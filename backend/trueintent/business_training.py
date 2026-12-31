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
from typing import Any

import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.compose import ColumnTransformer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from . import storage
from .business_data import OPTIONAL_PRELAUNCH_FIELDS, aggregate_labels_csv, prediction_row_id
from .business_estimators import (
    CascadedNetCVRModel,
    PairwiseDeltaGLM,
    delay_confidence_multiplier as _delay_confidence_multiplier,
    expit as _expit,
    row_group_key as _row_group_key,
    row_target_counts as _row_target_counts,
)
from .business_features import parse_feature_batch


CATEGORICAL = ("channel", "traffic_source", "audience_id", "segment_id", "attribution_window", "measurement_unit")
NUMERIC = ("final_price", "title_chars", "description_chars", "copy_chars", "promotion_chars", "benefits_chars", "month")
EXTENDED_CATEGORICAL = CATEGORICAL + ("brand", "category")
EXTENDED_NUMERIC = NUMERIC + ("discount_rate", "competitor_chars")
CLEAN_NUMERIC = ("final_price", "month")
CLEAN_EXTENDED_NUMERIC = ("final_price", "month", "discount_rate")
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


def feature_frame(rows: list[dict], *, extended: bool = False, drop_length_features: bool = False) -> pd.DataFrame:
    records = []
    for row in rows:
        item = {
            "channel": row["channel"], "traffic_source": row["traffic_source"],
            "audience_id": row["audience_id"], "segment_id": row.get("segment_id", ""),
            "attribution_window": row["attribution_window"],
            "measurement_unit": row["measurement_unit"], "final_price": row["final_price"],
            "month": int(str(row["measurement_start"])[5:7]),
        }
        if not drop_length_features:
            item.update({
                "title_chars": len(row["product_title"]), "description_chars": len(row["product_description"]),
                "copy_chars": len(row["marketing_copy"]), "promotion_chars": len(row["promotion_rules"]),
                "benefits_chars": len(row["service_benefits"]),
            })
        if extended:
            list_price = row.get("list_price")
            discount_rate = max(0.0, (float(list_price) - float(row["final_price"])) / float(list_price)) if list_price and float(list_price) > 0 else 0.0
            item.update({
                "brand": row.get("brand") or "",
                "category": row.get("category") or "",
                "discount_rate": discount_rate,
            })
            if not drop_length_features:
                item["competitor_chars"] = len(row.get("competitor_context") or "")
        records.append(item)
    return pd.DataFrame(records)


def _fit_journey_preprocessing(rows, batches):
    """Fit using exactly the current training fold. Never inspect validation values."""
    from statistics import median
    from importlib.metadata import version
    from .journey_v3 import COLUMNS, VERSION

    batch=next((b for b in batches if b["family"]=="journey_v3"),None)
    if batch is None:
        return {}
    values=[batch["values"][prediction_row_id(r)] for r in rows]
    empty=[]
    medians={}
    for column in COLUMNS:
        observed=[v[column] for v in values if v[column] is not None]
        if not observed:
            empty.append(column)
        medians[column]=median(observed) if observed else 0
    return dict(version=VERSION, columns=list(batch["columns"]), medians=medians, unavailable=empty,
                units={c:("fen" if c.endswith("_fen") else "step" if c.endswith("_step") else
                          "count" if c.endswith("_count") else "effective_sample_size" if c=="pair_ess" else
                          "indicator" if c.endswith("__missing") or c=="has_rankable_pair" else "share")
                       for c in batch["columns"]},
                dependencies={n:version(n) for n in ["numpy","pandas","scikit-learn","catboost","joblib"]})


def _augmented_frame(rows: list[dict], batches: list[dict], *, preprocessing=None, extended: bool = False, drop_length_features: bool = False) -> pd.DataFrame:
    frame = feature_frame(rows, extended=extended, drop_length_features=drop_length_features)
    for batch in batches:
        values=[batch["values"][prediction_row_id(row)] for row in rows]
        if batch["family"]=="journey_v3" and (not preprocessing or preprocessing["columns"]!=list(batch["columns"]) or
                preprocessing["version"]!=batch["version"]):
            raise ValueError("缺少训练折拟合的逐屏预处理参数，或版本和列不匹配")
        for column in batch["columns"]:
            frame[column]=[v[column] if v[column] is not None else preprocessing["medians"][column] for v in values]
    return frame


