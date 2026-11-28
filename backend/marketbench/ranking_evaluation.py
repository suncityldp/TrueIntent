"""Independent observed A/B ranking metrics from frozen choices and counts."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from .evaluation import _read_csv


def _count(value: str, column: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{column} 必须为非负整数") from exc
    if number < 0:
        raise ValueError(f"{column} 必须为非负整数")
    return number


def evaluate(predictions: bytes, labels: bytes) -> dict:
    choices = _read_csv(predictions, {"id", "choice"}, "排序预测文件")
    outcomes = _read_csv(labels, {"id", "impressions_a", "clicks_a", "impressions_b", "clicks_b"}, "排序标签文件")
    choice_ids = {row["id"] for row in choices}
    outcome_ids = {row["id"] for row in outcomes}
    if choice_ids != outcome_ids:
        raise ValueError(f"预测与标签 id 不一致：缺少标签 {len(choice_ids - outcome_ids)} 组，缺少预测 {len(outcome_ids - choice_ids)} 组")
    by_id = {row["id"]: row for row in outcomes}
    chosen = []
    rates_a = []
    rates_b = []
    exposures_a = []
    exposures_b = []
    traffic = []
    for row in choices:
        if row["choice"] not in {"A", "B"}:
            raise ValueError("choice 必须为 A 或 B")
        observed = by_id[row["id"]]
        impressions_a = _count(observed["impressions_a"], "impressions_a")
        impressions_b = _count(observed["impressions_b"], "impressions_b")
        clicks_a = _count(observed["clicks_a"], "clicks_a")
        clicks_b = _count(observed["clicks_b"], "clicks_b")
        if not impressions_a or not impressions_b or clicks_a > impressions_a or clicks_b > impressions_b:
            raise ValueError("每组曝光须大于零，点击不得超过曝光")
        chosen.append(row["choice"] == "A")
        rates_a.append(clicks_a / impressions_a)
        rates_b.append(clicks_b / impressions_b)
        exposures_a.append(impressions_a)
        exposures_b.append(impressions_b)
        traffic.append(impressions_a + impressions_b)

    choose_a = np.asarray(chosen)
    rate_a = np.asarray(rates_a)
    rate_b = np.asarray(rates_b)
    weights = np.asarray(traffic)
    delta = rate_a - rate_b
    non_tie = delta != 0
    regret = np.maximum(rate_a, rate_b) - np.where(choose_a, rate_a, rate_b)
    random_regret = np.abs(delta) / 2
    standard_error = np.sqrt(rate_a * (1 - rate_a) / np.asarray(exposures_a) + rate_b * (1 - rate_b) / np.asarray(exposures_b))
    rng = np.random.default_rng(42)
    per_pair_gain = random_regret - regret
    gain = [float(100 * per_pair_gain[rng.integers(0, len(choices), len(choices))].mean()) for _ in range(1000)]
    return {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task": "observed_ab_ranking",
        "primary_metric": "macro_observed_regret_percentage_points",
        "sampling_unit": "CSV pair id",
        "evaluation_status": "exploratory",
        "status_reason": "复算原始计数的观测排序；分组随机性、预测冻结时点及目标业务外推须另行核验",
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(),
        "label_sha256": hashlib.sha256(labels).hexdigest(),
        "pairs": len(choices),
        "exact_ctr_ties": int((~non_tie).sum()),
        "uncertain_observed_winners_1_96_se": int((np.abs(delta) <= 1.96 * standard_error).sum()),
        "observed_pair_accuracy": float(np.mean(choose_a[non_tie] == (delta[non_tie] > 0))) if non_tie.any() else None,
        "macro_observed_regret_percentage_points": float(100 * regret.mean()),
        "traffic_weighted_observed_regret_percentage_points": float(100 * np.average(regret, weights=weights)),
        "random_expected_regret_percentage_points": float(100 * random_regret.mean()),
        "random_expected_traffic_weighted_regret_percentage_points": float(100 * np.average(random_regret, weights=weights)),
        "regret_gain_vs_random_95pct_pair_bootstrap_interval_pp": np.quantile(gain, [0.025, 0.975]).tolist(),
        "bootstrap_unit": "CSV pair id",
        "bootstrap_repetitions": 1000,
    }


def main():
    parser = argparse.ArgumentParser(description="独立复算同一实验两方案的观测点击排序")
    parser.add_argument("predictions", type=Path, help="CSV: id,choice（A/B）")
    parser.add_argument("labels", type=Path, help="CSV: id,impressions_a,clicks_a,impressions_b,clicks_b")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.predictions.read_bytes(), args.labels.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
