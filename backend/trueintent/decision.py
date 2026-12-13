"""One-step decision support for fixed first-day cohorts."""

import argparse
import json
import math
from itertools import combinations
from pathlib import Path

import numpy as np

from .delayed_feedback import DAY, DRAWS, MATURITY, WINDOWS, read_inputs


def leaders(scores):
    best = max(scores.values())
    return sorted(k for k, v in scores.items() if math.isclose(v, best, rel_tol=0, abs_tol=1e-14))


def winner_shortlist(scores, final, final_best):
    """Greedily cover joint draws with at least one winner, including ties."""
    ranked = sorted(scores, key=lambda k: (-scores[k], k))
    wins = {k: final[k] == final_best for k in ranked}
    uncovered = np.ones_like(final_best, dtype=bool)
    remaining = ranked.copy()
    picks = []
    for _ in range(min(len(ranked), 3)):
        # max preserves the mean ranking on equal marginal coverage.
        choice = max(remaining, key=lambda k: np.count_nonzero(uncovered & wins[k]))
        remaining.remove(choice)
        uncovered &= ~wins[choice]
        picks.append({"arm": choice, "cumulative_hit": float(1 - uncovered.mean())})
    outside = ~(wins[ranked[0]] | wins[ranked[1]])
    return {
        "mean_top_two": ranked[:2],
        "outside_top_two_risk": float(outside.mean()),
        "win_or_tie": {k: float(wins[k].mean()) for k in ranked},
        "picks": picks,
    }


class InsufficientHistory(ValueError):
    """A transition cannot be estimated from this fold."""


class DecisionModel:
    def __init__(self, history, *, hours, as_of):
        if hours not in WINDOWS:
            raise ValueError("Unsupported decision window")
        self.hours = hours
        self.as_of = as_of
        counts = np.zeros((2, 3))
        retained = np.zeros(2)
        for row in history:
            if row.clicked + MATURITY >= as_of:
                raise ValueError("Labels must mature before the decision cohort")
            cutoff = row.start + hours * 3600
            state = row.state(cutoff)
            if state == 2:
                continue
            nxt = row.state(cutoff + DAY)
            counts[state, nxt] += 1
            if nxt < 2:
                retained[nxt] += row.retained()
        if not counts.sum(axis=1).all() or not counts[:, :2].sum(axis=0).all():
            raise InsufficientHistory("Need both unpaid and open paid history at both snapshots")
        self.transition = counts / counts.sum(axis=1, keepdims=True)
        self.next_rates = (retained + 0.5) / (counts[:, :2].sum(axis=0) + 1)
        self.rates = self.transition[:, :2] @ self.next_rates

    def decide(self, arms, *, start, cost_pp=None, followup=False):
        if start < self.as_of or len(arms) < 2:
            raise ValueError("Need two or more arms after training cutoff")
        if cost_pp is not None and (not math.isfinite(cost_pp) or cost_pp < 0):
            raise ValueError("Expected finite nonnegative waiting cost")
        return self._estimate(arms, cost_pp=cost_pp, followup=followup)

    def _estimate(self, arms, *, cost_pp=None, followup=False):
        rng = np.random.default_rng(42)
        scores, final, tomorrow = {}, {}, {}
        for name, obs in sorted(arms.items()):
            sizes = (obs.clicks - obs.paid, obs.open_paid)
            rates = self.next_rates if followup else self.rates
            scores[name] = float(sizes @ rates / obs.clicks)
            if followup:
                continue
            counts = sum(rng.multinomial(n, self.transition[i], size=DRAWS) for i, n in enumerate(sizes))
            tomorrow[name] = (counts[:, :2] @ self.next_rates) / obs.clicks
            final[name] = rng.binomial(counts[:, :2], self.next_rates).sum(axis=1) / obs.clicks
        best = leaders(scores)
        if followup:
            return {"action": "choose", "candidates": best, "net_rates": scores}
        pairs = []
        for a, b in combinations(final, 2):
            diff = final[a] - final[b]
            pairs.append(
                {
                    "a": a,
                    "b": b,
                    "win": float((diff > 0).mean()),
                    "tie": float((diff == 0).mean()),
                    "loss": float((diff < 0).mean()),
                }
            )
        # Use paired simulation differences to avoid subtracting noisy independent maxima.
        next_best = np.maximum.reduce(list(tomorrow.values()))
        final_best = np.maximum.reduce(list(final.values()))
        value = float(np.mean([(next_best - tomorrow[k]).mean() for k in best]) * 100)
        regret = float(np.mean([(final_best - final[k]).mean() for k in best]) * 100)
        action = "compare_cost" if cost_pp is None else ("wait_24h" if value > cost_pp else "choose")
        return {
            "action": action,
            "candidates": best,
            "net_rates": scores,
            "pairs": pairs,
            "shortlist": winner_shortlist(scores, final, final_best),
            "expected_regret_pp": regret,
            "break_even_cost_pp": value,
            "wait_cost_pp": cost_pp,
        }


def decide_csv(history, current, cost_pp=None):
    rows, groups, start, cutoff = read_inputs(
        history, current, matched=True, windows=WINDOWS + tuple(h + 24 for h in WINDOWS)
    )
    hours = (cutoff - start) // 3600
    followup = hours not in WINDOWS
    model = DecisionModel(rows, hours=hours - 24 if followup else hours, as_of=start)
    return {
        "start": start,
        "hours": hours,
        "groups": {
            k: model.decide(v, start=start, cost_pp=cost_pp, followup=followup) for k, v in groups.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--wait-cost-pp", type=float)
    args = parser.parse_args()
    with (
        args.history.open(encoding="utf-8-sig") as history,
        args.snapshot.open(encoding="utf-8-sig") as current,
    ):
        print(
            json.dumps(
                decide_csv(history, current, args.wait_cost_pp), ensure_ascii=False, allow_nan=False, indent=2
            )
        )
