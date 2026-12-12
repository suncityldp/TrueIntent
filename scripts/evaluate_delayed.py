"""Temporal evaluation of retained clicks, subsequent refunds and leader reversals."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
from trueintent.delayed_feedback import (
    MATURITY,
    Click,
    DelayedForecast,
    eligible,
    snapshot,
)

from scripts.run_v1_cascade_netcvr_benchmark import BYTES_PER_DAY, _timestamps

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "reports/delayed-feedback-protocol.json"
CST = timezone(timedelta(hours=8))
METHODS = ("current", "pooled", "hierarchical")


def midnight(day):
    return int(datetime.strptime(day, "%Y%m%d").replace(tzinfo=CST).timestamp())


def read_day(directory, day, cfg, download, *, block=0):
    suffix = f"{8 * block}-{8 * (block + 1)}mb" if block else "8mb"
    path = directory / f"cascade_{day}_{suffix}.tsv"
    expected = cfg["files"][path.name]
    if not path.exists() and download:
        url = f"https://huggingface.co/datasets/alimamaTech/CASCADE/resolve/{cfg['revision']}/data/data_{day}.txt"
        first, last = max(0, block * BYTES_PER_DAY - 1), (block + 1) * BYTES_PER_DAY - 1
        if block:
            url += f"?download=true&block={block}"
        with httpx.stream(
            "GET", url, headers={"Range": f"bytes={first}-{last}"}, follow_redirects=True, timeout=60
        ) as response:
            response.raise_for_status()
            if response.status_code != 206 or not response.headers["content-range"].startswith(
                f"bytes {first}-{last}/"
            ):
                raise ValueError("Expected the frozen byte range")
            raw = response.read()
        if block:
            raw = raw[raw.index(b"\n") + 1 :]
        data = raw[: raw.rindex(b"\n") + 1]
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Unexpected download checksum for {day}")
        directory.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Input checksum mismatch for {day}")
    start = midnight(day)
    for row in csv.reader(raw.decode("utf8").splitlines(), delimiter="\t"):
        yield Click(
            start,
            row[11],
            row[9],
            int(row[0]),
            min(_timestamps(row[1]), default=None),
            min(_timestamps(row[2]), default=None),
        )


def forecast(model, start, group, cells):
    observed = {name: snapshot(rows, start + model.hours * 3600) for name, rows in cells.items()}
    full = model.predict(group, observed, start=start)
    pooled = model.predict(group, observed, start=start, pooled=True)
    current = {
        "arms": {
            k: {"net_rate": v.open_paid / v.clicks, "later_refund_risk": 0.0 if v.open_paid else None}
            for k, v in observed.items()
        },
        "reversal_risk": 0.0 if full["current_leader"] is not None else None,
    }
    return observed, {"current": current, "pooled": pooled, "hierarchical": full}


def score_group(start, hours, cells, observed, forecasts):
    final = {k: sum(c.retained() for c in rows) / len(rows) for k, rows in cells.items()}
    best = max(final.values())
    leader = forecasts["hierarchical"]["current_leader"]
    sums = Counter(groups=1, clicks=sum(s.clicks for s in observed.values()), arms=len(cells))
    if leader is not None:
        lost = int(final[leader] < best)
        sums.update(decided=1, lost=lost)
        for method, f in forecasts.items():
            sums[method + "_reversal"] = (f["reversal_risk"] - lost) ** 2
            sums[method + "_risk"] = f["reversal_risk"]
    for k, v in observed.items():
        later = sum(c.state(start + hours * 3600) == 1 and not c.retained() for c in cells[k])
        sums.update(open_paid=v.open_paid, refunded=later)
        for method, f in forecasts.items():
            pred = f["arms"][k]
            error = pred["net_rate"] - final[k]
            sums[method + "_abs"] += v.clicks * abs(error)
            sums[method + "_bias"] += v.clicks * error
            if v.open_paid:
                p = pred["later_refund_risk"]
                sums[method + "_refund"] += later * (1 - p) ** 2 + (v.open_paid - later) * p**2
                sums[method + "_expected_refunds"] += v.open_paid * p
    for method, f in forecasts.items():
        scores = {k: p["net_rate"] for k, p in f["arms"].items()}
        choice = [k for k, s in scores.items() if s == max(scores.values())]
        sums[method + "_regret"] = sum(best - final[k] for k in choice) / len(choice)
    return sums


def summarize(t, methods=METHODS):
    result = {k: t[k] for k in ("groups", "arms", "clicks", "open_paid", "refunded", "decided", "lost")}
    for name in methods:
        result[name] = {
            "weighted_mae_pp": 100 * t[name + "_abs"] / t["clicks"],
            "bias_pp": 100 * t[name + "_bias"] / t["clicks"],
            "regret_pp": 100 * t[name + "_regret"] / t["groups"],
            "refund_brier": t[name + "_refund"] / t["open_paid"] if t["open_paid"] else None,
            "mean_refund_risk": t[name + "_expected_refunds"] / t["open_paid"] if t["open_paid"] else None,
            "reversal_brier": t[name + "_reversal"] / t["decided"] if t["decided"] else None,
            "mean_reversal_risk": t[name + "_risk"] / t["decided"] if t["decided"] else None,
        }
    return result


def paired_days(daily, *, target="hierarchical", baselines=METHODS[:2], refund=False):
    days = list(daily.values())
    ix = np.random.default_rng(42).integers(0, len(days), size=(10000, len(days)))
    results = {}
    metrics = [("abs", "clicks"), ("regret", "groups")]
    if refund:
        metrics.append(("refund", "open_paid"))
    for metric, denom in metrics:
        scale = 1 if metric == "refund" else 100
        weight = np.array([d[denom] for d in days])
        for baseline in baselines:
            gain = np.array([d[baseline + "_" + metric] - d[target + "_" + metric] for d in days]) * scale
            draws = gain[ix].sum(axis=1) / weight[ix].sum(axis=1)
            key = {"abs": "mae", "regret": "regret", "refund": "brier"}[metric]
            suffix = "" if metric == "refund" else "_pp"
            results[f"{key}_gain_vs_{baseline}{suffix}"] = [
                float(gain.sum() / weight.sum()),
                *np.percentile(draws, [2.5, 97.5]).tolist(),
            ]
    return results


def evaluate(directory, download=False, emit=None):
    cfg = json.loads(PROTOCOL.read_text(encoding="utf8"))
    train = [c for day in cfg["train_days"] for c in read_day(directory, day, cfg, download)]
    cutoff = min(map(midnight, cfg["test_days"]))
    models = {h: DelayedForecast(train, hours=h, as_of=cutoff) for h in (24, 72)}
    report = {
        "train_clicks": len(train),
        "training_labels_mature_at": datetime.fromtimestamp(
            max(c.clicked for c in train) + MATURITY, CST
        ).isoformat(),
        "test_clicks": 0,
        "target_days": 14,
        "hours": {},
    }
    daily = {h: {} for h in models}
    for day in cfg["test_days"]:
        start = midnight(day)
        clicks = list(read_day(directory, day, cfg, download))
        report["test_clicks"] += len(clicks)
        groups = eligible(clicks)
        for hours, model in models.items():
            totals = Counter()
            for group, cells in groups.items():
                observed, forecasts = forecast(model, start, group, cells)
                if emit:
                    emit.write(
                        json.dumps({"day": day, "group": group, **forecasts["hierarchical"]}, allow_nan=False)
                        + "\n"
                    )
                totals.update(score_group(start, hours, cells, observed, forecasts))
            daily[hours][day] = totals
    for hours, stats in daily.items():
        total = Counter()
        for data in stats.values():
            total.update(data)
        report["hours"][hours] = {
            "summary": summarize(total),
            "paired_days": paired_days(stats),
            "daily": {day: summarize(t) for day, t in stats.items()},
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/cascade")
    parser.add_argument("--download", action="store_true", help="Fetch only missing frozen ranges")
    parser.add_argument("--predictions", type=Path, help="New JSONL file of forecasts without labels")
    args = parser.parse_args()
    if args.predictions:
        with args.predictions.open("x", encoding="utf8") as out:
            report = evaluate(args.data_dir, args.download, out)
    else:
        report = evaluate(args.data_dir, args.download)
    print(json.dumps(report, indent=2, allow_nan=False))
