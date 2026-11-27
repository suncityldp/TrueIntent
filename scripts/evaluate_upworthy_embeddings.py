"""Compare local text embeddings with the frozen Upworthy TF-IDF baseline."""

import asyncio
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import vstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from marketbench.creative import _metrics, prepare_pairs, split_pairs
from marketbench.models import Provider
from marketbench.provider import ModelClient


SOURCE = Path("data/upworthy/exploratory.csv")
BASELINE = Path("reports/upworthy-exploratory-baseline.json")
MODEL = "text-embedding-nomic-embed-text-v1.5"


async def embed_headlines(headlines: list[str]) -> np.ndarray:
    provider = Provider(base_url="http://127.0.0.1:1235/v1", chat_model="unused", embedding_model=MODEL)
    vectors = []
    async with ModelClient(provider) as client:
        for start in range(0, len(headlines), 64):
            batch = [f"classification: {text}" for text in headlines[start:start + 64]]
            vectors.extend(await client.embed(batch))
    return np.asarray(vectors, dtype=np.float32)


data = SOURCE.read_bytes()
baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
assert hashlib.sha256(data).hexdigest() == baseline["sha256"]
pairs, quality = prepare_pairs(pd.read_csv(SOURCE))
train, test = split_pairs(pairs)
assert len(train) == baseline["split"]["train_pairs"]
assert len(test) == baseline["split"]["test_pairs"]

headlines = sorted(set(pd.concat([pairs["headline_a"], pairs["headline_b"]])))
vectors = asyncio.run(embed_headlines(headlines))
assert len(vectors) == len(headlines) and np.isfinite(vectors).all()
cache = Path("data/upworthy/headline-classification-embeddings.npz")
np.savez_compressed(cache, headlines=np.asarray(headlines), vectors=vectors)
by_headline = dict(zip(headlines, vectors))


def embedding_difference(rows):
    return np.stack([by_headline[a] - by_headline[b] for a, b in zip(rows["headline_a"], rows["headline_b"])])


train_delta = train["clicks_a"] / train["impressions_a"] - train["clicks_b"] / train["impressions_b"]
non_tie = train_delta != 0
labels = (train_delta.loc[non_tie] > 0).astype(int)
x_embedding = embedding_difference(train.loc[non_tie])
embedding_model = LogisticRegression(fit_intercept=False, max_iter=1000)
embedding_model.fit(np.concatenate([x_embedding, -x_embedding]), np.r_[labels, 1 - labels])
choose_embedding = embedding_model.predict_proba(embedding_difference(test))[:, 1] >= 0.5

vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20000, strip_accents="unicode", lowercase=True)
vectorizer.fit(pd.concat([train["headline_a"], train["headline_b"]]))


def tfidf_difference(rows):
    return vectorizer.transform(rows["headline_a"]) - vectorizer.transform(rows["headline_b"])


x_tfidf = tfidf_difference(train.loc[non_tie])
tfidf_model = LogisticRegression(fit_intercept=False, max_iter=1000)
tfidf_model.fit(vstack([x_tfidf, -x_tfidf]), np.r_[labels, 1 - labels])
choose_tfidf = tfidf_model.predict_proba(tfidf_difference(test))[:, 1] >= 0.5
tfidf_metrics = _metrics(test, choose_tfidf)
assert abs(tfidf_metrics["macro_observed_regret_percentage_points"] - baseline["baselines"]["pairwise_tfidf_logistic"]["macro_observed_regret_percentage_points"]) < 1e-10

rate_a = test["clicks_a"].to_numpy() / test["impressions_a"].to_numpy()
rate_b = test["clicks_b"].to_numpy() / test["impressions_b"].to_numpy()
embedding_regret = np.maximum(rate_a, rate_b) - np.where(choose_embedding, rate_a, rate_b)
tfidf_regret = np.maximum(rate_a, rate_b) - np.where(choose_tfidf, rate_a, rate_b)
gain = 100 * (tfidf_regret - embedding_regret)
rng = np.random.default_rng(42)
bootstrap = [float(gain[rng.integers(0, len(gain), len(gain))].mean()) for _ in range(2000)]
report = {
    "benchmark": "CreativeBench",
    "dataset_sha256": baseline["sha256"],
    "source_rows": quality["source_rows"],
    "train_pairs": len(train),
    "test_pairs": len(test),
    "embedding_model": MODEL,
    "embedding_task_prefix": "classification: ",
    "embedding_dimension": vectors.shape[1],
    "unique_headlines_embedded": len(headlines),
    "embedding_cache": str(cache),
    "tfidf_logistic": tfidf_metrics,
    "pairwise_embedding_logistic": _metrics(test, choose_embedding),
    "embedding_vs_tfidf_regret_gain_pp": float(gain.mean()),
    "paired_bootstrap_95pct_interval_pp": np.quantile(bootstrap, [0.025, 0.975]).tolist(),
    "evaluation_status": "exploratory",
    "scope": "English media headlines and observed click ranking; no Chinese commerce outcome claim",
}
Path("reports/upworthy-embedding-baseline.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
