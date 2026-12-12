import json
from io import StringIO
from pathlib import Path

import pytest
from trueintent.decision import DecisionModel, decide_csv
from trueintent.delayed_feedback import DAY, MATURITY, Click, Snapshot

from scripts.evaluate_decision import replay

START = 20 * DAY


def history():
    return [
        Click(0, "g", "a", 0, paid, refund)
        for paid, refund in [(None, None), (DAY + 1, None), (1, None), (1, 2 * DAY)]
    ]


def test_probabilities_and_analytic_wait_value():
    model = DecisionModel(history(), hours=24, as_of=START)
    arms = {"a": Snapshot(1, 1, 0), "b": Snapshot(1, 1, 0)}
    r = model.decide(arms, start=START)
    # Each has a 1/2 chance to survive to tomorrow, then 5/6 to maturity.
    assert r["net_rates"]["a"] == pytest.approx(5 / 12)
    assert r["candidates"] == ["a", "b"]
    assert r["action"] == "compare_cost"
    pair = r["pairs"][0]
    assert pair["win"] + pair["tie"] + pair["loss"] == 1
    assert pair["win"] == pytest.approx(5 / 12 * 7 / 12, abs=0.025)
    assert pair["loss"] == pytest.approx(pair["win"], abs=0.035)
    assert r["expected_regret_pp"] == pytest.approx(100 * 5 / 12 * 7 / 12, abs=2)
    assert r["break_even_cost_pp"] == pytest.approx(100 * 5 / 6 / 4, abs=2)
    assert model.decide(dict(reversed(arms.items())), start=START) == r
    assert model.decide(arms, start=START, cost_pp=0)["action"] == "wait_24h"
    assert model.decide(arms, start=START, cost_pp=r["break_even_cost_pp"])["action"] == "choose"


def test_refunds_no_information_and_input_guards():
    model = DecisionModel(history(), hours=24, as_of=START)
    arms = {"a": Snapshot(2, 2, 2), "b": Snapshot(1, 1, 1)}
    r = model.decide(arms, start=START, cost_pp=0)
    assert r["action"] == "choose"
    assert r["break_even_cost_pp"] == r["expected_regret_pp"] == 0
    assert r["pairs"][0]["tie"] == 1
    for cost in [-1, float("nan"), float("inf")]:
        with pytest.raises(ValueError, match="cost"):
            model.decide(arms, start=START, cost_pp=cost)
    with pytest.raises(ValueError, match="mature"):
        DecisionModel(history(), hours=24, as_of=MATURITY)
    with pytest.raises(ValueError, match="cutoff"):
        model.decide(arms, start=START - 1)


@pytest.mark.parametrize("hours", [24, 72, 168])
def test_csv_one_step_only(hours):
    train = "start,group,arm,clicked,paid,refunded\n" + "0,g,a,0,,\n0,g,b,0,1,\n" * 30

    def run(h):
        s = (
            f"start,as_of,group,arm,clicks,paid_clicks,refunded_clicks\n"
            f"{START},{START + h * 3600},g,a,30,30,0\n{START},{START + h * 3600},g,b,30,30,30\n"
        )
        return decide_csv(StringIO(train), StringIO(s), 0)["groups"]["g"]

    assert run(hours)["break_even_cost_pp"] == 0
    assert run(hours + 24)["action"] == "choose"
    assert run(hours + 24)["candidates"] == ["a"]
    assert "pairs" not in run(hours + 24)


@pytest.mark.slow
def test_public_decision_results():
    root = Path(__file__).resolve().parents[2]
    directory = root / "data/cascade"
    if not (directory / "cascade_20250525_24-32mb.tsv").exists():
        pytest.skip("CASCADE decision slices not present")
    result = replay(directory)
    reference = json.loads((root / "reports/decision-results.json").read_text())
    for label, report in result.items():
        for hours, row in report.items():
            expected = reference[label][hours]
            assert row["pairs"] == expected["pairs"]
            assert row["pair_brier"] == pytest.approx(expected["pair_brier"])
            assert row["loss_pp"] == pytest.approx(expected["loss_pp"])
            for cost, scenario in row["scenarios"].items():
                assert scenario["total_loss_pp"] == pytest.approx(
                    expected["scenarios"][cost]["total_loss_pp"]
                )