def _binomial_training(frame: pd.DataFrame, rows: list[dict], *, target: str = "paid_rate", use_delay_weights: bool = False) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    successes = np.asarray([_row_target_counts(row, target)[0] for row in rows], dtype=float)
    visitors = np.asarray([_row_target_counts(row, target)[1] for row in rows], dtype=float)
    mult = np.asarray([_delay_confidence_multiplier(row) for row in rows], dtype=float) if use_delay_weights else np.ones(len(rows), dtype=float)
    doubled = pd.concat([frame, frame], ignore_index=True)
    labels = np.r_[np.ones(len(rows), dtype=int), np.zeros(len(rows), dtype=int)]
    weights = np.r_[successes * mult, (visitors - successes) * mult]
    used = weights > 0
    return doubled.loc[used].reset_index(drop=True), labels[used], weights[used]


def _refund_binomial_training(frame: pd.DataFrame, rows: list[dict]) -> tuple[pd.DataFrame, np.ndarray, np.ndarray] | None:
    paid = np.asarray([float(row["paid_users"]) for row in rows], dtype=float)
    refunds = []
    for row in rows:
        if row.get("refund_or_cancel_users") is not None:
            refunds.append(float(row["refund_or_cancel_users"]))
        elif row.get("net_paid_users") is not None:
            refunds.append(float(row["paid_users"]) - float(row["net_paid_users"]))
        else:
            refunds.append(0.0)
    refunds_arr = np.asarray(refunds, dtype=float)
    doubled = pd.concat([frame, frame], ignore_index=True)
    labels = np.r_[np.ones(len(rows), dtype=int), np.zeros(len(rows), dtype=int)]
    weights = np.r_[refunds_arr, np.maximum(0.0, paid - refunds_arr)]
    used = weights > 0
    if not np.any(labels[used] == 1) or not np.any(labels[used] == 0):
        return None
    return doubled.loc[used].reset_index(drop=True), labels[used], weights[used]


def _logit(probabilities: np.ndarray) -> np.ndarray:
    clipped = np.clip(probabilities, 1e-6, 1 - 1e-6)
    return np.log(clipped / (1 - clipped)).reshape(-1, 1)


def _fit_calibrators(probabilities: np.ndarray, rows: list[dict], *, target: str = "paid_rate") -> tuple[LogisticRegression, IsotonicRegression]:
    paid = np.asarray([_row_target_counts(row, target)[0] for row in rows], dtype=float)
    visitors = np.asarray([_row_target_counts(row, target)[1] for row in rows], dtype=float)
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


def _group_residual_radius(rows: list[dict], probabilities: np.ndarray, mode: str, alpha: float, *, target: str = "paid_rate") -> tuple[float, int]:
    maxima = defaultdict(float)
    for row, probability in zip(rows, probabilities, strict=True):
        group = _row_group_key(row, mode)
        s, n = _row_target_counts(row, target)
        residual = abs(s / n - float(probability))
        maxima[group] = max(maxima[group], residual)
    ordered = sorted(maxima.values())
    rank = math.ceil((len(ordered) + 1) * (1 - alpha))
    return (ordered[rank - 1] if rank <= len(ordered) else 1.0), len(ordered)


def _group_kfold_assignments(rows: list[dict], mode: str, max_folds: int = 5) -> list[tuple[list[int], list[int]]]:
    by_group: dict[str, list[int]] = defaultdict(list)
    for idx, row in enumerate(rows):
        by_group[_row_group_key(row, mode)].append(idx)
    ordered_groups = sorted(by_group, key=lambda key: hashlib.sha256(f"{SPLIT_SEED}:oof:{key}".encode()).hexdigest())
    k = min(max_folds, len(ordered_groups))
    if k < 2:
        raise ValueError("Grouped OOF 至少需要 2 个独立开发组")
    fold_groups: list[list[str]] = [[] for _ in range(k)]
    for i, g in enumerate(ordered_groups):
        fold_groups[i % k].append(g)
    splits: list[tuple[list[int], list[int]]] = []
    for f_idx in range(k):
        val_set = set(fold_groups[f_idx])
        val_idx = [idx for g in fold_groups[f_idx] for idx in by_group[g]]
        tr_idx = [idx for g, idxs in by_group.items() if g not in val_set for idx in idxs]
        splits.append((tr_idx, val_idx))
    return splits


