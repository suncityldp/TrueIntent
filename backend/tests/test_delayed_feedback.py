from dataclasses import replace
from io import StringIO
from itertools import product
from pathlib import Path

import pytest
from trueintent.delayed_feedback import (
    DAY,
    MATURITY,
    Click,
    DelayedForecast,
    Snapshot,
    guarded_choice,
    matched_history,
    predict_csv,
    snapshot,
)

from scripts.evaluate_delayed import evaluate, forecast, score_group
from scripts.evaluate_matched import evaluate_matched

START = 20 * DAY


def history():
    return [
        Click(0, "g", "a", 0, None, None),
        Click(0, "g", "a", 0, 7 * DAY, None),
        Click(0, "g", "a", 0, 1, None),
        Click(0, "g", "a", 0, 1, 6 * DAY),
    ]


def test_training_cutoff_and_snapshot_boundaries():
    paid = Click(0, "g", "a", 1, DAY, 3 * DAY)
    assert [paid.state(t) for t in (DAY - 1, DAY, 3 * DAY - 1, 3 * DAY)] == [0, 1, 1, 2]
    assert not replace(paid, refunded=1 + MATURITY).retained()
    assert replace(paid, refunded=2 + MATURITY).retained()
    assert replace(paid, paid=1 + MATURITY, refunded=None).retained()
    assert not replace(paid, paid=2 + MATURITY, refunded=None).retained()
    with pytest.raises(ValueError, match="mature"):
        DelayedForecast(history() + [paid], hours=24, as_of=1 + MATURITY)
    model = DelayedForecast(history() + [paid], hours=24, as_of=2 + MATURITY)
    with pytest.raises(ValueError, match="predates"):
        model.predict("g", {"a": Snapshot(1, 1, 0), "b": Snapshot(1, 0, 0)}, start=1 + MATURITY)


@pytest.mark.parametrize("hours", [24, 72, 168])
def test_future_events_change_outcomes_but_never_change_predictions(hours):
    model = DelayedForecast(history(), hours=hours, as_of=START)
    cutoff = START + hours * 3600
    a = Click(START, "g", "a", START, cutoff, None)
    b = Click(START, "g", "b", START, None, None)
    seen = None
    for later_paid, later_refunded in product([None, cutoff + 1, cutoff + DAY], repeat=2):
        cells = {"a": [replace(a, refunded=later_refunded)], "b": [replace(b, paid=later_paid)]}
        observed, pred = forecast(model, START, "g", cells)
        if seen is None:
            seen = pred
        assert pred == seen
        totals = score_group(START, hours, cells, observed, pred)
        assert totals["lost"] == int(later_paid is not None and later_refunded is not None)
        assert totals["refunded"] == int(later_refunded is not None)
        assert pred["hierarchical"]["current_leader"] == "a"


def test_exact_small_domain_and_tie_rule():
    # Both states have probability 1/2. For one click per arm only (0,1) is a strict reversal.
    model = DelayedForecast(history(), hours=24, as_of=START)
    arms = {"a": Snapshot(1, 1, 0), "b": Snapshot(1, 0, 0)}
    result = model.predict("g", arms, start=START)
    assert result["reversal_risk"] == pytest.approx(0.25, abs=0.025)
    assert result == model.predict("g", dict(reversed(arms.items())), start=START)
    assert result["arms"]["b"]["later_refund_risk"] is None
    for total in range(1, 5):
        for paid in range(total + 1):
            for refunded in range(paid + 1):
                obs = Snapshot(total, paid, refunded)
                r = model.predict(
                    "unknown", {"a": obs, "b": Snapshot(2 * total, 2 * paid, 2 * refunded)}, start=START
                )
                assert r["current_leader"] is None and r["reversal_risk"] is None
                assert r["arms"]["a"]["net_rate"] == pytest.approx(0.5 * (total - refunded) / total)


def test_asymmetric_history_and_known_refunds():
    model = DelayedForecast([history()[0], history()[2]], hours=72, as_of=START)
    s = snapshot(history(), 3 * DAY)
    assert s == Snapshot(4, 2, 0)
    arms = {"a": Snapshot(4, 4, 0), "b": Snapshot(4, 0, 0), "c": Snapshot(4, 4, 4)}
    r = model.predict("g", arms, start=START, pooled=True)
    assert [r["arms"][k]["net_rate"] for k in arms] == [0.75, 0.25, 0.0]
    assert r["arms"]["a"]["later_refund_risk"] == 0.25


