"""Reconcile a frozen local forecast with later aggregate business outcomes."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from .aggregate_evaluation import evaluate
from .business_data import aggregate_labels_csv, parse as parse_business_data, prediction_row_id
from .business_features import parse_prospective_feature_batch
from .business_predict import parse_inputs
from .campaign_outcomes import DETAIL_FIELDS, normalize_postings, retention_metrics
from .evaluation import _read_csv
from .preregistration import verify_data as verify_preregistration_data


def comparison_groups(outcome_rows: list[dict]) -> dict:
    groups = defaultdict(list)
    for raw in outcome_rows:
        row = normalize_postings(raw)
        key = (row["experiment_id"] or row["campaign_id"], row["sku_id"], row["audience_id"],
               row["channel"], row["traffic_source"], row["measurement_start"],
               row["measurement_end"], row["attribution_window"], row["measurement_unit"],
               row["assignment_unit"], row["data_source"], row.get("segment_id", ""))
        groups[key].append(row)
    return groups


def observed_ranking(predictions: bytes, outcome_rows: list[dict]) -> dict:
    predicted = {row["id"]: float(row["probability"])
                 for row in _read_csv(predictions, {"id", "probability"}, "冻结预测")}
    groups = comparison_groups(outcome_rows)
    comparisons = []
    skipped = {"single_variant": 0, "duplicate_variant": 0, "predicted_tie": 0}
    for key, rows in groups.items():
        if len(rows) < 2:
            skipped["single_variant"] += 1
            continue
        if len({row["variant_id"] for row in rows}) != len(rows):
            skipped["duplicate_variant"] += 1
            continue
        top_probability = max(predicted[prediction_row_id(row)] for row in rows)
        selected = [row for row in rows if predicted[prediction_row_id(row)] == top_probability]
        if len(selected) != 1:
            skipped["predicted_tie"] += 1
            continue
        observed_rates = {row["variant_id"]: row["paid_users"] / row["unique_visitors"] for row in rows}
        top_observed = max(observed_rates.values())
        winners = sorted(variant for variant, rate in observed_rates.items() if rate == top_observed)
        chosen = selected[0]["variant_id"]
        comparisons.append({
            "experiment_id": key[0], "sku_id": key[1], "audience_id": key[2],
            "channel": key[3], "traffic_source": key[4],
            "measurement_start": key[5], "measurement_end": key[6],
            "attribution_window": key[7], "measurement_unit": key[8],
            "assignment_unit": key[9], "data_source": key[10],
            **({"segment_id": key[11]} if key[11] else {}),
            "variants": len(rows), "selected_variant_id": chosen,
            "observed_unique_visitors": sum(row["unique_visitors"] for row in rows),
            "observed_winner_variant_ids": winners,
            "variant_observations": [{"variant_id": row["variant_id"],
                                      "predicted_paid_rate": predicted[prediction_row_id(row)],
                                      "observed_paid_rate": observed_rates[row["variant_id"]],
                                      "paid_users": row["paid_users"], "unique_visitors": row["unique_visitors"]}
                                     for row in rows],
            "top_choice_matches_observed": chosen in winners,
            "observed_decision_regret_percentage_points": 100 * (top_observed - observed_rates[chosen]),
        })
    return {
        "status": "descriptive_comparison" if comparisons else "no_comparable_groups",
        "scope_groups": len(groups), "compared_groups": len(comparisons),
        "skipped_groups": skipped, "comparisons": comparisons,
        "top_choice_agreement": sum(row["top_choice_matches_observed"] for row in comparisons) / len(comparisons) if comparisons else None,
        "macro_observed_decision_regret_percentage_points": sum(row["observed_decision_regret_percentage_points"] for row in comparisons) / len(comparisons) if comparisons else None,
        "traffic_weighted_observed_decision_regret_percentage_points": (
            sum(row["observed_decision_regret_percentage_points"] * row["observed_unique_visitors"] for row in comparisons)
            / sum(row["observed_unique_visitors"] for row in comparisons)) if comparisons else None,
        "interpretation": "只比较同口径用户提供计数的事前概率顺序与观测支付率；未证明随机分组、因果 Lift 或实际决策收益",
    }


def observed_difference_interval_95(treatment_paid: int, treatment_total: int,
                                    control_paid: int, control_total: int) -> list[float]:
    z = 1.959963984540054

    def wilson(paid: int, total: int) -> tuple[float, float]:
        rate = paid / total
        denominator = 1 + z * z / total
        center = (rate + z * z / (2 * total)) / denominator
        radius = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / denominator
        return center - radius, center + radius

    treatment_rate = treatment_paid / treatment_total
    control_rate = control_paid / control_total
    treatment_lower, treatment_upper = wilson(treatment_paid, treatment_total)
    control_lower, control_upper = wilson(control_paid, control_total)
    difference = treatment_rate - control_rate
    return [100 * (difference - math.hypot(treatment_rate - treatment_lower, control_upper - control_rate)),
            100 * (difference + math.hypot(treatment_upper - treatment_rate, control_rate - control_lower))]


def observed_paid_rate_contrasts(predictions: bytes, outcome_rows: list[dict]) -> dict:
    predicted = {row["id"]: float(row["probability"])
                 for row in _read_csv(predictions, {"id", "probability"}, "冻结预测")}
    groups = comparison_groups(outcome_rows)
    comparisons = []
    skipped = {"single_variant": 0, "duplicate_variant": 0, "unlabeled": 0, "invalid_control_or_treatment": 0}
    for key, rows in groups.items():
        if len(rows) < 2:
            skipped["single_variant"] += 1
            continue
        if len({row["variant_id"] for row in rows}) != len(rows):
            skipped["duplicate_variant"] += 1
            continue
        if any(row["treatment_assignment"] is None for row in rows):
            skipped["unlabeled"] += 1
            continue
        controls = [row for row in rows if row["treatment_assignment"] == "control"]
        treatments = [row for row in rows if row["treatment_assignment"] == "treatment"]
        if len(controls) != 1 or not treatments:
            skipped["invalid_control_or_treatment"] += 1
            continue
        control = controls[0]
        control_probability = predicted[prediction_row_id(control)]
        control_rate = control["paid_users"] / control["unique_visitors"]
        for treatment in treatments:
            treatment_probability = predicted[prediction_row_id(treatment)]
            treatment_rate = treatment["paid_users"] / treatment["unique_visitors"]
            predicted_difference = treatment_probability - control_probability
            observed_difference = treatment_rate - control_rate
            comparisons.append({
                "experiment_id": key[0], "sku_id": key[1], "audience_id": key[2],
                "channel": key[3], "traffic_source": key[4],
                "measurement_start": key[5], "measurement_end": key[6],
                "attribution_window": key[7], "measurement_unit": key[8],
                "assignment_unit": key[9], "data_source": key[10],
                **({"segment_id": key[11]} if key[11] else {}),
                "control_variant_id": control["variant_id"],
                "treatment_variant_id": treatment["variant_id"],
                "control_unique_visitors": control["unique_visitors"],
                "treatment_unique_visitors": treatment["unique_visitors"],
                "control_paid_users": control["paid_users"],
                "treatment_paid_users": treatment["paid_users"],
                "predicted_control_paid_rate": control_probability,
                "predicted_treatment_paid_rate": treatment_probability,
                "observed_control_paid_rate": control_rate,
                "observed_treatment_paid_rate": treatment_rate,
                "predicted_absolute_difference_percentage_points": 100 * predicted_difference,
                "observed_absolute_difference_percentage_points": 100 * observed_difference,
                "observed_difference_95pct_interval_percentage_points": observed_difference_interval_95(
                    treatment["paid_users"], treatment["unique_visitors"],
                    control["paid_users"], control["unique_visitors"]),
                "predicted_minus_observed_percentage_points": 100 * (predicted_difference - observed_difference),
                "absolute_error_percentage_points": 100 * abs(predicted_difference - observed_difference),
                "predicted_relative_change": predicted_difference / control_probability if control_probability else None,
                "observed_relative_change": observed_difference / control_rate if control_rate else None,
            })
    return {
        "status": "descriptive_contrasts" if comparisons else "no_labeled_comparable_groups",
        "causal_status": "randomization_unverified",
        "interval_method": "Newcombe-Wilson 95% score interval without continuity correction",
        "interval_assumption_status": "independent_binomial_counts_unverified; pairwise_intervals_unadjusted",
        "scope_groups": len(groups), "compared_pairs": len(comparisons),
        "skipped_groups": skipped, "comparisons": comparisons,
        "macro_absolute_error_percentage_points": sum(row["absolute_error_percentage_points"] for row in comparisons) / len(comparisons) if comparisons else None,
        "treatment_traffic_weighted_absolute_error_percentage_points": (
            sum(row["absolute_error_percentage_points"] * row["treatment_unique_visitors"] for row in comparisons)
            / sum(row["treatment_unique_visitors"] for row in comparisons)) if comparisons else None,
        "interpretation": "只比较明确标记的对照与处理方案的预测和观测支付率差值；随机分组与流量去重未核验，不作为因果 Lift 或增量收益",
    }


def observed_assigned_outcome_contrasts(outcome_rows: list[dict], *, legacy=False) -> dict:
    groups = comparison_groups(outcome_rows)
    comparisons = []
    skipped = {"single_variant": 0, "duplicate_variant": 0, "unlabeled": 0,
               "invalid_control_or_treatment": 0, "missing_or_zero_assignment_pairs": 0}
    for key, rows in groups.items():
        if len(rows) < 2:
            skipped["single_variant"] += 1
            continue
        if len({row["variant_id"] for row in rows}) != len(rows):
            skipped["duplicate_variant"] += 1
            continue
        if any(row["treatment_assignment"] is None for row in rows):
            skipped["unlabeled"] += 1
            continue
        controls = [row for row in rows if row["treatment_assignment"] == "control"]
        treatments = [row for row in rows if row["treatment_assignment"] == "treatment"]
        if len(controls) != 1 or not treatments:
            skipped["invalid_control_or_treatment"] += 1
            continue
        control = controls[0]
        for treatment in treatments:
            control_assigned = control["assigned_users"]
            treatment_assigned = treatment["assigned_users"]
            if not control_assigned or not treatment_assigned:
                skipped["missing_or_zero_assignment_pairs"] += 1
                continue
            control_orders = control.get("paid_order_count")
            treatment_orders = treatment.get("paid_order_count")
            control_gmv = Decimal(control["gmv"]) if control.get("gmv") is not None else None
            treatment_gmv = Decimal(treatment["gmv"]) if treatment.get("gmv") is not None else None
            control_refunds = Decimal(control["refund_amount"]) if control.get("refund_amount") is not None else None
            treatment_refunds = Decimal(treatment["refund_amount"]) if treatment.get("refund_amount") is not None else None
            if legacy:
                control_cost, treatment_cost = _total_cost(control), _total_cost(treatment)
            else:
                control_cost, treatment_cost = _effective_total_cost(control), _effective_total_cost(treatment)
            same_currency = control.get("currency_code") == treatment.get("currency_code")
            comparable_gmv = same_currency and control_gmv is not None and treatment_gmv is not None
            comparable_profit = (comparable_gmv and control_refunds is not None and treatment_refunds is not None
                                 and control_cost is not None and treatment_cost is not None
                                 and _cost_basis(control) == _cost_basis(treatment))
            comparisons.append({
                "experiment_id": key[0], "sku_id": key[1], "audience_id": key[2],
                "channel": key[3], "traffic_source": key[4],
                "measurement_start": key[5], "measurement_end": key[6],
                "attribution_window": key[7], "measurement_unit": key[8],
                "assignment_unit": key[9], "data_source": key[10],
                **({"segment_id": key[11]} if key[11] else {}),
                "control_variant_id": control["variant_id"],
                "treatment_variant_id": treatment["variant_id"],
                "control_assigned_users": control_assigned,
                "treatment_assigned_users": treatment_assigned,
                "control_paid_users": control["paid_users"],
                "treatment_paid_users": treatment["paid_users"],
                "observed_paid_per_assigned_user_difference_percentage_points": 100 * (
                    treatment["paid_users"] / treatment_assigned - control["paid_users"] / control_assigned),
                "observed_paid_per_assigned_user_difference_95pct_interval_percentage_points": observed_difference_interval_95(
                    treatment["paid_users"], treatment_assigned, control["paid_users"], control_assigned),
                "observed_paid_orders_per_assigned_user_difference": (
                    treatment_orders / treatment_assigned - control_orders / control_assigned
                    if control_orders is not None and treatment_orders is not None else None),
                "currency_code": control["currency_code"] if comparable_gmv else None,
                "observed_gmv_per_assigned_user_difference": str(
                    treatment_gmv / treatment_assigned - control_gmv / control_assigned) if comparable_gmv else None,
                "observed_gmv_minus_refunds_per_assigned_user_difference": str(
                    (treatment_gmv - treatment_refunds) / treatment_assigned
                    - (control_gmv - control_refunds) / control_assigned)
                if comparable_gmv and control_refunds is not None and treatment_refunds is not None else None,
                **({"cost_basis": _cost_basis(control)} if comparable_profit and not legacy else {}),
                **({"observed_contribution_profit_per_assigned_user_difference": str(
                    (treatment_gmv - treatment_refunds - treatment_cost) / treatment_assigned
                    - (control_gmv - control_refunds - control_cost) / control_assigned)
                    if comparable_profit else None}
                   if control_cost is not None or treatment_cost is not None else {}),
            })
    return {
        "status": "descriptive_assigned_contrasts" if comparisons else "no_assigned_comparable_groups",
        "causal_status": "randomization_unverified",
        "scope_groups": len(groups), "compared_pairs": len(comparisons),
        "skipped_groups_or_pairs": skipped, "comparisons": comparisons,
        "interval_method": "Newcombe-Wilson 95% score interval without continuity correction",
        "interval_assumption_status": "independent_binomial_assignment_counts_unverified; pairwise_intervals_unadjusted",
        "interpretation": "仅按同口径用户提供的分配人数、支付、订单和金额计数比较对照／处理方案；当前冻结模型预测的是访客条件支付率，不与分配口径差值比较；原始随机分组、去重和成本未核验，差值不作为因果 Lift 或利润",
    }


def _effective_net_paid_users(row: dict) -> int | None:
    if row.get("retained_users") is not None:
        return int(row["retained_users"])
    if row.get("net_paid_users") is not None:
        return int(row["net_paid_users"])
    if row.get("refund_or_cancel_users") is not None:
        return int(row["paid_users"]) - int(row["refund_or_cancel_users"])
    return None


def _total_cost(row: dict) -> Decimal | None:
    return Decimal(row["total_cost"]) if row.get("total_cost") is not None else None


def _cost_basis(row: dict) -> str:
    return "total" if row.get("total_cost") is not None else "promotion_and_logistics"


def _effective_total_cost(row: dict, *, legacy=False) -> Decimal | None:
    if row.get("total_cost") is not None:
        return _total_cost(row)
    sub = row.get("subsidy_and_promo_cost")
    inst = row.get("install_and_reverse_logistics_cost")
    if sub is not None and inst is not None:
        return Decimal(sub) + Decimal(inst)
    if legacy and (sub is not None or inst is not None):
        return Decimal(sub or 0) + Decimal(inst or 0)
    return None


def observed_net_and_profit_ranking(predictions: bytes, outcome_rows: list[dict], *, legacy=False) -> dict:
    """ITT-first 3-layer decision regret: Gross CVR (pp), NetCVR (pp), and Net Profit per 100 Assigned Users."""
    predicted = {row["id"]: float(row["probability"])
                 for row in _read_csv(predictions, {"id", "probability"}, "冻结预测")}
    groups = comparison_groups(outcome_rows)
    comparisons = []
    skipped = {"single_variant": 0, "duplicate_variant": 0, "predicted_tie": 0}
    for key, rows in groups.items():
        if len(rows) < 2:
            skipped["single_variant"] += 1
            continue
        if len({row["variant_id"] for row in rows}) != len(rows):
            skipped["duplicate_variant"] += 1
            continue
        top_probability = max(predicted[prediction_row_id(row)] for row in rows)
        selected = [row for row in rows if predicted[prediction_row_id(row)] == top_probability]
        if len(selected) != 1:
            skipped["predicted_tie"] += 1
            continue
        chosen = selected[0]["variant_id"]
        use_itt = all(row.get("assigned_users") and int(row["assigned_users"]) > 0 for row in rows)
        denom_field = "assigned_users" if use_itt else "unique_visitors"
        denoms = {row["variant_id"]: int(row[denom_field]) for row in rows}
        gross_rates = {row["variant_id"]: row["paid_users"] / denoms[row["variant_id"]] for row in rows}
        top_gross = max(gross_rates.values())
        gross_regret_pp = 100.0 * (top_gross - gross_rates[chosen])

        net_counts = {row["variant_id"]: _effective_net_paid_users(row) for row in rows}
        has_net = all(val is not None for val in net_counts.values())
        net_rates = {vid: net_counts[vid] / denoms[vid] for vid in net_counts} if has_net else None
        net_regret_pp = 100.0 * (max(net_rates.values()) - net_rates[chosen]) if net_rates else None
        net_winners = (
            sorted(vid for vid, rate in net_rates.items() if rate == max(net_rates.values()))
            if net_rates else None
        )

        # Net contribution profit per 100 assigned (or visitor) users when GMV, refunds, costs & currency match
        currencies = {row.get("currency_code") for row in rows}
        same_currency = len(currencies) == 1 and next(iter(currencies)) is not None
        bases = {_cost_basis(row) for row in rows}
        profits = {}
        if same_currency and (legacy or len(bases) == 1):
            for row in rows:
                cost = _effective_total_cost(row, legacy=legacy)
                refunds = row.get("refund_amount")
                if row.get("gmv") is None or cost is None or (refunds is None and not legacy):
                    break
                net = Decimal(row["gmv"]) - Decimal(refunds if refunds is not None else 0) - cost
                vid = row["variant_id"]
                # Historical receipts used binary floats. New rankings compare exact per-person ratios.
                profits[vid] = (float(net) if legacy else Fraction(net)) * 100 / denoms[vid]
        profit_winners = profit_regret_per_100 = None
        if len(profits) == len(rows):
            best = max(profits.values())
            profit_regret_per_100 = float(best - profits[chosen])
            profit_winners = sorted(vid for vid, amount in profits.items() if amount == best)

        comparisons.append({
            "experiment_id": key[0], "sku_id": key[1], "audience_id": key[2],
            "channel": key[3], "traffic_source": key[4],
            "measurement_start": key[5], "measurement_end": key[6],
            "attribution_window": key[7], "measurement_unit": key[8],
            "assignment_unit": key[9], "data_source": key[10],
            **({"segment_id": key[11]} if key[11] else {}),
            "denominator_mode": "itt_assigned_users" if use_itt else "unique_visitors_fallback",
            "denominator_total": sum(denoms.values()),
            "selected_variant_id": chosen,
            "gross_paid_rate_regret_pp": round(gross_regret_pp, 6),
            "net_cvr_regret_pp": round(net_regret_pp, 6) if net_regret_pp is not None else None,
            "net_cvr_winner_variant_ids": net_winners,
            "top_choice_matches_net_cvr": (chosen in net_winners) if net_winners is not None else None,
            "currency_code": next(iter(currencies)) if profit_winners else None,
            **({} if legacy else {"cost_basis": next(iter(bases)) if profit_winners else None}),
            "net_contribution_profit_regret_per_100_users": round(profit_regret_per_100, 4) if profit_regret_per_100 is not None else None,
            "net_profit_winner_variant_ids": profit_winners,
            "top_choice_matches_net_profit": (chosen in profit_winners) if profit_winners is not None else None,
        })

    net_items = [c for c in comparisons if c["net_cvr_regret_pp"] is not None]
    profit_items = [c for c in comparisons if c["net_contribution_profit_regret_per_100_users"] is not None]
    breakdown = defaultdict(list)
    if not legacy:
        for item in profit_items:
            key = (item["currency_code"], item["denominator_mode"], item["cost_basis"])
            breakdown[key].append(item["net_contribution_profit_regret_per_100_users"])
    report = {
        "status": "descriptive_net_profit_comparison" if comparisons else "no_comparable_groups",
        "scope_groups": len(groups),
        "compared_groups": len(comparisons),
        "itt_groups": sum(c["denominator_mode"] == "itt_assigned_users" for c in comparisons),
        "skipped_groups": skipped,
        "comparisons": comparisons,
        "macro_gross_paid_rate_regret_pp": (
            round(sum(c["gross_paid_rate_regret_pp"] for c in comparisons) / len(comparisons), 6) if comparisons else None
        ),
        "macro_net_cvr_regret_pp": (
            round(sum(c["net_cvr_regret_pp"] for c in net_items) / len(net_items), 6) if net_items else None
        ),
        "net_cvr_top_choice_agreement": (
            round(sum(bool(c["top_choice_matches_net_cvr"]) for c in net_items) / len(net_items), 4) if net_items else None
        ),
        "macro_net_contribution_profit_regret_per_100_users": (
            round(sum(c["net_contribution_profit_regret_per_100_users"] for c in profit_items) / len(profit_items), 4)
            if profit_items else None
        ),
        "net_profit_top_choice_agreement": (
            round(sum(bool(c["top_choice_matches_net_profit"]) for c in profit_items) / len(profit_items), 4)
            if profit_items else None
        ),
        "interpretation": "存在 assigned_users 时优先采用随机分配用户分母（ITT）以消除点击选择偏差，同步输出毛支付率遗憾、净支付率（NetCVR）遗憾与每百名分配用户净贡献利润遗憾。",
    }
    if not legacy:
        report["profit_method"] = "complete-cost-v2"
        report["profit_breakdown"] = [
            {"currency_code": currency, "denominator_mode": mode, "cost_basis": basis,
             "groups": len(values), "regret_per_100": round(sum(values) / len(values), 4)}
            for (currency, mode, basis), values in sorted(breakdown.items())
        ]
        if len(breakdown) != 1:
            report["macro_net_contribution_profit_regret_per_100_users"] = None
            report["net_profit_top_choice_agreement"] = None
        if len({c["denominator_mode"] for c in comparisons}) > 1:
            report["macro_gross_paid_rate_regret_pp"] = report["macro_net_cvr_regret_pp"] = None
        report["interpretation"] = (
            "按分配人数或独立访客分别计算。利润比较须同币种、同成本口径，且各方案均有成交额和退款额。"
            "总成本优先，分项仅扣除补贴促销和安装逆向物流两项。空白不作零处理。观测差异不代表因果增量。"
        )
    return report


def observed_funnel_metrics(outcome_rows: list[dict], *, legacy=False) -> dict:
    rows = []
    for raw in outcome_rows:
        row = normalize_postings(raw)
        visitors = row["unique_visitors"]
        exposures = row["exposure_count"]
        assigned = row["assigned_users"]
        gmv = Decimal(row["gmv"]) if row.get("gmv") is not None else None
        refunds = Decimal(row["refund_amount"]) if row.get("refund_amount") is not None else None
        cost = _effective_total_cost(row, legacy=legacy)
        profit = gmv - refunds - cost if gmv is not None and refunds is not None and cost is not None else None
        orders = row.get("paid_order_count")
        net_paid = _effective_net_paid_users(row)
        refund_users = row.get("refund_or_cancel_users")
        detailed = any(row.get(k) is not None for k in DETAIL_FIELDS)
        if refund_users is None and net_paid is not None and not detailed:
            refund_users = row["paid_users"] - net_paid
        rows.append({
            "id": prediction_row_id(row), "campaign_id": row["campaign_id"],
            "experiment_id": row["experiment_id"], "variant_id": row["variant_id"],
            "sku_id": row["sku_id"], "audience_id": row["audience_id"],
            **({"segment_id": row["segment_id"]} if row.get("segment_id") else {}),
            "measurement_start": row["measurement_start"], "measurement_end": row["measurement_end"],
            "attribution_window": row["attribution_window"], "measurement_unit": row["measurement_unit"],
            "assignment_unit": row["assignment_unit"], "data_source": row["data_source"],
            "currency_code": row.get("currency_code"),
            "observed_ctr": row["click_count"] / exposures if exposures else None,
            "observed_add_to_cart_rate": row["add_to_cart_users"] / visitors if row.get("add_to_cart_users") is not None and visitors else None,
            "observed_paid_cvr": row["paid_users"] / visitors if visitors else None,
            "observed_paid_per_assigned_user": row["paid_users"] / assigned if assigned else None,
            **({"observed_net_paid_cvr": net_paid / visitors if visitors else None,
                "observed_net_paid_per_assigned_user": net_paid / assigned if assigned else None,
                "observed_refund_or_cancel_rate": refund_users / row["paid_users"] if refund_users is not None and row["paid_users"] else None}
               if net_paid is not None else {}),
            **(retention_metrics(row, profit) if not legacy and (detailed or refund_users is not None) else {}),
            "observed_gmv": str(gmv) if gmv is not None else None,
            "observed_refund_amount": str(refunds) if refunds is not None else None,
            "observed_gmv_minus_refunds": str(gmv - refunds) if gmv is not None and refunds is not None else None,
            "observed_gmv_per_paid_order": str(gmv / orders) if gmv is not None and orders else None,
            "observed_gmv_per_assigned_user": str(gmv / assigned) if gmv is not None and assigned else None,
            **({"cost_basis": _cost_basis(row)} if cost is not None and not legacy else {}),
            **({"observed_total_cost": str(cost),
                "observed_contribution_profit": str(profit) if profit is not None else None,
                "observed_contribution_profit_per_assigned_user": str(profit / assigned) if profit is not None and assigned else None}
               if cost is not None else {}),
        })
    return {
        "status": "descriptive_user_provided_counts",
        "rows": rows,
        "interpretation": "CTR 按点击次数/曝光次数，加购率与支付 CVR 按独立访客数，分配支付率和每分配用户 GMV 按分配人数；GMV 减退款额仅为已提供金额之差，未扣营销成本；统计窗口、访客去重及随机分组仍待原始记录核验",
    }


def verify_forecast_package(forecast_dir: Path) -> dict:
    forecast_data = (forecast_dir / "forecast.json").read_bytes()
    forecast_hash = hashlib.sha256(forecast_data).hexdigest()
    checksum_record = (forecast_dir / "forecast.sha256").read_text(encoding="ascii").strip()
    if checksum_record != f"{forecast_hash}  forecast.json":
        raise ValueError("预测清单与 SHA-256 凭证不一致")
    forecast = json.loads(forecast_data)
    input_data = (forecast_dir / "input.csv").read_bytes()
    normalized_data = (forecast_dir / "normalized-inputs.csv").read_bytes()
    predictions = (forecast_dir / "predictions.csv").read_bytes()
    for name, data, key in (("原始输入", input_data, "input_sha256"),
                            ("规范化输入", normalized_data, "normalized_input_sha256"),
                            ("冻结预测", predictions, "prediction_sha256")):
        if hashlib.sha256(data).hexdigest() != forecast[key]:
            raise ValueError(f"{name}与预测清单 SHA-256 不一致")
    input_rows = parse_inputs(input_data)
    input_ids = [prediction_row_id(row) for row in input_rows]
    normalized_ids = [prediction_row_id(row) for row in parse_inputs(normalized_data)]
    if input_ids != normalized_ids or input_ids != forecast["input_ids"]:
        raise ValueError("原始输入、规范化输入与预测清单的稳定 ID 不一致")
    preregistration_data = None
    preregistration = forecast.get("preregistration")
    if preregistration is not None:
        preregistration_data = (forecast_dir / "preregistration.json").read_bytes()
        record = verify_preregistration_data(preregistration_data)
        expected = {
            "experiment_id": record["protocol"]["experiment_id"],
            "protocol_intent": record["protocol"]["protocol_intent"],
            "frozen_at": record["frozen_at"],
            "protocol_sha256": record["protocol_sha256"],
            "record_sha256": hashlib.sha256(preregistration_data).hexdigest(),
        }
        if (preregistration != expected
                or {row["experiment_id"] for row in input_rows} != {expected["experiment_id"]}
                or datetime.fromisoformat(expected["frozen_at"]) > datetime.fromisoformat(forecast["prediction_time"])):
            raise ValueError("预注册记录与冻结预测清单或实验 ID 不一致")
    feature_files = {}
    for family, expected in forecast.get("ai_feature_batches", {}).items():
        data = (forecast_dir / f"features-{family}.csv").read_bytes()
        batch = parse_prospective_feature_batch(data, forecast["input_sha256"], input_rows)
        if batch["family"] != family or batch["sha256"] != expected["sha256"] or batch["version"] != expected["version"] or batch["model_id"] != expected["model_id"] or list(batch["columns"]) != expected["columns"]:
            raise ValueError(f"{family} 事前特征文件与预测清单不一致")
        feature_files[family] = data

    return {"forecast": forecast, "forecast_data": forecast_data, "forecast_hash": forecast_hash,
            "checksum_record": checksum_record, "input_data": input_data, "normalized_data": normalized_data,
            "predictions": predictions, "feature_files": feature_files,
            "preregistration_data": preregistration_data}


def reconcile_bytes(forecast_dir: Path, outcome_data: bytes, outcome_filename: str, output: Path) -> dict:
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("结果回流输出目录必须为空，以免覆盖原始评测")
    package = verify_forecast_package(forecast_dir)
    forecast = package["forecast"]
    forecast_data = package["forecast_data"]
    forecast_hash = package["forecast_hash"]
    checksum_record = package["checksum_record"]
    input_data = package["input_data"]
    normalized_data = package["normalized_data"]
    predictions = package["predictions"]
    feature_files = package["feature_files"]
    preregistration_data = package["preregistration_data"]

    parsed = parse_business_data(outcome_data, outcome_filename)
    if parsed["problems"]:
        raise ValueError(f"业务结果存在 {len(parsed['problems'])} 条无效行：{parsed['problems'][0]['error']}")
    label_target = "net_paid_rate" if forecast.get("prediction_target") == "aggregate_net_paid_user_rate" else "paid_rate"
    labels, skipped = aggregate_labels_csv(parsed["rows"], target=label_target)
    if skipped:
        raise ValueError("业务结果存在零访客行，无法与全部冻结预测逐行配对")
    report = evaluate(predictions, labels)
    report["observed_marketing_ranking"] = observed_ranking(predictions, parsed["rows"])
    report["observed_net_and_profit_ranking"] = observed_net_and_profit_ranking(predictions, parsed["rows"])
    report["observed_paid_rate_contrasts"] = observed_paid_rate_contrasts(predictions, parsed["rows"])
    report["observed_assigned_outcome_contrasts"] = observed_assigned_outcome_contrasts(parsed["rows"])
    report["observed_funnel_metrics"] = observed_funnel_metrics(parsed["rows"])
    if forecast.get("preregistration") is not None:
        report["preregistration"] = forecast["preregistration"]
    report.update(
        evaluation_status="exploratory_forecast_reconciliation",
        status_reason="仅校验本地冻结文件与用户提供结果的配对及指标；外部上线时间、随机分组、访客去重和来源仍需独立核验",
        forecast_id=forecast["forecast_id"], forecast_sha256=forecast_hash,
        forecast_timing_status=forecast["evaluation_status"],
        model_capability_status=forecast.get("model_capability_status", "exploratory"),
        prediction_time=forecast["prediction_time"],
        model_sha256=forecast["model_sha256"],
        training_data_version=forecast["training_data_version"],
        outcome_source_filename=outcome_filename,
        outcome_source_sha256=hashlib.sha256(outcome_data).hexdigest(),
        normalized_input_sha256=forecast["normalized_input_sha256"],
    )
    output.mkdir(parents=True, exist_ok=True)
    (output / "forecast.json").write_bytes(forecast_data)
    (output / "forecast.sha256").write_text(checksum_record + "\n", encoding="ascii")
    (output / "input.csv").write_bytes(input_data)
    (output / "normalized-inputs.csv").write_bytes(normalized_data)
    (output / "predictions.csv").write_bytes(predictions)
    if preregistration_data is not None:
        (output / "preregistration.json").write_bytes(preregistration_data)
    for family, data in feature_files.items():
        (output / f"features-{family}.csv").write_bytes(data)
    (output / f"outcomes-original{Path(outcome_filename).suffix.lower()}").write_bytes(outcome_data)
    (output / "aggregate-labels.csv").write_bytes(labels)
    evaluation_data = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    (output / "evaluation.json").write_bytes(evaluation_data)
    (output / "evaluation.sha256").write_text(hashlib.sha256(evaluation_data).hexdigest() + "  evaluation.json\n", encoding="ascii")
    return report


def reconcile(forecast_dir: Path, outcome_file: Path, output: Path) -> dict:
    return reconcile_bytes(forecast_dir, outcome_file.read_bytes(), outcome_file.name, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="核验冻结预测包并与后来的聚合业务结果独立复算")
    parser.add_argument("forecast_dir", type=Path)
    parser.add_argument("outcome_file", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = reconcile(args.forecast_dir, args.outcome_file, args.output)
    print(json.dumps({"forecast_id": result["forecast_id"], "evaluation_id": result["id"],
                      "outcome_source_sha256": result["outcome_source_sha256"]}, ensure_ascii=False))
