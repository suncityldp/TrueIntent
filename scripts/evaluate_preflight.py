"""Fixed cross-channel and cross-site title-only ranking checks."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from trueintent.creative import prepare_pairs
from trueintent.preflight import fit, normalize, phrase_model, score, vector

HASHES = {
    "bilibili": "7e23c66f565fc689fa83e8591cc5c0dd357ae1efddff5b6ff141516be5e66cd6",
    "youtube": "09b4eb71295752705e472ebefeac9d2afab4177b7a818af795dea62744a48eb2",
    "upworthy": "b2a88288c88f2b67d40413c9bdbebe79a1c0b5d9a9354180549f59f3bfff685f",
}


def videos(path, site):
    if site == "bilibili":
        d = pd.read_csv(path, usecols=["bvid", "title", "pubdate", "owner_mid", "view"])
        d = d.rename(
            columns={
                "bvid": "id",
                "pubdate": "ts",
                "owner_mid": "author",
                "view": "views",
            }
        )
        d = d[d.ts <= 1730388359 - 30 * 86400]
        d["day"] = d.ts // 86400
    else:
        d = pd.read_csv(
            path,
            usecols=[
                "video_id",
                "title",
                "channel_title",
                "trending_date",
                "publish_time",
                "views",
            ],
        )
        d = d.rename(columns={"video_id": "id", "channel_title": "author"})
        d["ts"] = pd.to_datetime(d.publish_time, utc=True)
        trend = pd.to_datetime(d.trending_date, format="%y.%d.%m", utc=True)
        d = d[(trend - d.ts.dt.normalize()).dt.days == 2]
        d = d.drop_duplicates("id", keep=False)
        d["day"] = d.ts.dt.floor("D").map(lambda t: t.toordinal())
    d = d.sort_values(["author", "ts", "id"])
    for author, rows in d.groupby("author"):
        items = list(rows.itertuples(index=False))
        for a, b in zip(items[::2], items[1::2], strict=False):
            if b.day - a.day <= 14:
                yield str(author), a.title, b.title, int(np.sign(a.views - b.views))


def replay(directory):
    sources = {}
    used = set()
    for site, sha in HASHES.items():
        path = directory / (site + ".csv")
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError(site + " file changed")
        if site == "upworthy":
            pairs, _ = prepare_pairs(pd.read_csv(path, low_memory=False))
            stream = (
                (
                    r.article_group,
                    r.headline_a,
                    r.headline_b,
                    int(
                        np.sign(
                            r.clicks_a * r.impressions_b - r.clicks_b * r.impressions_a
                        )
                    ),
                )
                for r in pairs.itertuples()
            )
        else:
            stream = videos(path, site)
        train, test = [], []
        raw_train, raw_test = [], []
        train_ids, test_ids = set(), set()
        for author, a, b, y in stream:
            keys = {normalize(a), normalize(b)}
            if len(keys) < 2 or used & keys:
                continue
            used.update(keys)
            is_test = int(hashlib.sha256(author.encode()).hexdigest(), 16) % 3 == 0
            (test_ids if is_test else train_ids).add(author)
            (test if is_test else train).append((vector(a, b), y))
            (raw_test if is_test else raw_train).append((a, b, y))
        assert train_ids.isdisjoint(test_ids)
        sources[site] = (train, test, len(test_ids), raw_train, raw_test)
    result = {}
    for site, (train, test, authors, raw_train, _) in sources.items():
        predict, _ = phrase_model(raw_train)
        phrases = {}
        for target, source in sources.items():
            values = predict(source[4])
            phrases[target] = score(
                (v, y) for v, (_, y) in zip(values, source[1], strict=True)
            )
        weights = fit(train)
        baseline = np.zeros_like(weights)
        baseline[0] = -1
        result[site] = {
            "input": HASHES[site],
            "training_pairs": len(train),
            "test_groups": authors,
            "phrases": phrases,
            "shorter": score((baseline @ v, y) for v, y in test),
            "evaluation": {
                target: score((weights @ v, y) for v, y in data[1])
                for target, data in sources.items()
            },
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(replay(parser.parse_args().directory), indent=2, allow_nan=False))
