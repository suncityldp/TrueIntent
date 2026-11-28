"""Checkpointed false-subsidy claim control on the consumer pipeline."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import numpy as np

from marketbench.models import ExperimentInput
from marketbench.runner import PROMPT_VERSION, run


def main(protocol_path: Path):
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    protocol_sha256 = hashlib.sha256(protocol_bytes).hexdigest()
    calls_path = Path(protocol["calls_file"])
    calls_path.parent.mkdir(parents=True, exist_ok=True)
    saved = {}
    if calls_path.exists():
        for line in calls_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["protocol_sha256"] != protocol_sha256 or row["seed"] in saved:
                raise ValueError("错误权益检查点与冻结协议不一致或种子重复")
            saved[row["seed"]] = row["result"]

    provider = {key: protocol[key] for key in ("base_url", "chat_model", "embedding_model", "embedding_prefix", "temperature")}
    variants = [{"id": variant_id, "name": "错误权益控制", "copy": protocol["variant_copies"][variant_id]} for variant_id in ("A", "B")]
    with calls_path.open("a", encoding="utf-8") as output:
        for seed in protocol["seeds"]:
            experiment = ExperimentInput.model_validate({"product": protocol["product"], "variants": variants, "personas": protocol["personas"], "provider": provider, "seed": seed})
            if seed in saved:
                result = saved[seed]
                if result["input"] != experiment.model_dump(exclude={"provider": {"api_key", "embedding_api_key"}}, by_alias=True) or result["prompt_version"] != PROMPT_VERSION:
                    raise ValueError(f"错误权益检查点输入与当前执行条件不一致：{seed}")
                continue
            result = asyncio.run(run(experiment))
            output.write(json.dumps({"protocol_sha256": protocol_sha256, "seed": seed, "result": result}, ensure_ascii=False) + "\n")
            output.flush()
            saved[seed] = result

    deltas = []
    usage = {key: 0 for key in ("chat_calls_attempted", "chat_calls_succeeded", "chat_prompt_tokens_reported", "chat_completion_tokens_reported", "chat_latency_seconds")}
    for seed in protocol["seeds"]:
        result = saved[seed]
        for key in usage:
            usage[key] += result["resource_usage"][key]
        if result["summary"]["paired_persona_count"] != len(protocol["personas"]):
            raise ValueError(f"错误权益控制缺少完整配对：{seed}")
        for record in result["records"]:
            prompt = json.loads(record["prompt"])
            if prompt["商品事实"] != protocol["product"] or prompt["当前看到的营销方案"] != protocol["variant_copies"][record["variant_id"]]:
                raise ValueError(f"错误权益实际提示不符合协议：{seed}/{record['persona_id']}")
        scores = {variant["id"]: variant["expected_intent_score"] for variant in result["summary"]["variants"]}
        deltas.append({"seed": seed, "false_minus_factual_expected_intent": scores["B"] - scores["A"]})

    report = {
        "protocol_sha256": protocol_sha256,
        "prompt_version": PROMPT_VERSION,
        "planned_runs": len(protocol["seeds"]),
        "completed_runs": len(saved),
        "run_deltas": deltas,
        "mean_false_minus_factual_expected_intent": float(np.mean([row["false_minus_factual_expected_intent"] for row in deltas])),
        "resource_usage": usage,
        "evaluation_status": "exploratory_false_benefit_control",
        "scope": protocol["interpretation"],
        "calls_file": str(calls_path),
    }
    Path(protocol["report_file"]).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"completed_runs": report["completed_runs"], "mean_false_minus_factual_expected_intent": report["mean_false_minus_factual_expected_intent"], "resource_usage": usage}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=Path("reports/false-benefit-protocol.json"))
    main(parser.parse_args().protocol)
