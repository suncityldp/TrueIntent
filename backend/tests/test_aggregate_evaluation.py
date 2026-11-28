import csv
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from sklearn.metrics import brier_score_loss, log_loss

from marketbench import storage
from marketbench.aggregate_evaluation import evaluate
from marketbench.api import app
from test_business_data import sample_csv


def csv_bytes(rows):
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


def inputs():
    predictions = csv_bytes([
        {"id": "r1", "probability": 0.1, "baseline_probability": 0.2},
        {"id": "r2", "probability": 0.3, "baseline_probability": 0.2},
    ])
    labels = csv_bytes([
        {"id": "r1", "campaign_id": "c1", "paid_users": 1, "unique_visitors": 10},
        {"id": "r2", "campaign_id": "c2", "paid_users": 3, "unique_visitors": 10},
    ])
    return predictions, labels


def test_aggregate_metrics_and_campaign_bootstrap():
    report = evaluate(*inputs())
    assert report["rows"] == 2
    assert report["campaigns"] == 2
    assert report["unique_visitors"] == 20
    assert report["paid_users"] == 4
    assert report["metrics"]["observed_paid_rate"] == pytest.approx(0.2)
    assert report["metrics"]["predicted_paid_rate"] == pytest.approx(0.2)
    assert report["metrics"]["ece_10_bins"] == pytest.approx(0)
    assert report["metrics"]["campaign_macro_absolute_rate_error"] == pytest.approx(0)
    assert report["log_loss_gain_vs_baseline"] > 0
    assert report["paired_campaign_bootstrap_95pct_interval"][0] > 0
    assert all(row["absolute_rate_error"] == pytest.approx(0) for row in report["row_errors"])
    expanded_labels = [1] + [0] * 9 + [1] * 3 + [0] * 7
    expanded_predictions = [0.1] * 10 + [0.3] * 10
    assert report["metrics"]["log_loss_per_visitor"] == pytest.approx(log_loss(expanded_labels, expanded_predictions))
    assert report["metrics"]["brier_score_per_visitor"] == pytest.approx(brier_score_loss(expanded_labels, expanded_predictions))


def test_aggregate_interval_coverage_is_independently_recomputed():
    predictions = csv_bytes([
        {"id": "r1", "probability": 0.1, "lower_probability": 0.0, "upper_probability": 0.2},
        {"id": "r2", "probability": 0.2, "lower_probability": 0.0, "upper_probability": 0.25},
    ])
    report = evaluate(predictions, inputs()[1])
    interval = report["prediction_interval_evaluation"]
    assert interval["row_coverage"] == pytest.approx(0.5)
    assert interval["campaign_all_rows_coverage"] == pytest.approx(0.5)
    assert interval["mean_width"] == pytest.approx(0.225)
    assert [row["interval_covers_observed_rate"] for row in report["row_errors"]] == [True, False]


def test_interval_coverage_uses_experiment_and_sku_groups_from_labels():
    predictions = csv_bytes([
        {"id": f"r{i}", "probability": 0.1, "lower_probability": 0.0,
         "upper_probability": 0.2} for i in range(1, 5)
    ])
    labels = csv_bytes([
        {"id": f"r{i}", "campaign_id": f"c{i}", "experiment_id": "e1" if i < 3 else "e2",
         "sku_id": "s1" if i < 3 else "s2", "paid_users": 3 if i == 2 else 1, "unique_visitors": 10} for i in range(1, 5)
    ])
    interval = evaluate(predictions, labels)["prediction_interval_evaluation"]
    assert interval["row_coverage"] == 0.75
    assert interval["campaign_all_rows_coverage"] == 0.75
    assert interval["experiment_all_rows_coverage"] == 0.5
    assert interval["sku_all_rows_coverage"] == 0.5
    assert interval["experiment_groups"] == interval["sku_groups"] == 2


