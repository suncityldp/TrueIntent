"""Separate profile composition and repeated-generation variation in the A/A control."""

import hashlib
import json
from pathlib import Path

import numpy as np


PROTOCOL = Path("reports/aa-stability-protocol.json")
REPORT = Path("reports/aa-sampling-variance.json")


def main():
    protocol_bytes = PROTOCOL.read_bytes()
    protocol = json.loads(protocol_bytes)
    calls = Path(protocol["calls_file"])
    participants = [item["id"] for item in protocol["personas"]]
    expected = {(seed, variant, pid) for seed in protocol["seeds"] for variant in ("A", "B") for pid in participants}
    observed = {}
    prompts = {}
    for line in calls.read_text(encoding="utf-8").splitlines():
        run = json.loads(line)
        if run["protocol_sha256"] != hashlib.sha256(protocol_bytes).hexdigest():
            raise ValueError("A/A 调用不属于冻结协议")
        seed = run["seed"]
        if run["result"]["summary"]["paired_persona_count"] != len(participants):
            raise ValueError(f"A/A 未完整配对：{seed}")
        for record in run["result"]["records"]:
            key = (seed, record["variant_id"], record["persona_id"])
            if key not in expected or key in observed or record["status"] != "ok":
                raise ValueError(f"A/A 调用缺失、重复或失败：{key}")
            score = float(record["ssr"]["expected_intent_score"])
            if not np.isfinite(score) or not 1 <= score <= 5:
                raise ValueError(f"SSR 分数无效：{key}")
            observed[key] = score
            prompt = json.loads(record["prompt"])
            previous = prompts.setdefault(record["persona_id"], prompt)
            if prompt != previous:
                raise ValueError(f"同一画像的消费者提示发生变化：{key}")
    if set(observed) != expected or len(prompts) != len(participants):
        raise ValueError("A/A 调用数量或画像集合不完整")

    scores = np.asarray([[observed[seed, variant, pid] for seed in protocol["seeds"] for variant in ("A", "B")] for pid in participants])
    profile_means = scores.mean(axis=1)
    profile_variances = scores.var(axis=1)
    composition_variance = float(profile_means.var())
    generation_variance = float(profile_variances.mean())
    total_variance = composition_variance + generation_variance
    if not np.isclose(total_variance, scores.var()):
        raise ValueError("画像与重复生成方差未能还原总方差")
    report = {
        "source_protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
        "source_calls_sha256": hashlib.sha256(calls.read_bytes()).hexdigest(),
        "profile_count": len(participants),
        "repeat_count_per_profile": scores.shape[1],
        "profile_score_mean": {pid: float(mean) for pid, mean in zip(participants, profile_means)},
        "profile_generation_sd": {pid: float(np.sqrt(variance)) for pid, variance in zip(participants, profile_variances)},
        "single_draw_variance": {
            "profile_composition": composition_variance,
            "repeated_generation": generation_variance,
            "total": total_variance,
        },
        "iid_panel_mean_sd": {
            str(size): {
                "profile_composition": float(np.sqrt(composition_variance / size)),
                "repeated_generation": float(np.sqrt(generation_variance / size)),
                "total": float(np.sqrt(total_variance / size)),
            }
            for size in (3, 10, 30)
        },
        "evaluation_status": "exploratory_three_synthetic_profile_resampling",
        "scope": "Exact empirical-mixture variance decomposition under equal-probability draws from three fixed synthetic profiles and their twelve saved A/A responses. Run seeds changed call order, not the model RNG seed; no real-person sampling or business outcome validation.",
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"single_draw_variance": report["single_draw_variance"], "iid_panel_mean_sd": report["iid_panel_mean_sd"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
