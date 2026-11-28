"""Observed coupon-campaign purchase prediction on the public completejourney release."""

import argparse
import hashlib
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pyreadr
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parents[2]
SOURCE_FILES = ("campaign_descriptions.rda", "campaigns.rda", "coupons.rda", "transactions.rds")
TRAIN_START = pd.Timestamp("2017-04-01")
TRAIN_END = pd.Timestamp("2017-09-01")
TEST_END = pd.Timestamp("2018-01-01")
HISTORY_DAYS = 90


def load_source(source_dir: Path, manifest_path: Path) -> tuple[dict, dict]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tables = {}
    hashes = {}
    for name in SOURCE_FILES:
        raw = (source_dir / name).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != manifest["files"][name]["sha256"]:
            raise ValueError(f"completejourney 来源哈希不匹配：{name}")
        hashes[name] = digest
        tables[name] = next(iter(pyreadr.read_r(source_dir / name).values()))
    return tables, hashes


def prepare(tables: dict) -> tuple[pd.DataFrame, dict]:
    descriptions = tables["campaign_descriptions.rda"].copy()
    assignments = tables["campaigns.rda"].copy()
    coupons = tables["coupons.rda"].copy()
    transactions = tables["transactions.rds"].copy()
    for frame in (descriptions, assignments, coupons):
        frame["campaign_id"] = frame.campaign_id.astype(str)
    for frame in (assignments, transactions):
        frame["household_id"] = frame.household_id.astype(str)
    for frame in (coupons, transactions):
        frame["product_id"] = frame.product_id.astype(str)
    descriptions["start_date"] = pd.to_datetime(descriptions.start_date)
    descriptions["end_date"] = pd.to_datetime(descriptions.end_date)
    transactions["transaction_timestamp"] = pd.to_datetime(transactions.transaction_timestamp)
    if assignments.duplicated(["campaign_id", "household_id"]).any():
        raise ValueError("活动—家庭分配键重复")
    if descriptions.campaign_id.duplicated().any():
        raise ValueError("活动元数据键重复")
    if (descriptions.end_date < descriptions.start_date).any():
        raise ValueError("活动结束日期早于开始日期")
    if (transactions.quantity < 0).any() or (transactions.sales_value < 0).any():
        raise ValueError("交易数量或销售额为负")
    if not set(assignments.campaign_id) <= set(descriptions.campaign_id):
        raise ValueError("活动收件记录缺少元数据")
    if not set(coupons.campaign_id) <= set(descriptions.campaign_id):
        raise ValueError("优惠券记录缺少活动元数据")

    source_transactions = len(transactions)
    zero_quantity_rows = int((transactions.quantity == 0).sum())
    zero_sales_positive_quantity_rows = int(((transactions.quantity > 0) & (transactions.sales_value == 0)).sum())
    observed_end = transactions.transaction_timestamp.max()
    transactions = transactions[(transactions.quantity > 0) & (transactions.sales_value > 0)].copy()
    campaigns = assignments.merge(descriptions, on="campaign_id", validate="many_to_one")
    campaigns = campaigns[campaigns.campaign_type.isin(["Type B", "Type C"])].copy()
    targets = coupons.groupby("campaign_id").product_id.agg(lambda ids: frozenset(ids))
    by_household = {key: group for key, group in transactions.groupby("household_id", sort=False)}
    rows = []
    for row in campaigns.itertuples(index=False):
        if row.campaign_id not in targets:
            raise ValueError(f"活动缺少优惠券商品：{row.campaign_id}")
        start = pd.Timestamp(row.start_date).normalize()
        end_exclusive = pd.Timestamp(row.end_date).normalize() + timedelta(days=1)
        if end_exclusive > observed_end.normalize():
            continue
        household = by_household.get(row.household_id)
        if household is None:
            household = transactions.iloc[:0]
        time = household.transaction_timestamp
        history = household[(time >= start - timedelta(days=HISTORY_DAYS)) & (time < start)]
        during = household[(time >= start) & (time < end_exclusive)]
        eligible = targets[row.campaign_id]
        historical_target = history[history.product_id.isin(eligible)]
        rows.append({
            "id": f"{row.campaign_id}:{row.household_id}",
            "campaign_id": row.campaign_id,
            "household_id": row.household_id,
            "start_date": start,
            "end_date": row.end_date.normalize(),
            "campaign_type": row.campaign_type,
            "target_product_count": len(eligible),
            "campaign_days": (end_exclusive - start).days,
            "prior_baskets_90d": history.basket_id.nunique(),
            "prior_spend_90d": history.sales_value.sum(),
            "prior_target_baskets_90d": historical_target.basket_id.nunique(),
            "prior_target_spend_90d": historical_target.sales_value.sum(),
            "label": int(during.product_id.isin(eligible).any()),
        })
    examples = pd.DataFrame(rows)
    if examples.id.duplicated().any():
        raise ValueError("评测行 ID 重复")
    quality = {
        "source_campaigns": len(descriptions),
        "source_assignments": len(assignments),
        "source_coupons": len(coupons),
        "source_transactions": source_transactions,
        "zero_quantity_rows_excluded": zero_quantity_rows,
        "zero_sales_positive_quantity_rows_excluded": zero_sales_positive_quantity_rows,
        "observed_transaction_end": observed_end.isoformat(),
        "type_b_c_fully_observed_outcome_rows": len(examples),
    }
    return examples, quality


