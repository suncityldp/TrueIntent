"""Offline A/A on appliance events and a positive control using original email assignments."""

import argparse
import hashlib
import json
import math
from datetime import timedelta
from pathlib import Path

import pandas as pd
from trueintent import hillstrom, rees46
from trueintent.installation_audit import SplitPlan


def cohort(data):
    appliances = data[data.category_code.str.startswith("appliances.", na=False)].copy()
    appliances["time"] = pd.to_datetime(appliances.event_time, utc=True)
    first = appliances[appliances.event_type == "view"].groupby("user_id").time.min()
    end = pd.to_datetime(data.event_time.max(), utc=True)
    window = timedelta(days=14)
    mature = first[first + window <= end]
    purchases = appliances[appliances.event_type == "purchase"].join(
        mature.rename("start"), on="user_id"
    )
    buyers = purchases.loc[
        (purchases.time > purchases.start)
        & (purchases.time <= purchases.start + window),
        "user_id",
    ]
    return pd.Series(mature.index.isin(buyers), index=mature.index), len(first) - len(
        mature
    )


def compare(outcome, treatment):
    # Wilson score bounds combined as a Newcombe difference interval.
    def arm(mask):
        n = int(mask.sum())
        successes = int(outcome[mask].sum())
        p = successes / n
        z = 1.96
        center = (successes + z * z / 2) / (n + z * z)
        radius = z * math.sqrt(n * p * (1 - p) + z * z / 4) / (n + z * z)
        return (
            {"n": n, "buyers": successes, "rate": p},
            center - radius,
            center + radius,
        )

    a, lo_a, hi_a = arm(~treatment)
    b, lo_b, hi_b = arm(treatment)
    x, y = a["rate"], b["rate"]
    low = y - x - math.hypot(y - lo_b, hi_a - x)
    high = y - x + math.hypot(hi_b - y, x - lo_a)
    return {
        "control": a,
        "treatment": b,
        "difference": y - x,
        "interval95": [low, high],
        "direction": "higher" if low > 0 else "lower" if high < 0 else "undecided",
    }


def replay(root):
    events = root / "rees46/electronics-events.csv.gz"
    email = root / "hillstrom/hillstrom.csv"
    for path, expected in [
        (events, rees46.SOURCE_SHA256),
        (email, hillstrom.SOURCE_SHA256),
    ]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected input digest for {path.name}")
    outcomes, pending = cohort(
        pd.read_csv(
            events,
            usecols=["event_time", "event_type", "category_code", "user_id"],
            dtype={"user_id": str},
        )
    )
    trials = []
    for seed in range(100):
        plan = SplitPlan(
            experiment_id="appliances-aa-v1", seed=str(seed), control="A", treatment="B"
        )
        mask = outcomes.index.map(plan.version) == "B"
        trials.append(compare(outcomes, mask))
    customers = pd.read_csv(email)
    selected = customers[customers.segment.isin([hillstrom.CONTROL, "Mens E-Mail"])]
    return {
        "source_sha256": {
            "rees46": rees46.SOURCE_SHA256,
            "hillstrom": hillstrom.SOURCE_SHA256,
        },
        "appliance_aa": {
            "eligible_mature": len(outcomes),
            "pending": pending,
            "buyers": int(outcomes.sum()),
            "seed_zero": trials[0],
            "seed_count": len(trials),
            "seeds_with_interval_excluding_zero": [
                i for i, t in enumerate(trials) if t["direction"] != "undecided"
            ],
            "mean_difference": sum(t["difference"] for t in trials) / len(trials),
        },
        "hillstrom_mens_vs_no_email": compare(
            selected.conversion, selected.segment == "Mens E-Mail"
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.data), indent=2, allow_nan=False))
