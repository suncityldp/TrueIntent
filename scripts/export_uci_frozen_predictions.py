"""Export the existing UCI holdout model predictions and separate labels."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from marketbench.baseline import FEATURES  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    source = args.source.read_bytes()
    metadata = json.loads(args.metadata.read_text(encoding="utf-8"))
    if hashlib.sha256(source).hexdigest() != metadata["training_data_sha256"]:
        raise ValueError("UCI 原始数据哈希与模型元数据不一致")
    if hashlib.sha256(args.model.read_bytes()).hexdigest() != metadata["model_file_sha256"]:
        raise ValueError("UCI 模型文件哈希与元数据不一致")
    if metadata["split"] != "stratified random, 25% test, seed 42" or metadata["feature_columns"] != FEATURES:
        raise ValueError("模型的划分或特征版本与本导出器不一致")
    frame = pd.read_csv(args.source)
    labels = frame["Revenue"].astype(str).str.lower().map({"true": 1, "false": 0, "1": 1, "0": 0})
    train_ids, test_ids = train_test_split(frame.index, test_size=0.25, stratify=labels, random_state=42)
    model = joblib.load(args.model)
    probabilities = model.predict_proba(frame.loc[test_ids, FEATURES])[:, 1]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    prediction_path = args.output_dir / "uci-holdout-predictions.csv"
    label_path = args.output_dir / "uci-holdout-labels.csv"
    pd.DataFrame({"id": test_ids.astype(str), "probability": probabilities, "baseline_probability": labels.loc[train_ids].mean()}).to_csv(prediction_path, index=False)
    pd.DataFrame({"id": test_ids.astype(str), "label": labels.loc[test_ids].astype(int).to_numpy()}).to_csv(label_path, index=False)
    manifest = {
        "source_sha256": metadata["training_data_sha256"],
        "model_sha256": metadata["model_file_sha256"],
        "split": metadata["split"],
        "prediction_sha256": hashlib.sha256(prediction_path.read_bytes()).hexdigest(),
        "label_sha256": hashlib.sha256(label_path.read_bytes()).hexdigest(),
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "scope": "UCI shopping sessions; independent holdout from the saved baseline model",
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
