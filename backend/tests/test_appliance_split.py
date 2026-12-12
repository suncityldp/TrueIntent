import json
from pathlib import Path

import pandas as pd
import pytest
from trueintent.installation_audit import Audit, Roster, SplitPlan, summarize

from scripts.replay_appliance_split import cohort, compare, replay


def test_frozen_split():
    plan = SplitPlan(experiment_id="first", seed="123", control="a", treatment="b")
    units = [{"assigned_on": "2026-05-01", "unit_id": str(i)} for i in range(100)]
    roster = Roster(plan=plan, eligible=units)
    assigned = roster.allocate()
    assert assigned == Roster(plan=plan, eligible=units[::-1]).allocate()[::-1]
    assert assigned[:20] == Roster(plan=plan, eligible=units[:20]).allocate()
    with pytest.raises(ValueError, match="duplicate"):
        Roster(plan=plan, eligible=units + [units[0]]).allocate()
    audit = Audit(
        plan=plan,
        as_of="2026-05-15",
        horizon_days=14,
        assignments=assigned,
        outcomes=[],
        materials={v: {"display_title": v} for v in ("a", "b")},
        ground_truth_ledger={"true_list_price": 1, "true_net_price": 1},
    )
    checks = summarize(audit, roster=roster)["allocation_check"]
    assert checks["roster_verified"] and not checks["empty_arm"]
    assert 0 <= checks["split_p_normal_approx"] <= 1
    audit.assignments.pop()
    with pytest.raises(ValueError, match="frozen roster"):
        summarize(audit, roster=roster)
    audit.assignments = [row for row in assigned if row.material_version == "b"]
    assert summarize(audit)["allocation_check"]["empty_arm"]
    audit.assignments[0].material_version = "a"
    with pytest.raises(ValueError, match="differs from split plan"):
        summarize(audit)


def test_purchase_window():
    events = pd.DataFrame(
        [
            ("a", "view", 1),
            ("a", "view", 2),
            ("a", "purchase", 15),
            ("a", "purchase", 16),
            ("b", "purchase", 1),
            ("b", "view", 2),
            ("b", "purchase", 17),
            ("c", "view", 10),
            ("c", "purchase", 11),
            ("d", "view", 1),
            ("d", "purchase", 1),
        ],
        columns=["user_id", "event_type", "day"],
    )
    events["event_time"] = events.day.map(lambda d: f"2021-01-{d:02} 00:00:00 UTC")
    events["category_code"] = "appliances.kitchen"
    result, pending = cohort(events.iloc[::-1])
    assert result.to_dict() == {"a": True, "b": False, "d": False}
    assert pending == 1


def test_interval_direction_and_swap():
    labels = pd.Series([0] * 100 + [1] * 100)
    for outcome in (labels, labels * 0):
        a = compare(outcome, labels == 1)
        b = compare(outcome, labels == 0)
        assert a["interval95"] == pytest.approx([-i for i in b["interval95"][::-1]])
        assert a["direction"] == ("higher" if outcome.sum() else "undecided")


@pytest.mark.slow
def test_public_replay():
    root = Path(__file__).resolve().parents[2]
    if (
        not (root / "data/rees46/electronics-events.csv.gz").exists()
        or not (root / "data/hillstrom/hillstrom.csv").exists()
    ):
        pytest.skip("public event files not downloaded")
    expected = json.loads((root / "reports/appliance-split.json").read_text())
    assert replay(root / "data") == expected
