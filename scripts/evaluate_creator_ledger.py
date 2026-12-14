"""Chronological headline replay on public same-image pairs, independent of user data."""

import hashlib
import json
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from trueintent.creative import prepare_pairs
from trueintent.creator import Trial
from trueintent.creator_ledger import measure, summaries
from trueintent.preflight import normalize, phrase_model

from scripts.evaluate_preflight import HASHES


def split(path):
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if sha != HASHES["upworthy"]:
        raise ValueError("Unexpected Upworthy source")
    raw = pd.read_csv(path, low_memory=False)
    pairs, _ = prepare_pairs(raw)
    starts = (
        pd.to_datetime(raw.created_at, errors="coerce")
        .groupby(raw.clickability_test_id)
        .min()
    )
    pairs["start"] = pairs.test_id.map(starts)
    used = set()
    rows = []
    for row in pairs.sort_values(["start", "test_id"]).itertuples():
        keys = {
            ("article", row.article_group),
            ("title", normalize(row.headline_a)),
            ("title", normalize(row.headline_b)),
        }
        if len(keys) != 3 or used & keys:
            continue
        used.update(keys)
        rows.append(row)
    mid = rows[len(rows) // 2].start
    last = rows[3 * len(rows) // 4].start
    gap = timedelta(days=7)
    train = [r for r in rows if r.start + gap <= mid]
    calibration = [r for r in rows if mid <= r.start and r.start + gap <= last]
    test = [r for r in rows if last <= r.start]
    report = {
        "sha256": sha,
        "same_image": len(pairs),
        "unique": len(rows),
        "training": len(train),
        "calibration_start": str(mid),
        "test_start": str(last),
        "calibration": len(calibration),
        "test": len(test),
    }
    return train, calibration, test, report


def replay(path):
    train, calibration, test, report = split(path)
    labels = []
    for r in train:
        delta = r.clicks_a * r.impressions_b - r.clicks_b * r.impressions_a
        labels.append((r.headline_a, r.headline_b, int(delta > 0) - int(delta < 0)))
    predict, _ = phrase_model(labels)
    predictions = {}
    for method in ("phrases", "shorter"):
        probability = 0.5
        result = {}
        for name, block in [("calibration", calibration), ("test", test)]:
            inputs = [(r.headline_a, r.headline_b, None) for r in block]
            values = (
                predict(inputs)
                if method == "phrases"
                else [len(b) - len(a) for a, b, _ in inputs]
            )
            items = []
            for r, v in zip(block, values, strict=True):
                pick = None if abs(v) < 1e-12 else "A" if v > 0 else "B"
                trial = Trial(
                    metric="clicks",
                    a={"impressions": r.impressions_a, "clicks": r.clicks_a},
                    b={"impressions": r.impressions_b, "clicks": r.clicks_b},
                )
                items.append(
                    {
                        "platform": "Upworthy",
                        "account": "archive",
                        "format": "article",
                        "audience": "all",
                        "factor": "title",
                        "metric": "clicks",
                        "method": method,
                        "pick": pick,
                        "prior": {"probability": probability},
                        "outcome": measure(trial, pick),
                    }
                )
            g = next(iter(summaries(items).values()))
            result[name] = {
                k: g[k] for k in ("hits", "misses", "invalid", "uncertain", "abstain")
            }
            result[name].update(
                locked_probability=round(probability, 6),
                brier=round(g["brier"], 6),
                mean_selected_minus_other_pp=round(100 * g["advantage"], 6),
            )
            probability = g["probability"]
        report[method] = result
        predictions[method] = items
    gains = []
    for x, y in zip(predictions["phrases"], predictions["shorter"], strict=True):
        if not x["pick"] or not y["pick"] or x["outcome"]["status"] == "invalid":
            continue
        rates = x["outcome"]["primary"]
        gains.append(100 * (rates[x["pick"].lower()] - rates[y["pick"].lower()]))
    gains = np.array(gains)
    rng = np.random.default_rng(42)
    means = [rng.choice(gains, size=len(gains)).mean() for _ in range(5000)]
    report["paired_test"] = {
        "n": len(gains),
        "phrases_minus_shorter_pp": round(float(gains.mean()), 6),
        "bootstrap_95_pp": np.quantile(means, [0.025, 0.975]).round(6).tolist(),
    }
    return report


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2, allow_nan=False))
