"""Time-held-out purchase-event prediction from REES46 electronics events."""

import argparse
import hashlib
import io
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


SOURCE_URL = "https://data.rees46.com/datasets/electronics-events/electronics-events.csv.gz"
SOURCE_SHA256 = "cbcbedc28c39a6b2add493bbbd9f71c061ad9d84087b85e64c442e4d47f418e7"
REQUIRED = {"event_time", "event_type", "product_id", "category_id", "category_code", "brand", "price", "user_id", "user_session"}
CUTOFF = pd.Timestamp("2021-01-01", tz="UTC")
BUFFER = timedelta(days=1)


def prepare(data: bytes) -> tuple[pd.DataFrame, dict]:
    frame = pd.read_csv(io.BytesIO(data), compression="gzip", dtype={
        "product_id": "string", "category_id": "string", "category_code": "string",
        "brand": "string", "user_id": "string", "user_session": "string",
    })
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"REES46 事件文件缺少字段：{', '.join(sorted(missing))}")
    if frame.empty or frame[["event_time", "event_type", "product_id", "user_id", "price"]].isna().any().any():
        raise ValueError("REES46 事件关键字段缺失")
    if not frame.event_type.isin({"view", "cart", "purchase"}).all():
        raise ValueError("REES46 事件类型须为 view、cart 或 purchase")
    if not np.isfinite(frame.price).all() or (frame.price <= 0).any():
        raise ValueError("REES46 价格须为正的有限值")
    rows = len(frame)
    missing_sessions = int(frame.user_session.isna().sum())
    frame = frame.dropna(subset=["user_session"]).copy()
    frame["time"] = pd.to_datetime(frame.event_time, utc=True)
    frame = frame.sort_values("time", kind="stable").reset_index(drop=True)
    frame["row_number"] = np.arange(len(frame))
    base = ["user_id", "user_session"]
    gap = frame.groupby(base, sort=False).time.diff()
    new_visit = gap.isna() | gap.gt(timedelta(minutes=30))
    frame["visit_number"] = new_visit.astype("int32").groupby(
        [frame["user_id"], frame["user_session"]], sort=False).cumsum()
    keys = base + ["visit_number", "product_id"]
    first_views = frame[frame.event_type == "view"].drop_duplicates(keys, keep="first").copy()
    last_purchase = frame[frame.event_type == "purchase"].groupby(keys, sort=False).row_number.max()
    first_views = first_views.join(last_purchase.rename("purchase_row"), on=keys)
    first_views["label"] = first_views.purchase_row.gt(first_views.row_number).astype("int8")
    quality = {
        "source_rows": rows,
        "missing_session_rows_excluded": missing_sessions,
        "observed_start_utc": frame.time.min().isoformat(),
        "observed_end_utc": frame.time.max().isoformat(),
        "visit_count": int(frame.groupby(base + ["visit_number"], sort=False).ngroups),
        "first_view_candidates": len(first_views),
        "first_view_later_purchase_events": int(first_views.label.sum()),
        "missing_brand_first_views": int(first_views.brand.isna().sum()),
        "missing_category_first_views": int(first_views.category_code.isna().sum()),
    }
    return first_views, quality


def metrics(labels: np.ndarray, probabilities: np.ndarray) -> dict:
    bins = np.minimum((probabilities * 10).astype(int), 9)
    ece = sum(float(np.mean(bins == i) * abs(np.mean(labels[bins == i]) - np.mean(probabilities[bins == i])))
              for i in range(10) if np.any(bins == i))
    return {
        "log_loss": float(log_loss(labels, probabilities)),
        "brier_score": float(brier_score_loss(labels, probabilities)),
        "roc_auc": float(roc_auc_score(labels, probabilities)),
        "average_precision": float(average_precision_score(labels, probabilities)),
        "ece_10_bins": ece,
    }


