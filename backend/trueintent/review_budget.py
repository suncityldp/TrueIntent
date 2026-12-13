"""Fixed-cost shortlist allocation and historical calibration for decision review."""

import math
from collections import defaultdict

from .decision import DecisionModel, InsufficientHistory
from .delayed_feedback import eligible, snapshot


def adjust(probability, odds):
    return probability * odds / (1 - probability + probability * odds)


def calibrate(history, hours, as_of):
    """Cross-fit on mature days only. No label from a held-out day enters its forecast."""
    days = defaultdict(list)
    for row in history:
        days[row.start].append(row)
    observations = []
    if len(days) >= 2:
        for day, held in sorted(days.items()):
            train = (r for d, rows in days.items() if d != day for r in rows)
            try:
                model = DecisionModel(train, hours=hours, as_of=as_of)
            except InsufficientHistory:
                continue
            for cells in eligible(held).values():
                arms = {k: snapshot(v, day + hours * 3600) for k, v in cells.items()}
                result = model._estimate(arms)
                actual = {k: sum(c.retained() for c in v) / len(v) for k, v in cells.items()}
                best = max(actual.values())
                hit = False
                for pick in result["shortlist"]["picks"][: len(arms) - 1]:
                    hit |= actual[pick["arm"]] == best
                    observations.append((pick["cumulative_hit"], int(hit)))
    odds = 1.0
    if observations:
        # Single log-odds intercept shrunk toward zero. Its score decreases monotonically.
        lo, hi = -10.0, 10.0
        for _ in range(40):
            shift = (lo + hi) / 2
            odds = math.exp(shift)
            if sum(y - adjust(p, odds) for p, y in observations) > 5 * shift:
                lo = shift
            else:
                hi = shift
    return {"odds": odds, "observations": len(observations), "days": len(days)}


def allocate(curves, budget, target):
    """Exact multiple-choice knapsack on one to three equally priced slots per group."""
    available = sum(map(len, curves.values()))
    if not curves or not len(curves) <= budget <= available:
        raise ValueError(f"总名额应为 {len(curves)} 至 {available}")
    states = {0: (0.0, ())}
    names = sorted(curves)
    for name in names:
        next_states = {}
        for used, (value, choices) in states.items():
            for slots, p in enumerate(curves[name], 1):
                cost = used + slots
                if cost <= budget:
                    score = value + min(target, p)
                    if cost not in next_states or score > next_states[cost][0]:
                        next_states[cost] = (score, choices + (slots,))
        states = next_states
    used = max(states, key=lambda cost: (states[cost][0], -cost))
    return dict(zip(names, states[used][1], strict=True))
