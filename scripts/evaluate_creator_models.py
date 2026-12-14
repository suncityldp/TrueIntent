"""Chronological same-image headline comparison. Use only text available before release."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
from trueintent.creator import Trial
from trueintent.creator_ledger import measure
from trueintent.preflight import normalize

from scripts.evaluate_creator_ledger import split


def replay(path):
    train, cal, test, info = split(path)
    rows = train + cal + test
    raw = [normalize(t) for r in rows for t in (r.headline_a, r.headline_b)]
    n = len(train)
    y = np.sign(
        [r.clicks_a * r.impressions_b - r.clicks_b * r.impressions_a for r in train]
    )
    features = []
    for analyzer, ngram in [("char", (2, 4)), ("word", (1, 2))]:
        vocab = TfidfVectorizer(
            analyzer=analyzer,
            ngram_range=ngram,
            min_df=3,
            max_features=25000,
            sublinear_tf=True,
        )
        vocab.fit(raw[: 2 * n])
        x = vocab.transform(raw)
        features.append(x[::2] - x[1::2])
    char, word = features
    both = hstack([char, word], format="csr")
    models = {"character": char, "character_word": both, "mlp": both}
    results = []
    for r in cal + test:
        trial = Trial(
            metric="clicks",
            a={"impressions": r.impressions_a, "clicks": r.clicks_a},
            b={"impressions": r.impressions_b, "clicks": r.clicks_b},
        )
        results.append(measure(trial, "A"))
    valid = np.array([r["status"] != "invalid" for r in results])
    delta = np.array([-100 * r["primary"]["delta"] for r in results])
    clear = np.array([r["winner"] is not None for r in results])
    validation = valid & (np.arange(len(valid)) < len(cal))
    holdout = valid & ~validation
    info.update(
        valid_calibration=int(validation.sum()),
        valid_test=int(holdout.sum()),
        decisive_test=int((holdout & clear).sum()),
    )
    gains = {}
    for name, x in models.items():
        if name == "mlp":
            reg = MLPRegressor(
                hidden_layer_sizes=(16,),
                activation="tanh",
                alpha=0.1,
                random_state=42,
                batch_size=128,
                early_stopping=True,
                n_iter_no_change=5,
                max_iter=60,
            )
        else:
            reg = Ridge(alpha=5, fit_intercept=False, solver="lsqr")
        reg.fit(x[:n][y != 0], y[y != 0])
        # Remove any global preference for the first position.
        pick = np.sign(reg.predict(x[n:]) - reg.predict(-x[n:]))
        # Gain vs uniform random selection. An abstention has zero expected gain.
        gains[name] = pick * delta / 2
        info[name] = {
            "calibration_pp": round(float(gains[name][validation].mean()), 6),
            "test_pp": round(float(gains[name][holdout].mean()), 6),
            "hits": int((holdout & clear & (pick * delta > 0)).sum()),
            "abstentions": int((holdout & (pick == 0)).sum()),
        }
    baseline = max(
        ("character", "character_word"), key=lambda m: gains[m][validation].mean()
    )
    diff = (gains["mlp"] - gains[baseline])[holdout]
    rng = np.random.default_rng(42)
    means = [rng.choice(diff, size=len(diff)).mean() for _ in range(5000)]
    info["paired"] = {
        "baseline": baseline,
        "mlp_minus_baseline_pp": round(float(diff.mean()), 6),
        "bootstrap_95_pp": np.quantile(means, [0.025, 0.975]).round(6).tolist(),
    }
    return info


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2, allow_nan=False))