def evaluate_source(data: bytes) -> tuple[dict, bytes, bytes]:
    digest = hashlib.sha256(data).hexdigest()
    if digest != SOURCE_SHA256:
        raise ValueError(f"REES46 事件来源 SHA-256 不匹配：{digest}")
    examples, quality = prepare(data)
    end = pd.Timestamp(quality["observed_end_utc"])
    train = examples[examples.time < CUTOFF - BUFFER].copy()
    test = examples[(examples.time >= CUTOFF) & (examples.time < end - BUFFER)].copy()
    if train.label.nunique() != 2 or test.label.nunique() != 2:
        raise ValueError("REES46 时间留出训练或测试分区缺少正负例")
    for part in (train, test):
        part["brand"] = part.brand.fillna("__missing__")
        part["category_code"] = part.category_code.fillna("__missing__")
        part["log_price"] = np.log(part.price)
    features = ["category_code", "brand", "log_price"]
    model = make_pipeline(
        ColumnTransformer([
            ("category_brand", OneHotEncoder(handle_unknown="ignore"), ["category_code", "brand"]),
            ("log_price", StandardScaler(), ["log_price"]),
        ]),
        LogisticRegression(solver="liblinear", max_iter=300),
    )
    model.fit(train[features], train.label)
    y = test.label.to_numpy()
    prediction = model.predict_proba(test[features])[:, 1]
    baseline = np.full(len(test), train.label.mean())
    gain = -(y * np.log(baseline) + (1 - y) * np.log1p(-baseline)) + (
        y * np.log(prediction) + (1 - y) * np.log1p(-prediction))
    grouped = pd.DataFrame({"user_id": test.user_id.to_numpy(), "gain": gain}).groupby("user_id").gain.agg(["sum", "size"])
    totals = grouped.to_numpy()
    rng = np.random.default_rng(42)
    draws = []
    for _ in range(10):
        indices = rng.integers(0, len(totals), size=(100, len(totals)))
        sampled = totals[indices].sum(axis=1)
        draws.extend((sampled[:, 0] / sampled[:, 1]).tolist())
    predictions = pd.DataFrame({
        "id": test.row_number.astype(str), "probability": prediction,
        "baseline_probability": baseline,
    }).to_csv(index=False, float_format="%.17g").encode("utf-8")
    labels = pd.DataFrame({"id": test.row_number.astype(str), "label": y}).to_csv(index=False).encode("utf-8")
    appliance = test.category_code.str.startswith("appliances.").to_numpy()
    report = {
        "benchmark": "ConversionBench",
        "dataset_id": "rees46-electronics-events",
        "evaluation_status": "exploratory",
        "source_url": SOURCE_URL,
        "sha256": digest,
        "rows": quality["source_rows"],
        "quality": quality,
        "split": {
            "method": "UTC time; train before 2020-12-31, test 2021-01-01 through 24h before file end",
            "cutoff_utc": CUTOFF.isoformat(), "boundary_buffer_hours": 24,
            "train_rows": len(train), "test_rows": len(test),
            "train_purchase_events": int(train.label.sum()), "test_purchase_events": int(test.label.sum()),
            "train_users": int(train.user_id.nunique()), "test_users": int(test.user_id.nunique()),
            "user_overlap": len(set(train.user_id) & set(test.user_id)),
            "new_test_products": len(set(test.product_id) - set(train.product_id)),
        },
        "target": "first view of a product in a 30-minute-gap visit followed by that product purchase event in the same visit",
        "feature_availability": "first-view category code, brand, price only; no product ID, user ID, cart, or future event",
        "historical_frequency": metrics(y, baseline),
        "product_context_logistic": metrics(y, prediction),
        "log_loss_gain": float(gain.mean()),
        "gain_95pct_user_bootstrap_interval": np.quantile(draws, [0.025, 0.975]).tolist(),
        "bootstrap_repetitions": 1000,
        "appliance_test": {
            "rows": int(appliance.sum()), "purchase_events": int(y[appliance].sum()),
            "historical_frequency": metrics(y[appliance], baseline[appliance]),
            "product_context_logistic": metrics(y[appliance], prediction[appliance]),
        },
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(),
        "label_sha256": hashlib.sha256(labels).hexdigest(),
        "scope": "Observed REES46 electronics-store purchase events after product views; no full page creative, verified payment, randomized treatment, or target Chinese home-appliance validity",
    }
    return report, predictions, labels


def evaluate(path: Path) -> tuple[dict, bytes, bytes]:
    return evaluate_source(path.read_bytes())


def evaluate_upload(data: bytes) -> dict:
    return evaluate_source(data)[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="REES46 电子及家电浏览后购买事件基线")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2] / "data/rees46/electronics-events.csv.gz")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    args = parser.parse_args()
    report, predictions, labels = evaluate(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.artifacts_dir.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.artifacts_dir / "predictions.csv").write_bytes(predictions)
    (args.artifacts_dir / "labels.csv").write_bytes(labels)
    print(args.output)


if __name__ == "__main__":
    main()
