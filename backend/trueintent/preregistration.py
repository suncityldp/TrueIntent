"""Write-once local preregistration records for future independent evaluations."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "protocols"


class Protocol(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol_intent: Literal["exploratory", "formal"]
    experiment_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    research_hypothesis: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    split_version: str = Field(min_length=1)
    prediction_target: str = Field(min_length=1)
    prediction_time: str = Field(min_length=1)
    primary_metric: str = Field(min_length=1)
    metric_direction: Literal["higher", "lower"]
    secondary_metrics: list[str]
    baseline: str = Field(min_length=1)
    candidate_model: str = Field(min_length=1)
    minimum_meaningful_effect: float | None = Field(ge=0, allow_inf_nan=False)
    confidence_level: float = Field(default=0.95, gt=0, lt=1, allow_inf_nan=False)
    sampling_unit: str = Field(min_length=1)
    required_sample_size: int | None = Field(ge=1)
    random_seeds: list[int] = Field(min_length=1)
    tuning_budget: str = Field(min_length=1)
    inference_budget: str = Field(min_length=1)
    subgroup_constraints: str = Field(min_length=1)
    calibration_requirements: str = Field(min_length=1)
    acceptance_rule: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_formal_threshold(self):
        if self.protocol_intent == "formal" and (self.minimum_meaningful_effect is None or self.required_sample_size is None):
            raise ValueError("正式实验须在冻结前确定最小有效改善与所需样本量")
        return self


def digest(protocol: dict) -> str:
    data = json.dumps(protocol, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def freeze(source: Path, output_dir: Path = DEFAULT_DIR) -> Path:
    protocol = Protocol.model_validate_json(source.read_text(encoding="utf-8-sig")).model_dump(mode="json")
    record = {
        "protocol_schema_version": "trueintent-prereg-v1",
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "protocol_sha256": digest(protocol),
        "protocol": protocol,
    }
    record["record_sha256"] = digest(record)
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"{protocol['experiment_id']}.json"
    with destination.open("x", encoding="utf-8") as file:
        json.dump(record, file, ensure_ascii=False, indent=2)
        file.write("\n")
    return destination


def verify_data(data: bytes) -> dict:
    record = json.loads(data.decode("utf-8-sig"))
    required = {"record_sha256", "protocol_schema_version", "protocol_sha256", "protocol", "frozen_at"}
    if not isinstance(record, dict) or not required <= record.keys() or not isinstance(record["frozen_at"], str):
        raise ValueError("预注册记录缺少必需字段")
    expected_record = digest({key: value for key, value in record.items() if key != "record_sha256"})
    if expected_record != record["record_sha256"]:
        raise ValueError("预注册记录摘要不匹配")
    if record["protocol_schema_version"] not in {"trueintent-prereg-v1", "marketbench-prereg-v1"}:
        raise ValueError("预注册协议版本不匹配")
    protocol = Protocol.model_validate(record["protocol"]).model_dump(mode="json")
    if digest(protocol) != record["protocol_sha256"]:
        raise ValueError("预注册协议摘要不匹配")
    frozen_at = datetime.fromisoformat(record["frozen_at"])
    if frozen_at.tzinfo is None or frozen_at.utcoffset() is None:
        raise ValueError("预注册冻结时间须包含时区")
    return record


def verify(path: Path) -> dict:
    record = verify_data(path.read_bytes())
    if path.stem != record["protocol"]["experiment_id"]:
        raise ValueError("预注册文件名与实验 ID 不匹配")
    return record


def evaluate_verdict(
    record: dict,
    improvement_interval: list[float] | tuple[float, float] | None,
    *,
    observed_sample_size: int | None = None,
    external_timing_verified: bool = False,
) -> dict:
    """Apply Spec 5.8 acceptance rule: L > delta -> PASS, U <= delta -> FAIL, else INCONCLUSIVE."""
    protocol = record["protocol"]
    intent = protocol["protocol_intent"]
    delta = protocol.get("minimum_meaningful_effect")
    required_n = protocol.get("required_sample_size")
    base = {
        "experiment_id": protocol["experiment_id"],
        "protocol_intent": intent,
        "primary_metric": protocol["primary_metric"],
        "minimum_meaningful_effect": delta,
        "required_sample_size": required_n,
        "observed_sample_size": observed_sample_size,
        "improvement_interval": list(improvement_interval) if improvement_interval is not None else None,
        "external_timing_verified": external_timing_verified,
    }
    if intent != "formal":
        return base | {
            "verdict": "EXPLORATORY",
            "reason": "预注册协议为 exploratory，仅记录探索性结果，不作正式 PASS/FAIL 判定",
        }
    if delta is None or required_n is None:
        return base | {"verdict": "BLOCKED", "reason": "正式协议缺少最小有效改善或所需样本量"}
    if improvement_interval is None or len(improvement_interval) != 2:
        return base | {"verdict": "BLOCKED", "reason": "缺少主指标改善值的配对置信区间，无法判定"}
    lower, upper = float(improvement_interval[0]), float(improvement_interval[1])
    if lower > upper:
        raise ValueError("改善值置信区间下界不能高于上界")
    if observed_sample_size is not None and observed_sample_size < required_n:
        return base | {
            "verdict": "INCONCLUSIVE",
            "reason": f"实际独立样本量 {observed_sample_size} 低于预注册所需样本量 {required_n}",
        }
    if lower > delta:
        if not external_timing_verified:
            return base | {
                "verdict": "BLOCKED",
                "statistical_signal": "interval_exceeds_delta",
                "reason": "统计区间下界超过最小有效改善，但外部上线时间或随机分组尚未核验，暂不能授予正式 PASS",
            }
        return base | {"verdict": "PASS", "reason": f"改善区间下界 {lower:.6g} > 最小有效改善 {delta:.6g} 且外部条件已核验"}
    if upper <= delta:
        return base | {"verdict": "FAIL", "reason": f"改善区间上界 {upper:.6g} <= 最小有效改善 {delta:.6g}"}
    return base | {"verdict": "INCONCLUSIVE", "reason": f"改善区间 [{lower:.6g}, {upper:.6g}] 跨越最小有效改善 {delta:.6g}"}


def main():
    parser = argparse.ArgumentParser(description="Freeze or verify a TrueIntent preregistration record")
    commands = parser.add_subparsers(dest="command", required=True)
    freeze_parser = commands.add_parser("freeze")
    freeze_parser.add_argument("source", type=Path)
    freeze_parser.add_argument("--output-dir", type=Path, default=DEFAULT_DIR)
    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "freeze":
        path = freeze(args.source, args.output_dir)
        record = verify(path)
        print(json.dumps({"path": str(path), "frozen_at": record["frozen_at"], "protocol_sha256": record["protocol_sha256"]}, ensure_ascii=False))
    else:
        record = verify(args.path)
        print(json.dumps({"experiment_id": record["protocol"]["experiment_id"], "frozen_at": record["frozen_at"], "protocol_sha256": record["protocol_sha256"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
