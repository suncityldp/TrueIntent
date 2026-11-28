"""Compare frozen five-level intent distributions with separate human ratings."""

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from .evaluation import _read_csv, _probability


LEVELS = range(1, 6)
PROBABILITY_COLUMNS = [f"p{level}" for level in LEVELS]
COUNT_COLUMNS = [f"count_{level}" for level in LEVELS]


def evaluate(predictions: bytes, labels: bytes) -> dict:
    prediction_rows = _read_csv(predictions, {"id", *PROBABILITY_COLUMNS}, "意向预测文件")
    label_rows = _read_csv(labels, {"id", *COUNT_COLUMNS}, "真人标签文件")
    prediction_ids = {row["id"] for row in prediction_rows}
    label_ids = {row["id"] for row in label_rows}
    if prediction_ids != label_ids:
        raise ValueError(f"预测与标签 id 不一致：缺少标签 {len(prediction_ids - label_ids)} 项，缺少预测 {len(label_ids - prediction_ids)} 项")

    label_by_id = {row["id"]: row for row in label_rows}
    items = []
    for row in prediction_rows:
        probability = np.asarray([_probability(row[column], column) for column in PROBABILITY_COLUMNS])
        if not math.isclose(float(probability.sum()), 1.0, abs_tol=1e-6, rel_tol=0):
            raise ValueError("五级意向概率之和必须为 1")
        try:
            counts = np.asarray([int(label_by_id[row["id"]][column]) for column in COUNT_COLUMNS])
        except (TypeError, ValueError) as exc:
            raise ValueError("真人五级计数必须为非负整数") from exc
        if np.any(counts < 0) or not counts.sum():
            raise ValueError("真人五级计数必须为非负整数，且每项至少有一份标签")
        observed = counts / counts.sum()
        cdf_distance = np.abs(np.cumsum(probability)[:-1] - np.cumsum(observed)[:-1])
        items.append({
            "id": row["id"],
            "human_rating_count": int(counts.sum()),
            "wasserstein_1_to_5": float(cdf_distance.sum()),
            "ks_similarity": float(1 - cdf_distance.max()),
            "predicted_mean_level": float(np.dot(probability, list(LEVELS))),
            "human_mean_level": float(np.dot(observed, list(LEVELS))),
        })

    distances = np.asarray([item["wasserstein_1_to_5"] for item in items])
    counts = np.asarray([item["human_rating_count"] for item in items])
    rng = np.random.default_rng(42)
    interval = np.quantile([distances[rng.integers(0, len(items), len(items))].mean() for _ in range(2000)], [0.025, 0.975]).tolist() if len(items) > 1 else None
    return {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task": "five_level_intent_distribution",
        "primary_metric": "macro_wasserstein_1_to_5",
        "sampling_unit": "CSV stimulus id",
        "evaluation_status": "exploratory",
        "status_reason": "只复算冻结概率与独立真人计数；同刺激匹配、标签来源与预测冻结时点须外部核验",
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(),
        "label_sha256": hashlib.sha256(labels).hexdigest(),
        "stimuli": len(items),
        "human_ratings": int(counts.sum()),
        "macro_wasserstein_1_to_5": float(distances.mean()),
        "human_count_weighted_wasserstein_1_to_5": float(np.average(distances, weights=counts)),
        "macro_ks_similarity": float(np.mean([item["ks_similarity"] for item in items])),
        "macro_wasserstein_95pct_stimulus_bootstrap_interval": interval,
        "bootstrap_repetitions": 2000 if interval is not None else 0,
        "items": items,
    }


def main():
    parser = argparse.ArgumentParser(description="独立复算五级 SSR 意向分布与真人标签")
    parser.add_argument("predictions", type=Path, help="CSV: id,p1,p2,p3,p4,p5")
    parser.add_argument("labels", type=Path, help="CSV: id,count_1,count_2,count_3,count_4,count_5")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.predictions.read_bytes(), args.labels.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