def evaluate(tables: dict, hashes: dict) -> tuple[dict, bytes, bytes]:
    examples, quality = prepare(tables)
    train = examples[(examples.start_date >= TRAIN_START) & (examples.end_date < TRAIN_END)].copy()
    test = examples[(examples.start_date >= TRAIN_END) & (examples.end_date < TEST_END)].copy()
    if train.label.nunique() != 2 or test.label.nunique() != 2:
        raise ValueError("时间留出训练或测试缺少正负例")
    numeric = ["target_product_count", "campaign_days", "prior_baskets_90d", "prior_spend_90d",
               "prior_target_baskets_90d", "prior_target_spend_90d"]
    for part in (train, test):
        part[numeric] = np.log1p(part[numeric])
    features = numeric + ["campaign_type"]
    model = make_pipeline(
        ColumnTransformer([
            ("numeric", StandardScaler(), numeric),
            ("campaign_type", OneHotEncoder(handle_unknown="ignore"), ["campaign_type"]),
        ]),
        LogisticRegression(max_iter=500),
    )
    model.fit(train[features], train.label)
    probability = model.predict_proba(test[features])[:, 1]
    baseline = np.full(len(test), train.label.mean())
    y = test.label.to_numpy()
    campaign_metrics = {}
    for campaign_id in sorted(test.campaign_id.unique(), key=int):
        mask = test.campaign_id.to_numpy() == campaign_id
        campaign_metrics[campaign_id] = {
            "rows": int(mask.sum()),
            "positive_rows": int(y[mask].sum()),
            "log_loss": float(log_loss(y[mask], probability[mask])),
            "historical_rate_log_loss": float(log_loss(y[mask], baseline[mask])),
        }
    predictions = pd.DataFrame({"id": test.id, "probability": probability,
                                "baseline_probability": baseline}).to_csv(
        index=False, float_format="%.17g").encode("utf-8")
    labels = pd.DataFrame({"id": test.id, "label": y}).to_csv(index=False).encode("utf-8")
    report = {
        "benchmark": "ConversionBench",
        "dataset_id": "completejourney-coupon-recipients",
        "evaluation_status": "exploratory",
        "source_revision": "5b5d06192b9856edd04e4d405787af2f2e4a1fef",
        "source_sha256": hashes,
        "quality": quality,
        "target": "Any campaign coupon-eligible product with positive sales value bought by a recipient household during the campaign window",
        "split": {
            "method": "campaign-time holdout; only Type B/C and fully observed windows; 90-day pre-start features",
            "train_campaigns": sorted(train.campaign_id.unique(), key=int),
            "test_campaigns": sorted(test.campaign_id.unique(), key=int),
            "train_rows": len(train), "test_rows": len(test),
            "train_positive": int(train.label.sum()), "test_positive": int(y.sum()),
            "household_overlap": len(set(train.household_id) & set(test.household_id)),
        },
        "test_campaign_metrics": campaign_metrics,
        "historical_rate": {
            "log_loss": float(log_loss(y, baseline)),
            "brier_score": float(brier_score_loss(y, baseline)),
            "roc_auc": float(roc_auc_score(y, baseline)),
        },
        "pre_campaign_logistic": {
            "log_loss": float(log_loss(y, probability)),
            "brier_score": float(brier_score_loss(y, probability)),
            "roc_auc": float(roc_auc_score(y, probability)),
        },
        "prediction_sha256": hashlib.sha256(predictions).hexdigest(),
        "label_sha256": hashlib.sha256(labels).hexdigest(),
        "scope": "Observed US grocery coupon-recipient purchase prediction; no random assignment, coupon face value, readable creative, online impression/click, or Chinese appliance validity",
    }
    return report, predictions, labels


def main() -> None:
    parser = argparse.ArgumentParser(description="completejourney 优惠券活动后购买观察性基线")
    parser.add_argument("--source-dir", type=Path, default=ROOT / "data/completejourney")
    parser.add_argument("--manifest", type=Path, default=ROOT / "reports/completejourney-source-manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    args = parser.parse_args()
    tables, hashes = load_source(args.source_dir, args.manifest)
    report, predictions, labels = evaluate(tables, hashes)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.artifacts_dir.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.artifacts_dir / "predictions.csv").write_bytes(predictions)
    (args.artifacts_dir / "labels.csv").write_bytes(labels)
    print(args.output)


if __name__ == "__main__":
    main()
