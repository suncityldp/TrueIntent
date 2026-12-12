"""Real-data Cascaded NetCVR empirical benchmark using Alibaba/Alimama CASCADE (WWW 2026).

Streams a deterministic multi-day slice from Hugging Face (`alimamaTech/CASCADE`, Apache-2.0),
caches it with SHA-256 verification under `data/cascade/`, aggregates click -> pay -> refund
events with true payment delay (`pay_ts - click_ts`) into grouped business cohorts, and compares:
  1. Gross-CVR-trained model evaluated on true NetCVR (naive gross baseline, ignoring refunds)
  2. Direct NetCVR models (`pairwise_delta_glm_platt`, `logistic_platt`, `catboost_platt`)
  3. TrueIntent v1.0 Two-Tower Cascaded NetCVR (`cascaded_netcvr`, `cascaded_netcvr_platt`)
     with Grouped OOF calibration & 90% Cross-Conformal intervals.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import httpx
import numpy as np

from trueintent.aggregate_evaluation import evaluate as evaluate_aggregate
from trueintent.business_reconcile import observed_ranking
from trueintent.business_training import train as train_business

ROOT = Path(__file__).resolve().parents[1]
CASCADE_DIR = ROOT / "data" / "cascade"
OUT_JSON = ROOT / "reports" / "v1-cascade-netcvr-benchmark.json"

HF_BASE = "https://huggingface.co/datasets/alimamaTech/CASCADE/resolve/main/data"
# Stream 8 MB per day across 4 real days (~32 MB total, ~55k-65k real Taobao click/pay/refund records)
DAYS = ("20250501", "20250502", "20250503", "20250504")
BYTES_PER_DAY = 8 * 1024 * 1024


def fetch_cascade_slices() -> tuple[list[Path], dict[str, str]]:
    CASCADE_DIR.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    checksums: dict[str, str] = {}
    for day in DAYS:
        local = CASCADE_DIR / f"cascade_{day}_8mb.tsv"
        if not local.exists() or local.stat().st_size < 1024:
            url = f"{HF_BASE}/data_{day}.txt"
            with httpx.Client(timeout=60.0, follow_redirects=True) as client:
                resp = client.get(url, headers={"Range": f"bytes=0-{BYTES_PER_DAY - 1}"})
                if resp.status_code not in (200, 206):
                    raise RuntimeError(f"下载 CASCADE {day} 失败：HTTP {resp.status_code}")
                raw = resp.content
                # Trim trailing partial line cleanly
                last_nl = raw.rfind(b"\n")
                if last_nl > 0:
                    raw = raw[: last_nl + 1]
                local.write_bytes(raw)
        paths.append(local)
        checksums[local.name] = hashlib.sha256(local.read_bytes()).hexdigest()
    return paths, checksums


HORIZONS = (1, 3, 7, 14, 30)


def _timestamps(field):
    values = json.loads(field) if field else []
    if not isinstance(values, list):
        raise ValueError("Expected a CASCADE timestamp array")
    return [int(value) for value in values]


def _rank_changes(groups, day):
    # Compare the same eligible slots at each cutoff. Count ties separately.
    ties = changed = 0
    for arms in groups:
        current = {slot: Fraction(b["as_of"][day], b["clicks"]) for slot, b in arms}
        final = {slot: Fraction(b["paid"] - b["refunds"], b["clicks"]) for slot, b in arms}
        best = max(current.values())
        leaders = [slot for slot, rate in current.items() if rate == best]
        if len(leaders) > 1:
            ties += 1
        elif final[leaders[0]] < max(final.values()):
            changed += 1
    return {"tied": ties, "unique_leader_lost": changed}


def parse_and_aggregate_cascade(paths: list[Path]) -> tuple[list[dict], dict]:
    """Parse real CASCADE TSV rows (click_ts, pay_ts, refund_ts, 22 hashed categorical features)
    and aggregate into grouped multi-variant cohorts with real refund rates & pay delays."""
    total_events = 0
    total_paid = 0
    total_refunds = 0
    windows = {day: {"retained": 0, "later_refunded": 0, "later_retained": 0} for day in HORIZONS}
    multi_pay = fewer_refunds = reordered_pay = reordered_refund = 0
    all_pay_delays_min: list[float] = []
    all_refund_delays_hr: list[float] = []

    # Feature columns (after col 0..2 timestamps):
    # f0 (col 3, ~8 values): scene/channel
    # f4 (col 7, ~8192 values): item/category-level group
    # f6 (col 9, ~16 values): traffic/slot sub-channel
    # f7 (col 10, ~32 values): audience/user segment
    # f8 (col 11, ~256 values): fine category
    buckets: dict[tuple[str, str, str], dict] = defaultdict(lambda: {
        "clicks": 0,
        "paid": 0,
        "refunds": 0,
        "pay_delays_min": [],
        "as_of": defaultdict(int),
        "f7_counts": defaultdict(int),
        "f11_counts": defaultdict(int),
        "f15_counts": defaultdict(int),
    })

    for path in paths:
        day_str = path.stem.split("_")[1]
        with path.open(encoding="utf-8", newline="") as fh:
            for line, parts in enumerate(csv.reader(fh, delimiter="\t"), 1):
                if len(parts) < 20:
                    raise ValueError(f"{path.name}:{line} incomplete CASCADE row")
                click_ts = int(parts[0])
                payments, refunds = _timestamps(parts[1]), _timestamps(parts[2])
                pay_ts = min(payments, default=None)
                refund_ts = min(refunds, default=None)
                is_paid = pay_ts is not None
                is_refund = refund_ts is not None
                if (click_ts <= 0 or (is_paid and pay_ts < click_ts)
                        or (is_refund and (not is_paid or refund_ts < pay_ts))):
                    raise ValueError(f"{path.name}:{line} invalid click, payment or refund chronology")
                multi_pay += len(payments) > 1
                fewer_refunds += 0 < len(refunds) < len(payments)
                reordered_pay += is_paid and payments[0] != pay_ts
                reordered_refund += is_refund and refunds[0] != refund_ts

                total_events += 1
                if is_paid:
                    total_paid += 1
                    delay_min = (pay_ts - click_ts) / 60.0
                    all_pay_delays_min.append(delay_min)
                if is_refund:
                    total_refunds += 1
                    all_refund_delays_hr.append((refund_ts - pay_ts) / 3600.0)

                f6 = parts[9].strip() or "0"
                f7 = parts[10].strip() or "0"
                f8 = parts[11].strip() or "0"
                f11 = parts[14].strip() or "0"
                f15 = parts[18].strip() or "0"

                # Primary cohort key: (day, f8_category) with arm = f6_slot (gives real multi-arm groups with rich refund variation)
                key = (day_str, f8, f6)
                b = buckets[key]
                b["clicks"] += 1
                if is_paid:
                    b["paid"] += 1
                    b["pay_delays_min"].append(delay_min)
                    for day, counts in windows.items():
                        cutoff = click_ts + day * 86400
                        if pay_ts <= cutoff and (not is_refund or refund_ts > cutoff):
                            counts["retained"] += 1
                            counts["later_refunded"] += is_refund
                            b["as_of"][day] += 1
                        elif pay_ts > cutoff and not is_refund:
                            counts["later_retained"] += 1
                if is_refund:
                    b["refunds"] += 1
                b["f7_counts"][f7] += 1
                b["f11_counts"][f11] += 1
                b["f15_counts"][f15] += 1

    # Filter to cohorts with sufficient clicks (>= 30) and keep multi-arm (day, f8) groups (>= 2 arms)
    by_group: dict[tuple[str, str], list[tuple[str, dict]]] = defaultdict(list)
    for (day_str, f8, f6), b in buckets.items():
        if b["clicks"] >= 30:
            by_group[(day_str, f8)].append((f6, b))

    rows: list[dict] = []
    for (day_str, f8), arms in sorted(by_group.items()):
        if len(arms) < 2:
            continue
        dt = date(int(day_str[:4]), int(day_str[4:6]), int(day_str[6:8]))
        exp_id = f"cascade-{day_str}-cat-{f8[-6:]}"
        sku_id = f"cat-{f8[-6:]}"
        for f6, b in sorted(arms, key=lambda x: x[0]):
            top_f7 = max(b["f7_counts"], key=b["f7_counts"].get)
            top_f11 = max(b["f11_counts"], key=b["f11_counts"].get)
            top_f15 = max(b["f15_counts"], key=b["f15_counts"].get)
            med_delay = float(np.median(b["pay_delays_min"])) if b["pay_delays_min"] else 0.0
            # Encode deterministic hashed numeric proxy from slot/category features (strictly pre-outcome!)
            slot_hash = int(hashlib.sha256(f6.encode()).hexdigest()[:6], 16) % 1000
            rows.append({
                "campaign_id": exp_id,
                "experiment_id": exp_id,
                "variant_id": f"slot_{f6[-5:]}",
                "sku_id": sku_id,
                "brand": f"f11_{top_f11[-5:]}",
                "category": f"f8_{f8[-6:]}",
                "product_title": f"CASCADE Cat {f8[-6:]} Slot {f6[-5:]}",
                "product_description": f"Alibaba CASCADE cohort {exp_id}",
                "marketing_copy": f"Slot {f6[-5:]}",
                "list_price": None,
                "final_price": float(slot_hash),
                "promotion_rules": "",
                "service_benefits": "",
                "competitor_context": "",
                "channel": f"slot_{f6[-5:]}",
                "traffic_source": f"f15_{top_f15[-5:]}",
                "material_version": "v1",
                "available_at": (dt - timedelta(days=1)).isoformat(),
                "measurement_start": dt.isoformat(),
                "measurement_end": dt.isoformat(),
                "attribution_window": "cascade_full_window",
                "measurement_unit": "click",
                "assignment_unit": None,
                "audience_id": f"f7_{top_f7[-5:]}",
                "segment_id": "",
                "exposure_count": b["clicks"],
                "click_count": b["clicks"],
                "unique_visitors": b["clicks"],
                "paid_users": b["paid"],
                "refund_or_cancel_users": b["refunds"],
                "net_paid_users": b["paid"] - b["refunds"],
                "median_pay_delay_minutes": round(med_delay, 2),
                "data_source": "alimamaTech/CASCADE",
                "assigned_users": None,
                "treatment_assignment": None,
            })

    eligible = [arms for arms in by_group.values() if len(arms) >= 2]
    stats = {
        "label": "click with at least one payment and no recorded refund; not order-level net sales",
        "multiple_payments": multi_pay,
        "fewer_refunds_than_payments_on_refunded_clicks": fewer_refunds,
        "first_listed_payment_not_earliest": reordered_pay,
        "first_listed_refund_not_earliest": reordered_refund,
        "by_days_after_click": {d: {**counts, **_rank_changes(eligible, d)} for d, counts in windows.items()},
        "raw_events_parsed": total_events,
        "raw_paid_events": total_paid,
        "raw_refund_events": total_refunds,
        "raw_gross_cvr": round(total_paid / max(1, total_events), 5),
        "raw_refund_rate_given_pay": round(total_refunds / max(1, total_paid), 5),
        "raw_net_cvr": round((total_paid - total_refunds) / max(1, total_events), 5),
        "median_pay_delay_minutes": round(float(np.median(all_pay_delays_min)), 2) if all_pay_delays_min else None,
        "median_refund_delay_hours": round(float(np.median(all_refund_delays_hr)), 2) if all_refund_delays_hr else None,
        "aggregated_rows": len(rows),
        "aggregated_multi_arm_groups": len({r["experiment_id"] for r in rows}),
        "aggregated_total_clicks": sum(r["unique_visitors"] for r in rows),
        "aggregated_total_paid": sum(r["paid_users"] for r in rows),
        "aggregated_total_refunds": sum(r["refund_or_cancel_users"] for r in rows),
        "aggregated_total_net_paid": sum(r["net_paid_users"] for r in rows),
    }
    return rows, stats


def run_benchmark() -> dict:
    paths, checksums = fetch_cascade_slices()
    rows, stats = parse_and_aggregate_cascade(paths)
    if len({r["experiment_id"] for r in rows}) < 8:
        raise RuntimeError(f"聚合后独立实验组不足：{stats}")

    source_sha = hashlib.sha256(json.dumps(checksums, sort_keys=True).encode()).hexdigest()

    # 1. Naive Gross-CVR model (trained on paid_users, ignoring refunds) evaluated against TRUE net_paid_users!
    gross_meta, _, _, gross_preds = train_business(
        rows,
        source_sha,
        mode="experiment",
        test_fraction=0.25,
        catboost_iterations=80,
        calibration="both",
        prediction_interval_alpha=0.10,
        strategy="oof_adaptive",
        target="paid_rate",
    )
    # 2. v1.0 NetCVR models including Two-Tower Cascaded NetCVR (`cascaded_netcvr` & `cascaded_netcvr_platt`)
    net_meta, _, net_labels, net_preds = train_business(
        rows,
        source_sha,
        mode="experiment",
        test_fraction=0.25,
        catboost_iterations=80,
        calibration="both",
        prediction_interval_alpha=0.10,
        strategy="oof_adaptive",
        target="net_paid_rate",
    )

    test_group_set = set(net_meta["split"]["test_groups"])
    test_rows = [r for r in rows if r["experiment_id"] in test_group_set]
    # Replace paid_users with net_paid_users copy for net-ranking check
    test_rows_net = [{**r, "paid_users": r["net_paid_users"]} for r in test_rows]

    def _eval_against_true_net(pred_bytes: bytes) -> dict:
        ev = evaluate_aggregate(pred_bytes, net_labels)
        rk = observed_ranking(pred_bytes, test_rows_net)
        pi = ev.get("prediction_interval_evaluation") or {}
        return {
            "net_log_loss_per_click": round(float(ev["metrics"]["log_loss_per_visitor"]), 6),
            "net_brier_per_click": round(float(ev["metrics"]["brier_score_per_visitor"]), 6),
            "net_ece_10_bins": round(float(ev["metrics"]["ece_10_bins"]), 6),
            "predicted_mean_rate": round(float(ev["metrics"]["predicted_paid_rate"]), 5),
            "observed_true_net_cvr": round(float(ev["metrics"]["observed_paid_rate"]), 5),
            "coverage_90": round(float(pi.get("row_coverage", 0.0)), 4),
            "interval_width_90": round(float(pi.get("mean_width", 0.0)), 4),
            "net_top_choice_accuracy": rk["top_choice_agreement"],
            "net_decision_regret_pp": round(float(rk["macro_observed_decision_regret_percentage_points"]), 4)
            if rk["macro_observed_decision_regret_percentage_points"] is not None else None,
        }

    evaluations = {
        "naive_gross_logistic_platt_on_net": _eval_against_true_net(gross_preds["logistic_platt"]),
        "naive_gross_catboost_platt_on_net": _eval_against_true_net(gross_preds["catboost_platt"]),
        "v10_net_historical": _eval_against_true_net(net_preds["historical"]),
        "v10_net_pairwise_delta_glm_platt": _eval_against_true_net(net_preds["pairwise_delta_glm_platt"]),
        "v10_net_logistic_platt": _eval_against_true_net(net_preds["logistic_platt"]),
        "v10_net_catboost_platt": _eval_against_true_net(net_preds["catboost_platt"]),
        "v10_cascaded_netcvr_raw": _eval_against_true_net(net_preds["cascaded_netcvr"]),
        "v10_cascaded_netcvr_platt": _eval_against_true_net(net_preds["cascaded_netcvr_platt"]),
    }

    # v0.6.1 fair comparisons: every net-target model vs the net historical-mean baseline and
    # cascaded vs single-tower logistic, with paired campaign bootstrap 95% intervals on the
    # Log Loss gain (positive = candidate better). Gross-target models are a target-mismatch
    # reference only and must not be used as the headline baseline.
    def _paired(candidate: bytes, baseline: bytes) -> dict:
        base_rows = {r["id"]: r for r in csv.DictReader(io.StringIO(baseline.decode("utf-8")))}
        out_lines = ["id,probability,baseline_probability"]
        for r in csv.DictReader(io.StringIO(candidate.decode("utf-8"))):
            out_lines.append(f"{r['id']},{r['probability']},{base_rows[r['id']]['probability']}")
        ev = evaluate_aggregate(("\n".join(out_lines) + "\n").encode("utf-8"), net_labels)
        lo, hi = ev.get("paired_campaign_bootstrap_95pct_interval") or [None, None]
        return {
            "log_loss_gain_vs_baseline": round(float(ev["log_loss_gain_vs_baseline"]), 7),
            "paired_campaign_bootstrap_95pct": [round(float(lo), 7), round(float(hi), 7)] if lo is not None else None,
            "interval_crosses_zero": bool(lo is not None and lo <= 0.0 <= hi),
        }

    fair_comparisons = {
        f"{name}_vs_net_historical": _paired(net_preds[key], net_preds["historical"])
        for name, key in (
            ("net_logistic_platt", "logistic_platt"),
            ("net_catboost_platt", "catboost_platt"),
            ("net_pairwise_delta_glm_platt", "pairwise_delta_glm_platt"),
            ("cascaded_netcvr_raw", "cascaded_netcvr"),
            ("cascaded_netcvr_platt", "cascaded_netcvr_platt"),
        )
    }
    fair_comparisons["cascaded_netcvr_platt_vs_single_tower_net_logistic_platt"] = _paired(
        net_preds["cascaded_netcvr_platt"], net_preds["logistic_platt"]
    )

    report = {
        "benchmark": "alibaba_cascade_real_netcvr_empirical",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_status": "empirical_public_benchmark",
        "dataset": "alimamaTech/CASCADE (WWW 2026, Apache-2.0)",
        "source_slices_sha256": checksums,
        "dataset_stats": stats,
        "split": net_meta["split"],
        "sample_size_guardrail": net_meta["sample_size_guardrail"],
        "models_evaluated_on_true_netcvr": evaluations,
        "fair_comparisons_log_loss_gain": fair_comparisons,
        "scientific_note": (
            "基于阿里妈妈真实淘宝 CASCADE 流水切片（点击→支付→退单真实时间戳）。v0.6.1 更正：毛转化模型去预测净转化属于目标错配，"
            "只能证明“不能用 Gross CVR 冒充 NetCVR”，不能作为模型收益的基线；公平对照为净转化历史均值与单塔净转化 Logistic，"
            "见 fair_comparisons_log_loss_gain。数值特征 final_price 为 slot 哈希代理，无语义；仅 10 个留出组，结论为探索性。"
        ),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit-only", type=Path, metavar="SLICE_DIR", help="Check frozen slices offline without overwriting the model report")
    args = parser.parse_args()
    if args.audit_only:
        checksums = json.loads(OUT_JSON.read_text(encoding="utf8"))["source_slices_sha256"]
        paths = [args.audit_only / name for name in checksums]
        for path in paths:
            if hashlib.sha256(path.read_bytes()).hexdigest() != checksums[path.name]:
                raise ValueError(f"CASCADE checksum mismatch: {path.name}")
        _, rep = parse_and_aggregate_cascade(paths)
    else:
        rep = run_benchmark()
    print(json.dumps(rep, ensure_ascii=False, indent=2))
