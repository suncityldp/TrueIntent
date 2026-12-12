"""Regression checks on observed business outcomes, independent of model fitting."""

import csv
import json
from itertools import permutations, product

import pytest
from scripts.run_v1_cascade_netcvr_benchmark import parse_and_aggregate_cascade
from test_v1_business_netcvr import _generate_grouped_appliance_experiments
from trueintent.business_data import prediction_row_id
from trueintent.business_reconcile import (
    observed_assigned_outcome_contrasts,
    observed_funnel_metrics,
    observed_net_and_profit_ranking,
)


def outcomes():
    rows = _generate_grouped_appliance_experiments(n_groups=2)
    for i, r in enumerate(rows):
        r.update(
            assigned_users=100,
            unique_visitors=80,
            paid_users=10,
            paid_order_count=10,
            refund_or_cancel_users=2,
            net_paid_users=8,
            gmv=("1000", "900", "1000", "1200")[i],
            refund_amount=("250", "0", "0", "0")[i],
            total_cost=None,
            subsidy_and_promo_cost="50",
            install_and_reverse_logistics_cost="50",
            currency_code="CNY" if i < 2 else "USD",
        )
    return rows


def rank(rows, **kwargs):
    lines = ["id,probability"] + [f"{prediction_row_id(r)},{0.7 if r['variant_id'] == 'A' else 0.3}" for r in rows]
    return observed_net_and_profit_ranking("\n".join(lines).encode(), rows, **kwargs)


def test_cost_completeness_and_total_precedence():
    fields = ("refund_amount", "subsidy_and_promo_cost", "install_and_reverse_logistics_cost", "total_cost")
    for masks in product([False, True], repeat=4):
        rows = outcomes()[:2]
        for r in rows:
            r.update({k: "0" if present else None for k, present in zip(fields, masks)})
        refund, sub, logistics, total = masks
        available = refund and (total or (sub and logistics))
        comp = rank(rows)["comparisons"][0]
        assert comp["net_profit_winner_variant_ids"] == (["A"] if available else None)
        funnel = observed_funnel_metrics(rows)["rows"][0]
        contrast = observed_assigned_outcome_contrasts(rows)["comparisons"][0]
        assert (funnel.get("observed_contribution_profit") is not None) == available
        assert (contrast.get("observed_contribution_profit_per_assigned_user_difference") is not None) == available
    rows[0]["total_cost"] = "200"
    rows[0]["subsidy_and_promo_cost"] = "500"
    assert rank(rows)["macro_net_contribution_profit_regret_per_100_users"] == 100


def test_missing_refund_cannot_reverse_a_winner():
    rows = outcomes()[:2]
    for order in permutations(rows):
        assert rank(order)["comparisons"][0]["net_profit_winner_variant_ids"] == ["B"]
    rows[0]["refund_amount"] = None
    comp = rank(rows)["comparisons"][0]
    assert comp["net_profit_winner_variant_ids"] is None
    assert comp["net_cvr_regret_pp"] == 0
    assert rank(rows, legacy=True)["comparisons"][0]["net_profit_winner_variant_ids"] == ["A"]


@pytest.mark.parametrize("mode", ["currency", "denominator", "cost_scope"])
def test_incompatible_amounts_do_not_average(mode):
    rows = outcomes()
    for r in rows[2:]:
        if mode != "currency":
            r["currency_code"] = "CNY"
        if mode == "denominator":
            r.update(assigned_users=None, assignment_unit=None)
        if mode == "cost_scope":
            r["total_cost"] = "100"
    report = rank(rows)
    assert report["macro_net_contribution_profit_regret_per_100_users"] is None
    groups = report["profit_breakdown"]
    assert len(groups) == 2
    assert sorted(r["regret_per_100"] for r in groups) == [150, 250 if mode == "denominator" else 200]


def test_cascade_timestamp_order_and_maturity(tmp_path):
    path = tmp_path / "cascade_20250501_slice.tsv"
    for payments, refunds in product(permutations(["160", "220"]), permutations(["3700", "7400"])):
        with path.open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f, delimiter="\t")
            writer.writerow([100, json.dumps(payments), json.dumps(refunds)] + ["1"] * 22)
            writer.writerow([100, '["172900"]', "[]"] + ["1"] * 22)
        _, stats = parse_and_aggregate_cascade([path])
        assert stats["median_pay_delay_minutes"] == 1440.5
        assert stats["median_refund_delay_hours"] == 0.98
        assert stats["raw_refund_events"] == 1
        assert stats["raw_paid_events"] == 2

        assert stats["by_days_after_click"][1]["later_retained"] == 1
        for window in stats["by_days_after_click"].values():
            assert window["retained"] - window["later_refunded"] + window["later_retained"] == 1


def test_early_leader_is_not_necessarily_final(tmp_path):
    path = tmp_path / "cascade_20250501_slice.tsv"
    with path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        for slot, delay in (("a", 86400), ("b", 2 * 86400)):
            for i in range(30):
                fields = ["x"] * 22
                fields[6] = slot
                writer.writerow(
                    [
                        100,
                        json.dumps([100 + delay]) if i < 3 else "",
                        json.dumps([100 + 3 * 86400]) if i < 3 and slot == "a" else "",
                    ]
                    + fields
                )
    _, stats = parse_and_aggregate_cascade([path])
    windows = stats["by_days_after_click"]
    assert windows[1] == {
        "retained": 3,
        "later_refunded": 3,
        "later_retained": 3,
        "tied": 0,
        "unique_leader_lost": 1,
    }
    assert windows[3] == {
        "retained": 3,
        "later_refunded": 0,
        "later_retained": 0,
        "tied": 0,
        "unique_leader_lost": 0,
    }


@pytest.mark.parametrize("paid,refund", [("[]", '["105"]'), ('["90"]', "[]"), ('["105"]', '["102"]')])
def test_invalid_chronology_cannot_become_zero_delay(tmp_path, paid, refund):
    path = tmp_path / "cascade_20250501_slice.tsv"
    with path.open("w", encoding="utf8", newline="") as f:
        csv.writer(f, delimiter="\t").writerow([100, paid, refund] + ["1"] * 22)
    with pytest.raises(ValueError, match="chronology"):
        parse_and_aggregate_cascade([path])


def test_mixing_cost_scope_within_pair_blocks_only_amount():
    rows = outcomes()[:2]
    rows[0]["total_cost"] = "100"
    report = rank(rows)
    assert report["profit_breakdown"] == []
    assert report["macro_gross_paid_rate_regret_pp"] == 0
    assert (
        observed_assigned_outcome_contrasts(rows)["comparisons"][0][
            "observed_contribution_profit_per_assigned_user_difference"
        ]
        is None
    )
