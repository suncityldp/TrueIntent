"""Train aggregate paid-user baselines with grouped, frozen holdouts."""

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.compose import ColumnTransformer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from . import storage
from .business_data import OPTIONAL_PRELAUNCH_FIELDS, aggregate_labels_csv, prediction_row_id
from .business_features import parse_feature_batch


CATEGORICAL = ("channel", "traffic_source", "audience_id", "segment_id", "attribution_window", "measurement_unit")
NUMERIC = ("final_price", "title_chars", "description_chars", "copy_chars", "promotion_chars", "benefits_chars", "month")
EXTENDED_CATEGORICAL = CATEGORICAL + ("brand", "category")
EXTENDED_NUMERIC = NUMERIC + ("discount_rate", "competitor_chars")
SPLIT_SEED = 42


def split_rows(rows: list[dict], mode: str, test_fraction: float = 0.25) -> tuple[list[dict], list[dict], list[dict], dict]:
    if mode not in {"experiment", "sku", "time"}:
        raise ValueError("划分方式须为 experiment、sku 或 time")
    if not 0 < test_fraction < 1:
        raise ValueError("测试比例须在 0 到 1 之间")
    eligible = [row for row in rows if row["unique_visitors"] > 0]
    groups = defaultdict(list)
    for row in eligible:
        key = row["sku_id"] if mode == "sku" else row["experiment_id"] or row["campaign_id"]
        groups[key].append(row)
    if len(groups) < 2:
        raise ValueError("至少需要两个非零访客的独立划分组")
    test_count = max(1, round(len(groups) * test_fraction))
    if mode == "time":
        ordered = sorted(groups, key=lambda key: (min(row["measurement_start"] for row in groups[key]), key))
        cutoff = min(row["measurement_start"] for key in ordered[-test_count:] for row in groups[key])
        test_keys = {key for key, group in groups.items() if min(row["measurement_start"] for row in group) >= cutoff}
        train_keys = {key for key, group in groups.items() if max(row["measurement_end"] for row in group) < cutoff}
        excluded_keys = set(groups) - test_keys - train_keys
    else:
        ordered = sorted(groups, key=lambda key: hashlib.sha256(f"{SPLIT_SEED}:{key}".encode()).hexdigest())
        test_keys = set(ordered[:test_count])
        train_keys = set(groups) - test_keys
        excluded_keys = set()
        cutoff = None
    if not train_keys or not test_keys:
        raise ValueError("划分后训练集或测试集为空；请增加独立实验、商品或时间批次")
    key_for = (lambda row: row["sku_id"]) if mode == "sku" else (lambda row: row["experiment_id"] or row["campaign_id"])
    train = [row for row in eligible if key_for(row) in train_keys]
    test = [row for row in eligible if key_for(row) in test_keys]
    excluded = [row for row in eligible if key_for(row) in excluded_keys]
    metadata = {
        "mode": mode, "seed": SPLIT_SEED if mode != "time" else None, "test_fraction_requested": test_fraction,
        "train_groups": sorted(train_keys), "test_groups": sorted(test_keys), "excluded_groups": sorted(excluded_keys),
        "time_cutoff": str(cutoff) if cutoff is not None else None,
        "train_rows": len(train), "test_rows": len(test), "excluded_rows": len(excluded),
        "zero_visitor_rows": len(rows) - len(eligible),
        "train_skus": sorted({row["sku_id"] for row in train}), "test_skus": sorted({row["sku_id"] for row in test}),
    }
    return train, test, excluded, metadata


def has_extended_business_features(rows: list[dict]) -> bool:
    return any(row.get(field) not in (None, "") for row in rows for field in OPTIONAL_PRELAUNCH_FIELDS)


def feature_frame(rows: list[dict], *, extended: bool = False) -> pd.DataFrame:
    records = []
    for row in rows:
        item = {
            "channel": row["channel"], "traffic_source": row["traffic_source"],
            "audience_id": row["audience_id"], "segment_id": row.get("segment_id", ""),
            "attribution_window": row["attribution_window"],
            "measurement_unit": row["measurement_unit"], "final_price": row["final_price"],
            "title_chars": len(row["product_title"]), "description_chars": len(row["product_description"]),
            "copy_chars": len(row["marketing_copy"]), "promotion_chars": len(row["promotion_rules"]),
            "benefits_chars": len(row["service_benefits"]), "month": int(str(row["measurement_start"])[5:7]),
        }
        if extended:
            list_price = row.get("list_price")
            discount_rate = max(0.0, (float(list_price) - float(row["final_price"])) / float(list_price)) if list_price and float(list_price) > 0 else 0.0
            item.update({
                "brand": row.get("brand") or "",
                "category": row.get("category") or "",
                "discount_rate": discount_rate,
                "competitor_chars": len(row.get("competitor_context") or ""),
            })
        records.append(item)
    return pd.DataFrame(records)


