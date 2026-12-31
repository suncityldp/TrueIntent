"""Freeze exploratory paid-rate predictions before importing outcome counts."""

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path
from uuid import uuid4

import joblib
import numpy as np
from pydantic import ValidationError

from .business_data import (
    BusinessPredictionInput,
    EXTENDED_PREDICTION_FIELDS,
    LEGACY_PREDICTION_FIELDS,
    OPTIONAL_PRELAUNCH_FIELDS,
    PREDICTION_FIELDS,
    _has_extended_prelaunch,
    prediction_row_id,
)
from .business_features import parse_prospective_feature_batch
from .business_training import _augmented_frame, _logit, feature_frame
from .preregistration import verify_data as verify_preregistration_data


MODELS = (
    "historical",
    "channel_audience_smoothed",
    "pairwise_delta_glm",
    "pairwise_delta_glm_platt",
    "pairwise_delta_glm_isotonic",
    "logistic",
    "catboost",
    "logistic_platt",
    "logistic_isotonic",
    "catboost_platt",
    "catboost_isotonic",
    "cascaded_netcvr",
    "cascaded_netcvr_platt",
    "cascaded_netcvr_isotonic",
)
ENHANCED_PREFIXES = (
    ("pairwise_delta_glm_plus_", "ablation_pairwise_delta_glm"),
    ("cascaded_netcvr_plus_", "ablation_cascaded_netcvr"),
    ("logistic_plus_", "ablation_logistic"),
    ("catboost_plus_", "ablation_catboost"),
)


def parse_inputs(data: bytes) -> list[dict]:
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("事前预测输入须为 UTF-8 CSV") from exc
    reader = csv.DictReader(StringIO(source, newline=""))
    headers = reader.fieldnames
    header_set = set(headers) - {"id"} if headers else set()
    valid_header_base = (
        header_set == set(LEGACY_PREDICTION_FIELDS)
        or header_set == set(PREDICTION_FIELDS)
        or (set(PREDICTION_FIELDS) <= header_set <= set(EXTENDED_PREDICTION_FIELDS))
    )
    if headers is None or len(headers) != len(set(headers)) or not valid_header_base:
        raise ValueError("事前预测输入只允许稳定 id 和事前字段；不能包含结果计数")
    records = list(reader)
    if not records or any(None in record or any(value is None for value in record.values()) for record in records):
        raise ValueError("事前预测输入存在空行、缺少字段值或多余列")
    rows = []
    seen = set()
    for record in records:
        values = {field: record[field] for field in EXTENDED_PREDICTION_FIELDS if field in record}
        if values.get("assignment_unit") == "":
            values["assignment_unit"] = None
        if values.get("list_price") == "":
            values["list_price"] = None
        try:
            row = BusinessPredictionInput.model_validate(values).model_dump(mode="json")
        except ValidationError as exc:
            raise ValueError(f"事前预测输入 {record.get('id', '无 ID 行')} 无效：{'; '.join(error['msg'] for error in exc.errors())}") from exc
        row_id = prediction_row_id(row)
        if "id" in record and row_id != record["id"]:
            raise ValueError(f"事前预测输入 {record['id']} 与字段快照不匹配")
        if row_id in seen:
            raise ValueError(f"事前预测输入 id 重复：{row_id}")
        seen.add(row_id)
        rows.append(row)
    return rows