def _paired_bootstrap_logloss_superiority(
    rows: list[dict],
    challenger_probs: np.ndarray,
    baseline_probs: np.ndarray,
    mode: str,
    target: str,
    n_boot: int = 200,
) -> dict:
    by_group: dict[str, list[int]] = defaultdict(list)
    for idx, row in enumerate(rows):
        by_group[_row_group_key(row, mode)].append(idx)
    group_diffs = []
    for idxs in by_group.values():
        c_loss = 0.0
        b_loss = 0.0
        vis_sum = 0.0
        for i in idxs:
            s, n = _row_target_counts(rows[i], target)
            pc = min(1.0 - 1e-12, max(1e-12, float(challenger_probs[i])))
            pb = min(1.0 - 1e-12, max(1e-12, float(baseline_probs[i])))
            c_loss += -(s * math.log(pc) + (n - s) * math.log1p(-pc))
            b_loss += -(s * math.log(pb) + (n - s) * math.log1p(-pb))
            vis_sum += n
        # Positive diff means challenger has LOWER (better) log loss than baseline
        group_diffs.append((b_loss - c_loss) / max(1.0, vis_sum))
    arr = np.asarray(group_diffs, dtype=float)
    rng = np.random.default_rng(SPLIT_SEED)
    boot_means = [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(n_boot)]
    ci_low, ci_high = float(np.percentile(boot_means, 2.5)), float(np.percentile(boot_means, 97.5))
    return {
        "groups": len(arr),
        "mean_logloss_improvement": round(float(np.mean(arr)), 6),
        "ci95_low": round(ci_low, 6),
        "ci95_high": round(ci_high, 6),
        "promoted": bool(ci_low > 0.0),
    }


def _fit_base_models(
    frame: pd.DataFrame,
    rows: list[dict],
    categorical_cols: tuple[str, ...],
    numeric_cols: list[str],
    *,
    mode: str,
    target: str,
    catboost_iterations: int,
    catboost_depth: int = 4,
) -> dict:
    # PairwiseDeltaGLM (always fitted with strong L2 regularization on within-group demeaned features)
    pglm = PairwiseDeltaGLM(numeric_cols, l2_alpha=12.0).fit(frame, rows, mode=mode, target=target)

    # Logistic Regression (delay-weighted when median_pay_delay_minutes is available)
    expanded, outcomes, weights = _binomial_training(frame, rows, target=target, use_delay_weights=True)
    preprocessing = ColumnTransformer([
        ("categorical", OneHotEncoder(handle_unknown="ignore"), list(categorical_cols)),
        ("numeric", StandardScaler(), list(numeric_cols)),
    ])
    logistic = Pipeline([("features", preprocessing), ("classifier", LogisticRegression(max_iter=1000, C=0.5))])
    logistic.fit(expanded, outcomes, classifier__sample_weight=weights)

    # Constrained shallow CatBoost (depth <= 4)
    catboost = CatBoostClassifier(
        iterations=catboost_iterations,
        depth=min(4, catboost_depth),
        learning_rate=0.03,
        l2_leaf_reg=8.0,
        loss_function="Logloss",
        random_seed=SPLIT_SEED,
        thread_count=4,
        verbose=False,
        allow_writing_files=False,
    )
    catboost.fit(expanded, outcomes, sample_weight=weights, cat_features=list(categorical_cols))

    fitted = {
        "pairwise_delta_glm": pglm,
        "logistic": logistic,
        "catboost": catboost,
    }

    if target == "net_paid_rate":
        # Two-tower Cascaded NetCVR: Tower 1 (gross CVR with delay confidence weight) x (1 - Tower 2 RFR)
        gross_exp, gross_y, gross_w = _binomial_training(frame, rows, target="paid_rate", use_delay_weights=True)
        cvr_pre = ColumnTransformer([
            ("categorical", OneHotEncoder(handle_unknown="ignore"), list(categorical_cols)),
            ("numeric", StandardScaler(), list(numeric_cols)),
        ])
        cvr_tower = Pipeline([("features", cvr_pre), ("classifier", LogisticRegression(max_iter=1000, C=0.5))])
        cvr_tower.fit(gross_exp, gross_y, classifier__sample_weight=gross_w)

        refund_pack = _refund_binomial_training(frame, rows)
        total_paid = sum(float(r["paid_users"]) for r in rows)
        total_refunds = sum(
            float(r["refund_or_cancel_users"]) if r.get("refund_or_cancel_users") is not None
            else (float(r["paid_users"]) - float(r["net_paid_users"]))
            for r in rows
        )
        fallback_rfr = (total_refunds + 0.5) / (total_paid + 1.0) if total_paid > 0 else 0.0
        rfr_tower = None
        if refund_pack is not None:
            rfr_x, rfr_y, rfr_w = refund_pack
            rfr_pre = ColumnTransformer([
                ("categorical", OneHotEncoder(handle_unknown="ignore"), list(categorical_cols)),
                ("numeric", StandardScaler(), list(numeric_cols)),
            ])
            rfr_tower = Pipeline([("features", rfr_pre), ("classifier", LogisticRegression(max_iter=1000, C=0.5))])
            rfr_tower.fit(rfr_x, rfr_y, classifier__sample_weight=rfr_w)
        fitted["cascaded_netcvr"] = CascadedNetCVRModel(cvr_tower, rfr_tower, fallback_rfr)

    return fitted


