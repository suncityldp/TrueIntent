"""Score decisions on two disjoint byte ranges of each CASCADE test day."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from trueintent.decision import DecisionModel, leaders
from trueintent.delayed_feedback import (
    DAY,
    WINDOWS,
    DelayedForecast,
    eligible,
    matched_history,
    snapshot,
)

from scripts.evaluate_delayed import PROTOCOL, midnight, read_day

COSTS = (0.0, 0.10, 0.25, 0.50)


def score(cells, group, start, model, baseline):
    cutoff = start + model.hours * 3600
    now = {k: snapshot(rows, cutoff) for k, rows in cells.items()}
    decision = model.decide(now, start=start, cost_pp=0.10)
    old = baseline.predict(group, now, start=start)
    current = {k: v.open_paid / v.clicks for k, v in now.items()}
    later = {k: snapshot(rows, cutoff + DAY) for k, rows in cells.items()}
    next_choice = model.decide(later, start=start, followup=True)["candidates"]
    final = {k: sum(c.retained() for c in rows) / len(rows) for k, rows in cells.items()}
    best = max(final.values())

    def loss(keys):
        return 100 * sum(best - final[k] for k in keys) / len(keys)

    immediate = loss(decision["candidates"])
    wait = loss(next_choice)
    pairs = decision["pairs"]
    t = Counter(
        groups=1,
        clicks=sum(s.clicks for s in now.values()),
        pairs=len(pairs),
        current=loss(leaders(current)),
        hierarchical=loss(leaders({k: v["net_rate"] for k, v in old["arms"].items()})),
        immediate=immediate,
        wait=wait,
        predicted_loss=decision["expected_regret_pp"],
        value=decision["break_even_cost_pp"],
    )
    for pair in pairs:
        a, b = pair["a"], pair["b"]
        truth = np.sign(final[a] - final[b])
        rank = np.sign(current[a] - current[b])
        for label, p in [
            ("model", (pair["win"], pair["tie"], pair["loss"])),
            ("current", (rank == 1, rank == 0, rank == -1)),
            ("half", (0.5, 0, 0.5)),
        ]:
            t["brier_" + label] += sum(
                (float(q) - int(truth == j)) ** 2 for j, q in zip((1, 0, -1), p, strict=True)
            ) / len(pairs)
    for cost in COSTS:
        defer = decision["break_even_cost_pp"] > cost
        t[f"defer_{cost}"] = int(defer)
        t[f"policy_{cost}"] = wait + cost if defer else immediate
    return t


def summarize(days):
    total = Counter()
    for day in days:
        total.update(day)
    n = total["groups"]
    report = {k: total[k] for k in ("groups", "pairs", "clicks")}
    report["pair_brier"] = {k: total["brier_" + k] / n for k in ("current", "half", "model")}
    report["loss_pp"] = {
        k: total[k] / n for k in ("current", "hierarchical", "immediate", "wait", "predicted_loss")
    }
    report["mean_break_even_pp"] = total["value"] / n
    ix = np.random.default_rng(42).integers(0, len(days), size=(10000, len(days)))
    weights = np.array([day["groups"] for day in days])[ix].sum(axis=1)
    report["scenarios"] = {}
    for cost in COSTS:
        policy = f"policy_{cost}"
        gains = np.array([day["immediate"] - day[policy] for day in days])
        ci = np.percentile(gains[ix].sum(axis=1) / weights, [2.5, 97.5])
        report["scenarios"][str(cost)] = {
            "deferred": total[f"defer_{cost}"],
            "total_loss_pp": total[policy] / n,
            "always_wait_pp": total["wait"] / n + cost,
            "gain_pp": float(gains.sum() / n),
            "gain_ci95_pp": ci.tolist(),
        }
    return report


def replay(directory, download=False):
    cfg = json.loads(PROTOCOL.read_text())
    cfg["files"].update(json.loads(PROTOCOL.with_name("decision-hashes.json").read_text()))
    train = list(
        matched_history(c for day in cfg["train_days"] for c in read_day(directory, day, cfg, download))
    )
    cutoff = min(map(midnight, cfg["test_days"]))
    results = {}
    for block, label in [(2, "primary"), (3, "replication")]:
        groups = {
            day: eligible(read_day(directory, day, cfg, download, block=block)) for day in cfg["test_days"]
        }
        report = {}
        for h in WINDOWS:
            model = DecisionModel(train, hours=h, as_of=cutoff)
            baseline = DelayedForecast(train, hours=h, as_of=cutoff)
            days = []
            for day, buckets in groups.items():
                counts = Counter()
                for group, cells in buckets.items():
                    counts.update(score(cells, group, midnight(day), model, baseline))
                days.append(counts)
            report[str(h)] = summarize(days)
        results[label] = report
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    print(json.dumps(replay(args.directory, args.download), indent=2, allow_nan=False))
