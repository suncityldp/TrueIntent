import hashlib
from io import BytesIO

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder


# Session-entry context only. UCI page behavior and PageValues have different availability.
FEATURES = ["Month", "OperatingSystems", "Browser", "Region", "TrafficType", "VisitorType", "Weekend", "SpecialDay"]
CATEGORICAL = ["Month", "OperatingSystems", "Browser", "Region", "TrafficType", "VisitorType", "Weekend"]


def evaluate(data: bytes) -> dict:
    frame = pd.read_csv(BytesIO(data))
    missing = set(FEATURES + ["Revenue"]) - set(frame.columns)
    if missing:
        raise ValueError(f"缺少 UCI 字段：{', '.join(sorted(missing))}")
    if frame["Revenue"].isna().any():
        raise ValueError("Revenue 标签缺失")
    labels = frame["Revenue"].astype(str).str.lower().map({"true": 1, "false": 0, "1": 1, "0": 0})
    if labels.isna().any() or labels.nunique() != 2:
        raise ValueError("Revenue 必须为二分类布尔标签")
    x_train, x_test, y_train, y_test = train_test_split(frame[FEATURES], labels.astype(int), test_size=0.25, stratify=labels, random_state=42)
    transform = ColumnTransformer([
        ("category", Pipeline([("impute", SimpleImputer(strategy="most_frequent")), ("encode", OneHotEncoder(handle_unknown="ignore"))]), CATEGORICAL),
        ("numeric", Pipeline([("impute", SimpleImputer(strategy="median"))]), ["SpecialDay"]),
    ])
    model = Pipeline([("features", transform), ("classifier", LogisticRegression(max_iter=1000))])
    model.fit(x_train, y_train)
    prediction = model.predict_proba(x_test)[:, 1]
    historical = np.full(len(y_test), y_train.mean())

    def metrics(probabilities):
        return {"log_loss": float(log_loss(y_test, probabilities)), "brier_score": float(brier_score_loss(y_test, probabilities)), "roc_auc": float(roc_auc_score(y_test, probabilities))}

    return {
        "dataset": "UCI Online Shoppers Purchasing Intention",
        "source": "https://archive.ics.uci.edu/dataset/468/online",
        "sha256": hashlib.sha256(data).hexdigest(),
        "rows": len(frame),
        "train_rows": len(x_train),
        "test_rows": len(x_test),
        "target": "Revenue（会话是否完成购买）",
        "feature_columns": FEATURES,
        "excluded_columns": [column for column in frame.columns if column not in FEATURES + ["Revenue"]],
        "split": "stratified random, 25% test, seed 42",
        "historical_frequency": metrics(historical),
        "logistic_regression": metrics(prediction),
        "evaluation_status": "exploratory",
        "scope": "公开购物会话购买预测；未验证中国家电营销素材或事前转化预测",
    }