def _train_oof_adaptive(
    rows: list[dict],
    source_sha256: str,
    mode: str,
    test_fraction: float,
    catboost_iterations: int,
    calibration: str,
    ai_feature_batches: dict[str, dict] | None,
    prediction_interval_alpha: float | None,
    *,
    target: str = "paid_rate",
    drop_length_features: bool = True,
) -> tuple[dict, dict, bytes, dict[str, bytes]]:
    """Grouped K-Fold OOF stacking + Cross-Conformal intervals + sample-size complexity guardrail."""
    training, test, _, split = split_rows(rows, mode, test_fraction)
    dev_groups = sorted({_row_group_key(row, mode) for row in training})
    g_dev = len(dev_groups)
    extended_features = has_extended_business_features(rows)
    categorical_cols = EXTENDED_CATEGORICAL if extended_features else CATEGORICAL
    if drop_length_features:
        numeric_cols = CLEAN_EXTENDED_NUMERIC if extended_features else CLEAN_NUMERIC
        feature_version = "business-clean-extended-v4" if extended_features else "business-clean-v4"
    else:
        numeric_cols = EXTENDED_NUMERIC if extended_features else NUMERIC
        feature_version = "business-basic-v3" if extended_features else "business-basic-v2"

    dev_frame = feature_frame(training, extended=extended_features, drop_length_features=drop_length_features)
    test_frame = feature_frame(test, extended=extended_features, drop_length_features=drop_length_features)

    # 1. Grouped K-Fold Out-of-Fold predictions covering 100% of development set (no triple-split starvation!)
    need_oof = (calibration == "both") or (prediction_interval_alpha is not None) or (g_dev >= 80)
    folds = _group_kfold_assignments(training, mode, max_folds=5) if need_oof else []
    base_model_names = ["pairwise_delta_glm", "logistic", "catboost"]
    if target == "net_paid_rate":
        base_model_names.append("cascaded_netcvr")

    ai_feature_batches = ai_feature_batches or {}
    variants = [(family, [batch]) for family, batch in sorted(ai_feature_batches.items())]
    if "content_embedding" in ai_feature_batches and "ssr" in ai_feature_batches:
        variants.append(("content_embedding_ssr", [ai_feature_batches["content_embedding"], ai_feature_batches["ssr"]]))
    ablation_batches_by_name = {name: batches for name, batches in variants}

    oof_probs: dict[str, np.ndarray] = {
        "historical": np.zeros(len(training), dtype=float),
        "channel_audience_smoothed": np.zeros(len(training), dtype=float),
    }
    for m_name in base_model_names:
        oof_probs[m_name] = np.zeros(len(training), dtype=float)
    for name in ablation_batches_by_name:
        for m_name in base_model_names:
            oof_probs[f"{m_name}_plus_{name}"] = np.zeros(len(training), dtype=float)

    fold_preprocessing=[]
    for tr_idx, val_idx in folds:
        tr_rows = [training[i] for i in tr_idx]
        val_rows = [training[i] for i in val_idx]
        tr_frame = dev_frame.iloc[tr_idx].reset_index(drop=True)
        val_frame = dev_frame.iloc[val_idx].reset_index(drop=True)

        tr_succ = sum(_row_target_counts(r, target)[0] for r in tr_rows)
        tr_vis = sum(_row_target_counts(r, target)[1] for r in tr_rows)
        fold_global = (tr_succ + 1.0) / (tr_vis + 2.0)
        oof_probs["historical"][val_idx] = fold_global

        seg_tot: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for r in tr_rows:
            s, n = _row_target_counts(r, target)
            seg_tot[(r["channel"], r["audience_id"])][0] += s
            seg_tot[(r["channel"], r["audience_id"])][1] += n
        for i_pos, r in zip(val_idx, val_rows):
            sc, vc = seg_tot.get((r["channel"], r["audience_id"]), (0.0, 0.0))
            oof_probs["channel_audience_smoothed"][i_pos] = (sc + 20.0 * fold_global) / (vc + 20.0)

        oof_cb_iters = min(catboost_iterations, 80)
        fold_models = _fit_base_models(
            tr_frame, tr_rows, categorical_cols, list(numeric_cols),
            mode=mode, target=target, catboost_iterations=oof_cb_iters, catboost_depth=4,
        )
        for m_name in base_model_names:
            oof_probs[m_name][val_idx] = fold_models[m_name].predict_proba(val_frame)[:, 1]

        for name, batches in ablation_batches_by_name.items():
            aug_cols = list(numeric_cols) + [col for batch in batches for col in batch["columns"]]
            fold_transform=_fit_journey_preprocessing(tr_rows,batches)
            if fold_transform:
                fold_preprocessing.append(dict(training_groups=sorted({_row_group_key(r,mode) for r in tr_rows}),
                    validation_groups=sorted({_row_group_key(r,mode) for r in val_rows}),**fold_transform))
            aug_tr = _augmented_frame(tr_rows, batches, preprocessing=fold_transform, extended=extended_features, drop_length_features=drop_length_features)
            aug_val = _augmented_frame(val_rows, batches, preprocessing=fold_transform, extended=extended_features, drop_length_features=drop_length_features)
            aug_fitted = _fit_base_models(
                aug_tr, tr_rows, categorical_cols, aug_cols,
                mode=mode, target=target, catboost_iterations=oof_cb_iters, catboost_depth=4,
            )
            for m_name in base_model_names:
                oof_probs[f"{m_name}_plus_{name}"][val_idx] = aug_fitted[m_name].predict_proba(aug_val)[:, 1]

    # 2. Refit final models on 100% of development set (`training`)
    dev_succ = sum(_row_target_counts(r, target)[0] for r in training)
    dev_vis = sum(_row_target_counts(r, target)[1] for r in training)
    global_rate = (dev_succ + 1.0) / (dev_vis + 2.0)
    segment_totals: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
    for row in training:
        s, n = _row_target_counts(row, target)
        segment_totals[(row["channel"], row["audience_id"])][0] += s
        segment_totals[(row["channel"], row["audience_id"])][1] += n

    full_models = _fit_base_models(
        dev_frame, training, categorical_cols, list(numeric_cols),
        mode=mode, target=target, catboost_iterations=catboost_iterations, catboost_depth=4,
    )
    probabilities: dict[str, np.ndarray] = {
        "historical": np.full(len(test), global_rate, dtype=float),
        "channel_audience_smoothed": np.asarray([
            (segment_totals.get((row["channel"], row["audience_id"]), (0.0, 0.0))[0] + 20.0 * global_rate)
            / (segment_totals.get((row["channel"], row["audience_id"]), (0.0, 0.0))[1] + 20.0)
            for row in test
        ], dtype=float),
    }
    for m_name in base_model_names:
        probabilities[m_name] = full_models[m_name].predict_proba(test_frame)[:, 1]

    ablation_models: dict[str, Any] = {}
    ablation_catboost: dict[str, Any] = {}
    preprocessing=_fit_journey_preprocessing(training, ai_feature_batches.values())
    ablation_pglm: dict[str, Any] = {}
    ablation_cascaded: dict[str, Any] = {}
    for name, batches in ablation_batches_by_name.items():
        aug_cols = list(numeric_cols) + [col for batch in batches for col in batch["columns"]]
        aug_dev = _augmented_frame(training, batches, preprocessing=preprocessing, extended=extended_features, drop_length_features=drop_length_features)
        aug_test = _augmented_frame(test, batches, preprocessing=preprocessing, extended=extended_features, drop_length_features=drop_length_features)
        aug_full = _fit_base_models(
            aug_dev, training, categorical_cols, aug_cols,
            mode=mode, target=target, catboost_iterations=catboost_iterations, catboost_depth=4,
        )
        ablation_pglm[name] = aug_full["pairwise_delta_glm"]
        ablation_models[name] = aug_full["logistic"]
        ablation_catboost[name] = aug_full["catboost"]
        if "cascaded_netcvr" in aug_full:
            ablation_cascaded[name] = aug_full["cascaded_netcvr"]
        for m_name in base_model_names:
            probabilities[f"{m_name}_plus_{name}"] = aug_full[m_name].predict_proba(aug_test)[:, 1]

    # 3. Lossless OOF Calibration (Platt + Isotonic fitted on 100% development OOF predictions!)
    calibrators: dict[str, dict[str, Any]] = {}
    if calibration == "both":
        calibratable = [k for k in oof_probs if k not in {"historical", "channel_audience_smoothed"}]
        for name in calibratable:
            platt, isotonic = _fit_calibrators(oof_probs[name], training, target=target)
            calibrators[name] = {"platt": platt, "isotonic": isotonic}
            probabilities[f"{name}_platt"] = platt.predict_proba(_logit(probabilities[name]))[:, 1]
            probabilities[f"{name}_isotonic"] = isotonic.predict(probabilities[name])
            oof_probs[f"{name}_platt"] = platt.predict_proba(_logit(oof_probs[name]))[:, 1]
            oof_probs[f"{name}_isotonic"] = isotonic.predict(oof_probs[name])

    # 4. Group-Weighted Cross-Conformal Prediction Intervals on full OOF residuals
    interval_radii: dict[str, float] = {}
    group_count = 0
    if prediction_interval_alpha is not None:
        for name, values in oof_probs.items():
            radius, group_count = _group_residual_radius(training, values, mode, prediction_interval_alpha, target=target)
            interval_radii[name] = radius

    # 5. Sample-size complexity guardrail & GBDT promotion bootstrap check
    gbdt_gate = None
    if g_dev < 15:
        tier = "micro_exploratory"
        model_status = "ranking_exploratory"
        recommended = "channel_audience_smoothed"
        guardrail_note = (
            f"当前开发集仅有 {g_dev} 组独立实验（< 15 组微样本区间），模型能力锁定为 ranking_exploratory，"
            "优先使用经验贝叶斯基线与固定温度单调排名信号，不建议直接采用高自由度树模型。"
        )
    elif g_dev < 80:
        tier = "small_medium_pairwise_glm"
        model_status = "exploratory"
        base_rec = "cascaded_netcvr" if target == "net_paid_rate" else "pairwise_delta_glm"
        recommended = f"{base_rec}_platt" if calibration == "both" else base_rec
        guardrail_note = (
            f"当前开发集有 {g_dev} 组独立实验（15~79 组中小样本区间），默认推荐 PairwiseDeltaGLM（组内去均值强 L2 正则）"
            "以吸收大促/自然流量水位波动并抑制小样本过拟合。"
        )
    else:
        tier = "large_constrained_gbdt"
        model_status = "exploratory"
        gbdt_gate = _paired_bootstrap_logloss_superiority(
            training, oof_probs["catboost"], oof_probs["pairwise_delta_glm"], mode, target
        )
        base_rec = "catboost" if gbdt_gate["promoted"] else ("cascaded_netcvr" if target == "net_paid_rate" else "pairwise_delta_glm")
        recommended = f"{base_rec}_platt" if calibration == "both" else base_rec
        guardrail_note = (
            f"当前开发集达 {g_dev} 组独立实验（>= 80 组），已解锁受约束浅层 CatBoost（depth<=4）；"
            f"配对 Bootstrap 检验结果：{'CatBoost 显著优于 PairwiseDeltaGLM，已晋级推荐' if gbdt_gate['promoted'] else '未显著超越 PairwiseDeltaGLM，保持稳健线性模型推荐'}。"
        )

    labels, _ = aggregate_labels_csv(test, target=target)
    prediction_files: dict[str, bytes] = {}
    for name, values in probabilities.items():
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("id", "probability", "baseline_probability", "lower_probability", "upper_probability")
                        if prediction_interval_alpha is not None else ("id", "probability", "baseline_probability"))
        for row, probability in zip(test, values):
            record = (prediction_row_id(row), float(probability), global_rate)
            if prediction_interval_alpha is not None:
                record += (max(0.0, float(probability) - interval_radii[name]),
                           min(1.0, float(probability) + interval_radii[name]))
            writer.writerow(record)
        prediction_files[name] = output.getvalue().encode("utf-8")

    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_status": "exploratory",
        "model_status": model_status,
        "training_strategy": "oof_adaptive",
        "target": target,
        "source_sha256": source_sha256,
        "split": split,
        "oof_folds": len(folds),
        "train_ids": [prediction_row_id(row) for row in training],
        "fit_ids": [prediction_row_id(row) for row in training],
        "calibration_ids": [prediction_row_id(row) for row in training] if calibration == "both" else [],
        "calibration_excluded_ids": [],
        "interval_calibration_ids": [prediction_row_id(row) for row in training] if prediction_interval_alpha is not None else [],
        "interval_excluded_ids": [],
        "development_utilization_fraction": round(len(training) / max(1, len(training) + len(test)), 4),
        "sample_size_guardrail": {
            "development_independent_groups": g_dev,
            "tier": tier,
            "model_status": model_status,
            "recommended_model": recommended,
            "gbdt_bootstrap_gate": gbdt_gate,
            "note": guardrail_note,
        },
        "prediction_interval": {
            "method": "grouped-oof-cross-conformal-v1",
            "alpha": prediction_interval_alpha,
            "nominal_coverage": 1 - prediction_interval_alpha,
            "split": {"mode": mode, "oof_folds": len(folds)},
            "independent_groups": group_count,
            "radius_by_model": interval_radii,
            "target": "未来同口径聚合行的观测净支付率/毛支付率；基于全量开发集折外分组最大残差",
            "condition": "分组可交换且折外残差来自严格按组隔离的 K 折交叉验证；时间划分仅做经验覆盖检验",
        } if prediction_interval_alpha is not None else None,
        "calibration": {
            "method": calibration,
            "strategy": "grouped_oof_stacking",
            "oof_folds": len(folds),
            "split": None,
            "versions": {"platt": "oof-logit-binomial-v2", "isotonic": "oof-aggregate-weighted-v2"} if calibration == "both" else {},
            "data_rule": "全量开发集分组 K 折折外（OOF）校准，零二次切分耗损；外层冻结测试集绝不参与拟合或校准",
        },
        "test_ids": [prediction_row_id(row) for row in test],
        "feature_version": feature_version,
        "drop_length_features": drop_length_features,
        "categorical_features": categorical_cols,
        "numeric_features": numeric_cols,
        "excluded_from_features": [
            "paid_users", "refund_or_cancel_users", "net_paid_users", "unique_visitors",
            "exposure_count", "unique_exposed_users", "click_count", "add_to_cart_users",
            "paid_order_count", "gmv", "refund_amount", "total_cost",
            "subsidy_and_promo_cost", "install_and_reverse_logistics_cost",
            "currency_code", "assigned_users", "treatment_assignment", "data_source",
            "campaign_id", "experiment_id", "sku_id", "variant_id",
            *(["title_chars", "description_chars", "copy_chars", "promotion_chars", "benefits_chars", "competitor_chars"] if drop_length_features else []),
        ],
        "historical_rate_smoothing": "Beta(1,1)",
        "segment_prior_strength": 20,
        "catboost_iterations": catboost_iterations,
        "test_label_sha256": hashlib.sha256(labels).hexdigest(),
        "ai_feature_batches": {
            family: {
                key: batch[key]
                for key in ("sha256", "source_sha256", "version", "model_id", "columns", "earliest_available_at",
                            "latest_available_at", "availability_rule", "simulation_run_ids", "simulation_run_id",
                            "frozen_reconciliation_id", "forecast_sha256")
                if key in batch
            }
            for family, batch in sorted(ai_feature_batches.items())
        },
        "ablation_rule": "基础与 AI 增强模型使用完全相同的分组 OOF 折外划分与冻结外层测试集",
        "prediction_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in prediction_files.items()},
        "scope": "仅训练导入文件的聚合计数；预测时点、访客去重、原始实验独立性与来源真实性需另行核验",
    }
    if preprocessing:
        metadata.update(journey_preprocessing=preprocessing, journey_folds=fold_preprocessing)
    saved_models = {
        **({"journey_preprocessing":preprocessing} if preprocessing else {}),
        "pairwise_delta_glm": full_models["pairwise_delta_glm"],
        "logistic": full_models["logistic"],
        "catboost": full_models["catboost"],
        **({"cascaded_netcvr": full_models["cascaded_netcvr"]} if "cascaded_netcvr" in full_models else {}),
        "global_rate": global_rate,
        "segment_totals": dict(segment_totals),
        "calibrators": calibrators,
        "prediction_interval": {"alpha": prediction_interval_alpha, "radius_by_model": interval_radii} if prediction_interval_alpha is not None else None,
        "ablation_pairwise_delta_glm": ablation_pglm,
        "ablation_logistic": ablation_models,
        "ablation_catboost": ablation_catboost,
        "ablation_cascaded_netcvr": ablation_cascaded,
        "feature_version": feature_version,
        "drop_length_features": drop_length_features,
        "target": target,
    }
    return metadata, saved_models, labels, prediction_files


