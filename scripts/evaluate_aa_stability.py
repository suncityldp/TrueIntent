"""Checkpointed copy-stability controls using the actual consumer and SSR pipeline."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import numpy as np

from marketbench.models import ExperimentInput
from marketbench.runner import PROMPT_VERSION, run


PROTOCOL = Path("reports/aa-stability-protocol.json")


def main(protocol_path=None):
    protocol_bytes = (protocol_path or PROTOCOL).read_bytes()
    protocol = json.loads(protocol_bytes)
    protocol_sha256 = hashlib.sha256(protocol_bytes).hexdigest()
    copies = protocol.get("variant_copies", {"A": protocol.get("copy"), "B": protocol.get("copy")})
    identical_copy = copies["A"] == copies["B"]
    calls_path = Path(protocol["calls_file"])
    calls_path.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if calls_path.exists():
        for line in calls_path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["protocol_sha256"] != protocol_sha256:
                raise ValueError("文案稳定性检查点与冻结协议不一致")
            if record["seed"] in existing:
                raise ValueError(f"重复的文案稳定性检查点：{record['seed']}")
            existing[record["seed"]] = record

    provider = {
        "base_url": protocol["base_url"], "chat_model": protocol["chat_model"],
        "embedding_model": protocol["embedding_model"], "embedding_prefix": protocol["embedding_prefix"],
        "temperature": protocol["temperature"],
    }
    variants = [
        {"id": variant_id, "name": "文案稳定性控制", "copy": copies[variant_id]}
        for variant_id in ("A", "B")
    ]
    with calls_path.open("a", encoding="utf-8") as output:
        for seed in protocol["seeds"]:
            experiment = ExperimentInput.model_validate({
                "product": protocol["product"], "variants": variants,
                "personas": protocol["personas"], "provider": provider, "seed": seed,
            })
            if seed in existing:
                saved = existing[seed]["result"]
                if saved["input"] != experiment.model_dump(exclude={"provider": {"api_key", "embedding_api_key"}}, by_alias=True) or saved["prompt_version"] != PROMPT_VERSION:
                    raise ValueError(f"文案稳定性检查点输入与当前执行条件不一致：{seed}")
                continue
            result = asyncio.run(run(experiment))
            record = {"protocol_sha256": protocol_sha256, "seed": seed, "result": result}
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            output.flush()
            existing[seed] = record

    run_deltas = []
    persona_deltas = []
    action_matches = []
    incomplete_seeds = []
    usage = {key: 0 for key in ("chat_calls_attempted", "chat_calls_succeeded", "chat_prompt_tokens_reported", "chat_completion_tokens_reported", "chat_latency_seconds", "embedding_calls", "embedding_input_count", "embedding_latency_seconds")}
    for seed in protocol["seeds"]:
        result = existing[seed]["result"]
        for key in usage:
            usage[key] += result["resource_usage"][key]
        pairs = {}
        for record in result["records"]:
            pairs.setdefault(record["persona_id"], {})[record["variant_id"]] = record
        for persona_id, pair in pairs.items():
            prompt_a = json.loads(pair["A"]["prompt"])
            prompt_b = json.loads(pair["B"]["prompt"])
            copy_a = prompt_a.pop("当前看到的营销方案")
            copy_b = prompt_b.pop("当前看到的营销方案")
            if prompt_a != prompt_b or copy_a != copies["A"] or copy_b != copies["B"] or (identical_copy and copy_a != copy_b):
                raise ValueError(f"文案稳定性输入条件不一致：{seed}/{persona_id}")
        if result["summary"]["paired_persona_count"] != len(protocol["personas"]):
            incomplete_seeds.append(seed)
            continue
        summaries = {variant["id"]: variant for variant in result["summary"]["variants"]}
        run_deltas.append({
            "seed": seed,
            "expected_intent_score_A_minus_B": summaries["A"]["expected_intent_score"] - summaries["B"]["expected_intent_score"],
            "top_two_box_A_minus_B": summaries["A"]["top_two_box_probability"] - summaries["B"]["top_two_box_probability"],
        })
        for pair in pairs.values():
            persona_deltas.append(pair["A"]["ssr"]["expected_intent_score"] - pair["B"]["ssr"]["expected_intent_score"])
            action_matches.append(pair["A"]["response"]["selected_action"] == pair["B"]["response"]["selected_action"])

    report = {
        "protocol_version": protocol["protocol_version"], "protocol_sha256": protocol_sha256,
        "copy_relation": "identical" if identical_copy else "semantic_equivalent_candidate",
        "prompt_version": PROMPT_VERSION, "planned_runs": len(protocol["seeds"]),
        "completed_runs": len(existing), "complete_paired_runs": len(run_deltas),
        "incomplete_seeds": incomplete_seeds, "run_deltas": run_deltas,
        "summary": {
            "mean_signed_expected_intent_score_difference": float(np.mean([row["expected_intent_score_A_minus_B"] for row in run_deltas])) if run_deltas else None,
            "mean_absolute_expected_intent_score_difference": float(np.mean(np.abs([row["expected_intent_score_A_minus_B"] for row in run_deltas]))) if run_deltas else None,
            "mean_absolute_persona_score_difference": float(np.mean(np.abs(persona_deltas))) if persona_deltas else None,
            "selected_action_agreement": float(np.mean(action_matches)) if action_matches else None,
        },
        "resource_usage": usage,
        "evaluation_status": f"exploratory_{'aa' if identical_copy else 'semantic_equivalence'}_{'complete' if not incomplete_seeds else 'incomplete'}",
        "scope": protocol["interpretation"], "calls_file": str(calls_path),
    }
    Path(protocol["report_file"]).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"evaluation_status": report["evaluation_status"], "summary": report["summary"], "resource_usage": usage}, ensure_ascii=False, indent=2))
    if incomplete_seeds:
        raise RuntimeError(f"文案稳定性控制未取得完整配对：{incomplete_seeds}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    main(parser.parse_args().protocol)