def _augmented_frame(rows: list[dict], batches: list[dict], *, extended: bool = False) -> pd.DataFrame:
    frame = feature_frame(rows, extended=extended)
    for batch in batches:
        for column in batch["columns"]:
            frame[column] = [batch["values"][prediction_row_id(row)][column] for row in rows]
    return frame


def _binomial_training(frame: pd.DataFrame, rows: list[dict]) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    paid = np.asarray([row["paid_users"] for row in rows], dtype=float)
    visitors = np.asarray([row["unique_visitors"] for row in rows], dtype=float)
    doubled = pd.concat([frame, frame], ignore_index=True)
    labels = np.r_[np.ones(len(rows), dtype=int), np.zeros(len(rows), dtype=int)]
    weights = np.r_[paid, visitors - paid]
    used = weights > 0
    return doubled.loc[used].reset_index(drop=True), labels[used], weights[used]


def _logit(probabilities: np.ndarray) -> np.ndarray:
    clipped = np.clip(probabilities, 1e-6, 1 - 1e-6)
    return np.log(clipped / (1 - clipped)).reshape(-1, 1)


def _fit_calibrators(probabilities: np.ndarray, rows: list[dict]) -> tuple[LogisticRegression, IsotonicRegression]:
    paid = np.asarray([row["paid_users"] for row in rows], dtype=float)
    visitors = np.asarray([row["unique_visitors"] for row in rows], dtype=float)
    if paid.sum() == 0 or paid.sum() == visitors.sum():
        raise ValueError("校准分区须同时包含支付与未支付访客")
    logits = _logit(probabilities)
    platt = LogisticRegression(max_iter=1000)
    platt.fit(np.vstack([logits, logits]),
              np.r_[np.ones(len(rows), dtype=int), np.zeros(len(rows), dtype=int)],
              sample_weight=np.r_[paid, visitors - paid])
    isotonic = IsotonicRegression(out_of_bounds="clip")
    isotonic.fit(probabilities, paid / visitors, sample_weight=visitors)
    return platt, isotonic


def _group_residual_radius(rows: list[dict], probabilities: np.ndarray, mode: str, alpha: float) -> tuple[float, int]:
    maxima = defaultdict(float)
    for row, probability in zip(rows, probabilities, strict=True):
        group = row["sku_id"] if mode == "sku" else row["experiment_id"] or row["campaign_id"]
        residual = abs(row["paid_users"] / row["unique_visitors"] - float(probability))
        maxima[group] = max(maxima[group], residual)
    ordered = sorted(maxima.values())
    rank = math.ceil((len(ordered) + 1) * (1 - alpha))
    return (ordered[rank - 1] if rank <= len(ordered) else 1.0), len(ordered)