def train(rows: list[dict], source_sha256: str, mode: str = "experiment", test_fraction: float = 0.25,
          catboost_iterations: int = 200, calibration: str = "none",
          ai_feature_batches: dict[str, dict] | None = None,
          prediction_interval_alpha: float | None = None,
          *,
          strategy: str = "legacy_split",
          target: str = "paid_rate",
          drop_length_features: bool | None = None) -> tuple[dict, dict, bytes, dict[str, bytes]]:
    if calibration not in {"none", "both"}:
        raise ValueError("校准方式须为 none 或 both")
    if prediction_interval_alpha is not None and not 0 < prediction_interval_alpha < 1:
        raise ValueError("预测区间 alpha 须在 0 到 1 之间")
    if strategy not in {"legacy_split", "oof_adaptive"}:
        raise ValueError("训练策略须为 legacy_split 或 oof_adaptive")
    if target not in {"paid_rate", "net_paid_rate"}:
        raise ValueError("训练目标须为 paid_rate 或 net_paid_rate")
    if strategy == "oof_adaptive" or target == "net_paid_rate":
        return _train_oof_adaptive(
            rows,
            source_sha256,
            mode,
            test_fraction,
            catboost_iterations,
            calibration,
            ai_feature_batches,
            prediction_interval_alpha,
            target=target,
            drop_length_features=True if drop_length_features is None else drop_length_features,
        )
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
    preprocessing=_fit_journey_preprocessing(fitting, ai_feature_batches.values())
    for name, batches in variants:
        ablation_batches_by_name[name] = batches
        numeric_columns = list(numeric_cols) + [column for batch in batches for column in batch["columns"]]
        augmented_train = _augmented_frame(fitting, batches, preprocessing=preprocessing, extended=extended_features)
        augmented_test = _augmented_frame(test, batches, preprocessing=preprocessing, extended=extended_features)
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
            aug_interval = _augmented_frame(interval_rows, batches, preprocessing=preprocessing, extended=extended_features)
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
            aug_cal = _augmented_frame(calibration_rows, batches, preprocessing=preprocessing, extended=extended_features)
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
    if preprocessing:
        metadata["journey_preprocessing"]=preprocessing
    return metadata, {**({"journey_preprocessing":preprocessing} if preprocessing else {}),"logistic": logistic, "catboost": catboost, "global_rate": global_rate,
                      "segment_totals": dict(segment_totals), "calibrators": calibrators,
                      "prediction_interval": {"alpha": prediction_interval_alpha, "radius_by_model": interval_radii} if interval_rows else None,
                      "ablation_logistic": ablation_models,
                      "ablation_catboost": ablation_catboost,
                      "feature_version": feature_version}, labels, prediction_files


