"""Checkpointed paired price control using the consumer and SSR pipeline."""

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
            item = json.loads(line)
            if item["protocol_sha256"] != protocol_sha256:
                raise ValueError("价格控制检查点与冻结协议不一致")
            key = (item["seed"], item["condition"])
            if key in saved:
                raise ValueError(f"重复的价格控制检查点：{key}")
            saved[key] = item["result"]

    provider = {key: protocol[key] for key in ("base_url", "chat_model", "embedding_model", "embedding_prefix", "temperature")}
    variants = [{"id": variant_id, "name": "同文案重复", "copy": protocol["copy"]} for variant_id in ("A", "B")]
    with calls_path.open("a", encoding="utf-8") as output:
        for seed in protocol["seeds"]:
            for condition, price in protocol["conditions"].items():
                product = {**protocol["product"], "final_price": price}
                experiment = ExperimentInput.model_validate({"product": product, "variants": variants, "personas": protocol["personas"], "provider": provider, "seed": seed})
                key = (seed, condition)
                if key in saved:
                    result = saved[key]
                    if result["input"] != experiment.model_dump(exclude={"provider": {"api_key", "embedding_api_key"}}, by_alias=True) or result["prompt_version"] != PROMPT_VERSION:
                        raise ValueError(f"价格控制检查点输入与当前执行条件不一致：{key}")
                    continue
                result = asyncio.run(run(experiment))
                output.write(json.dumps({"protocol_sha256": protocol_sha256, "seed": seed, "condition": condition, "result": result}, ensure_ascii=False) + "\n")
                output.flush()
                saved[key] = result

    rows = []
    usage = {key: 0 for key in ("chat_calls_attempted", "chat_calls_succeeded", "chat_prompt_tokens_reported", "chat_completion_tokens_reported", "chat_latency_seconds")}
    for seed in protocol["seeds"]:
        scores = {}
        for condition in protocol["conditions"]:
            result = saved[(seed, condition)]
            for key in usage:
                usage[key] += result["resource_usage"][key]
            if result["summary"]["paired_persona_count"] != len(protocol["personas"]):
                raise ValueError(f"价格控制缺少完整配对：{seed}/{condition}")
            scores[condition] = float(np.mean([variant["expected_intent_score"] for variant in result["summary"]["variants"]]))
            for record in result["records"]:
                prompt = json.loads(record["prompt"])
                if prompt["商品事实"]["final_price"] != protocol["conditions"][condition] or prompt["当前看到的营销方案"] != protocol["copy"]:
                    raise ValueError(f"价格控制实际提示不符合协议：{seed}/{condition}")
        rows.append({"seed": seed, "base_expected_intent": scores["base"], "lower_expected_intent": scores["lower"], "lower_minus_base": scores["lower"] - scores["base"]})

    report = {
        "protocol_sha256": protocol_sha256,
        "prompt_version": PROMPT_VERSION,
        "planned_runs": len(protocol["seeds"]) * len(protocol["conditions"]),
        "completed_runs": len(saved),
        "run_deltas": rows,
        "mean_lower_minus_base": float(np.mean([row["lower_minus_base"] for row in rows])),
        "positive_seed_count": sum(row["lower_minus_base"] > 0 for row in rows),
        "resource_usage": usage,
        "evaluation_status": "exploratory_price_sensitivity_control",
        "scope": protocol["interpretation"],
        "calls_file": str(calls_path),
    }
    Path(protocol["report_file"]).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"completed_runs": report["completed_runs"], "mean_lower_minus_base": report["mean_lower_minus_base"], "positive_seed_count": report["positive_seed_count"], "resource_usage": usage}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=Path("reports/price-sensitivity-protocol.json"))
    main(parser.parse_args().protocol)
