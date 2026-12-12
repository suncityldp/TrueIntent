"""Post-hoc title decisions on frozen blind votes. No network or model calls."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import hypergeom

from scripts.prepare_upworthy_v061_retest import ROOT, _sha256_json, prepare_pool
from trueintent.creative import fit_text_baseline


def decode(batches, mapping, ids, protocol):
    votes = {}
    for batch in batches:
        if batch["kind"] != "pairwise" or batch["protocol_version"] != protocol:
            continue
        for item in batch["results"]:
            meta = mapping[item["item_id"]]
            key = meta["test_id"], meta["order"]
            if key in votes or meta["batch_id"] != batch["batch_id"]:
                raise ValueError("Duplicate or misassigned blind vote")
            votes[key] = {"Option 1": 1, "Option 2": -1, "neither": 0}[item["preferred_label"]]
    if set(votes) != {(i, order) for i in ids for order in ("ab", "ba")}:
        raise ValueError("Both orders are required exactly once")
    return np.array([votes[i, "ab"] - votes[i, "ba"] for i in ids])


def trial_gain(na, ca, nb, cb, baseline, k):
    """Expected extra clicks per 1,000 future impressions over baseline after k pilot views per arm."""
    if not 0 < k < min(na, nb):
        raise ValueError("Pilot must leave observations in both arms")
    hits = np.arange(k + 1)
    pa = hypergeom.pmf(hits, na, ca, k)
    pb = hypergeom.pmf(hits, nb, cb, k)
    # Average over all pilot outcomes. Tied pilots keep the pre-trial choice.
    a_win = hits[:, None] > hits if baseline == -1 else hits[:, None] >= hits
    holdout_gap = (ca - hits[:, None]) / (na - k) - (cb - hits) / (nb - k)
    return 1000 * np.sum(pa[:, None] * pb * (a_win.astype(int) - (baseline == 1)) * holdout_gap)


def replay(data, k):
    proto = json.loads((ROOT / "reports/upworthy-v061-confirmatory-retest-protocol.json").read_text("utf8"))
    mapping = json.loads((data / "confirmatory-agent-retest-inputs.json").read_text("utf8"))["private_mapping"]
    if _sha256_json(mapping) != proto["blind_mapping_sha256"]:
        raise ValueError("Blind mapping checksum mismatch")
    calls = (data / "confirmatory-agent-retest-calls.jsonl").read_bytes()
    batches = [json.loads(line) for line in calls.splitlines() if line.strip()]
    ids = [row["test_id"] for row in proto["selected_pairs"]]
    votes = decode(batches, mapping["pairwise"], ids, proto["protocol_version"])
    source = [data / f"{name}.csv" for name in ("exploratory", "confirmatory")]
    for path in source:
        if hashlib.sha256(path.read_bytes()).hexdigest() != proto[path.stem + "_csv_sha256"]:
            raise ValueError(f"CSV checksum mismatch: {path}")
    pool, _ = prepare_pool(*source)
    test = pool.set_index("test_id").loc[ids]
    strata = test.stratum.to_numpy()
    if (
        test.article_group.nunique() != len(ids)
        or pool.stratum.value_counts().to_dict() != proto["population_stratum_counts"]
        or test.stratum.value_counts().to_dict() != proto["sample_stratum_targets"]
    ):
        raise ValueError("Frozen sample mismatch")
    headlines = set(pd.concat([test.headline_a, test.headline_b]).str.casefold())
    train = pool[
        ~pool.article_group.isin(test.article_group)
        & ~pool.headline_a.str.casefold().isin(headlines)
        & ~pool.headline_b.str.casefold().isin(headlines)
    ]
    base = fit_text_baseline(train)(test[["headline_a", "headline_b"]]).astype(int) * 2 - 1
    ai = np.sign(votes)
    # Freeze decisions before looking at clicks. No z score or stratum is visible to routing.
    routes = {"disagree": ai == -base, "undecided": ai == 0, "agree": ai == base}
    gap = (test.rate_a - test.rate_b).to_numpy()
    gains = np.array(
        [
            trial_gain(r.impressions_a, r.clicks_a, r.impressions_b, r.clicks_b, b, k)
            for r, b in zip(test.itertuples(), base, strict=True)
        ]
    )
    rng = np.random.default_rng(20261212)
    weights = np.array(
        [proto["population_stratum_counts"][s] / proto["sample_stratum_targets"][s] for s in strata]
    )
    samples = []
    for name in sorted(set(strata)):
        idx = np.flatnonzero(strata == name)
        samples.append(rng.choice(idx, (10000, len(idx))))
    ix = np.vstack([np.arange(len(ids)), np.hstack(samples)])

    def mean(x):
        return np.average(x[ix], axis=1, weights=weights[ix])

    def interval(x):
        return [round(float(v), 5) for v in (x[0], *np.percentile(x[1:], [2.5, 97.5]))]

    results = {
        "calls_sha256": hashlib.sha256(calls).hexdigest(),
        "train": len(train),
        "test": len(ids),
        "pilot_per_arm": k,
        "decisions": {},
        "routing": {},
    }
    for name, choice in {
        "tfidf": base,
        "ai": ai,
        "strict_ai_else_tfidf": np.where(abs(votes) == 2, ai, base),
    }.items():
        results["decisions"][name] = {
            "accuracy_pct": interval(mean(50 * (1 + choice * np.sign(gap)))),
            "clicks_vs_tfidf_per_1000": interval(mean(500 * (choice - base) * gap)),
        }
    for name, mask in routes.items():
        share = mean(mask)
        targeted = mean(mask * gains)
        random = share * mean(gains)
        results["routing"][name] = {
            "pairs": int(mask.sum()),
            "share_pct": interval(share * 100),
            "vs_no_pilot": interval(targeted),
            "vs_random_same_budget": interval(targeted - random),
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/upworthy")
    parser.add_argument("--pilot", type=int, default=500)
    args = parser.parse_args()
    print(json.dumps(replay(args.data_dir, args.pilot), indent=2))
