"""Compare matched and full-history forecasts on disjoint CASCADE byte ranges."""

import argparse
import json
from collections import Counter
from pathlib import Path

from trueintent.delayed_feedback import (
    WINDOWS,
    DelayedForecast,
    eligible,
    guarded_choice,
    matched_history,
)

from scripts.evaluate_delayed import (
    PROTOCOL,
    forecast,
    midnight,
    paired_days,
    read_day,
    score_group,
    summarize,
)


def evaluate_matched(directory, download=False):
    cfg = json.loads(PROTOCOL.read_text(encoding="utf8"))
    cfg["files"].update(json.loads(PROTOCOL.with_name("delayed-matched-hashes.json").read_text()))
    train = [c for day in cfg["train_days"] for c in read_day(directory, day, cfg, download)]
    matched = list(matched_history(train))
    cutoff = min(map(midnight, cfg["test_days"]))
    report = {"all_train": len(train), "matched_train": len(matched)}
    models = {h: [DelayedForecast(rows, hours=h, as_of=cutoff) for rows in (train, matched)] for h in WINDOWS}
    for second, label in [(False, "development"), (True, "new_slice")]:
        report[label] = {}
        days = {
            day: eligible(read_day(directory, day, cfg, download, second=second)) for day in cfg["test_days"]
        }
        for h, (base, model) in models.items():
            daily = {}
            total = Counter()
            for day, groups in days.items():
                start = midnight(day)
                daily[day] = Counter()
                for group, cells in groups.items():
                    obs, f = forecast(base, start, group, cells)
                    del f["pooled"]
                    f["matched"] = model.predict(group, obs, start=start)
                    f["matched_pool"] = model.predict(group, obs, start=start, pooled=True)
                    choice = guarded_choice(f["matched"])
                    t = score_group(start, h, cells, obs, f)
                    if choice is not None:
                        t.update(accepted=1, wrong=t["lost"], selected_regret=t["current_regret"])
                    daily[day].update(t)
                total.update(daily[day])
            n = total["accepted"]
            summary = summarize(total, ("current", "hierarchical", "matched_pool", "matched"))
            summary["observed_refund_rate"] = total["refunded"] / total["open_paid"]
            summary["guard"] = {
                "accepted": n,
                "wrong": total["wrong"],
                "abstained": total["groups"] - n,
                "accepted_regret_pp": 100 * total["selected_regret"] / n if n else None,
            }
            summary["paired_days"] = paired_days(
                daily, target="matched", baselines=("hierarchical", "matched_pool"), refund=True
            )
            report[label][str(h)] = summary
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    print(json.dumps(evaluate_matched(args.directory, args.download), indent=2, allow_nan=False))