def export(rows: list[dict], source_sha256: str, mode: str, output: Path, test_fraction: float = 0.25,
           catboost_iterations: int = 200, calibration: str = "none",
           ai_feature_batches: dict[str, dict] | None = None,
           prediction_interval_alpha: float | None = None,
           *,
           strategy: str = "legacy_split",
           target: str = "paid_rate",
           drop_length_features: bool | None = None) -> dict:
    if output.exists() and any(output.iterdir()):
        raise ValueError("输出目录必须为空，以免覆盖已冻结的模型或预测")
    metadata, models, labels, predictions = train(
        rows, source_sha256, mode, test_fraction, catboost_iterations,
        calibration, ai_feature_batches, prediction_interval_alpha,
        strategy=strategy, target=target, drop_length_features=drop_length_features,
    )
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
    parser.add_argument("--strategy", choices=("legacy_split", "oof_adaptive"), default="oof_adaptive")
    parser.add_argument("--target", choices=("paid_rate", "net_paid_rate"), default="paid_rate")
    parser.add_argument("--feature-file", type=Path, action="append", default=[])
    args = parser.parse_args()
    imported_rows = storage.get_business_rows(args.import_sha256)
    if imported_rows is None:
        parser.error("业务导入批次不存在")
    batches = {}
    for path in args.feature_file:
        batch = parse_feature_batch(path.read_bytes(), args.import_sha256, imported_rows, canonical_journey=True)
        if batch["family"] in batches:
            parser.error(f"重复的 AI 特征族：{batch['family']}")
        batches[batch["family"]] = batch
    export(imported_rows, args.import_sha256, args.split, args.output, args.test_fraction,
           calibration=args.calibration, ai_feature_batches=batches,
           prediction_interval_alpha=args.prediction_interval_alpha,
           strategy=args.strategy, target=args.target)
    print(args.output)
