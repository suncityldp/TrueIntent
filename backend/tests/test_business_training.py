import csv
import hashlib
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

import joblib
import pytest

from marketbench.aggregate_evaluation import evaluate
from marketbench import storage
from marketbench.business_data import parse
from marketbench.business_training import _binomial_training, export, feature_frame, split_rows
from test_business_data import sample_csv


def synthetic_rows():
    originals = parse(sample_csv())["rows"]
    rows = []
    for index in range(8):
        start = date(2026, 1, 1) + timedelta(days=10 * index)
        for original in originals:
            row = original.copy()
            row.update(
                campaign_id=f"campaign-{index}", experiment_id=f"experiment-{index}",
                sku_id=f"sku-{index // 2}", product_title=f"商品 {index // 2}",
                marketing_copy=f"方案 {index} {original['variant_id']}", final_price=2000 + index * 100,
                measurement_start=start.isoformat(), measurement_end=(start + timedelta(days=3)).isoformat(),
                paid_users=index + (original["variant_id"] == "B"), unique_visitors=50,
            )
            rows.append(row)
    return rows


@pytest.mark.parametrize("mode", ["experiment", "sku", "time"])
def test_grouped_business_splits_keep_related_rows_together(mode):
    train, test, excluded, metadata = split_rows(synthetic_rows(), mode)
    assert train and test
    assert not set(metadata["train_groups"]) & set(metadata["test_groups"])
    assert not set(metadata["train_groups"]) & set(metadata["excluded_groups"])
    if mode == "sku":
        assert not set(metadata["train_skus"]) & set(metadata["test_skus"])
    if mode == "time":
        cutoff = metadata["time_cutoff"]
        assert all(row["measurement_end"] < cutoff for row in train)
        assert all(row["measurement_start"] >= cutoff for row in test)
        assert not excluded
    assert len(train) + len(test) + len(excluded) == len(synthetic_rows())


def test_business_training_exports_frozen_predictions_and_separate_labels(tmp_path):
    rows = synthetic_rows()
    output = tmp_path / "experiment"
    manifest = export(rows, "synthetic-sha", "experiment", output, catboost_iterations=10)
    assert len(manifest["train_ids"]) + len(manifest["test_ids"]) == len(rows)
    assert not set(manifest["train_ids"]) & set(manifest["test_ids"])
    assert set(feature_frame(rows)) == set(manifest["categorical_features"]) | set(manifest["numeric_features"])
    labels = (output / "test-labels.csv").read_bytes()
    for name in ("historical", "channel_audience_smoothed", "logistic", "catboost"):
        predictions = (output / f"{name}-predictions.csv").read_bytes()
        report = evaluate(predictions, labels)
        assert report["rows"] == len(manifest["test_ids"])
        assert report["metrics"]["log_loss_per_visitor"] > 0
        prediction_rows = list(csv.DictReader(StringIO(predictions.decode())))
        assert set(prediction_rows[0]) == {"id", "probability", "baseline_probability"}
        assert {row["id"] for row in prediction_rows} == set(manifest["test_ids"])
    saved = joblib.load(output / "models.joblib")
    assert saved["feature_version"] == "business-basic-v1"
    assert saved["logistic"].predict_proba(feature_frame(rows[:1])).shape == (1, 2)
    with pytest.raises(ValueError, match="输出目录必须为空"):
        export(rows, "synthetic-sha", "experiment", output, catboost_iterations=10)


def test_binomial_training_uses_success_and_failure_counts_as_weights():
    rows = synthetic_rows()[:2]
    doubled, labels, weights = _binomial_training(feature_frame(rows), rows)
    assert len(doubled) == 3
    assert all(weights > 0)
    assert sum(weights[labels == 1]) == sum(row["paid_users"] for row in rows)
    assert sum(weights[labels == 0]) == sum(row["unique_visitors"] - row["paid_users"] for row in rows)


def test_time_split_excludes_groups_crossing_cutoff():
    rows = synthetic_rows()
    rows[10]["measurement_end"] = "2026-05-01"
    train, test, excluded, metadata = split_rows(rows, "time")
    assert metadata["excluded_rows"] == 2
    assert all(row["experiment_id"] != "experiment-5" for row in train + test)
    assert {row["experiment_id"] for row in excluded} == {"experiment-5"}


def test_training_cli_loads_imported_batch_and_writes_manifest(tmp_path, monkeypatch):
    database = tmp_path / "business.sqlite3"
    monkeypatch.setattr(storage, "DB_PATH", database)
    rows = synthetic_rows()
    raw = json.dumps(rows, ensure_ascii=False).encode()
    checksum = hashlib.sha256(raw).hexdigest()
    storage.save_business_import(checksum, "synthetic.json", rows, raw)
    output = tmp_path / "sku-model"
    environment = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1]), "MARKETBENCH_DB": str(database)}
    subprocess.run([sys.executable, "-m", "marketbench.business_training", checksum,
                    "--split", "sku", "--output", str(output)], env=environment, check=True,
                   capture_output=True, text=True, timeout=30)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_sha256"] == checksum
    assert manifest["split"]["mode"] == "sku"
    assert (output / "models.joblib").exists()
