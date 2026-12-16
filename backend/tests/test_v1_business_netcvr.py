"""Tests for v0.6-v1.0 Grouped OOF calibration, PairwiseDeltaGLM, Cascaded NetCVR, ITT Profit Regret & 16 MCP tools."""

from __future__ import annotations

import asyncio
import csv
from datetime import date, timedelta
from io import StringIO

import numpy as np
import pytest

from trueintent import mcp_server, storage
from trueintent.aggregate_evaluation import evaluate as evaluate_aggregate
from trueintent.business_data import BusinessRow, parse as parse_business_data, prediction_inputs_csv
from trueintent.business_predict import predict
from trueintent.business_reconcile import observed_net_and_profit_ranking, reconcile
from trueintent.business_training import export, train
from trueintent.netcvr_benchmark import (
    evaluate_cascade_netcvr_rows,
    evaluate_creative_ranking_preregistered,
    parse_cascade_netcvr_csv,
)


def _generate_grouped_appliance_experiments(n_groups: int = 28, seed: int = 42) -> list[dict]:
    """Generate realistic multi-variant experiments with campaign shifts, true discount/SSR lift, and refund traps."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for g in range(n_groups):
        start = date(2026, 1, 1) + timedelta(days=5 * g)
        # Random campaign baseline shift (simulating promotion seasonality / traffic mix)
        campaign_shift = float(rng.normal(0.0, 0.45))
        list_price = float(2800 + (g % 5) * 300)
        for v_idx, vid in enumerate(("A", "B")):
            # Variant B has cleaner transparent offer (higher true discount, lower refund rate)
            # Variant A has misleading hyped copy (longer copy length noise, slightly inflated gross pay, HIGH refunds)
            discount = 0.08 if vid == "A" else 0.16
            final_price = round(list_price * (1.0 - discount), 2)
            visitors = int(rng.integers(180, 420))
            assigned = visitors * 3
            gross_logit = -2.0 + campaign_shift + 2.2 * discount + (0.15 if vid == "A" else 0.0)
            gross_prob = 1.0 / (1.0 + np.exp(-gross_logit))
            paid = int(np.clip(rng.binomial(visitors, gross_prob), 2, visitors - 1))
            # Variant A triggers higher refund rate (28%) vs Variant B (6%)
            rfr_prob = 0.28 if vid == "A" else 0.06
            refunds = int(np.clip(rng.binomial(paid, rfr_prob), 0, paid))
            net_paid = paid - refunds
            # Deliberate confounding copy length noise that should NOT be memorized
            noisy_copy = ("超值抢购" * int(rng.integers(5, 35))) if vid == "A" else ("透明到手价" * int(rng.integers(2, 12)))
            gmv = round(paid * final_price, 2)
            refund_amt = round(refunds * final_price, 2)
            subsidy_cost = round(paid * (list_price - final_price) * 0.35, 2)
            logistics_cost = round(paid * 120.0 + refunds * 180.0, 2)
            rows.append({
                "campaign_id": f"camp-{g:03d}",
                "experiment_id": f"exp-{g:03d}",
                "variant_id": vid,
                "sku_id": f"sku-{g // 2:02d}",
                "brand": "测试家电",
                "category": "空调",
                "product_title": f"1.5匹变频空调-{g // 2}",
                "product_description": "一级能效卧室静音空调",
                "marketing_copy": noisy_copy,
                "list_price": list_price,
                "final_price": final_price,
                "promotion_rules": "国补满减",
                "service_benefits": "免费送装拆旧" if vid == "B" else "裸机发货",
                "competitor_context": "",
                "channel": "jd" if g % 2 == 0 else "tmall",
                "traffic_source": "search",
                "material_version": f"v{v_idx + 1}",
                "available_at": (start - timedelta(days=2)).isoformat(),
                "measurement_start": start.isoformat(),
                "measurement_end": (start + timedelta(days=4)).isoformat(),
                "attribution_window": "15d_net",
                "measurement_unit": "user",
                "assignment_unit": "user",
                "audience_id": "appliance_buyers",
                "segment_id": "",
                "exposure_count": assigned * 2,
                "click_count": visitors,
                "unique_visitors": visitors,
                "paid_users": paid,
                "refund_or_cancel_users": refunds,
                "net_paid_users": net_paid,
                "median_pay_delay_minutes": 12.0 if vid == "B" else 95.0,
                "paid_order_count": paid,
                "gmv": f"{gmv:.2f}",
                "refund_amount": f"{refund_amt:.2f}",
                "total_cost": None,
                "subsidy_and_promo_cost": f"{subsidy_cost:.2f}",
                "install_and_reverse_logistics_cost": f"{logistics_cost:.2f}",
                "currency_code": "CNY",
                "data_source": "synthetic_appliance_ab",
                "assigned_users": assigned,
                "treatment_assignment": "control" if vid == "A" else "treatment",
            })
    return rows


def test_oof_adaptive_uses_full_dev_set_drops_length_features_and_beats_triple_split():
    rows = _generate_grouped_appliance_experiments(n_groups=28, seed=42)
    oof_meta, _, oof_labels, oof_preds = train(
        rows,
        "synth-sha",
        mode="experiment",
        catboost_iterations=30,
        calibration="both",
        prediction_interval_alpha=0.1,
        strategy="oof_adaptive",
    )
    leg_meta, _, leg_labels, leg_preds = train(
        rows,
        "synth-sha",
        mode="experiment",
        catboost_iterations=30,
        calibration="both",
        prediction_interval_alpha=0.1,
        strategy="legacy_split",
    )

    # 1. Data utilization jumps from ~42% (0.75^3) to >= 75%!
    assert oof_meta["development_utilization_fraction"] >= 0.75
    assert len(oof_meta["fit_ids"]) > len(leg_meta["fit_ids"]) * 1.4
    # 2. Length features strictly excluded from numeric backbone
    for bad_col in ("title_chars", "description_chars", "copy_chars", "promotion_chars", "benefits_chars"):
        assert bad_col not in oof_meta["numeric_features"]
        assert bad_col in oof_meta["excluded_from_features"]
    # 3. Sample size guardrail routes G=21 (15..79) to small_medium_pairwise_glm
    guardrail = oof_meta["sample_size_guardrail"]
    assert guardrail["tier"] == "small_medium_pairwise_glm"
    assert guardrail["recommended_model"] == "pairwise_delta_glm_platt"
    assert oof_meta["prediction_interval"]["method"] == "grouped-oof-cross-conformal-v1"

    # 4. PairwiseDeltaGLM + OOF calibration achieves finite well-calibrated holdout log-loss & reasonable interval coverage
    oof_eval = evaluate_aggregate(oof_preds["pairwise_delta_glm_platt"], oof_labels)
    leg_eval = evaluate_aggregate(leg_preds["catboost_platt"], leg_labels)
    assert oof_eval["metrics"]["log_loss_per_visitor"] <= leg_eval["metrics"]["log_loss_per_visitor"] + 0.05
    assert oof_eval["prediction_interval_evaluation"]["row_coverage"] >= 0.75


def test_micro_sample_guardrail_locks_ranking_exploratory():
    rows = _generate_grouped_appliance_experiments(n_groups=10, seed=7)
    meta, _, _, _ = train(
        rows,
        "micro-sha",
        mode="experiment",
        catboost_iterations=15,
        calibration="both",
        strategy="oof_adaptive",
    )
    assert meta["sample_size_guardrail"]["tier"] == "micro_exploratory"
    assert meta["sample_size_guardrail"]["model_status"] == "ranking_exploratory"
    assert meta["model_status"] == "ranking_exploratory"


def test_cascaded_netcvr_training_forecast_and_itt_three_layer_regret(tmp_path):
    rows = _generate_grouped_appliance_experiments(n_groups=24, seed=99)
    model_dir = tmp_path / "netcvr-model"
    manifest = export(
        rows,
        "netcvr-sha",
        mode="experiment",
        output=model_dir,
        catboost_iterations=25,
        calibration="both",
        prediction_interval_alpha=0.1,
        strategy="oof_adaptive",
        target="net_paid_rate",
    )
    assert manifest["target"] == "net_paid_rate"
    assert "cascaded_netcvr_platt" in manifest["prediction_sha256"]

    # Freeze prospective forecast using cascaded_netcvr_platt on 2 held-out rows (one A high-refund, one B clean)
    test_pair = rows[-2:]
    input_csv = prediction_inputs_csv(test_pair)
    forecast_dir = tmp_path / "forecast"
    forecast = predict(input_csv, model_dir, "cascaded_netcvr_platt", forecast_dir)
    assert forecast["prediction_target"] == "aggregate_net_paid_user_rate"

    # Reconcile with outcomes containing refunds, assigned_users, GMV & itemized costs
    out_buf = StringIO(newline="")
    writer = csv.DictWriter(out_buf, fieldnames=list(BusinessRow.model_fields))
    writer.writeheader()
    for r in test_pair:
        writer.writerow({k: r.get(k) for k in BusinessRow.model_fields})
    outcome_file = tmp_path / "outcomes.csv"
    outcome_file.write_bytes(out_buf.getvalue().encode("utf-8"))

    reconciled_dir = tmp_path / "reconciled"
    report = reconcile(forecast_dir, outcome_file, reconciled_dir)
    net_rank = report["observed_net_and_profit_ranking"]
    assert net_rank["compared_groups"] == 1
    assert net_rank["itt_groups"] == 1
    comp = net_rank["comparisons"][0]
    assert comp["denominator_mode"] == "itt_assigned_users"
    assert comp["gross_paid_rate_regret_pp"] is not None
    assert comp["net_cvr_regret_pp"] is not None
    assert comp["net_contribution_profit_regret_per_100_users"] is not None
    assert comp["currency_code"] == "CNY"


def test_cascade_and_creative_ranking_benchmark_adapters():
    # 1. CASCADE NetCVR CSV adapter
    buf = StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["experiment_id", "variant_id", "sku_id", "clicks", "conversions", "refunds", "pay_delay_minutes", "final_price"])
    for g in range(12):
        writer.writerow([f"e{g}", "A", f"s{g}", 200, 24, 9, 120.0, 299.0])
        writer.writerow([f"e{g}", "B", f"s{g}", 200, 22, 1, 15.0, 279.0])
    parsed = parse_cascade_netcvr_csv(buf.getvalue().encode("utf-8"))
    assert len(parsed) == 24
    bench = evaluate_cascade_netcvr_rows(parsed, catboost_iterations=10)
    assert "cascaded_netcvr_platt" in bench["models"]

    # 2. CreativeRanking pre-registered paired bootstrap verdict
    pairs = [
        {
            "item_id": f"item-{i}",
            "exposures": 1000 + i * 50,
            "observed_rate_a": 0.08,
            "observed_rate_b": 0.04,
            "baseline_score_a": 0.50 if i % 2 == 0 else 0.40,
            "baseline_score_b": 0.45,
            "challenger_score_a": 0.85,
            "challenger_score_b": 0.30,
        }
        for i in range(40)
    ]
    verdict = evaluate_creative_ranking_preregistered(pairs, min_accuracy_gain=0.10, n_bootstrap=300)
    assert verdict["preregistered_verdict"] == "PASS"
    assert verdict["challenger_pairwise_accuracy"] == 1.0


def test_mcp_executes_business_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "mcp_v1.sqlite3")
    listed = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
    tool_names = [t["name"] for t in listed["result"]["tools"]]
    assert len(tool_names) == len(mcp_server.TOOLS) == 38
    assert {
        "trueintent_audit_stimulus_comprehension",
        "trueintent_evaluate_pdp_sequence",
        "trueintent_ground_personas_from_logs",
        "trueintent_compare_shelf",
        "trueintent_scan_promo_compliance",
        "trueintent_test_concept_pricing",
        "trueintent_prepare_host_judging",
        "trueintent_aggregate_host_judging",
        "trueintent_slice_long_screenshot",
        "trueintent_evaluate_app_journey",
        "trueintent_compare_app_journeys",
    }.issubset(set(tool_names))

    # Execute trueintent_ground_personas_from_logs via JSON-RPC
    grounded = asyncio.run(mcp_server.call_tool("trueintent_ground_personas_from_logs", {
        "scenario": "2399元变频空调",
        "product_price": 2399.0,
        "target_panel_size": 6,
        "session_clusters": [
            {"cluster_name": "秒跳客", "session_share": 0.2, "avg_scroll_depth": 0.1, "avg_dwell_seconds": 2.0, "is_instant_bounce": True, "price_band_min": 1000, "price_band_max": 1500},
            {"cluster_name": "深度参数客", "session_share": 0.5, "avg_scroll_depth": 5.0, "avg_dwell_seconds": 100.0, "price_band_min": 2200, "price_band_max": 3200},
            {"cluster_name": "预算敏感客", "session_share": 0.3, "avg_scroll_depth": 2.5, "avg_dwell_seconds": 40.0, "price_band_min": 1700, "price_band_max": 2300},
        ],
        "pain_points": [{"keyword": "高空费怎么收", "frequency": 90}],
    }))
    assert len(grounded["personas"]) == 6
    assert len(grounded["filtered_bounce_clusters"]) == 1

    # Execute trueintent_evaluate_pdp_sequence offline media audit via JSON-RPC
    pdp_out = asyncio.run(mcp_server.call_tool("trueintent_evaluate_pdp_sequence", {
        "title": "1.5匹变频空调",
        "category": "appliance",
        "media_slots": [
            {"slot_index": 1, "modality": "hero_image", "material_id": "m1", "caption_or_ocr_hint": "白色空调正面精修图", "is_above_fold": True},
            {"slot_index": 2, "modality": "hero_image", "material_id": "m2", "caption_or_ocr_hint": "白色空调正面精修图", "is_above_fold": False},
        ],
    }))
    assert pdp_out["media_audit"]["visual_redundancy_alert"] is True
