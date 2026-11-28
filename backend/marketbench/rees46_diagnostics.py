"""Post-hoc new-SKU readout from frozen REES46 holdout predictions."""

import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .rees46 import BUFFER, CUTOFF, SOURCE_SHA256, metrics, prepare


def diagnose(source: bytes, predictions: bytes, labels: bytes, baseline_report: dict) -> dict:
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256 or baseline_report["sha256"] != SOURCE_SHA256:
        raise ValueError("REES46 诊断来源与冻结基线不一致")
    if hashlib.sha256(predictions).hexdigest() != baseline_report["prediction_sha256"]:
        raise ValueError("REES46 预测文件与冻结基线不一致")
    if hashlib.sha256(labels).hexdigest() != baseline_report["label_sha256"]:
        raise ValueError("REES46 标签文件与冻结基线不一致")

    first_views, quality = prepare(source)
    end = pd.Timestamp(quality["observed_end_utc"])
    test = first_views[(first_views.time >= CUTOFF) & (first_views.time < end - BUFFER)]
    predicted = pd.read_csv(io.BytesIO(predictions))
    truth = pd.read_csv(io.BytesIO(labels))
    if set(predicted.columns) != {"id", "probability", "baseline_probability"} or set(truth.columns) != {"id", "label"}:
        raise ValueError("REES46 冻结预测或标签字段不一致")
    joined = test[["row_number", "user_id", "product_id", "label"]].merge(
        predicted, left_on="row_number", right_on="id", validate="one_to_one"
    ).merge(truth, on="id", validate="one_to_one", suffixes=("_source", "_file"))
    if len(joined) != len(test) or not joined.label_source.eq(joined.label_file).all():
        raise ValueError("REES46 诊断测试行与冻结标签不一致")

    prior = pd.read_csv(io.BytesIO(source), compression="gzip",
                        usecols=["event_time", "product_id"], dtype={"product_id": "string"})
    prior["time"] = pd.to_datetime(prior.event_time, utc=True)
    products_before_test = set(prior.loc[prior.time < CUTOFF, "product_id"])
    joined["new_sku"] = ~joined.product_id.isin(products_before_test)

    def scores(rows: pd.DataFrame) -> dict:
        y = rows.label_file.to_numpy()
        baseline = rows.baseline_probability.to_numpy()
        model = rows.probability.to_numpy()
        return {
            "rows": len(rows), "purchase_events": int(y.sum()),
            "distinct_skus": int(rows.product_id.nunique()),
            "historical_frequency": metrics(y, baseline),
            "product_context_logistic": metrics(y, model),
            "log_loss_gain": float(log_loss_gain(y, baseline, model).mean()),
        }

    new_rows = joined[joined.new_sku]
    new_scores = scores(new_rows)
    gain = log_loss_gain(new_rows.label_file.to_numpy(), new_rows.baseline_probability.to_numpy(),
                         new_rows.probability.to_numpy())
    grouped = pd.DataFrame({"user_id": new_rows.user_id.to_numpy(), "gain": gain}).groupby("user_id").gain.agg(["sum", "size"]).to_numpy()
    rng = np.random.default_rng(42)
    draws = []
    for _ in range(20):
        indices = rng.integers(0, len(grouped), size=(100, len(grouped)))
        sampled = grouped[indices].sum(axis=1)
        draws.extend((sampled[:, 0] / sampled[:, 1]).tolist())
    new_scores["gain_95pct_user_bootstrap_interval"] = np.quantile(draws, [0.025, 0.975]).tolist()
    new_scores["bootstrap_repetitions"] = 2000

    full = scores(joined)
    if not np.isclose(full["product_context_logistic"]["log_loss"],
                      baseline_report["product_context_logistic"]["log_loss"], atol=1e-12):
        raise ValueError("REES46 诊断与原留出指标不一致")
    return {
        "dataset_id": "rees46-electronics-events",
        "evaluation_status": "post_hoc_exploratory",
        "definition": "test first-view product ID absent from every source event before 2021-01-01 UTC",
        "source_sha256": SOURCE_SHA256,
        "prediction_sha256": baseline_report["prediction_sha256"],
        "label_sha256": baseline_report["label_sha256"],
        "test_rows": len(joined),
        "new_sku": new_scores,
        "previously_seen_sku": scores(joined[~joined.new_sku]),
        "scope": "New product IDs in the REES46 event log; no product ID enters the model. Not a new Chinese home-appliance business validation.",
    }


def log_loss_gain(labels: np.ndarray, baseline: np.ndarray, model: np.ndarray) -> np.ndarray:
    return -(labels * np.log(baseline) + (1 - labels) * np.log1p(-baseline)) + (
        labels * np.log(model) + (1 - labels) * np.log1p(-model))


def main() -> None:
    parser = argparse.ArgumentParser(description="从 REES46 冻结预测核查未见 SKU")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--baseline-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = diagnose(args.source.read_bytes(), args.predictions.read_bytes(), args.labels.read_bytes(),
                      json.loads(args.baseline_report.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
