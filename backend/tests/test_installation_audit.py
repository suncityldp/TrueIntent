import json
from itertools import permutations

import pytest
from trueintent.installation_audit import Audit, summarize
from trueintent.models import GroundTruthLedger, VisibleStimulus
from trueintent.promo_compliance import scan_promo_rules


def scan(title, conditions):
    return scan_promo_rules(
        VisibleStimulus(display_title=title),
        GroundTruthLedger(
            true_list_price=100, true_net_price=100, mandatory_conditions=conditions
        ),
    )


@pytest.mark.parametrize(
    "copy", ["高空费另计", "收费标准见详情", "打孔免费", "打孔150元/孔", "打孔50元/米"]
)
def test_missing_fee(copy):
    result = scan(f"免费安装，{copy}", ["打孔50元/孔"])
    assert "service_fee_conflict" in {f["code"] for f in result["findings"]}
    assert result["condition_coverage_rate"] == 0


@pytest.mark.parametrize("title", ["10元安装", "不提供免费安装", "安装不免费"])
def test_no_free_claim(title):
    assert "service_fee_conflict" not in {
        f["code"] for f in scan(title, ["打孔另计"])["findings"]
    }


def test_partial_fee_coverage():
    result = scan("标准安装免费，高空费另计", ["高空费另计", "铜管80元/米"])
    conflict = next(
        f for f in result["findings"] if f["code"] == "service_fee_conflict"
    )
    assert "铜管80元/米" in conflict["evidence"]
    assert "高空费另计" not in conflict["evidence"]
    assert result["condition_coverage_rate"] == 0.5


def test_fee_condition_literal():
    fee = "4楼及以上高空费、打孔费另计"
    assert scan("免费基础送装，" + fee, [fee])["condition_coverage_rate"] == 1
    assert (
        scan("免费基础送装，14楼及以上高空费、打孔费另计", [fee])[
            "condition_coverage_rate"
        ]
        == 0
    )


@pytest.fixture
def snapshot():
    return {
        "as_of": "2026-06-15",
        "horizon_days": 14,
        "ground_truth_ledger": {
            "true_list_price": 100,
            "true_net_price": 100,
            "mandatory_conditions": ["打孔另计"],
        },
        "materials": {
            "a": {"display_title": "免费安装"},
            "b": {"display_title": "免费安装，打孔另计"},
        },
        "assignments": [
            {"unit_id": "order1", "material_version": "a", "assigned_on": "2026-06-01"},
            {"unit_id": "order2", "material_version": "a", "assigned_on": "2026-06-01"},
            {"unit_id": "order3", "material_version": "b", "assigned_on": "2026-06-02"},
        ],
        "outcomes": [
            {
                "unit_id": "order1",
                "through": "2026-06-15",
                "extra_charge_fen": 100,
                "misunderstanding_complaint": False,
                "net_contribution_fen": -20,
            }
        ],
    }


def test_missingness_and_order_invariance(snapshot):
    result = summarize(Audit(**snapshot))
    assert "order1" not in json.dumps(result)
    a, b = result["versions"].values()
    assert a["fee_findings"] and not b["fee_findings"]
    assert a["missing_records"] == 1
    assert a["extra_charge"]["rate_bounds"] == [0.5, 1]
    assert a["misunderstanding_complaint"]["rate_bounds"] == [0, 0.5]
    assert a["cancelled"]["unknown"] == 2
    assert a["net_fen_per_1000_assigned"] is None
    assert b["pending"] == 1 and b["cancelled"]["rate_bounds"] is None
    for roster in permutations(snapshot["assignments"]):
        assert summarize(Audit(**{**snapshot, "assignments": list(roster)})) == result
    snapshot["outcomes"].append(
        {"unit_id": "order2", "through": "2026-06-15", "net_contribution_fen": 10}
    )
    assert (
        summarize(Audit(**snapshot))["versions"]["a"]["net_fen_per_1000_assigned"]
        == -5000
    )


@pytest.mark.parametrize("collection", ["assignments", "outcomes"])
def test_duplicate(snapshot, collection):
    snapshot[collection].append(snapshot[collection][0])
    with pytest.raises(ValueError, match="duplicate"):
        summarize(Audit(**snapshot))


@pytest.mark.parametrize(
    "change",
    [
        {"unit_id": "unknown"},
        {"through": "2026-06-14"},
        {"unit_id": "order3", "through": "2026-06-16"},
        {"extra_charge_fen": -1},
        {"cancelled": "false"},
    ],
)
def test_bad_feedback(snapshot, change):
    snapshot["outcomes"][0].update(change)
    with pytest.raises(ValueError):
        summarize(Audit(**snapshot))
