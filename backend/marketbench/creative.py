"""Exploratory headline ranking on the Upworthy Research Archive."""

import hashlib
from io import BytesIO

import numpy as np
import pandas as pd
from scipy.sparse import vstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit


SOURCE = "https://osf.io/jd64p/"
REQUIRED = {"created_at", "clickability_test_id", "headline", "eyecatcher_id", "impressions", "clicks", "lede"}
RISK_START = pd.Timestamp("2013-06-25")
RISK_END = pd.Timestamp("2014-01-11")


def prepare_pairs(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"Upworthy 字段缺失：{', '.join(sorted(missing))}")
    frame = frame.copy()
    frame["created_at"] = pd.to_datetime(frame["created_at"], errors="coerce")
    frame["impressions"] = pd.to_numeric(frame["impressions"], errors="coerce")
    frame["clicks"] = pd.to_numeric(frame["clicks"], errors="coerce")
    invalid_counts = frame["impressions"].isna() | frame["clicks"].isna() | (frame["impressions"] <= 0) | (frame["clicks"] < 0) | (frame["clicks"] > frame["impressions"]) | (frame["impressions"] % 1 != 0) | (frame["clicks"] % 1 != 0)
    if invalid_counts.any():
        raise ValueError(f"Upworthy 曝光/点击计数无效：{int(invalid_counts.sum())} 行")
    if frame["clickability_test_id"].isna().any():
        raise ValueError("Upworthy 原始实验 ID 缺失")
    frame["headline"] = frame["headline"].fillna("").astype(str).str.strip()
    frame["eyecatcher_id"] = frame["eyecatcher_id"].fillna("").astype(str).str.strip()
    frame["lede"] = frame["lede"].fillna("").astype(str).str.strip()

    risk = frame["created_at"].isna() | ((frame["created_at"] >= RISK_START) & (frame["created_at"] < RISK_END))
    excluded_tests = set(frame.loc[risk, "clickability_test_id"])
    eligible = frame[~frame["clickability_test_id"].isin(excluded_tests)]
    eligible = eligible[(eligible["headline"] != "") & (eligible["eyecatcher_id"] != "")]
    packages = eligible.groupby(["clickability_test_id", "eyecatcher_id", "headline"], as_index=False).agg(
        impressions=("impressions", "sum"), clicks=("clicks", "sum"), lede=("lede", "first")
    )
    pairs = []
    for test_id, test_rows in packages.groupby("clickability_test_id", sort=True):
        images = [(image, rows) for image, rows in test_rows.groupby("eyecatcher_id") if len(rows) >= 2]
        if not images:
            continue
        image, image_rows = max(images, key=lambda item: (len(item[1]), item[0]))
        top = image_rows.sort_values("headline").head(2)
        a, b = sorted(top.to_dict("records"), key=lambda row: row["headline"])
        lede = a["lede"] or b["lede"]
        article_group = hashlib.sha256(lede.casefold().encode()).hexdigest() if lede else f"test:{test_id}"
        pairs.append({
            "test_id": test_id,
            "eyecatcher_id": image,
            "article_group": article_group,
            "headline_a": a["headline"],
            "headline_b": b["headline"],
            "impressions_a": int(a["impressions"]),
            "impressions_b": int(b["impressions"]),
            "clicks_a": int(a["clicks"]),
            "clicks_b": int(b["clicks"]),
        })
    quality = {
        "source_rows": len(frame),
        "source_tests": int(frame["clickability_test_id"].nunique()),
        "rows_missing_creation_time": int(frame["created_at"].isna().sum()),
        "rows_in_randomization_risk_period": int(((frame["created_at"] >= RISK_START) & (frame["created_at"] < RISK_END)).sum()),
        "excluded_tests_unsafe_or_unknown_date": len(excluded_tests),
        "eligible_tests": int(eligible["clickability_test_id"].nunique()),
        "paired_tests_same_image": len(pairs),
        "selection": "每个原始实验按同图可用标题数及图片 ID 选择一组，再按标题文本排序取前两条；素材选择不使用曝光或点击结果",
    }
    return pd.DataFrame(pairs), quality


def _metrics(pairs: pd.DataFrame, choose_a: np.ndarray) -> dict:
    rate_a = pairs["clicks_a"].to_numpy() / pairs["impressions_a"].to_numpy()
    rate_b = pairs["clicks_b"].to_numpy() / pairs["impressions_b"].to_numpy()
    delta = rate_a - rate_b
    regret = np.maximum(rate_a, rate_b) - np.where(choose_a, rate_a, rate_b)
    weights = pairs["impressions_a"].to_numpy() + pairs["impressions_b"].to_numpy()
    non_tie = delta != 0
    return {
        "observed_pair_accuracy": float(np.mean(choose_a[non_tie] == (delta[non_tie] > 0))) if non_tie.any() else None,
        "macro_observed_regret_percentage_points": float(100 * regret.mean()),
        "traffic_weighted_observed_regret_percentage_points": float(100 * np.average(regret, weights=weights)),
    }