def train(rows: list[dict], source_sha256: str, mode: str = "experiment", test_fraction: float = 0.25,
          catboost_iterations: int = 200, calibration: str = "none",
          ai_feature_batches: dict[str, dict] | None = None,
          prediction_interval_alpha: float | None = None) -> tuple[dict, dict, bytes, dict[str, bytes]]:
    if calibration not in {"none", "both"}:
        raise ValueError("校准方式须为 none 或 both")
    if prediction_interval_alpha is not None and not 0 < prediction_interval_alpha < 1:
        raise ValueError("预测区间 alpha 须在 0 到 1 之间")
    training, test, _, split = split_rows(rows, mode, test_fraction)
    if prediction_interval_alpha is not None:
        model_training, interval_rows, interval_excluded, interval_split = split_rows(training, mode, test_fraction)
    else:
        model_training, interval_rows, interval_excluded, interval_split = training, [], [], None
    if calibration == "both":
        fitting, calibration_rows, calibration_excluded, calibration_split = split_rows(model_training, mode, test_fraction)
    else:
        fitting, calibration_rows, calibration_excluded, calibration_split = model_training, [], [], None
    extended_features = has_extended_business_features(rows)
    categorical_cols = EXTENDED_CATEGORICAL if extended_features else CATEGORICAL
    numeric_cols = EXTENDED_NUMERIC if extended_features else NUMERIC
    feature_version = "business-basic-v3" if extended_features else "business-basic-v2"

    train_frame = feature_frame(fitting, extended=extended_features)
    test_frame = feature_frame(test, extended=extended_features)
    expanded, outcomes, weights = _binomial_training(train_frame, fitting)
    global_rate = (sum(row["paid_users"] for row in fitting) + 1) / (sum(row["unique_visitors"] for row in fitting) + 2)

    preprocessing = ColumnTransformer([
        ("categorical", OneHotEncoder(handle_unknown="ignore"), list(categorical_cols)),
        ("numeric", StandardScaler(), list(numeric_cols)),
    ])
    logistic = Pipeline([("features", preprocessing), ("classifier", LogisticRegression(max_iter=1000))])
    logistic.fit(expanded, outcomes, classifier__sample_weight=weights)
    catboost = CatBoostClassifier(iterations=catboost_iterations, depth=5, learning_rate=0.03,
                                 loss_function="Logloss", random_seed=SPLIT_SEED, thread_count=4,
                                 verbose=False, allow_writing_files=False)
    catboost.fit(expanded, outcomes, sample_weight=weights, cat_features=list(categorical_cols))

    segment_totals = defaultdict(lambda: [0, 0])
    for row in fitting:
        totals = segment_totals[(row["channel"], row["audience_id"])]
        totals[0] += row["paid_users"]
        totals[1] += row["unique_visitors"]
    segment = []
    for row in test:
        paid_count, visitor_count = segment_totals.get((row["channel"], row["audience_id"]), (0, 0))
        segment.append((paid_count + 20 * global_rate) / (visitor_count + 20))
    probabilities = {
        "historical": np.full(len(test), global_rate),
        "channel_audience_smoothed": np.asarray(segment),
        "logistic": logistic.predict_proba(test_frame)[:, 1],
        "catboost": catboost.predict_proba(test_frame)[:, 1],
    }
    if interval_rows:
        interval_frame = feature_frame(interval_rows, extended=extended_features)
        interval_segment = []
        for row in interval_rows:
            paid_count, visitor_count = segment_totals.get((row["channel"], row["audience_id"]), (0, 0))
            interval_segment.append((paid_count + 20 * global_rate) / (visitor_count + 20))
        interval_probabilities = {
            "historical": np.full(len(interval_rows), global_rate),
            "channel_audience_smoothed": np.asarray(interval_segment),
            "logistic": logistic.predict_proba(interval_frame)[:, 1],
            "catboost": catboost.predict_proba(interval_frame)[:, 1],
        }
    else:
        interval_probabilities = {}
    ai_feature_batches = ai_feature_batches or {}
    ablation_models = {}
    ablation_catboost = {}
    ablation_batches_by_name = {}
    variants = [(family, [batch]) for family, batch in sorted(ai_feature_batches.items())]
    if "content_embedding" in ai_feature_batches and "ssr" in ai_feature_batches:
        variants.append(("content_embedding_ssr", [ai_feature_batches["content_embedding"], ai_feature_batches["ssr"]]))
    for name, batches in variants:
        ablation_batches_by_name[name] = batches
        numeric_columns = list(numeric_cols) + [column for batch in batches for column in batch["columns"]]
        augmented_train = _augmented_frame(fitting, batches, extended=extended_features)
        augmented_test = _augmented_frame(test, batches, extended=extended_features)
        augmented, augmented_outcomes, augmented_weights = _binomial_training(augmented_train, fitting)
        transform = ColumnTransformer([
            ("categorical", OneHotEncoder(handle_unknown="ignore"), list(categorical_cols)),
            ("numeric", StandardScaler(), numeric_columns),
        ])
        model = Pipeline([("features", transform), ("classifier", LogisticRegression(max_iter=1000))])
        model.fit(augmented, augmented_outcomes, classifier__sample_weight=augmented_weights)
        ablation_models[name] = model
        probabilities[f"logistic_plus_{name}"] = model.predict_proba(augmented_test)[:, 1]
        cb_model = CatBoostClassifier(iterations=catboost_iterations, depth=5, learning_rate=0.03,
                                      loss_function="Logloss", random_seed=SPLIT_SEED, thread_count=4,
                                      verbose=False, allow_writing_files=False)
        cb_model.fit(augmented, augmented_outcomes, sample_weight=augmented_weights, cat_features=list(categorical_cols))
        ablation_catboost[name] = cb_model
        probabilities[f"catboost_plus_{name}"] = cb_model.predict_proba(augmented_test)[:, 1]
        if interval_rows:
            aug_interval = _augmented_frame(interval_rows, batches, extended=extended_features)
            interval_probabilities[f"logistic_plus_{name}"] = model.predict_proba(aug_interval)[:, 1]
            interval_probabilities[f"catboost_plus_{name}"] = cb_model.predict_proba(aug_interval)[:, 1]
    calibrators = {}
    if calibration_rows:
        calibration_frame = feature_frame(calibration_rows, extended=extended_features)
        for name, model in (("logistic", logistic), ("catboost", catboost)):
            calibration_probabilities = model.predict_proba(calibration_frame)[:, 1]
            platt, isotonic = _fit_calibrators(calibration_probabilities, calibration_rows)
            calibrators[name] = {"platt": platt, "isotonic": isotonic}
            probabilities[f"{name}_platt"] = platt.predict_proba(_logit(probabilities[name]))[:, 1]
            probabilities[f"{name}_isotonic"] = isotonic.predict(probabilities[name])
            if interval_rows:
                interval_probabilities[f"{name}_platt"] = platt.predict_proba(_logit(interval_probabilities[name]))[:, 1]
                interval_probabilities[f"{name}_isotonic"] = isotonic.predict(interval_probabilities[name])
        for name, batches in ablation_batches_by_name.items():
            aug_cal = _augmented_frame(calibration_rows, batches, extended=extended_features)
            for prefix, model in ((f"logistic_plus_{name}", ablation_models[name]),
                                  (f"catboost_plus_{name}", ablation_catboost[name])):
                cal_probs = model.predict_proba(aug_cal)[:, 1]
                platt, isotonic = _fit_calibrators(cal_probs, calibration_rows)
                calibrators[prefix] = {"platt": platt, "isotonic": isotonic}
                probabilities[f"{prefix}_platt"] = platt.predict_proba(_logit(probabilities[prefix]))[:, 1]
                probabilities[f"{prefix}_isotonic"] = isotonic.predict(probabilities[prefix])
                if interval_rows:
                    interval_probabilities[f"{prefix}_platt"] = platt.predict_proba(_logit(interval_probabilities[prefix]))[:, 1]
                    interval_probabilities[f"{prefix}_isotonic"] = isotonic.predict(interval_probabilities[prefix])
    interval_radii = {}
    if interval_rows:
        for name, values in interval_probabilities.items():
            radius, group_count = _group_residual_radius(interval_rows, values, mode, prediction_interval_alpha)
            interval_radii[name] = radius
    labels, _ = aggregate_labels_csv(test)
    prediction_files = {}
    for name, values in probabilities.items():
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("id", "probability", "baseline_probability", "lower_probability", "upper_probability")
                        if interval_rows else ("id", "probability", "baseline_probability"))
        for row, probability in zip(test, values):
            record = (prediction_row_id(row), float(probability), global_rate)
            if interval_rows:
                record += (max(0.0, float(probability) - interval_radii[name]),
                           min(1.0, float(probability) + interval_radii[name]))
            writer.writerow(record)
        prediction_files[name] = output.getvalue().encode("utf-8")
    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(), "evaluation_status": "exploratory",
        "source_sha256": source_sha256, "split": split,
        "train_ids": [prediction_row_id(row) for row in training],
        "fit_ids": [prediction_row_id(row) for row in fitting],
        "calibration_ids": [prediction_row_id(row) for row in calibration_rows],
        "calibration_excluded_ids": [prediction_row_id(row) for row in calibration_excluded],
        "interval_calibration_ids": [prediction_row_id(row) for row in interval_rows],
        "interval_excluded_ids": [prediction_row_id(row) for row in interval_excluded],
        "prediction_interval": {
            "method": "split-group-maximum-absolute-residual-v1", "alpha": prediction_interval_alpha,
            "nominal_coverage": 1 - prediction_interval_alpha, "split": interval_split,
            "independent_groups": group_count, "radius_by_model": interval_radii,
            "target": "未来同口径聚合行的观测支付率；分组最大残差控制整组行覆盖",
            "condition": "分组可交换且预测模型与区间校准组独立；时间划分仅做经验覆盖检验",
        } if interval_rows else None,
        "calibration": {"method": calibration, "split": calibration_split,
                        "versions": {"platt": "logit-binomial-v1", "isotonic": "aggregate-weighted-v1"} if calibration_rows else {},
                        "data_rule": "独立训练侧分组校准；测试标签不参与拟合或模型选择"},
        "test_ids": [prediction_row_id(row) for row in test],
        "feature_version": feature_version, "categorical_features": categorical_cols, "numeric_features": numeric_cols,
        "excluded_from_features": ["paid_users", "unique_visitors", "exposure_count", "unique_exposed_users", "click_count", "add_to_cart_users", "paid_order_count", "gmv", "refund_amount", "currency_code", "assigned_users", "treatment_assignment", "data_source", "campaign_id", "experiment_id", "sku_id", "variant_id"],
        "historical_rate_smoothing": "Beta(1,1)", "segment_prior_strength": 20,
        "catboost_iterations": catboost_iterations, "test_label_sha256": hashlib.sha256(labels).hexdigest(),
        "ai_feature_batches": {family: {key: batch[key] for key in ("sha256", "source_sha256", "version", "model_id", "columns", "earliest_available_at", "latest_available_at", "availability_rule", "simulation_run_ids", "simulation_run_id", "frozen_reconciliation_id", "forecast_sha256") if key in batch}
                               for family, batch in sorted(ai_feature_batches.items())},
        "ablation_rule": "基础与 AI 增强 Logistic/CatBoost 使用相同拟合/测试划分、相同样本与超参数；启用校准时同分区分别校准",
        "prediction_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in prediction_files.items()},
        "scope": "仅训练导入文件的聚合计数；预测时点、访客去重、原始实验独立性与来源真实性需另行核验",
    }
    return metadata, {"logistic": logistic, "catboost": catboost, "global_rate": global_rate,
                      "segment_totals": dict(segment_totals), "calibrators": calibrators,
                      "prediction_interval": {"alpha": prediction_interval_alpha, "radius_by_model": interval_radii} if interval_rows else None,
                      "ablation_logistic": ablation_models,
                      "ablation_catboost": ablation_catboost,
                      "feature_version": feature_version}, labels, prediction_files


