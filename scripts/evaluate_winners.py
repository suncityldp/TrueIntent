"""Evaluate joint shortlists against equal-budget expected-rate rankings."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from trueintent.decision import DecisionModel
from trueintent.delayed_feedback import WINDOWS, eligible, matched_history, snapshot

from scripts.evaluate_delayed import PROTOCOL, midnight, read_day


def compare(result, final, k):
    scores = result["net_rates"]
    reference = sorted(scores, key=lambda a: (-scores[a], a))
    shortlist = result["shortlist"]
    picks = [p["arm"] for p in shortlist["picks"]]
    best = max(final.values())
    before = best - max(final[a] for a in reference[:k])
    after = best - max(final[a] for a in picks[:k])
    t = Counter(
        groups=1,
        baseline_hits=int(before == 0),
        joint_hits=int(after == 0),
        recovered=int(before > 0 and after == 0),
        displaced=int(before == 0 and after > 0),
        changed=int(set(reference[:k]) != set(picks[:k])),
        cutoff_ties=int(scores[reference[k - 1]] == scores[reference[k]]),
        final_ties=int(sum(v == best for v in final.values()) > 1),
        baseline_gap_pp=100 * before,
        joint_gap_pp=100 * after,
    )
    if k == 2:
        risk = shortlist["outside_top_two_risk"]
        missed = int(before > 0)
        t.update(predicted=risk, brier=(risk - missed) ** 2, size_brier=(1 - 2 / len(scores) - missed) ** 2)
    return t


def summarize(days, k):
    total = Counter()
    for row in days:
        total.update(row)
    n = total["groups"]
    out = {
        name: total[name]
        for name in (
            "groups",
            "baseline_hits",
            "joint_hits",
            "changed",
            "recovered",
            "displaced",
            "cutoff_ties",
            "final_ties",
        )
    }
    for key in ("baseline_gap_pp", "joint_gap_pp"):
        out[key] = total[key] / n
    ix = np.random.default_rng(42).integers(0, len(days), size=(10000, len(days)))
    weights = np.array([row["groups"] for row in days])[ix].sum(axis=1)
    gain = np.array([row["recovered"] - row["displaced"] for row in days]) * 100
    out["hit_gain_pp"] = float(gain.sum() / n)
    out["hit_gain_ci95_pp"] = np.percentile(gain[ix].sum(axis=1) / weights, [2.5, 97.5]).tolist()
    if k == 2:
        out["outside_risk"] = {
            "observed": 1 - total["baseline_hits"] / n,
            "predicted": total["predicted"] / n,
            "brier": total["brier"] / n,
            "size_brier": total["size_brier"] / n,
            "half_brier": 0.25,
        }
    return out


def replay(directory, download=False):
    cfg = json.loads(PROTOCOL.read_text())
    for name in ("decision-hashes.json", "winner-hashes.json"):
        cfg["files"].update(json.loads(PROTOCOL.with_name(name).read_text()))
    train = list(matched_history(c for d in cfg["train_days"] for c in read_day(directory, d, cfg, download)))
    models = {h: DecisionModel(train, hours=h, as_of=min(map(midnight, cfg["test_days"]))) for h in WINDOWS}
    report = {}
    for label, blocks in [("diagnostic", (2, 3)), ("primary", (4,)), ("replication", (5,))]:
        totals = defaultdict(lambda: defaultdict(Counter))
        for day in cfg["test_days"]:
            start = midnight(day)
            for block in blocks:
                for cells in eligible(read_day(directory, day, cfg, download, block=block)).values():
                    final = {a: sum(c.retained() for c in rows) / len(rows) for a, rows in cells.items()}
                    for h in [72] if label == "diagnostic" else WINDOWS:
                        arms = {a: snapshot(rows, start + h * 3600) for a, rows in cells.items()}
                        result = models[h].decide(arms, start=start)
                        for k in range(1, min(4, len(arms))):
                            counts = compare(result, final, k)
                            totals[h, k, "all"][day].update(counts)
                            if k == 2:
                                totals[h, k, "3-5" if len(arms) <= 5 else "6+"][day].update(counts)
        report[label] = {}
        for (h, k, band), days in totals.items():
            key = f"top_{k}" if band == "all" else f"top_{k}_size_{band}"
            report[label].setdefault(str(h), {})[key] = summarize(list(days.values()), k)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    print(json.dumps(replay(args.directory, args.download), indent=2, allow_nan=False))
