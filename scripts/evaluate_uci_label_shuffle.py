"""Train-label permutation control using the frozen UCI split and model structure."""

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.model_selection import train_test_split


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--protocol", type=Path, default=Path("reports/uci-label-shuffle-protocol.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/uci-label-shuffle.json"))
    args = parser.parse_args()
    protocol_bytes = args.protocol.read_bytes()
    protocol = json.loads(protocol_bytes)
    if hashlib.sha256(args.source.read_bytes()).hexdigest() != protocol["source_sha256"]:
        raise ValueError("原始数据哈希与标签置乱协议不一致")
    if hashlib.sha256(args.model.read_bytes()).hexdigest() != protocol["model_sha256"]:
        raise ValueError("模型文件哈希与标签置乱协议不一致")
    if protocol["split"] != "stratified random, 25% test, seed 42":
        raise ValueError("未知的 UCI 留出划分")

    frame = pd.read_csv(args.source)
    labels = frame["Revenue"].astype(str).str.lower().map({"true": 1, "false": 0, "1": 1, "0": 0}).astype(int)
    train_ids, test_ids = train_test_split(frame.index, test_size=0.25, stratify=labels, random_state=42)
    features = ["Month", "OperatingSystems", "Browser", "Region", "TrafficType", "VisitorType", "Weekend", "SpecialDay"]
    x_train = frame.loc[train_ids, features]
    x_test = frame.loc[test_ids, features]
    y_train = labels.loc[train_ids].to_numpy()
    y_test = labels.loc[test_ids].to_numpy()
    model = joblib.load(args.model)
    observed = model.predict_proba(x_test)[:, 1]
    observed_log_loss = float(log_loss(y_test, observed))
    observed_auc = float(roc_auc_score(y_test, observed))
    null_runs = []
    for seed in protocol["training_label_permutation_seeds"]:
        shuffled = np.random.default_rng(seed).permutation(y_train)
        candidate = clone(model)
        candidate.fit(x_train, shuffled)
        predicted = candidate.predict_proba(x_test)[:, 1]
        null_runs.append({"seed": seed, "log_loss": float(log_loss(y_test, predicted)), "roc_auc": float(roc_auc_score(y_test, predicted))})

    report = {
        "protocol_version": protocol["protocol_version"],
        "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
        "source_sha256": protocol["source_sha256"],
        "model_sha256": protocol["model_sha256"],
        "split": protocol["split"],
        "train_rows": len(train_ids),
        "test_rows": len(test_ids),
        "test_positive_rows": int(y_test.sum()),
        "observed_model": {"log_loss": observed_log_loss, "roc_auc": observed_auc},
        "training_label_shuffled_runs": null_runs,
        "shuffled_log_loss_range": [min(row["log_loss"] for row in null_runs), max(row["log_loss"] for row in null_runs)],
        "shuffled_auc_range": [min(row["roc_auc"] for row in null_runs), max(row["roc_auc"] for row in null_runs)],
        "observed_better_than_all_shuffles_on_log_loss": all(observed_log_loss < row["log_loss"] for row in null_runs),
        "evaluation_status": "exploratory_control",
        "scope": protocol["interpretation"],
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("observed_model", "shuffled_log_loss_range", "shuffled_auc_range", "observed_better_than_all_shuffles_on_log_loss")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
