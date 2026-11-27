"""Describe choice diversity in the frozen Upworthy LLM holdout without new calls."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from marketbench.creative import _metrics, prepare_pairs, split_pairs
from evaluate_upworthy_llm import PERSONAS


SOURCE = Path("data/upworthy/exploratory.csv")
REPORT = Path("reports/upworthy-llm-holdout.json")
OUTPUT = Path("reports/upworthy-persona-heterogeneity.json")


def main():
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != report["dataset_sha256"]:
        raise ValueError("Upworthy 原始数据与留出报告不一致")
    pairs, _ = prepare_pairs(pd.read_csv(SOURCE))
    _, holdout = split_pairs(pairs)
    selected = holdout.set_index("test_id").loc[report["selected_test_ids"]].reset_index()
    records = [json.loads(line) for line in Path(report["calls_file"]).read_text(encoding="utf-8").splitlines() if line]
    frozen_records = [row for row in records if row["protocol_version"] == "upworthy-click-choice-holdout-v1"]
    by_key = {(row["test_id"], row["condition"], row["repetition"]): row for row in frozen_records}
    if len(frozen_records) != len(by_key) or len(by_key) != report["total_calls"] or len(selected) != report["evaluated_pairs"]:
        raise ValueError("原始调用或留出样本数与报告不一致")

    choices = {
        condition: np.asarray([[by_key[(test_id, condition, repetition)]["canonical_choice"] == "a" for repetition in range(3)] for test_id in report["selected_test_ids"]])
        for condition in ("no_persona", "synthetic_persona")
    }
    for condition, baseline in (("no_persona", "repeated_no_persona"), ("synthetic_persona", "synthetic_persona_panel")):
        majority = np.sum(choices[condition], axis=1) >= 2
        observed = _metrics(selected, majority)
        if abs(observed["macro_observed_regret_percentage_points"] - report["baselines"][baseline]["macro_observed_regret_percentage_points"]) > 1e-12:
            raise ValueError(f"{condition} 的原始选择与主报告不一致")
    diversity = {}
    for condition, values in choices.items():
        agreements = [values[:, first] == values[:, second] for first, second in ((0, 1), (0, 2), (1, 2))]
        diversity[condition] = {
            "unanimous_pair_fraction": float(np.mean(np.logical_and.reduce(agreements))),
            "mean_pairwise_choice_agreement": float(np.mean(agreements)),
            "two_to_one_pairs": int(np.sum(~np.logical_and.reduce(agreements))),
        }
    profile_metrics = {
        PERSONAS[index]: _metrics(selected, choices["synthetic_persona"][:, index])
        for index in range(3)
    }
    output = {
        "source_report": str(REPORT),
        "dataset_sha256": report["dataset_sha256"],
        "evaluated_pairs": len(selected),
        "condition_diversity": diversity,
        "same_repetition_cross_condition_choice_agreement": float(np.mean(choices["no_persona"] == choices["synthetic_persona"])),
        "synthetic_profile_metrics": profile_metrics,
        "evaluation_status": "post_hoc_exploratory_diagnostic",
        "scope": "Choice diversity in three stochastic calls is not evidence that synthetic profiles reproduce real population heterogeneity.",
    }
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
