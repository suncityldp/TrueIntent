"""Forecast retained clicks from a closed first-day cohort, before refunds mature."""

import argparse
import csv
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

DAY = 86400
MATURITY = 14 * DAY
DRAWS = 4096
WINDOWS = (24, 72, 168)


@dataclass(frozen=True)
class Click:
    start: int
    group: str
    arm: str
    clicked: int
    paid: int | None
    refunded: int | None

    def __post_init__(self):
        if not self.start <= self.clicked < self.start + DAY:
            raise ValueError("Click outside the first day of its cohort")
        if self.paid is not None and self.paid < self.clicked:
            raise ValueError("Payment before click")
        if self.refunded is not None and (self.paid is None or self.refunded < self.paid):
            raise ValueError("Refund without a preceding payment")

    def state(self, cutoff: int) -> int:
        # Unpaid, paid and retained, refunded. One click can contain several orders.
        if self.paid is None or self.paid > cutoff:
            return 0
        return 2 if self.refunded is not None and self.refunded <= cutoff else 1

    def retained(self) -> bool:
        return self.state(self.clicked + MATURITY) == 1


@dataclass(frozen=True)
class Snapshot:
    clicks: int
    paid: int
    refunded: int

    def __post_init__(self):
        if not (self.clicks > 0 and 0 <= self.refunded <= self.paid <= self.clicks):
            raise ValueError("Require clicks > 0 and 0 <= refunded <= paid <= clicks")

    @property
    def open_paid(self):
        return self.paid - self.refunded


def snapshot(clicks: Iterable[Click], cutoff: int) -> Snapshot:
    counts = [0, 0, 0]
    for click in clicks:
        if click.clicked <= cutoff:
            counts[click.state(cutoff)] += 1
    return Snapshot(sum(counts), counts[1] + counts[2], counts[2])


def eligible(clicks):
    buckets = defaultdict(list)
    for c in clicks:
        buckets[c.group, c.arm].append(c)
    groups = defaultdict(dict)
    for (group, arm), items in buckets.items():
        if len(items) >= 30:
            groups[group][arm] = items
    return {k: v for k, v in groups.items() if len(v) >= 2}


def matched_history(rows):
    by_day = defaultdict(list)
    for row in rows:
        by_day[row.start].append(row)
    for day in by_day.values():
        for cells in eligible(day).values():
            for clicks in cells.values():
                yield from clicks


def guarded_choice(prediction):
    leader = prediction["current_leader"]
    if leader is None or prediction["reversal_risk"] > 0.20:
        return None
    arms = prediction["arms"]
    if any(p["net_rate"] >= arms[leader]["net_rate"] for k, p in arms.items() if k != leader):
        return None
    return leader


class DelayedForecast:
    """Learn transitions from mature cohorts. Prediction accepts only as-of counts."""

    def __init__(self, history: Iterable[Click], *, hours: int, as_of: int):
        if hours not in WINDOWS:
            raise ValueError("Expected a 24h, 72h or 168h snapshot")
        self.hours = hours
        self.as_of = as_of
        counts = defaultdict(lambda: [0, 0])
        for row in history:
            if row.clicked + MATURITY >= as_of:
                raise ValueError("Training labels must mature before the forecast cohort starts")
            state = row.state(row.start + hours * 3600)
            if state == 2:
                continue
            outcome = row.retained()
            for key in ((state,), (state, row.arm), (state, row.arm, row.group)):
                counts[key][int(outcome)] += 1
        if not all((state,) in counts for state in (0, 1)):
            raise ValueError("History must contain both unpaid and retained paid clicks")
        self.counts = dict(counts)

    def _beta(self, state, arm, group, pooled):
        failures, wins = self.counts[state,]
        a, b = wins + 0.5, failures + 0.5
        if not pooled:
            strength = 250 if state == 0 else 20
            for key in ((state, arm), (state, arm, group)):
                losses, hits = self.counts.get(key, (0, 0))
                rate = a / (a + b)
                a, b = hits + strength * rate, losses + strength * (1 - rate)
        return a, b

    def predict(self, group: str, arms: dict[str, Snapshot], *, start: int, pooled=False):
        if start < self.as_of:
            raise ValueError("Forecast cohort predates the training cutoff")
        if len(arms) < 2:
            raise ValueError("At least two arms are needed for reversal risk")
        rng = np.random.default_rng(42)
        current = {k: Fraction(v.open_paid, v.clicks) for k, v in arms.items()}
        maximum = max(current.values())
        leaders = [k for k in sorted(arms) if current[k] == maximum]
        forecasts, draws = {}, {}
        for name in sorted(arms):
            observed = arms[name]
            draws[name] = np.zeros(DRAWS, dtype=np.int64)
            expected = 0.0
            for state, size in enumerate((observed.clicks - observed.paid, observed.open_paid)):
                a, b = self._beta(state, name, group, pooled)
                expected += size * a / (a + b)
                if size:
                    draws[name] += rng.binomial(size, rng.beta(a, b, DRAWS))
                if state == 1:
                    refund_risk = b / (a + b) if size else None
            forecasts[name] = {
                "net_rate": expected / observed.clicks,
                "later_refund_risk": refund_risk,
            }
        leader = leaders[0] if len(leaders) == 1 else None
        risk = None
        if leader is not None:
            lost = np.zeros(DRAWS, dtype=bool)
            for name, obs in arms.items():
                lost |= draws[name] * arms[leader].clicks > draws[leader] * obs.clicks
            risk = float(lost.mean())
        return {"hours": self.hours, "arms": forecasts, "current_leader": leader, "reversal_risk": risk}