@pytest.mark.parametrize("values", [(0, 0, 0), (10, 11, 1), (3, 2, 3), (1, 1, -1)])
def test_impossible_snapshots(values):
    with pytest.raises(ValueError):
        Snapshot(*values)


@pytest.mark.slow
def test_frozen_delayed_cohort():
    directory = Path(__file__).resolve().parents[2] / "data/cascade"
    if not (directory / "cascade_20250525_8mb.tsv").exists():
        pytest.skip("CASCADE holdout slices not available")
    report = evaluate(directory)
    assert (report["train_clicks"], report["test_clicks"]) == (64536, 112552)
    for h, mae, lost in [(24, 1.546582, 43), (72, 1.486490, 37)]:
        s = report["hours"][h]["summary"]
        assert (s["clicks"], s["arms"], s["groups"], s["lost"]) == (30315, 398, 74, lost)
        assert s["hierarchical"]["weighted_mae_pp"] == pytest.approx(mae, abs=1e-6)


def test_csv_prediction_without_future_labels():
    data = "start,group,arm,clicked,paid,refunded\n0,g,a,2,3,\n0,g,b,1,,\n"
    header = "start,as_of,group,arm,clicks,paid_clicks,refunded_clicks\n"
    a = f"{START},{START + DAY},g,a,40,5,1\n"
    b = f"{START},{START + DAY},g,b,40,3,0\n"
    result = predict_csv(StringIO(data), StringIO(header + a + b))
    assert result["groups"]["g"]["current_leader"] == "a"
    with pytest.raises(ValueError, match="duplicate"):
        predict_csv(StringIO(data), StringIO(header + a + a))
    with pytest.raises(ValueError, match="common"):
        predict_csv(StringIO(data), StringIO(header + a + b.replace(str(START + DAY), str(START + 3 * DAY))))


def test_match_counts_per_day_and_group_only():
    a = history()[0]
    b = replace(a, arm="b")
    other_day = replace(b, start=DAY, clicked=DAY)
    rows = [a] * 30 + [b] * 29 + [other_day] * 30 + [replace(b, group="x")] * 30
    assert not list(matched_history(rows))
    assert list(matched_history(rows + [b])) == [a] * 30 + [b] * 30


def test_choice_abstains_on_disagreement_ties_or_excess_risk():
    f = {
        "current_leader": "a",
        "reversal_risk": 0.2,
        "arms": {"a": {"net_rate": 0.6}, "b": {"net_rate": 0.5}},
    }
    assert guarded_choice(f) == "a"
    assert guarded_choice({**f, "current_leader": None, "reversal_risk": None}) is None
    assert guarded_choice({**f, "current_leader": "b"}) is None
    assert guarded_choice({**f, "reversal_risk": 0.20001}) is None
    f["arms"]["b"]["net_rate"] = 0.6
    assert guarded_choice(f) is None


def test_matched_seven_day_cli():
    train = "start,group,arm,clicked,paid,refunded\n" + "0,g,a,0,,\n0,g,b,0,1,\n" * 30
    current = (
        "start,as_of,group,arm,clicks,paid_clicks,refunded_clicks\n"
        f"{START},{START + 7 * DAY},g,a,30,3,1\n"
        f"{START},{START + 7 * DAY},g,b,30,2,0\n"
    )
    result = predict_csv(StringIO(train), StringIO(current), matched=True)["groups"]["g"]
    assert result["hours"] == 168 and result["guarded_choice"] is None
    assert result["pooled_arms"]["b"]["later_refund_risk"] == pytest.approx(0.5 / 31)
    with pytest.raises(ValueError, match="30 clicks"):
        predict_csv(StringIO(train), StringIO(current.replace("a,30", "a,29")), matched=True)


@pytest.mark.slow
def test_new_byte_range():
    directory = Path(__file__).resolve().parents[2] / "data/cascade"
    if not (directory / "cascade_20250525_8-16mb.tsv").exists():
        pytest.skip("Second CASCADE slices not available")
    report = evaluate_matched(directory)
    assert report["matched_train"] == 15956
    for hours, count, wrong in [("24", 1, 0), ("72", 3, 0), ("168", 9, 1)]:
        s = report["new_slice"][hours]
        assert (s["clicks"], s["groups"]) == (29651, 72)
        assert (s["guard"]["accepted"], s["guard"]["wrong"]) == (count, wrong)
        assert s["matched"]["refund_brier"] < s["hierarchical"]["refund_brier"]
    assert report["new_slice"]["72"]["matched"]["refund_brier"] == pytest.approx(0.23764, abs=0.00001)
