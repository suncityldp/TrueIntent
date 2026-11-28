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
import numpy as np
import pytest
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from marketbench.aggregate_evaluation import evaluate
from marketbench import storage
from marketbench.business_data import parse, prediction_row_id
from marketbench.business_training import _binomial_training, _fit_calibrators, _group_residual_radius, _logit, export, feature_frame, split_rows, train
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
                marketing_copy=f"方案 {index} {original['variant_id']}", final_price=float(2000 + index * 100),
                available_at=(start - timedelta(days=1)).isoformat(),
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
    assert saved["feature_version"] == "business-basic-v2"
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


@pytest.mark.parametrize("mode", ["experiment", "sku", "time"])
def test_calibration_is_grouped_inside_training_and_scored_on_untouched_test(mode):
    manifest, models, labels, predictions = train(synthetic_rows(), "synthetic-sha", mode,
                                                   catboost_iterations=10, calibration="both")
    assert manifest["calibration"]["method"] == "both"
    assert set(manifest["fit_ids"]).isdisjoint(manifest["calibration_ids"])
    assert set(manifest["fit_ids"]).isdisjoint(manifest["test_ids"])
    assert set(manifest["calibration_ids"]).isdisjoint(manifest["test_ids"])
    assert set(manifest["fit_ids"]) | set(manifest["calibration_ids"]) <= set(manifest["train_ids"])
    if mode == "time":
        by_id = {prediction_row_id(row): row for row in synthetic_rows()}
        outer_cutoff = manifest["split"]["time_cutoff"]
        calibration_cutoff = manifest["calibration"]["split"]["time_cutoff"]
        assert calibration_cutoff < outer_cutoff
        assert all(by_id[row_id]["measurement_end"] < calibration_cutoff for row_id in manifest["fit_ids"])
        assert all(by_id[row_id]["measurement_start"] >= calibration_cutoff for row_id in manifest["calibration_ids"])
        assert all(by_id[row_id]["measurement_start"] >= outer_cutoff for row_id in manifest["test_ids"])
    assert models["calibrators"]["logistic"].keys() == {"platt", "isotonic"}
    for name in ("logistic_platt", "logistic_isotonic", "catboost_platt", "catboost_isotonic"):
        report = evaluate(predictions[name], labels)
        assert report["rows"] == len(manifest["test_ids"])
        assert 0 <= report["metrics"]["predicted_paid_rate"] <= 1


def test_calibration_reports_one_class_partition():
    rows = synthetic_rows()
    training, _, _, _ = split_rows(rows, "experiment")
    _, calibration_rows, _, _ = split_rows(training, "experiment")
    calibration_groups = {row["experiment_id"] for row in calibration_rows}
    for row in rows:
        if row["experiment_id"] in calibration_groups:
            row["paid_users"] = 0
    with pytest.raises(ValueError, match="校准分区须同时包含支付与未支付访客"):
        train(rows, "synthetic-sha", "experiment", catboost_iterations=10, calibration="both")


def test_weighted_calibration_matches_expanded_visitor_labels():
    probabilities = np.asarray([0.1, 0.3])
    rows = [{"paid_users": 1, "unique_visitors": 10}, {"paid_users": 3, "unique_visitors": 10}]
    platt, isotonic = _fit_calibrators(probabilities, rows)
    expanded_labels = np.asarray([1] + [0] * 9 + [1] * 3 + [0] * 7)
    expanded_probabilities = np.repeat(probabilities, 10)
    reference_platt = LogisticRegression(max_iter=1000).fit(_logit(expanded_probabilities), expanded_labels)
    reference_isotonic = IsotonicRegression(out_of_bounds="clip").fit(expanded_probabilities, expanded_labels)
    assert platt.predict_proba(_logit(probabilities))[:, 1] == pytest.approx(
        reference_platt.predict_proba(_logit(probabilities))[:, 1], abs=1e-5)
    assert isotonic.predict(probabilities) == pytest.approx(reference_isotonic.predict(probabilities), abs=1e-12)