def export(rows: list[dict], source_sha256: str, mode: str, output: Path, test_fraction: float = 0.25,
           catboost_iterations: int = 200, calibration: str = "none",
           ai_feature_batches: dict[str, dict] | None = None,
           prediction_interval_alpha: float | None = None) -> dict:
    if output.exists() and any(output.iterdir()):
        raise ValueError("输出目录必须为空，以免覆盖已冻结的模型或预测")
    metadata, models, labels, predictions = train(rows, source_sha256, mode, test_fraction, catboost_iterations,
                                                 calibration, ai_feature_batches, prediction_interval_alpha)
    output.mkdir(parents=True, exist_ok=True)
    (output / "test-labels.csv").write_bytes(labels)
    for name, data in predictions.items():
        (output / f"{name}-predictions.csv").write_bytes(data)
    joblib.dump(models, output / "models.joblib")
    metadata["model_sha256"] = hashlib.sha256((output / "models.joblib").read_bytes()).hexdigest()
    (output / "manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从业务导入批次训练聚合计数基线并导出冻结留出预测")
    parser.add_argument("import_sha256")
    parser.add_argument("--split", choices=("experiment", "sku", "time"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--test-fraction", type=float, default=0.25)
    parser.add_argument("--calibration", choices=("none", "both"), default="none")
    parser.add_argument("--prediction-interval-alpha", type=float)
    parser.add_argument("--feature-file", type=Path, action="append", default=[])
    args = parser.parse_args()
    imported_rows = storage.get_business_rows(args.import_sha256)
    if imported_rows is None:
        parser.error("业务导入批次不存在")
    batches = {}
    for path in args.feature_file:
        batch = parse_feature_batch(path.read_bytes(), args.import_sha256, imported_rows)
        if batch["family"] in batches:
            parser.error(f"重复的 AI 特征族：{batch['family']}")
        batches[batch["family"]] = batch
    export(imported_rows, args.import_sha256, args.split, args.output, args.test_fraction,
           calibration=args.calibration, ai_feature_batches=batches,
           prediction_interval_alpha=args.prediction_interval_alpha)
    print(args.output)
