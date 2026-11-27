"""Human survey intention and recorded behavior in the Taobao Serendipity data."""

import hashlib
from io import BytesIO

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


SOURCE = "https://github.com/greenblue96/Taobao-Serendipity-Dataset"
SURVEY_COLUMNS = ["Relevance", "Novelty", "Pur_diversity", "Rec_diversity", "Unexpectedness", "Serendipity", "Timeliness", "User satisfaction", "Purchase intention"]
REQUIRED = {"UserId", "ItemId", "CategoryId", "Clicked", "Purchased", *SURVEY_COLUMNS}


def _interval(successes: int, total: int) -> list[float]:
    z = 1.96
    rate = successes / total
    denominator = 1 + z * z / total
    center = (rate + z * z / (2 * total)) / denominator
    margin = z * np.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / denominator
    return [float(center - margin), float(center + margin)]


def evaluate(data: bytes) -> dict:
    frame = pd.read_csv(BytesIO(data))
    missing = REQUIRED - set(frame.columns)
    if missing:
        raise ValueError(f"淘宝调查字段缺失：{', '.join(sorted(missing))}")
    if frame[list(REQUIRED)].isna().any().any():
        raise ValueError("淘宝调查的标识、量表或行为字段存在缺失")
    if frame["UserId"].duplicated().any():
        raise ValueError("同一用户出现多条记录，需先确定用户级划分")
    if not all(frame[column].isin([0, 1]).all() for column in ("Clicked", "Purchased")):
        raise ValueError("Clicked/Purchased 必须为二元标签")
    if not all(frame[column].isin([1, 2, 3, 4, 5]).all() for column in SURVEY_COLUMNS):
        raise ValueError("问卷量表必须为 1–5 级")

    train_index, test_index = next(GroupShuffleSplit(test_size=0.25, random_state=42).split(frame, groups=frame["ItemId"]))
    train, test = frame.iloc[train_index], frame.iloc[test_index]
    y_train = train["Clicked"].to_numpy()
    y_test = test["Clicked"].to_numpy()
    if len(np.unique(y_train)) != 2 or len(np.unique(y_test)) != 2:
        raise ValueError("点击训练或留出分区缺少正例")
    prior = np.full(len(test), y_train.mean())
    intent = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    intent.fit(train[["Purchase intention"]], y_train)
    intent_prediction = intent.predict_proba(test[["Purchase intention"]])[:, 1]
    survey = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    survey.fit(train[SURVEY_COLUMNS], y_train)
    survey_prediction = survey.predict_proba(test[SURVEY_COLUMNS])[:, 1]

    def metrics(prediction):
        return {
            "log_loss": float(log_loss(y_test, prediction)),
            "brier_score": float(brier_score_loss(y_test, prediction)),
            "roc_auc": float(roc_auc_score(y_test, prediction)),
            "average_precision": float(average_precision_score(y_test, prediction)),
        }

    baseline_loss = -(y_test * np.log(prior) + (1 - y_test) * np.log1p(-prior))
    intent_loss = -(y_test * np.log(intent_prediction) + (1 - y_test) * np.log1p(-intent_prediction))
    _, group_index = np.unique(test["ItemId"].to_numpy(), return_inverse=True)
    group_improvement = np.bincount(group_index, weights=baseline_loss - intent_loss)
    group_size = np.bincount(group_index)
    rng = np.random.default_rng(42)
    samples = rng.integers(0, len(group_size), size=(1000, len(group_size)))
    improvement = group_improvement[samples].sum(axis=1) / group_size[samples].sum(axis=1)
    by_intent = []
    for level in range(1, 6):
        selected = frame[frame["Purchase intention"] == level]
        clicked = int(selected["Clicked"].sum())
        by_intent.append({"level": level, "respondents": len(selected), "clicked": clicked, "click_rate": clicked / len(selected) if len(selected) else None, "wilson_95pct_interval": _interval(clicked, len(selected)) if len(selected) else None})
    return {
        "benchmark": "IntentBench",
        "dataset": "Taobao Serendipity user survey",
        "source": SOURCE,
        "sha256": hashlib.sha256(data).hexdigest(),
        "rows": len(frame),
        "unique_users": int(frame["UserId"].nunique()),
        "unique_items": int(frame["ItemId"].nunique()),
        "clicked_count": int(frame["Clicked"].sum()),
        "purchased_or_cart_count": int(frame["Purchased"].sum()),
        "purchased_label_definition": "原始 Purchased：调查后当天购买或加购的合并标签",
        "intention_measure": "真实用户自报的五级 Purchase intention；并非 SSR 测量",
        "split": {"method": "item-disjoint 25% holdout, seed 42", "train_rows": len(train), "test_rows": len(test), "train_clicked": int(y_train.sum()), "test_clicked": int(y_test.sum()), "overlapping_item_ids": len(set(train["ItemId"]) & set(test["ItemId"]))},
        "target": "记录的推荐点击（Clicked）；仅研究调查意向与行为的关联",
        "baselines": {"historical_click_frequency": metrics(prior), "human_purchase_intention_logistic": metrics(intent_prediction), "all_nine_survey_items_logistic": metrics(survey_prediction)},
        "intent_vs_frequency_log_loss_improvement_95pct_item_bootstrap_interval": np.quantile(improvement, [0.025, 0.975]).tolist(),
        "clicked_by_intent_level": by_intent,
        "evaluation_status": "exploratory",
        "scope": "历史淘宝推荐调查；商品刺激材料未公开；Purchased 正例过少且合并加购，不能验证 SSR 或实际支付 CVR",
    }
