"""Temporal proxy check on REES46. Only purchase events and prices are observed."""

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

import pandas as pd
from trueintent.campaign import History, expected_counts, transitions
from trueintent.preregistration import digest
from trueintent.rees46 import SOURCE_SHA256


def cohorts(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("Unexpected REES46 source")
    df = pd.read_csv(path, dtype={"user_id": str})
    df = df.loc[df.category_code.str.startswith("appliances.", na=False)].copy()
    df["ts"] = pd.to_datetime(df.event_time, utc=True)
    first = df[df.event_type == "view"].groupby("user_id").ts.min()
    day = first.dt.normalize()
    purchases = df[df.event_type == "purchase"].join(
        first.rename("start"), on="user_id"
    )
    purchases = purchases[purchases.ts > purchases.start].copy()
    purchases["age"] = (
        purchases.ts.dt.floor("D") - purchases.start.dt.floor("D")
    ).dt.days

    def amounts(users, n):
        observed = purchases[purchases.user_id.isin(users) & (purchases.age < n)]
        events = (
            observed.sort_values("ts", kind="stable")
            .drop_duplicates("user_id")
            .set_index("user_id")
        )
        return events.price.reindex(users).fillna(0)

    early = amounts(day.index, 3)
    train = day < "2020-12-19"
    test = (day >= "2021-01-01") & (day < "2021-02-15")
    return day, early, train, test, amounts


def replay(path):
    day, early, train, test, amounts = cohorts(path)
    train_final = amounts(day[train & (early == 0)].index, 14)
    late = train_final[train_final > 0]
    rates = transitions(
        [
            History(
                experiment_id="train",
                through=date(2020, 12, 31),
                state="unpaid",
                assigned=len(train_final),
                retained=len(late),
                refunded=0,
            )
        ],
        date(2021, 1, 1),
        "test",
    )
    daily = {}
    for d, group in early[test].groupby(day[test]):
        delayed, _ = expected_counts(
            {"open": 0, "unpaid": int((group == 0).sum()), "refunded": 0}, rates
        )
        daily[d.date().isoformat()] = {
            "n": len(group),
            "early": float(group.sum()),
            "predicted": float(group.sum() + float(delayed) * late.mean()),
        }
    frozen = digest(daily)
    truth = amounts(day[test].index, 14).groupby(day[test]).sum()
    assert set(daily) == {d.date().isoformat() for d in truth.index}
    n = int(test.sum())

    def error(key):
        return (
            sum(abs(daily[d.date().isoformat()][key] - v) for d, v in truth.items())
            * 1000
            / n
        )

    return {
        "source_sha256": SOURCE_SHA256,
        "metric": "first appliance purchase price, no cost or refund labels",
        "train_users": int(train.sum()),
        "late_train_buyers": len(late),
        "test_users": n,
        "days": len(daily),
        "forecast_sha256": frozen,
        "late_days": int((truth > early[test].groupby(day[test]).sum() + 1e-8).sum()),
        "observed_per_1000": float(truth.sum() * 1000 / n),
        "early_per_1000": float(early[test].sum() * 1000 / n),
        "forecast_per_1000": sum(d["predicted"] for d in daily.values()) * 1000 / n,
        "day3_mae_per_1000": error("early"),
        "forecast_mae_per_1000": error("predicted"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    print(json.dumps(replay(parser.parse_args().path), indent=2, allow_nan=False))
