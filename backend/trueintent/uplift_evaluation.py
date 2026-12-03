"""Evaluate a frozen binary treatment policy on separate randomized outcomes."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from .evaluation import _probability, _read_csv


def _binary(value: str, column: str) -> int:
    if value not in {"0", "1"}:
        raise ValueError(f"{column} 必须为 0 或 1")
    return int(value)


def evaluate(predictions: bytes, labels: bytes) -> dict:
    policy_rows = _read_csv(predictions, {"id", "choice"}, "策略预测文件")
    outcome_rows = _read_csv(labels, {"id", "treatment", "outcome", "propensity"}, "随机实验标签文件")
    policy_ids = {row["id"] for row in policy_rows}
    outcome_ids = {row["id"] for row in outcome_rows}
    if policy_ids != outcome_ids:
        raise ValueError(f"预测与标签 id 不一致：缺少标签 {len(policy_ids - outcome_ids)} 条，缺少预测 {len(outcome_ids - policy_ids)} 条")

    by_id = {row["id"]: row for row in outcome_rows}
    choice, treatment, outcome, propensity = [], [], [], []
    for row in policy_rows:
        observed = by_id[row["id"]]
        choice.append(_binary(row["choice"], "choice"))
        treatment.append(_binary(observed["treatment"], "treatment"))
        outcome.append(_binary(observed["outcome"], "outcome"))
        probability = _probability(observed["propensity"], "propensity")
        if probability in {0, 1}:
            raise ValueError("随机分配概率 propensity 必须严格介于 0 与 1 之间")
        propensity.append(probability)

    choice = np.asarray(choice)
    treatment = np.asarray(treatment)
    outcome = np.asarray(outcome)
    propensity = np.asarray(propensity)
    if len(np.unique(treatment)) != 2:
        raise ValueError("独立实验标签必须同时包含处理组与对照组")
    treatment_value = (treatment == 1) * outcome / propensity
    control_value = (treatment == 0) * outcome / (1 - propensity)
    policy_value = np.where(choice == 1, treatment_value, control_value)
    difference = policy_value - control_value
    rng = np.random.default_rng(42)
    interval = np.quantile([100 * difference[rng.integers(0, len(choice), len(choice))].mean() for _ in range(2000)], [0.025, 0.975]).tolist() if len(choice) > 1 else None
    return {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task": "randomized_binary_policy_value",
        "primary_metric": "policy_minus_all_control_percentage_points",
        "sampling_unit": "randomized unit id",
        "method": "Horvitz-Thompson inverse-propensity weighting; unit bootstrap with fixed seed 42",
        "evaluation_status": "exploratory",
        "status_reason": "只复算已提供的分配概率和结果；随机化、分配概率来源、预测冻结时点与业务适用范围须外部核验",
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(),
        "label_sha256": hashlib.sha256(labels).hexdigest(),
        "units": len(choice),
        "assigned_treatment": int(treatment.sum()),
        "policy_treatment_share": float(choice.mean()),
        "policy_value": float(policy_value.mean()),
        "all_control_value": float(control_value.mean()),
        "all_treatment_value": float(treatment_value.mean()),
        "policy_minus_all_control_percentage_points": float(100 * difference.mean()),
        "policy_minus_all_control_95pct_unit_bootstrap_interval_pp": interval,
        "bootstrap_repetitions": 2000 if interval is not None else 0,
    }


def main():
    parser = argparse.ArgumentParser(description="独立复算随机实验中冻结二元策略的价值")
    parser.add_argument("predictions", type=Path, help="CSV: id,choice（0/1）")
    parser.add_argument("labels", type=Path, help="CSV: id,treatment,outcome,propensity")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.predictions.read_bytes(), args.labels.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
