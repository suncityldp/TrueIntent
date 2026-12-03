"""Recompute binary conversion metrics from frozen predictions and separate labels."""

import argparse
import csv
import hashlib
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
from sklearn.metrics import roc_auc_score


def _read_csv(data: bytes, required: set[str], name: str) -> list[dict[str, str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} 必须为 UTF-8 CSV") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if reader.fieldnames is None or len(reader.fieldnames) != len(set(reader.fieldnames)) or not required <= set(reader.fieldnames):
        raise ValueError(f"{name} 必须包含且不重复列：{', '.join(sorted(required))}")
    rows = list(reader)
    if not rows or any(None in row or not row["id"].strip() for row in rows):
        raise ValueError(f"{name} 存在空行、额外列或空 id")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{name} 的 id 必须唯一")
    return rows


def _probability(value: str, column: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{column} 必须为 0 到 1 的有限概率") from exc
    if not math.isfinite(number) or not 0 <= number <= 1:
        raise ValueError(f"{column} 必须为 0 到 1 的有限概率")
    return number


def _metrics(labels: np.ndarray, probabilities: np.ndarray) -> dict:
    clipped = np.clip(probabilities, 1e-15, 1 - 1e-15)
    losses = -(labels * np.log(clipped) + (1 - labels) * np.log1p(-clipped))
    bins = np.minimum((probabilities * 10).astype(int), 9)
    ece = sum(float(np.mean(bins == index) * abs(np.mean(labels[bins == index]) - np.mean(probabilities[bins == index]))) for index in range(10) if np.any(bins == index))
    return {
        "log_loss": float(losses.mean()),
        "brier_score": float(np.mean((probabilities - labels) ** 2)),
        "ece_10_bins": ece,
        "roc_auc": float(roc_auc_score(labels, probabilities)) if len(np.unique(labels)) == 2 else None,
    }


def evaluate(predictions: bytes, labels: bytes) -> dict:
    prediction_rows = _read_csv(predictions, {"id", "probability"}, "预测文件")
    label_rows = _read_csv(labels, {"id", "label"}, "标签文件")
    prediction_ids = {row["id"] for row in prediction_rows}
    label_ids = {row["id"] for row in label_rows}
    if prediction_ids != label_ids:
        raise ValueError(f"预测与标签 id 不一致：缺少标签 {len(prediction_ids - label_ids)} 条，缺少预测 {len(label_ids - prediction_ids)} 条")
    has_baseline = "baseline_probability" in prediction_rows[0]
    if has_baseline != all("baseline_probability" in row for row in prediction_rows):
        raise ValueError("baseline_probability 列须在所有预测记录中一致")

    by_id = {row["id"]: row for row in label_rows}
    truth = []
    predicted = []
    baseline = []
    for row in prediction_rows:
        label = by_id[row["id"]]["label"]
        if label not in {"0", "1"}:
            raise ValueError("label 必须为 0 或 1")
        truth.append(int(label))
        predicted.append(_probability(row["probability"], "probability"))
        if has_baseline:
            baseline.append(_probability(row["baseline_probability"], "baseline_probability"))
    y = np.asarray(truth)
    p = np.asarray(predicted)
    report = {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task": "binary_conversion",
        "primary_metric": "log_loss",
        "sampling_unit": "CSV row id",
        "evaluation_status": "exploratory",
        "status_reason": "仅复算独立输入的预测与标签；数据来源、预测冻结时点和预注册条件仍需外部核验",
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(),
        "label_sha256": hashlib.sha256(labels).hexdigest(),
        "rows": len(y),
        "positive_rows": int(y.sum()),
        "metrics": _metrics(y, p),
    }
    if has_baseline:
        b = np.asarray(baseline)
        report["baseline_metrics"] = _metrics(y, b)
        report["log_loss_gain_vs_baseline"] = report["baseline_metrics"]["log_loss"] - report["metrics"]["log_loss"]
        if len(y) > 1:
            rng = np.random.default_rng(42)
            clipped_baseline = np.clip(b, 1e-15, 1 - 1e-15)
            clipped_prediction = np.clip(p, 1e-15, 1 - 1e-15)
            per_row_gain = -(y * np.log(clipped_baseline) + (1 - y) * np.log1p(-clipped_baseline)) + y * np.log(clipped_prediction) + (1 - y) * np.log1p(-clipped_prediction)
            gains = [float(per_row_gain[rng.integers(0, len(y), len(y))].mean()) for _ in range(2000)]
            report["paired_bootstrap_95pct_interval"] = np.quantile(gains, [0.025, 0.975]).tolist()
            report["bootstrap_unit"] = "CSV row id"
            report["bootstrap_repetitions"] = 2000
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="独立复算冻结二分类转化预测；不调用模型")
    parser.add_argument("predictions", type=Path, help="CSV: id,probability[,baseline_probability]")
    parser.add_argument("labels", type=Path, help="CSV: id,label")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.predictions.read_bytes(), args.labels.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