def split_pairs(pairs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    parents = list(range(len(pairs)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    seen = {}
    for i, pair in pairs.iterrows():
        keys = [f"article:{pair['article_group']}", f"headline:{pair['headline_a'].casefold()}", f"headline:{pair['headline_b'].casefold()}"]
        for key in keys:
            if key in seen:
                parents[find(i)] = find(seen[key])
            else:
                seen[key] = i
    pairs["split_group"] = [find(i) for i in range(len(pairs))]
    train_index, test_index = next(GroupShuffleSplit(test_size=0.25, random_state=42).split(pairs, groups=pairs["split_group"]))
    return pairs.iloc[train_index], pairs.iloc[test_index]


def fit_text_baseline(train: pd.DataFrame):
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20000, strip_accents="unicode", lowercase=True)
    vectorizer.fit(pd.concat([train["headline_a"], train["headline_b"]]))

    def differences(rows):
        return vectorizer.transform(rows["headline_a"]) - vectorizer.transform(rows["headline_b"])

    train_delta = train["clicks_a"] / train["impressions_a"] - train["clicks_b"] / train["impressions_b"]
    non_tie_train = train_delta != 0
    labels = (train_delta.loc[non_tie_train] > 0).astype(int)
    if labels.nunique() != 2:
        raise ValueError("训练分区没有两个排序类别")
    model = LogisticRegression(fit_intercept=False, max_iter=1000)
    # Reversed pairs make the model's orientation symmetric by construction.
    x = differences(train.loc[non_tie_train])
    model.fit(vstack([x, -x]), np.r_[labels, 1 - labels])
    return lambda rows: model.predict_proba(differences(rows))[:, 1] >= 0.5


def evaluate(data: bytes) -> dict:
    pairs, quality = prepare_pairs(pd.read_csv(BytesIO(data)))
    if len(pairs) < 10:
        raise ValueError("可比较的同图标题实验不足 10 组")
    train, test = split_pairs(pairs)
    choose_text = fit_text_baseline(train)(test)
    choose_shorter = test["headline_a"].str.len().to_numpy() <= test["headline_b"].str.len().to_numpy()
    rate_a = test["clicks_a"].to_numpy() / test["impressions_a"].to_numpy()
    rate_b = test["clicks_b"].to_numpy() / test["impressions_b"].to_numpy()
    random_regret = np.abs(rate_a - rate_b) / 2
    model_regret = np.maximum(rate_a, rate_b) - np.where(choose_text, rate_a, rate_b)
    standard_error = np.sqrt(rate_a * (1 - rate_a) / test["impressions_a"].to_numpy() + rate_b * (1 - rate_b) / test["impressions_b"].to_numpy())
    rng = np.random.default_rng(42)
    samples = rng.integers(0, len(test), size=(1000, len(test)))
    improvement = (random_regret - model_regret)[samples].mean(axis=1) * 100
    random_macro = float(100 * random_regret.mean())
    random_weighted = float(100 * np.average(random_regret, weights=(test["impressions_a"] + test["impressions_b"])))
    train_headlines = set(pd.concat([train["headline_a"], train["headline_b"]]).str.casefold())
    test_headlines = set(pd.concat([test["headline_a"], test["headline_b"]]).str.casefold())
    return {
        "benchmark": "CreativeBench",
        "dataset": "Upworthy Research Archive exploratory packages",
        "source": SOURCE,
        "sha256": hashlib.sha256(data).hexdigest(),
        "dataset_quality": quality,
        "split": {"method": "shared article lede and exact headline groups, 25% holdout, seed 42", "train_pairs": len(train), "test_pairs": len(test), "overlapping_article_groups": len(set(train["article_group"]) & set(test["article_group"])), "overlapping_test_ids": len(set(train["test_id"]) & set(test["test_id"])), "overlapping_exact_headlines": len(train_headlines & test_headlines)},
        "target": "同一随机实验、同一图片下两条标题的观测点击率排序",
        "primary_metric": "macro observed decision regret, percentage points (lower is better)",
        "baselines": {
            "random_expected": {"observed_pair_accuracy": 0.5, "macro_observed_regret_percentage_points": random_macro, "traffic_weighted_observed_regret_percentage_points": random_weighted},
            "shorter_headline": _metrics(test, choose_shorter),
            "pairwise_tfidf_logistic": _metrics(test, choose_text),
        },
        "text_vs_random_regret_improvement_95pct_bootstrap_interval_pp": np.quantile(improvement, [0.025, 0.975]).tolist(),
        "test_pairs_with_uncertain_observed_winner": int((np.abs(rate_a - rate_b) <= 1.96 * standard_error).sum()),
        "test_pairs_exact_ctr_tie": int((rate_a == rate_b).sum()),
        "evaluation_status": "exploratory",
        "scope": "2013–2015 年美国媒体标题点击实验；已排除官方提示的随机分配风险时段；不推断中国电商购买效果",
    }