def predict(input_data: bytes, model_dir: Path, model_name: str, output: Path,
            ai_feature_files: list[bytes] | None = None, catalog_model_id: str | None = None,
            preregistration_data: bytes | None = None) -> dict:
    enhanced_match = next(((p, sk) for p, sk in ENHANCED_PREFIXES if model_name.startswith(p)), None)
    enhanced_prefix = enhanced_match[0] if enhanced_match else None
    enhanced = enhanced_prefix is not None
    if model_name not in MODELS and not enhanced:
        raise ValueError(f"模型须为基础模型或训练清单中的 *_plus_<AI 特征族>：{', '.join(MODELS)}")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("预测输出目录必须为空，以免覆盖已冻结的预测")
    rows = parse_inputs(input_data)
    preregistration = None
    if preregistration_data is not None:
        record = verify_preregistration_data(preregistration_data)
        experiment_ids = {row["experiment_id"] for row in rows}
        if experiment_ids != {record["protocol"]["experiment_id"]}:
            raise ValueError("预注册实验 ID 与全部预测输入行不一致")
        preregistration = {
            "experiment_id": record["protocol"]["experiment_id"],
            "protocol_intent": record["protocol"]["protocol_intent"],
            "frozen_at": record["frozen_at"],
            "protocol_sha256": record["protocol_sha256"],
            "record_sha256": hashlib.sha256(preregistration_data).hexdigest(),
        }
    manifest_data = (model_dir / "manifest.json").read_bytes()
    manifest = json.loads(manifest_data)
    model_data = (model_dir / "models.joblib").read_bytes()
    model_sha256 = hashlib.sha256(model_data).hexdigest()
    if model_sha256 != manifest["model_sha256"]:
        raise ValueError("模型文件与训练清单 SHA-256 不一致")
    models = joblib.load(BytesIO(model_data))
    if models["feature_version"] != manifest["feature_version"]:
        raise ValueError("模型特征版本与训练清单不一致")
    feature_files_by_family = {}
    feature_batches = {}
    extended_features = models["feature_version"] in {"business-basic-v3", "business-clean-extended-v4"}
    drop_length_features = bool(models.get("drop_length_features", False))
    calibration = None
    base = model_name
    if model_name.endswith(("_platt", "_isotonic")):
        base, calibration = model_name.rsplit("_", 1)
    if enhanced:
        assert enhanced_match is not None
        family_key = base.removeprefix(enhanced_prefix)
        store_key = enhanced_match[1]
        if family_key not in models.get(store_key, {}):
            raise ValueError(f"模型文件未包含 {model_name}")
        if calibration and base not in models.get("calibrators", {}):
            raise ValueError(f"模型文件未包含 {model_name} 校准器")
        required_families = {"content_embedding", "ssr"} if family_key == "content_embedding_ssr" else {family_key}
        for data in ai_feature_files or []:
            batch = parse_prospective_feature_batch(data, hashlib.sha256(input_data).hexdigest(), rows)
            family = batch["family"]
            if family in feature_batches:
                raise ValueError(f"重复的事前 AI 特征族：{family}")
            expected = manifest["ai_feature_batches"].get(family)
            if expected is None or (batch["version"], batch["model_id"], list(batch["columns"])) != (
                expected["version"], expected["model_id"], expected["columns"]
            ):
                raise ValueError(f"{family} 特征版本、模型 ID 或列与训练清单不一致")
            feature_batches[family] = batch
            feature_files_by_family[family] = data
        if set(feature_batches) != required_families:
            raise ValueError(f"{model_name} 需要事前 AI 特征族：{', '.join(sorted(required_families))}")
    elif ai_feature_files:
        raise ValueError("基础模型不接收 AI 特征文件；请选择对应的 *_plus_<AI 特征族> 模型")
    elif calibration and base not in models["calibrators"]:
        raise ValueError(f"模型文件未包含 {model_name} 校准器")
    if enhanced:
        ordered_batches = [feature_batches[family] for family in ("content_embedding", "ssr") if family in feature_batches]
        ordered_batches += [batch for family, batch in feature_batches.items() if family not in {"content_embedding", "ssr"}]
        values = models[store_key][family_key].predict_proba(
            _augmented_frame(rows, ordered_batches, preprocessing=models.get("journey_preprocessing"), extended=extended_features, drop_length_features=drop_length_features)
        )[:, 1]
    elif base == "historical":
        values = np.full(len(rows), models["global_rate"])
    elif base == "channel_audience_smoothed":
        values = np.asarray([
            (models["segment_totals"].get((row["channel"], row["audience_id"]), (0, 0))[0]
             + 20 * models["global_rate"])
            / (models["segment_totals"].get((row["channel"], row["audience_id"]), (0, 0))[1] + 20)
            for row in rows
        ])
    else:
        if base not in models:
            raise ValueError(f"模型文件未包含 {model_name}")
        frame = feature_frame(rows, extended=extended_features, drop_length_features=drop_length_features)
        if models["feature_version"] == "business-basic-v1":
            frame = frame.drop(columns="segment_id")
        values = models[base].predict_proba(frame)[:, 1]
    if calibration == "platt":
        values = models["calibrators"][base]["platt"].predict_proba(_logit(values))[:, 1]
    elif calibration == "isotonic":
        values = models["calibrators"][base]["isotonic"].predict(values)
    interval = models["prediction_interval"]
    radius = interval["radius_by_model"][model_name] if interval else None
    csv_output = StringIO(newline="")
    writer = csv.writer(csv_output)
    writer.writerow(("id", "probability", "baseline_probability", "lower_probability", "upper_probability")
                    if radius is not None else ("id", "probability", "baseline_probability"))
    for row, value in zip(rows, values, strict=True):
        record = (prediction_row_id(row), float(value), models["global_rate"])
        if radius is not None:
            record += (max(0.0, float(value) - radius), min(1.0, float(value) + radius))
        writer.writerow(record)
    prediction_data = csv_output.getvalue().encode("utf-8")
    normalized_output = StringIO(newline="")
    normalized_fields = EXTENDED_PREDICTION_FIELDS if any(_has_extended_prelaunch(row) for row in rows) else PREDICTION_FIELDS
    normalized_writer = csv.DictWriter(normalized_output, fieldnames=("id",) + normalized_fields)
    normalized_writer.writeheader()
    for row in rows:
        normalized_writer.writerow({"id": prediction_row_id(row), **{field: row.get(field, "") if row.get(field) is not None else "" for field in normalized_fields}})
    normalized_data = normalized_output.getvalue().encode("utf-8")
    prediction_at = datetime.now(timezone.utc)
    if preregistration is not None and datetime.fromisoformat(preregistration["frozen_at"]) > prediction_at:
        raise ValueError("预注册冻结时间晚于本机预测时间")
    prediction_local_date = prediction_at.astimezone().date().isoformat()
    first_measurement_date = min(row["measurement_start"] for row in rows)
    if first_measurement_date > prediction_local_date:
        timing_status = "exploratory_local_lock"
        timing_reason = "本机预测日期早于全部统计开始日；仍须用独立上线时间与外部登记记录核验"
    elif first_measurement_date == prediction_local_date:
        timing_status = "same_day_timing_unverified"
        timing_reason = "预测与至少一行统计开始日期相同；只有日期没有上线时刻，不能判定先后"
    else:
        timing_status = "retrospective_replay"
        timing_reason = "至少一行统计开始日期早于本机预测日期；此包不能作为上线前预测证据"
    forecast = {
        "forecast_id": str(uuid4()), "prediction_time": prediction_at.isoformat(),
        "prediction_local_date": prediction_local_date,
        "evaluation_status": timing_status,
        "prediction_target": "aggregate_net_paid_user_rate" if models.get("target") == "net_paid_rate" else "aggregate_paid_user_rate",
        "model_capability_status": manifest["evaluation_status"],
        "status_reason": timing_reason,
        "input_sha256": hashlib.sha256(input_data).hexdigest(),
        "normalized_input_sha256": hashlib.sha256(normalized_data).hexdigest(),
        "input_rows": len(rows), "input_ids": [prediction_row_id(row) for row in rows],
        "target_audiences": sorted({row["audience_id"] for row in rows}),
        "measurement_start_dates": sorted({row["measurement_start"] for row in rows}),
        "prediction_model_version": f"{model_name}:{model_sha256}",
        "catalog_model_id": catalog_model_id,
        "feature_version": manifest["feature_version"],
        "calibration_version": manifest["calibration"]["versions"].get(calibration) if calibration else None,
        "training_data_version": manifest["source_sha256"],
        "training_manifest_sha256": hashlib.sha256(manifest_data).hexdigest(),
        "model_sha256": model_sha256, "prediction_sha256": hashlib.sha256(prediction_data).hexdigest(),
        "ai_feature_batches": {family: {key: batch[key] for key in ("sha256", "source_sha256", "version", "model_id", "columns", "earliest_available_at", "latest_available_at", "simulation_run_ids", "simulation_run_id") if key in batch}
                               for family, batch in sorted(feature_batches.items())},
        "prediction_interval": {"method": manifest["prediction_interval"]["method"],
                                "alpha": interval["alpha"], "radius": radius} if interval else None,
        "evaluation_protocol": ("已关联本地冻结预注册记录；聚合标签回流后按稳定 id 独立复算；正式验收需外部时点与独立标签核验"
                                if preregistration is not None else "聚合标签回流后按稳定 id 独立复算；正式科学验收需另行预注册"),
        "preregistration": preregistration,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "input.csv").write_bytes(input_data)
    (output / "normalized-inputs.csv").write_bytes(normalized_data)
    (output / "predictions.csv").write_bytes(prediction_data)
    if preregistration_data is not None:
        (output / "preregistration.json").write_bytes(preregistration_data)
    for family, data in feature_files_by_family.items():
        (output / f"features-{family}.csv").write_bytes(data)
    forecast_data = json.dumps(forecast, ensure_ascii=False, indent=2).encode("utf-8")
    (output / "forecast.json").write_bytes(forecast_data)
    (output / "forecast.sha256").write_text(hashlib.sha256(forecast_data).hexdigest() + "  forecast.json\n", encoding="ascii")
    return forecast


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="用已训练业务基线冻结无结果列的新方案预测")
    parser.add_argument("input_csv", type=Path)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--feature-file", type=Path, action="append", default=[])
    parser.add_argument("--preregistration", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    forecast = predict(args.input_csv.read_bytes(), args.model_dir, args.model, args.output,
                       [path.read_bytes() for path in args.feature_file],
                       preregistration_data=args.preregistration.read_bytes() if args.preregistration else None)
    print(json.dumps({"forecast_id": forecast["forecast_id"], "prediction_time": forecast["prediction_time"],
                      "forecast_sha256": hashlib.sha256((args.output / "forecast.json").read_bytes()).hexdigest()}, ensure_ascii=False))
