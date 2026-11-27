"""Save a reproducible UCI session-entry baseline model artifact."""

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import sklearn

from .baseline import train_and_evaluate


def save(source: Path, output_dir: Path) -> dict:
    data = source.read_bytes()
    report, model = train_and_evaluate(data)
    output_dir.mkdir(parents=True, exist_ok=True)
    name = f"uci-logistic-v1-{report['sha256'][:12]}"
    model_path = output_dir / f"{name}.joblib"
    metadata_path = output_dir / f"{name}.json"
    joblib.dump(model, model_path)
    metadata = {
        "model_version": "uci-logistic-v1",
        "training_data_sha256": report["sha256"],
        "model_file_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
        "model_file_size_bytes": model_path.stat().st_size,
        "feature_columns": report["feature_columns"],
        "split": report["split"],
        "train_rows": report["train_rows"],
        "test_rows": report["test_rows"],
        "test_metrics": report["logistic_regression"],
        "sklearn_version": sklearn.__version__,
        "evaluation_status": "exploratory",
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"model_path": str(model_path), "metadata_path": str(metadata_path), **metadata}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train and save the UCI session-entry logistic baseline")
    parser.add_argument("source", type=Path)
    parser.add_argument("output_dir", type=Path)
    arguments = parser.parse_args()
    print(json.dumps(save(arguments.source, arguments.output_dir), ensure_ascii=False, indent=2))
