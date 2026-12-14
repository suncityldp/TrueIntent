"""Fixed-budget headline resampling and a sparse-tail check, using public data."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from trueintent.creative import prepare_pairs
from trueintent.creator import Tail, compare
from trueintent.preregistration import digest
from trueintent.rees46 import SOURCE_SHA256

from scripts.evaluate_campaign import cohorts


def headlines(path):
    pairs, _ = prepare_pairs(pd.read_csv(path, low_memory=False))
    rng = np.random.default_rng(42)
    chosen = []
    for row in pairs.itertuples():
        a, b = row.impressions_a, row.impressions_b
        if min(a, b) < 2:
            continue
        x, y = a // 2, b // 2
        ca = int(rng.hypergeometric(row.clicks_a, a - row.clicks_a, x))
        cb = int(rng.hypergeometric(row.clicks_b, b - row.clicks_b, y))
        pick = compare(ca, x, cb, y)["pick"]
        delta = (row.clicks_b - cb) / (b - y) - (row.clicks_a - ca) / (a - x)
        chosen.append((pick, cb / y - ca / x, delta))

    def score(rows):
        loss = [
            max(0, d) - d * (1 if diff > 0 else 0 if diff < 0 else 0.5)
            for _, diff, d in rows
        ]
        non_tie = [diff * d > 0 for _, diff, d in rows if diff and d]
        return {
            "n": len(rows),
            "direction_hits": sum(non_tie),
            "non_ties": len(non_tie),
            "loss_pp": 100 * sum(loss) / len(rows),
        }

    return {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "seed": 42,
        "all": score(chosen),
        "decided": score([r for r in chosen if r[0]]),
        "wait": score([r for r in chosen if not r[0]]),
    }


def sparse(path):
    day, early, train, test, amounts = cohorts(path)
    unpaid = early == 0
    train_daily = (
        amounts(day[train & unpaid].index, 14)
        .groupby(day[train & unpaid])
        .agg(["count", "sum"])
    )
    history = Tail()
    for exposure, extra in train_daily.itertuples(index=False, name=None):
        history.add(exposure, round(extra * 100))
    estimates = {}
    for d, group in early[test].groupby(day[test]):
        start = float(group.sum())
        pred = history.predict(int((group == 0).sum()))
        estimates[d.date().isoformat()] = {
            "early": start,
            "pooled": start + pred["pooled"] / 100,
            "typical": start + pred["typical"] / 100,
            "bounds": [start + v / 100 for v in pred["bounds"]],
        }
    frozen = digest(estimates)
    actual = amounts(day[test].index, 14).groupby(day[test]).sum()
    truth = {d.date().isoformat(): v for d, v in actual.items()}
    assert truth.keys() == estimates.keys()
    factor = 1000 / int(test.sum())

    def metrics(key):
        errors = [row[key] - truth[d] for d, row in estimates.items()]
        return {
            "total_abs_per_1000": abs(sum(errors)) * factor,
            "daily_mae_per_1000": sum(map(abs, errors)) * factor,
        }

    return {
        "sha256": SOURCE_SHA256,
        "forecast_sha256": frozen,
        "days": len(estimates),
        "train_days": len(history.ratios),
        "covered": sum(
            row["bounds"][0] - 1e-8 <= truth[d] <= row["bounds"][1] + 1e-8
            for d, row in estimates.items()
        ),
        "errors": {k: metrics(k) for k in ("early", "pooled", "typical")},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    root = parser.parse_args().data
    print(
        json.dumps(
            {
                "upworthy": headlines(root / "upworthy/confirmatory.csv"),
                "rees46": sparse(root / "rees46/electronics-events.csv.gz"),
            },
            indent=2,
            allow_nan=False,
        )
    )