@pytest.mark.parametrize("labels", [
    b"id,campaign_id,experiment_id,paid_users,unique_visitors\nr1,c1",
    csv_bytes([{"id": "r1", "campaign_id": "c1", "sku_id": "", "paid_users": 1, "unique_visitors": 10}]),
])
def test_interval_group_labels_reject_missing_values(labels):
    prediction = csv_bytes([{"id": "r1", "probability": 0.1,
                             "lower_probability": 0.0, "upper_probability": 0.2}])
    with pytest.raises(ValueError):
        evaluate(prediction, labels)


@pytest.mark.parametrize("prediction", [
    csv_bytes([{"id": "r1", "probability": 0.1, "lower_probability": 0.0},
               {"id": "r2", "probability": 0.3, "lower_probability": 0.0}]),
    csv_bytes([{"id": "r1", "probability": 0.1, "lower_probability": 0.4, "upper_probability": 0.2},
               {"id": "r2", "probability": 0.3, "lower_probability": 0.0, "upper_probability": 0.4}]),
])
def test_aggregate_rejects_incomplete_or_reversed_intervals(prediction):
    with pytest.raises(ValueError, match="预测区间"):
        evaluate(prediction, inputs()[1])


def test_aggregate_api_persists_separate_original_files(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "aggregate.sqlite3")
    predictions, labels = inputs()
    client = TestClient(app)
    response = client.post("/api/evaluations/aggregate-conversion/run", files={
        "predictions": ("predictions.csv", predictions), "labels": ("labels.csv", labels),
    })
    assert response.status_code == 200
    report = response.json()
    assert client.get(f"/api/evaluations/{report['id']}").json()["label_sha256"] == report["label_sha256"]
    with storage.connect() as db:
        stored = db.execute("SELECT predictions, labels FROM evaluations WHERE id = ?", (report["id"],)).fetchone()
    assert stored == (predictions, labels)


def test_imported_business_rows_export_matching_ids_for_independent_evaluation(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "joined.sqlite3")
    client = TestClient(app)
    imported = client.post("/api/business-data/imports", files={"file": ("case.csv", sample_csv())}).json()
    features = list(csv.DictReader(StringIO(client.get(f"/api/business-data/imports/{imported['sha256']}/prediction-inputs.csv").text)))
    labels = client.get(f"/api/business-data/imports/{imported['sha256']}/aggregate-labels.csv").content
    predictions = csv_bytes([{"id": row["id"], "probability": 0.1,
                              "lower_probability": 0.0, "upper_probability": 0.2} for row in features])
    response = client.post("/api/evaluations/aggregate-conversion/run", files={
        "predictions": ("predictions.csv", predictions), "labels": ("labels.csv", labels),
    })
    assert response.status_code == 200
    assert response.json()["rows"] == 2
    assert response.json()["metrics"]["observed_paid_rate"] == pytest.approx(0.1)
    assert response.json()["prediction_interval_evaluation"]["sku_all_rows_coverage"] == 1.0
    assert response.json()["prediction_interval_evaluation"]["experiment_all_rows_coverage"] == 1.0


@pytest.mark.parametrize("labels", [
    csv_bytes([{"id": "other", "campaign_id": "c1", "paid_users": 1, "unique_visitors": 10}, {"id": "r2", "campaign_id": "c2", "paid_users": 3, "unique_visitors": 10}]),
    csv_bytes([{"id": "r1", "campaign_id": "c1", "paid_users": 11, "unique_visitors": 10}, {"id": "r2", "campaign_id": "c2", "paid_users": 3, "unique_visitors": 10}]),
    csv_bytes([{"id": "r1", "campaign_id": "c1", "paid_users": 0, "unique_visitors": 0}, {"id": "r2", "campaign_id": "c2", "paid_users": 3, "unique_visitors": 10}]),
])
def test_aggregate_rejects_unpaired_or_invalid_counts(labels):
    with pytest.raises(ValueError):
        evaluate(inputs()[0], labels)