def read_inputs(history, current, *, matched=False, windows=WINDOWS):
    """Read mature event history and a single launch snapshot. Timestamps are Unix seconds."""
    reader = csv.DictReader(current)
    groups = defaultdict(dict)
    timestamps = set()
    for row in reader:
        group, arm = row["group"], row["arm"]
        if not group or not arm or arm in groups[group]:
            raise ValueError(f"Empty or duplicate group/arm: {group}/{arm}")
        timestamps.add((int(row["start"]), int(row["as_of"])))
        groups[group][arm] = Snapshot(
            int(row["clicks"]), int(row["paid_clicks"]), int(row["refunded_clicks"])
        )
    if len(timestamps) != 1:
        raise ValueError("Supply one nonempty launch snapshot with a common start and cutoff")
    start, as_of = timestamps.pop()
    if as_of - start not in {h * 3600 for h in windows}:
        raise ValueError(f"Snapshot hours must be one of {windows}")
    training = (
        Click(
            int(r["start"]),
            r["group"],
            r["arm"],
            int(r["clicked"]),
            int(r["paid"]) if r["paid"] else None,
            int(r["refunded"]) if r["refunded"] else None,
        )
        for r in csv.DictReader(history)
    )
    if matched:
        if any(len(arms) < 2 or any(s.clicks < 30 for s in arms.values()) for arms in groups.values()):
            raise ValueError("Matched mode needs at least two arms per group and 30 clicks per arm")
        training = matched_history(training)
    return training, groups, start, as_of


def predict_csv(history, current, *, matched=False):
    training, groups, start, as_of = read_inputs(history, current, matched=matched)
    model = DelayedForecast(training, hours=(as_of - start) // 3600, as_of=start)
    forecasts = {group: model.predict(group, arms, start=start) for group, arms in groups.items()}
    if matched:
        for group, result in forecasts.items():
            result["pooled_arms"] = model.predict(group, groups[group], start=start, pooled=True)["arms"]
            result["guarded_choice"] = guarded_choice(result)
    return {
        "start": start,
        "as_of": as_of,
        "target_days": 14,
        "groups": forecasts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history",
        type=Path,
        required=True,
        help="Mature first-day clicks with first payment and refund times",
    )
    parser.add_argument(
        "--snapshot", type=Path, required=True, help="Only first-day counts observed at 24h, 72h or 168h"
    )
    parser.add_argument(
        "--matched", action="store_true", help="Match training eligibility and abstain on uncertain rankings"
    )
    args = parser.parse_args()
    with (
        args.history.open(encoding="utf-8-sig", newline="") as history,
        args.snapshot.open(encoding="utf-8-sig", newline="") as current,
    ):
        print(
            json.dumps(
                predict_csv(history, current, matched=args.matched),
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
        )
