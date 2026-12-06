"""Benchmark adapters for CASCADE NetCVR evaluation and pre-registered CreativeRanking comparisons."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from typing import Any

import numpy as np

from .aggregate_evaluation import evaluate as evaluate_aggregate
from .business_training import train as train_business


def parse_cascade_netcvr_csv(data: bytes) -> list[dict[str, Any]]:
    """Parse an Alibaba CASCADE-style NetCVR CSV into TrueIntent BusinessRow dicts.

    Expected columns (or standard aliases):
    - experiment_id / campaign_id, variant_id, sku_id
    - unique_visitors (or clicks), paid_users (or conversions), refund_or_cancel_users (or refunds)
    - optional: median_pay_delay_minutes, final_price, list_price, channel, traffic_source, measurement_start
    """
    reader = csv.DictReader(StringIO(data.decode("utf-8-sig"), newline=""))
    if not reader.fieldnames:
        raise ValueError("CASCADE NetCVR CSV 缺少表头")
    rows: list[dict[str, Any]] = []
    base_date = date(2026, 1, 1)
    for idx, raw in enumerate(reader):
        exp_id = (raw.get("experiment_id") or raw.get("campaign_id") or f"cascade-exp-{idx // 2}").strip()
        var_id = (raw.get("variant_id") or raw.get("creative_id") or f"v{idx % 2}").strip()
        sku_id = (raw.get("sku_id") or raw.get("item_id") or exp_id).strip()
        visitors = int(float(raw.get("unique_visitors") or raw.get("clicks") or 0))
        paid = int(float(raw.get("paid_users") or raw.get("conversions") or 0))
        refunds = int(float(raw.get("refund_or_cancel_users") or raw.get("refunds") or 0))
        if visitors <= 0 or paid > visitors or refunds > paid:
            continue
        start_str = (raw.get("measurement_start") or (base_date + timedelta(days=idx // 2)).isoformat()).strip()
        end_str = (raw.get("measurement_end") or start_str).strip()
        avail_str = (raw.get("available_at") or (date.fromisoformat(start_str) - timedelta(days=1)).isoformat()).strip()
        delay = raw.get("median_pay_delay_minutes") or raw.get("pay_delay_minutes")
        rows.append({
            "campaign_id": exp_id,
            "experiment_id": exp_id,
            "variant_id": var_id,
            "sku_id": sku_id,
            "brand": raw.get("brand", ""),
            "category": raw.get("category", "cascade_benchmark"),
            "product_title": raw.get("product_title") or f"CASCADE Item {sku_id}",
            "product_description": raw.get("product_description") or f"CASCADE item {sku_id}",
            "marketing_copy": raw.get("marketing_copy") or f"Variant {var_id}",
            "list_price": float(raw["list_price"]) if raw.get("list_price") else None,
            "final_price": float(raw.get("final_price") or 100.0),
            "promotion_rules": raw.get("promotion_rules", ""),
            "service_benefits": raw.get("service_benefits", ""),
            "competitor_context": "",
            "channel": raw.get("channel") or "cascade",
            "traffic_source": raw.get("traffic_source") or "feed",
            "material_version": raw.get("material_version") or "v1",
            "available_at": avail_str,
            "measurement_start": start_str,
            "measurement_end": end_str,
            "attribution_window": raw.get("attribution_window") or "15d_net",
            "measurement_unit": "user",
            "assignment_unit": None,
            "audience_id": raw.get("audience_id") or "all",
            "segment_id": raw.get("segment_id", ""),
            "exposure_count": int(float(raw.get("exposure_count") or visitors * 5)),
            "click_count": visitors,
            "unique_visitors": visitors,
            "paid_users": paid,
            "refund_or_cancel_users": refunds,
            "net_paid_users": paid - refunds,
            "median_pay_delay_minutes": float(delay) if delay not in (None, "") else None,
            "data_source": "cascade_netcvr_benchmark",
            "assigned_users": None,
            "treatment_assignment": None,
        })
    if not rows:
        raise ValueError("CASCADE NetCVR 文件未解析出有效样本行")
    return rows


def evaluate_cascade_netcvr_rows(
    rows: list[dict[str, Any]],
    *,
    mode: str = "experiment",
    catboost_iterations: int = 40,
    prediction_interval_alpha: float = 0.1,
) -> dict[str, Any]:
    """Train & evaluate two-tower Cascaded NetCVR + Grouped OOF calibration on CASCADE-format rows."""
    manifest, _, labels, predictions = train_business(
        rows,
        source_sha256="cascade-netcvr-local",
        mode=mode,
        catboost_iterations=catboost_iterations,
        calibration="both",
        prediction_interval_alpha=prediction_interval_alpha,
        strategy="oof_adaptive",
        target="net_paid_rate",
    )
    scores = {}
    for name, pred_bytes in predictions.items():
        rep = evaluate_aggregate(pred_bytes, labels)
        scores[name] = {
            "log_loss_per_visitor": round(rep["metrics"]["log_loss_per_visitor"], 6),
            "ece_10_bins": round(rep["metrics"]["ece_10_bins"], 6),
            "brier_score_per_visitor": round(rep["metrics"]["brier_score_per_visitor"], 6),
            "interval_row_coverage": (
                round(rep["prediction_interval_evaluation"]["row_coverage"], 4)
                if rep.get("prediction_interval_evaluation") else None
            ),
        }
    return {
        "benchmark": "cascade_netcvr",
        "evaluation_status": "exploratory_benchmark",
        "target": "net_paid_rate",
        "sample_size_guardrail": manifest["sample_size_guardrail"],
        "models": scores,
    }


def evaluate_creative_ranking_preregistered(
    pairs: list[dict[str, Any]],
    *,
    min_accuracy_gain: float = 0.03,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Pre-registered two-sided paired bootstrap comparison for CreativeRanking visual vs VLM+hybrid scoring.

    Each item in `pairs` contains:
      - `item_id`: SKU/product ID
      - `exposures`: positive weight for exposure-weighted regret
      - `observed_rate_a`, `observed_rate_b`: ground-truth CTR/CVR of creatives A and B
      - `baseline_score_a`, `baseline_score_b`: pure visual embedding baseline scores
      - `challenger_score_a`, `challenger_score_b`: VLM isolated + hybrid_gated + visual redundancy scores
    """
    if len(pairs) < 5:
        raise ValueError("CreativeRanking 预注册检验至少需要 5 组同商品配对样本")

    acc_diffs: list[float] = []
    regret_diffs: list[float] = []
    base_hits: list[float] = []
    chal_hits: list[float] = []
    base_regrets: list[float] = []
    chal_regrets: list[float] = []
    weights: list[float] = []

    for row in pairs:
        ra, rb = float(row["observed_rate_a"]), float(row["observed_rate_b"])
        if ra == rb:
            continue
        true_a = ra > rb
        b_pick_a = float(row["baseline_score_a"]) >= float(row["baseline_score_b"])
        c_pick_a = float(row["challenger_score_a"]) >= float(row["challenger_score_b"])
        b_hit = 1.0 if b_pick_a == true_a else 0.0
        c_hit = 1.0 if c_pick_a == true_a else 0.0
        best_r = max(ra, rb)
        b_reg = best_r - (ra if b_pick_a else rb)
        c_reg = best_r - (ra if c_pick_a else rb)
        w = max(1.0, float(row.get("exposures", 1.0)))

        base_hits.append(b_hit)
        chal_hits.append(c_hit)
        base_regrets.append(b_reg)
        chal_regrets.append(c_reg)
        acc_diffs.append(c_hit - b_hit)
        regret_diffs.append(b_reg - c_reg)  # positive = challenger reduces regret
        weights.append(w)

    if not acc_diffs:
        raise ValueError("所有配对样本观测结果相等，无可比对项")

    acc_arr = np.asarray(acc_diffs, dtype=float)
    reg_arr = np.asarray(regret_diffs, dtype=float)
    w_arr = np.asarray(weights, dtype=float)
    rng = np.random.default_rng(seed)
    n = len(acc_arr)
    boot_acc = []
    boot_wreg = []
    for _ in range(n_bootstrap):
        idx = rng.integers(0, n, size=n)
        boot_acc.append(float(np.mean(acc_arr[idx])))
        boot_wreg.append(float(np.sum(reg_arr[idx] * w_arr[idx]) / np.sum(w_arr[idx])))

    acc_low, acc_high = float(np.percentile(boot_acc, 2.5)), float(np.percentile(boot_acc, 97.5))
    reg_low, reg_high = float(np.percentile(boot_wreg, 2.5)), float(np.percentile(boot_wreg, 97.5))
    if acc_low > min_accuracy_gain:
        verdict = "PASS"
    elif acc_high < 0.0:
        verdict = "FAIL"
    else:
        verdict = "INCONCLUSIVE"

    return {
        "benchmark": "creative_ranking_preregistered",
        "compared_pairs": n,
        "min_accuracy_gain_threshold": min_accuracy_gain,
        "baseline_pairwise_accuracy": round(float(np.mean(base_hits)), 4),
        "challenger_pairwise_accuracy": round(float(np.mean(chal_hits)), 4),
        "accuracy_gain": round(float(np.mean(acc_arr)), 4),
        "accuracy_gain_ci95": [round(acc_low, 4), round(acc_high, 4)],
        "baseline_exposure_weighted_regret": round(float(np.sum(np.asarray(base_regrets) * w_arr) / np.sum(w_arr)), 6),
        "challenger_exposure_weighted_regret": round(float(np.sum(np.asarray(chal_regrets) * w_arr) / np.sum(w_arr)), 6),
        "exposure_weighted_regret_reduction_ci95": [round(reg_low, 6), round(reg_high, 6)],
        "preregistered_verdict": verdict,
    }