def test_group_maximum_interval_radius_uses_finite_sample_rank():
    rows = [dict(sku_id=f"s{i}", experiment_id=f"e{i}", campaign_id=f"c{i}",
                 paid_users=paid, unique_visitors=10) for i, paid in enumerate((1, 2, 3, 4))]
    radius, groups = _group_residual_radius(rows, np.zeros(4), "sku", 0.4)
    assert groups == 4
    assert radius == pytest.approx(0.3)
    assert _group_residual_radius(rows, np.zeros(4), "sku", 0.1)[0] == 1.0


def test_prediction_interval_without_probability_calibration_exports_conservative_bounds():
    manifest, _, labels, predictions = train(synthetic_rows(), "synthetic-sha", "experiment",
                                             catboost_iterations=10, prediction_interval_alpha=0.1)
    assert manifest["calibration_ids"] == []
    assert manifest["prediction_interval"]["radius_by_model"]["logistic"] == 1.0
    report = evaluate(predictions["logistic"], labels)
    assert report["prediction_interval_evaluation"]["row_coverage"] == 1.0
    with pytest.raises(ValueError, match="预测区间 alpha"):
        train(synthetic_rows(), "synthetic-sha", prediction_interval_alpha=1)


@pytest.mark.parametrize("mode", ["experiment", "sku", "time"])
def test_prediction_intervals_keep_fit_probability_calibration_interval_and_test_separate(mode):
    rows = synthetic_rows()
    manifest, _, labels, predictions = train(rows, "synthetic-sha", mode, catboost_iterations=10,
                                             calibration="both", prediction_interval_alpha=0.25)
    partitions = [set(manifest[key]) for key in ("fit_ids", "calibration_ids", "interval_calibration_ids", "test_ids")]
    assert all(partitions) and all(not left & right for index, left in enumerate(partitions) for right in partitions[index + 1:])
    assert set().union(*partitions[:3], set(manifest["interval_excluded_ids"]),
                       set(manifest["calibration_excluded_ids"])) == set(manifest["train_ids"])
    assert manifest["prediction_interval"]["method"] == "split-group-maximum-absolute-residual-v1"
    assert manifest["prediction_interval"]["independent_groups"] > 0
    if mode == "time":
        by_id = {prediction_row_id(row): row for row in rows}
        interval_cutoff = manifest["prediction_interval"]["split"]["time_cutoff"]
        assert all(by_id[row_id]["measurement_end"] < interval_cutoff for row_id in manifest["fit_ids"] + manifest["calibration_ids"])
        assert all(by_id[row_id]["measurement_start"] >= interval_cutoff for row_id in manifest["interval_calibration_ids"])
    for name, data in predictions.items():
        report = evaluate(data, labels)
        assert 0 <= report["prediction_interval_evaluation"]["row_coverage"] <= 1
        assert report["prediction_interval_evaluation"]["rows_covered"] <= report["rows"]
        records = list(csv.DictReader(StringIO(data.decode())))
        radius = manifest["prediction_interval"]["radius_by_model"][name]
        for record in records:
            probability = float(record["probability"])
            assert float(record["lower_probability"]) == pytest.approx(max(0, probability - radius))
            assert float(record["upper_probability"]) == pytest.approx(min(1, probability + radius))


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
                    "--split", "sku", "--calibration", "both", "--prediction-interval-alpha", "0.25",
                    "--output", str(output)], env=environment, check=True,
                   capture_output=True, text=True, timeout=30)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_sha256"] == checksum
    assert manifest["split"]["mode"] == "sku"
    assert manifest["calibration"]["method"] == "both"
    assert manifest["prediction_interval"]["alpha"] == 0.25
    assert evaluate((output / "logistic_platt-predictions.csv").read_bytes(),
                    (output / "test-labels.csv").read_bytes())["prediction_interval_evaluation"]["row_coverage"] >= 0
    saved = joblib.load(output / "models.joblib")
    assert saved["calibrators"]["logistic"].keys() == {"platt", "isotonic"}
