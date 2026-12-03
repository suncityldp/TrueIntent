"""Randomized policy evaluation on the Hillstrom e-mail experiment."""

import hashlib
from io import BytesIO

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


SOURCE = "https://www.uplift-modeling.com/en/v0.3.0/api/datasets/fetch_hillstrom.html"
ARMS = ["No E-Mail", "Mens E-Mail", "Womens E-Mail"]
FEATURES = ["recency", "history_segment", "history", "mens", "womens", "zip_code", "newbie", "channel"]
CATEGORICAL = ["history_segment", "zip_code", "channel"]
NUMERIC = ["recency", "history", "mens", "womens", "newbie"]


def evaluate(data: bytes) -> dict:
    frame = pd.read_csv(BytesIO(data), compression="gzip" if data[:2] == b"\x1f\x8b" else None)
    missing = set(FEATURES + ["segment", "conversion"]) - set(frame.columns)
    if missing:
        raise ValueError(f"Hillstrom 字段缺失：{', '.join(sorted(missing))}")
    if frame[FEATURES + ["segment", "conversion"]].isna().any().any():
        raise ValueError("Hillstrom 治疗分组、结果或历史特征存在缺失")
    if set(frame["segment"]) != set(ARMS) or not frame["conversion"].isin([0, 1]).all():
        raise ValueError("Hillstrom 分组或购买标签无效")
    train, test = train_test_split(frame, test_size=0.25, random_state=42, stratify=frame["segment"])
    models = []
    for arm in ARMS:
        transform = ColumnTransformer([
            ("category", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
            ("numeric", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), NUMERIC),
        ])
        model = Pipeline([("features", transform), ("classifier", LogisticRegression(max_iter=1000))])
        assigned = train["segment"] == arm
        model.fit(train.loc[assigned, FEATURES], train.loc[assigned, "conversion"])
        models.append(model)
    probabilities = np.column_stack([model.predict_proba(test[FEATURES])[:, 1] for model in models])
    assignments = test["segment"].map({arm: i for i, arm in enumerate(ARMS)}).to_numpy()
    outcomes = test["conversion"].to_numpy()
    fixed_arm = int(train.groupby("segment")["conversion"].mean().reindex(ARMS).to_numpy().argmax())
    policies = {
        "no_email": np.zeros(len(test), dtype=int),
        "best_fixed_email_or_control_from_train": np.full(len(test), fixed_arm),
        "personalized_t_learner": probabilities.argmax(axis=1),
    }
    # The original trial randomized customers equally among the three arms.
    def dr_values(policy):
        rows = np.arange(len(test))
        return probabilities[rows, policy] + (assignments == policy) * (outcomes - probabilities[rows, assignments]) * 3

    values = {name: dr_values(policy) for name, policy in policies.items()}
    rng = np.random.default_rng(42)
    sampled = rng.integers(0, len(test), size=(1000, len(test)))
    difference = (values["personalized_t_learner"] - values["best_fixed_email_or_control_from_train"])[sampled].mean(axis=1) * 100
    test_rates = test.groupby("segment")["conversion"].agg(["sum", "count", "mean"]).reindex(ARMS)
    control_rate = test_rates.loc["No E-Mail", "mean"]
    control_count = test_rates.loc["No E-Mail", "count"]
    effect = {}
    for arm in ARMS[1:]:
        arm_rate = test_rates.loc[arm, "mean"]
        arm_count = test_rates.loc[arm, "count"]
        delta = float(arm_rate - control_rate)
        standard_error = float(np.sqrt(arm_rate * (1 - arm_rate) / arm_count + control_rate * (1 - control_rate) / control_count))
        effect[arm] = {"absolute_lift_percentage_points": delta * 100, "normal_95pct_interval_percentage_points": [100 * (delta - 1.96 * standard_error), 100 * (delta + 1.96 * standard_error)]}
    return {
        "benchmark": "UpliftBench",
        "dataset": "Hillstrom MineThatData randomized e-mail test",
        "source": SOURCE,
        "sha256": hashlib.sha256(data).hexdigest(),
        "rows": len(frame),
        "target": "两周内是否购买（conversion）",
        "sampling_unit": "随机分配的消费者",
        "pre_treatment_features": FEATURES,
        "split": {"method": "treatment-stratified random, 25% test, seed 42", "train_rows": len(train), "test_rows": len(test)},
        "test_arm_observed_rates": {arm: {"users": int(test_rates.loc[arm, "count"]), "paid_users": int(test_rates.loc[arm, "sum"]), "conversion_rate": float(test_rates.loc[arm, "mean"])} for arm in ARMS},
        "test_difference_in_means_vs_control": effect,
        "best_fixed_arm_selected_on_train": ARMS[fixed_arm],
        "policy_values": {name: {"doubly_robust_conversion_rate": float(value.mean()), "selected_arm_shares": {arm: float(np.mean(policies[name] == i)) for i, arm in enumerate(ARMS)}} for name, value in values.items()},
        "personalized_minus_best_fixed_95pct_bootstrap_interval_percentage_points": np.quantile(difference, [0.025, 0.975]).tolist(),
        "method": "train-only T-learner logistic response models; independent test doubly robust policy value with known assignment probability 1/3; customer bootstrap",
        "evaluation_status": "exploratory",
        "scope": "历史美国邮件随机实验，不包含中国家电商品素材或 AI 消费者特征；业务最小有效提升阈值尚未设定",
    }
