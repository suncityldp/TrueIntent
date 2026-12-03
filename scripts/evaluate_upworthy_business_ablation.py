"""Public open-source end-to-end Business Modeling + AI Feature Ablation on Upworthy Research Archive.

Feeds real Upworthy A/B headline tests (real readable copy + real impressions + real clicks + real timestamps)
natively through TrueIntent's exact pipeline:
  business_data.parse_business_file -> business_features.parse_feature_batch ->
  business_training.export (experiment split, Platt/Isotonic calibration, prediction intervals, Logistic + CatBoost + AI) ->
  business_predict.predict (frozen forecast package) ->
  business_reconcile.reconcile (independent evaluation + ranking + control/treatment contrasts).

Scope note: Upworthy `clicks / impressions` is a public A/B click-through proxy (NOT e-commerce checkout).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import shutil
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from trueintent.aggregate_evaluation import evaluate as evaluate_aggregate
from trueintent.business_data import parse as parse_business_file, prediction_inputs_csv, prediction_row_id
from trueintent.business_features import parse_feature_batch
from trueintent.business_predict import predict
from trueintent.business_reconcile import reconcile_bytes as reconcile
from trueintent.business_training import export as train_export
from trueintent.models import Provider
from trueintent.provider import ModelClient
from trueintent.ssr import diagnose_ssr_run, score


ROOT = Path(__file__).resolve().parents[1]
UPWORTHY_CSV = ROOT / "data" / "upworthy" / "exploratory.csv"

CLICK_ANCHOR_SETS = [
    [
        "This headline is completely uninteresting and I would definitely ignore it.",
        "This headline is somewhat dull and I would probably scroll past it.",
        "This headline is average and I might or might not click on it.",
        "This headline is intriguing and I would probably click to read more.",
        "This headline is irresistibly compelling and I would definitely click right away.",
    ],
    [
        "No curiosity at all; I would never click this story.",
        "Low interest; I am unlikely to click this story.",
        "Neutral interest; I am undecided about clicking this story.",
        "Strong curiosity; I am likely to click this story.",
        "Must read immediately; I would definitely click this story.",
    ],
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_clean_upworthy_ab_rows(csv_path: Path, max_experiments: int = 120, min_impressions: int = 500) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            created = (row.get("created_at") or "").strip()
            test_id = (row.get("clickability_test_id") or "").strip()
            eye_id = (row.get("eyecatcher_id") or "").strip()
            headline = (row.get("headline") or "").strip()
            if not (created and test_id and eye_id and headline):
                continue
            date_str = created[:10]
            # Exclude official 2024 Upworthy archive risk window (2013-06-25 .. 2014-01-10)
            if "2013-06-25" <= date_str <= "2014-01-10":
                continue
            try:
                imp = int(float(row["impressions"]))
                clk = int(float(row["clicks"]))
            except (KeyError, ValueError):
                continue
            if imp < min_impressions or clk < 0 or clk > imp:
                continue
            grouped[(test_id, eye_id)].append({
                "test_id": test_id,
                "eye_id": eye_id,
                "date": date_str,
                "headline": headline,
                "lede": (row.get("lede") or "").strip()[:300] or "Upworthy A/B test package",
                "slug": (row.get("slug") or test_id).strip()[:120],
                "impressions": imp,
                "clicks": clk,
            })

    # Keep clean multi-variant experiments with unique headlines & same test date
    valid_groups = []
    seen_tests = set()
    for (test_id, eye_id), items in grouped.items():
        if test_id in seen_tests:
            continue
        by_headline: dict[str, dict[str, Any]] = {}
        for item in items:
            h_key = item["headline"].lower()
            if h_key not in by_headline:
                by_headline[h_key] = item
        if len(by_headline) < 2 or len(by_headline) > 4:
            continue
        variants = list(by_headline.values())
        dates = sorted({v["date"] for v in variants})
        valid_groups.append((dates[0], test_id, eye_id, variants))
        seen_tests.add(test_id)

    valid_groups.sort(key=lambda x: (x[0], x[1]))
    selected = valid_groups[-max_experiments:]

    out_rows = []
    for date_str, test_id, eye_id, variants in selected:
        start_dt = datetime.strptime(date_str, "%Y-%m-%d")
        avail_str = (start_dt - timedelta(days=1)).strftime("%Y-%m-%d")
        end_str = (start_dt + timedelta(days=7)).strftime("%Y-%m-%d")
        for idx, v in enumerate(variants):
            vid = f"v{idx + 1}"
            out_rows.append({
                "campaign_id": test_id,
                "experiment_id": test_id,
                "variant_id": vid,
                "sku_id": eye_id,
                "product_title": v["slug"],
                "product_description": v["lede"],
                "marketing_copy": v["headline"],
                "final_price": 0,
                "promotion_rules": "公开A/B标题测试无价格促销",
                "service_benefits": "Upworthy公开新闻点击基准",
                "channel": "Upworthy",
                "traffic_source": "randomized_ab",
                "material_version": vid,
                "available_at": avail_str,
                "measurement_start": date_str,
                "measurement_end": end_str,
                "attribution_window": "session",
                "exposure_count": v["impressions"],
                "click_count": v["clicks"],
                "unique_visitors": v["impressions"],
                "paid_users": v["clicks"],
                "data_source": "Upworthy Research Archive (CC BY)",
                "assigned_users": v["impressions"],
                "assignment_unit": "impression",
                "audience_id": "all_readers",
                "measurement_unit": "impression",
                "treatment_assignment": "control" if idx == 0 else "treatment",
                "brand": "Upworthy",
                "category": "editorial_headline_ab",
            })
    return out_rows


def rows_to_csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    fields = list(rows[0].keys())
    w = csv.DictWriter(buf, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def block_pool_embedding(vec: list[float], target_dim: int = 32) -> list[float]:
    arr = np.asarray(vec, dtype=float)
    blocks = np.array_split(arr, target_dim)
    pooled = np.asarray([float(b.mean()) for b in blocks], dtype=float)
    norm = float(np.linalg.norm(pooled))
    return (pooled / norm).tolist() if norm > 0 else pooled.tolist()


def build_feature_csv(
    rows: list[dict[str, Any]],
    source_sha256: str,
    family: str,
    version: str,
    model_id: str,
    col_names: list[str],
    values_by_row: list[list[float]],
) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "source_sha256", "feature_family", "feature_version", "model_id", "feature_available_at", *col_names])
    for row, vals in zip(rows, values_by_row, strict=True):
        rid = prediction_row_id(row)
        avail = f"{row['available_at']}T00:00:00+00:00"
        w.writerow([rid, source_sha256, family, version, model_id, avail, *[f"{v:.8f}" for v in vals]])
    return buf.getvalue().encode("utf-8")


async def run_ablation(base_url: str, embedding_model: str, max_experiments: int) -> dict[str, Any]:
    raw_rows = load_clean_upworthy_ab_rows(UPWORTHY_CSV, max_experiments=max_experiments)
    business_bytes = rows_to_csv_bytes(raw_rows)
    parsed = parse_business_file(business_bytes, "upworthy-ab-business.csv")
    if parsed["problems"]:
        raise ValueError(f"Business schema validation failed: {parsed['problems'][:5]}")
    rows = parsed["rows"]
    source_sha = parsed["sha256"]

    # Embed all headlines + English clickability anchors in one batched call
    provider = Provider(base_url=base_url, chat_model="unused", embedding_model=embedding_model, embedding_prefix="")
    client = ModelClient(provider)
    try:
        texts = [f"{r['marketing_copy']} | {r['product_description'][:140]}" for r in rows]
        anchor_flat = [a for g in CLICK_ANCHOR_SETS for a in g]
        vecs = await client.embed(texts + anchor_flat)
    finally:
        await client.client.aclose()

    resp_vecs = vecs[:len(rows)]
    anc_vecs = [vecs[len(rows) + i * 5: len(rows) + (i + 1) * 5] for i in range(len(CLICK_ANCHOR_SETS))]
    ssr_diag = diagnose_ssr_run(resp_vecs, anc_vecs)

    emb_cols = [f"content_embedding_{i:03d}" for i in range(32)]
    emb_vals = [block_pool_embedding(v, 32) for v in resp_vecs]
    ssr_cols = ["ssr_p1", "ssr_p2", "ssr_p3", "ssr_p4", "ssr_p5"]
    ssr_vals = [score(v, anc_vecs, anchor_set_version="en-click-v1")["intent_distribution"] for v in resp_vecs]

    emb_csv = build_feature_csv(rows, source_sha, "content_embedding", "bge-m3-pool32-v1", embedding_model, emb_cols, emb_vals)
    ssr_csv = build_feature_csv(rows, source_sha, "ssr", "bge-m3-click-ssr-v1", embedding_model, ssr_cols, ssr_vals)

    emb_batch = parse_feature_batch(emb_csv, source_sha, rows)
    ssr_batch = parse_feature_batch(ssr_csv, source_sha, rows)

    tmp_dir = Path(tempfile.mkdtemp(prefix="upworthy-ablation-"))
    try:
        model_dir = tmp_dir / "model"
        manifest = train_export(
            rows,
            source_sha,
            "experiment",
            model_dir,
            catboost_iterations=150,
            calibration="both",
            prediction_interval_alpha=0.1,
            ai_feature_batches={"content_embedding": emb_batch, "ssr": ssr_batch},
        )
        labels_bytes = (model_dir / "test-labels.csv").read_bytes()
        model_metrics: dict[str, dict[str, Any]] = {}
        for model_name in manifest["prediction_sha256"]:
            pred_bytes = (model_dir / f"{model_name}-predictions.csv").read_bytes()
            ev = evaluate_aggregate(pred_bytes, labels_bytes)
            model_metrics[model_name] = {
                "log_loss_per_visitor": ev["metrics"]["log_loss_per_visitor"],
                "brier_score_per_visitor": ev["metrics"]["brier_score_per_visitor"],
                "ece_10_bins": ev["metrics"]["ece_10_bins"],
                "campaign_macro_absolute_rate_error": ev["metrics"]["campaign_macro_absolute_rate_error"],
                "log_loss_improvement_vs_baseline": ev.get("baseline_comparison", {}).get("log_loss_improvement"),
                "log_loss_improvement_95pct_ci": ev.get("baseline_comparison", {}).get("log_loss_improvement_95pct_campaign_bootstrap_interval"),
                "interval_row_coverage": (ev.get("prediction_interval_evaluation") or {}).get("row_coverage"),
                "interval_mean_width": (ev.get("prediction_interval_evaluation") or {}).get("mean_width"),
            }

        # Pick best AI-enhanced model by log_loss_per_visitor for end-to-end frozen forecast + reconciliation check
        best_model = min(model_metrics, key=lambda k: model_metrics[k]["log_loss_per_visitor"])
        test_ids = set(manifest["test_ids"])
        test_rows = [r for r in rows if prediction_row_id(r) in test_ids]
        test_input_bytes = prediction_inputs_csv(test_rows)
        test_input_sha = hashlib.sha256(test_input_bytes).hexdigest()
        test_idx = [i for i, r in enumerate(rows) if prediction_row_id(r) in test_ids]

        needed_feats = []
        if "content_embedding" in best_model:
            needed_feats.append(build_feature_csv(
                test_rows, test_input_sha, "content_embedding", "bge-m3-pool32-v1", embedding_model,
                emb_cols, [emb_vals[i] for i in test_idx],
            ))
        if "ssr" in best_model:
            needed_feats.append(build_feature_csv(
                test_rows, test_input_sha, "ssr", "bge-m3-click-ssr-v1", embedding_model,
                ssr_cols, [ssr_vals[i] for i in test_idx],
            ))

        forecast_dir = tmp_dir / "forecast"
        forecast_manifest = predict(test_input_bytes, model_dir, best_model, forecast_dir, needed_feats)
        reconcile_dir = tmp_dir / "reconcile"
        test_outcome_bytes = rows_to_csv_bytes(test_rows)
        reconcile_report = reconcile(forecast_dir, test_outcome_bytes, "upworthy-holdout-outcomes.csv", reconcile_dir)

        return {
            "task": "upworthy_public_business_modeling_ai_ablation",
            "evaluation_status": "public_ab_click_proxy_benchmark",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "dataset": "Upworthy Research Archive (exploratory.csv, CC BY)",
            "source_sha256": sha256_file(UPWORTHY_CSV),
            "embedding_model": embedding_model,
            "scope": "公开新闻标题 A/B 随机实验（曝光→点击代理转化率），用于验证 TrueIntent 业务建模、AI 特征消融、冻结预测与独立回流全链路；不能外推中国家电真实支付率。",
            "dataset_summary": {
                "experiments": len({r["experiment_id"] for r in rows}),
                "rows": len(rows),
                "total_impressions": sum(r["unique_visitors"] for r in rows),
                "total_clicks": sum(r["paid_users"] for r in rows),
                "train_rows": len(manifest["train_ids"]),
                "test_rows": len(manifest["test_ids"]),
                "feature_version": manifest["feature_version"],
            },
            "ssr_diagnostics": ssr_diag,
            "model_metrics": model_metrics,
            "best_model_by_holdout_log_loss": best_model,
            "end_to_end_reconciliation_verification": {
                "forecast_model": best_model,
                "forecast_rows": forecast_manifest["input_rows"],
                "reconcile_metrics": reconcile_report["metrics"],
                "observed_marketing_ranking": reconcile_report["observed_marketing_ranking"],
                "observed_paid_rate_contrasts_summary": {
                    "compared_pairs": reconcile_report["observed_paid_rate_contrasts"]["compared_pairs"],
                    "macro_absolute_error_percentage_points": reconcile_report["observed_paid_rate_contrasts"]["macro_absolute_error_percentage_points"],
                },
            },
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:1235/v1")
    parser.add_argument("--embedding-model", default="text-embedding-bge-m3")
    parser.add_argument("--max-experiments", type=int, default=120)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "upworthy-business-ablation.json")
    args = parser.parse_args()

    report = asyncio.run(run_ablation(args.base_url, args.embedding_model, args.max_experiments))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ds = report["dataset_summary"]
    print(f"=== UPWORTHY PUBLIC BUSINESS MODELING ABLATION ({ds['experiments']} exps, {ds['rows']} rows, {ds['total_impressions']:,} imp) ===")
    for name, m in sorted(report["model_metrics"].items(), key=lambda kv: kv[1]["log_loss_per_visitor"]):
        imp = m["log_loss_improvement_vs_baseline"]
        imp_s = f"{imp:+.6f}" if imp is not None else "   n/a   "
        print(f"  {name:44s} | LL={m['log_loss_per_visitor']:.6f} (imp={imp_s}) | ECE={m['ece_10_bins']:.5f} | MAE={m['campaign_macro_absolute_rate_error']*100:.3f}pp")
    rec = report["end_to_end_reconciliation_verification"]
    print("\nEnd-to-end frozen forecast + reconciliation:", json.dumps(rec["observed_marketing_ranking"], ensure_ascii=False))
    print("Contrast MAE (pp):", rec["observed_paid_rate_contrasts_summary"])
    print("Saved:", args.output)


if __name__ == "__main__":
    main()
