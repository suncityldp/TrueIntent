"""Score equal-cap review budgets by day, with no labels in allocation."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from trueintent.decision import DecisionModel
from trueintent.delayed_feedback import WINDOWS, eligible, matched_history, snapshot
from trueintent.review_budget import adjust, allocate, calibrate

from scripts.evaluate_delayed import PROTOCOL, midnight, read_day


def score(groups, model, start, odds):
    curves, orders, truth = {}, {}, {}
    t = Counter()
    for key, cells in groups.items():
        if len(cells) < 3:
            continue
        arms = {a: snapshot(v, start + model.hours * 3600) for a, v in cells.items()}
        picks = model.decide(arms, start=start)["shortlist"]["picks"]
        orders[key] = [p["arm"] for p in picks]
        curves[key] = [adjust(p["cumulative_hit"], odds) for p in picks]
        truth[key] = {a: sum(c.retained() for c in v) / len(v) for a, v in cells.items()}
        for i, pick in enumerate(picks[: len(cells) - 1]):
            y = int(max(truth[key][a] for a in orders[key][: i + 1]) == max(truth[key].values()))
            t.update(
                observations=1, raw=(pick["cumulative_hit"] - y) ** 2, calibrated=(curves[key][i] - y) ** 2
            )
    if not curves:
        return t
    plan = allocate(curves, 2 * len(curves), 0.9)
    for key, k in plan.items():
        t.update(groups=1, slots=k, reached=int(curves[key][k - 1] >= 0.9))
        for kind, slots in (("fixed", 2), ("adaptive", k)):
            gap = max(truth[key].values()) - max(truth[key][a] for a in orders[key][:slots])
            t[kind + "_hits"] += int(gap == 0)
            t[kind + "_gap"] += 100 * gap
    return t


def replay(directory, download=False):
    cfg = json.loads(PROTOCOL.read_text())
    cfg["files"].update(json.loads(PROTOCOL.with_name("budget-hashes.json").read_text()))
    train = list(matched_history(c for d in cfg["train_days"] for c in read_day(directory, d, cfg, download)))
    cutoff = min(map(midnight, cfg["test_days"]))
    models = {h: (DecisionModel(train, hours=h, as_of=cutoff), calibrate(train, h, cutoff)) for h in WINDOWS}
    report = {"calibration": {str(h): c for h, (_, c) in models.items()}}
    for label, block in [("primary", 6), ("replication", 7)]:
        groups = {
            midnight(d): eligible(read_day(directory, d, cfg, download, block=block))
            for d in cfg["test_days"]
        }
        report[label] = {}
        for h, (model, cal) in models.items():
            days = [score(g, model, s, cal["odds"]) for s, g in groups.items()]
            t = Counter()
            for day in days:
                t.update(day)
            ix = np.random.default_rng(42).integers(0, len(days), size=(10000, len(days)))
            gain = np.array([d["fixed_gap"] - d["adaptive_gap"] for d in days])
            weight = np.array([d["groups"] for d in days])
            ci = np.percentile(gain[ix].sum(axis=1) / weight[ix].sum(axis=1), [2.5, 97.5])
            report[label][str(h)] = {
                **{
                    k: t[k]
                    for k in ("groups", "slots", "reached", "fixed_hits", "adaptive_hits", "observations")
                },
                "fixed_gap_pp": t["fixed_gap"] / t["groups"],
                "adaptive_gap_pp": t["adaptive_gap"] / t["groups"],
                "gain_ci95_pp": ci.tolist(),
                "raw_brier": t["raw"] / t["observations"],
                "calibrated_brier": t["calibrated"] / t["observations"],
            }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    print(json.dumps(replay(args.directory, args.download), indent=2, allow_nan=False))
