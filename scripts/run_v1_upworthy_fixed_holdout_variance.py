"""Fixed-holdout estimation variance check on Upworthy Confirmatory (isolating estimator variance from test-set variance)."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from trueintent.aggregate_evaluation import evaluate as evaluate_aggregate
from trueintent.business_data import aggregate_labels_csv, prediction_inputs_csv
from trueintent.business_predict import predict
from trueintent.business_training import export as export_business
from trueintent.creative import prepare_pairs

from run_v1_upworthy_small_sample_benchmark import ROOT, UPWORTHY_PATH, _pairs_to_business_rows

OUT_JSON = ROOT / "reports" / "v1-upworthy-fixed-holdout-variance.json"


def run_fixed_holdout_check() -> dict:
    df = pd.read_csv(UPWORTHY_PATH, low_memory=False)
    pairs, _ = prepare_pairs(df)
    pairs = pairs[
        (pairs["impressions_a"] >= 500)
        & (pairs["impressions_b"] >= 500)
        & ((pairs["clicks_a"] + pairs["clicks_b"]) > 0)
    ].drop_duplicates(subset=["article_group"]).reset_index(drop=True)

    rng = np.random.default_rng(2026)
    perm = rng.permutation(len(pairs))
    fixed_test_pairs = pairs.iloc[perm[:200]].reset_index(drop=True)
    train_pool = pairs.iloc[perm[200:]].reset_index(drop=True)

    test_rows = _pairs_to_business_rows(fixed_test_pairs)
    test_input_csv = prediction_inputs_csv(test_rows)
    test_labels_csv, _ = aggregate_labels_csv(test_rows)

    regimes = [20, 30, 40]
    n_draws = 12
    results = []
    cursor = 0
    for g_size in regimes:
        arms = {
            "naive_pooled_mean": [],
            "v041_legacy_catboost_platt": [],
            "v10_oof_pairwise_delta_glm_platt": [],
            "v10_oof_logistic_platt": [],
            "v10_oof_catboost_platt": [],
        }
        for draw in range(n_draws):
            sample = train_pool.iloc[cursor : cursor + g_size].reset_index(drop=True)
            cursor += g_size
            tr_rows = _pairs_to_business_rows(sample)
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                m_leg = td_p / "leg"
                m_oof = td_p / "oof"
                export_business(
                    tr_rows, f"fixed:{g_size}:{draw}", "experiment", m_leg,
                    test_fraction=0.2, catboost_iterations=50, calibration="both",
                    prediction_interval_alpha=0.10, strategy="legacy_split",
                )
                export_business(
                    tr_rows, f"fixed:{g_size}:{draw}", "experiment", m_oof,
                    test_fraction=0.2, catboost_iterations=50, calibration="both",
                    prediction_interval_alpha=0.10, strategy="oof_adaptive",
                )
                # v0.6.1 naive baselines (no model): pooled training mean with an empirical
                # 5%-95% row-rate interval. Every row shares channel/audience in Upworthy, so the
                # segment Empirical-Bayes mean collapses to the same pooled mean here.
                tr_clicks = sum(r["paid_users"] for r in tr_rows)
                tr_imps = sum(r["unique_visitors"] for r in tr_rows)
                pooled = (tr_clicks + 0.5) / (tr_imps + 1.0)
                row_rates = np.asarray([r["paid_users"] / r["unique_visitors"] for r in tr_rows])
                lo_q, hi_q = (float(x) for x in np.quantile(row_rates, [0.05, 0.95]))
                label_ids = [line.split(",")[0] for line in test_labels_csv.decode("utf-8").splitlines()[1:] if line.strip()]
                naive_csv = "id,probability,lower_probability,upper_probability\n" + "".join(
                    f"{rid},{pooled:.10f},{min(lo_q, pooled):.10f},{max(hi_q, pooled):.10f}\n" for rid in label_ids
                )
                ev = evaluate_aggregate(naive_csv.encode("utf-8"), test_labels_csv)
                pi = ev.get("prediction_interval_evaluation") or {}
                arms["naive_pooled_mean"].append({
                    "log_loss": float(ev["metrics"]["log_loss_per_visitor"]),
                    "ece": float(ev["metrics"]["ece_10_bins"]),
                    "coverage_90": float(pi.get("row_coverage", 0.0)),
                    "width_90": float(pi.get("mean_width", 1.0)),
                })
                for arm_name, m_dir, m_key in (
                    ("v041_legacy_catboost_platt", m_leg, "catboost_platt"),
                    ("v10_oof_pairwise_delta_glm_platt", m_oof, "pairwise_delta_glm_platt"),
                    ("v10_oof_logistic_platt", m_oof, "logistic_platt"),
                    ("v10_oof_catboost_platt", m_oof, "catboost_platt"),
                ):
                    f_dir = td_p / f"f_{arm_name}"
                    predict(test_input_csv, m_dir, m_key, f_dir)
                    ev = evaluate_aggregate((f_dir / "predictions.csv").read_bytes(), test_labels_csv)
                    pi = ev.get("prediction_interval_evaluation") or {}
                    arms[arm_name].append({
                        "log_loss": float(ev["metrics"]["log_loss_per_visitor"]),
                        "ece": float(ev["metrics"]["ece_10_bins"]),
                        "coverage_90": float(pi.get("row_coverage", 0.0)),
                        "width_90": float(pi.get("mean_width", 1.0)),
                    })

        summary = {}
        for k, vals in arms.items():
            ll = np.asarray([v["log_loss"] for v in vals])
            ece = np.asarray([v["ece"] for v in vals])
            cov = np.asarray([v["coverage_90"] for v in vals])
            wid = np.asarray([v["width_90"] for v in vals])
            summary[k] = {
                "log_loss_mean": round(float(ll.mean()), 6),
                "log_loss_std": round(float(ll.std(ddof=1)), 6),
                "log_loss_var": round(float(ll.var(ddof=1)), 9),
                "ece_mean": round(float(ece.mean()), 6),
                "coverage_90_mean": round(float(cov.mean()), 4),
                "width_90_mean": round(float(wid.mean()), 4),
            }
        leg_v = summary["v041_legacy_catboost_platt"]["log_loss_var"]
        pglm_v = summary["v10_oof_pairwise_delta_glm_platt"]["log_loss_var"]
        var_red = ((leg_v - pglm_v) / leg_v * 100.0) if leg_v > 0 else 0.0
        results.append({
            "G_total": g_size,
            "n_draws": n_draws,
            "fixed_holdout_experiments": 200,
            "fixed_holdout_exposures": sum(r["unique_visitors"] for r in test_rows),
            "logloss_variance_reduction_pct": round(var_red, 2),
            "models": summary,
        })

    out = {"benchmark": "upworthy_fixed_200exp_holdout_estimation_variance", "regimes": results}
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(run_fixed_holdout_check(), ensure_ascii=False, indent=2))
