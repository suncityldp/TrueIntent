import csv
import hashlib
from io import StringIO
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.business_predict import parse_inputs
from test_business_features import feature_csv
from test_business_reconcile import fictional_outcomes
from test_business_training import synthetic_rows


def test_forecast_workbench_freezes_reconciles_and_verifies_files(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "marketbench.sqlite3")
    rows = synthetic_rows()
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    client = TestClient(app)
    imported = client.post("/api/business-data/imports", files={"file": ("synthetic.csv", output.getvalue().encode())})
    assert imported.status_code == 200, imported.text
    columns = {"ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.4, "ssr_p4": 0.2, "ssr_p5": 0.1}
    training_features = feature_csv(rows, "ssr", columns, source=imported.json()["sha256"])
    trained = client.post("/api/business-models/train",
                          data={"import_sha256": imported.json()["sha256"], "split": "experiment",
                                "prediction_interval_alpha": "0.25"},
                          files={"feature_files": ("ssr.csv", training_features)})
    assert trained.status_code == 200, trained.text
    model_id = trained.json()["id"]
    input_data = (Path(__file__).resolve().parents[2] / "examples" /
                  "business-prediction-input-example.csv").read_bytes()
    created = client.post("/api/business-forecasts",
                          data={"model_id": model_id, "model_name": "logistic"},
                          files={"file": ("proposals.csv", input_data)})
    assert created.status_code == 200, created.text
    forecast = created.json()
    forecast_id = forecast["id"]
    assert forecast["forecast"]["catalog_model_id"] == model_id
    assert forecast["forecast"]["input_rows"] == 2
    assert len(forecast["prediction_preview"]) == 2
    assert client.get("/api/business-forecasts").json()[0]["id"] == forecast_id
    assert client.get(f"/api/business-forecasts/{forecast_id}").json() == forecast
    assert client.get(f"/api/business-forecasts/{forecast_id}/files/input.csv").content == input_data
    assert client.get(f"/api/business-forecasts/{forecast_id}/files/no.csv").status_code == 404
    assert client.get(f"/api/business-forecasts/{uuid4()}").status_code == 404
    assert client.post("/api/business-forecasts", data={"model_id": model_id, "model_name": "unknown"},
                       files={"file": ("proposals.csv", input_data)}).status_code == 422

    prospective_features = feature_csv(parse_inputs(input_data), "ssr", columns,
                                       source=hashlib.sha256(input_data).hexdigest())
    enhanced = client.post("/api/business-forecasts",
                           data={"model_id": model_id, "model_name": "logistic_plus_ssr"},
                           files=[("file", ("proposals.csv", input_data)),
                                  ("feature_files", ("ssr.csv", prospective_features))])
    assert enhanced.status_code == 200, enhanced.text
    enhanced_id = enhanced.json()["id"]
    assert enhanced.json()["forecast"]["ai_feature_batches"]["ssr"]["sha256"] == hashlib.sha256(prospective_features).hexdigest()
    assert client.get(f"/api/business-forecasts/{enhanced_id}/files/features-ssr.csv").content == prospective_features

    outcomes = fictional_outcomes(input_data)
    reconciled = client.post(f"/api/business-forecasts/{forecast_id}/reconciliations",
                             files={"file": ("outcomes.csv", outcomes)})
    assert reconciled.status_code == 200, reconciled.text
    item = reconciled.json()
    report = item["report"]
    assert report["forecast_id"] == forecast["forecast"]["forecast_id"]
    assert report["forecast_sha256"] == forecast["forecast_sha256"]
    assert report["outcome_source_sha256"] == hashlib.sha256(outcomes).hexdigest()
    assert report["rows"] == 2
    assert report["prediction_interval_evaluation"]["row_coverage"] >= 0
    assert report["observed_marketing_ranking"]["compared_groups"] == 1
    assert item["business_import"] is None
    assert client.get("/api/business-reconciliations").json()[0]["id"] == item["id"]
    assert client.get(f"/api/business-reconciliations/{item['id']}").json() == item
    assert client.get(f"/api/business-reconciliations/{item['id']}/files/outcomes-original.csv").content == outcomes
    assert b"evaluation.json" in client.get(f"/api/business-reconciliations/{item['id']}/files/evaluation.sha256").content
    assert client.get(f"/api/business-reconciliations/{item['id']}/files/no.csv").status_code == 404
    assert client.post(f"/api/business-reconciliations/{uuid4()}/import").status_code == 404

    report_path = tmp_path / "business-reconciliations" / item["id"] / "evaluation.json"
    checksum_path = report_path.with_suffix(".sha256")
    original_checksum = checksum_path.read_bytes()
    checksum_path.unlink()
    legacy = client.get(f"/api/business-reconciliations/{item['id']}")
    assert legacy.status_code == 200
    assert legacy.json()["integrity_status"] == "legacy_recomputed_no_checksum"
    assert "evaluation.sha256" not in legacy.json()["files"]
    original_report = report_path.read_bytes()
    report_path.write_bytes(original_report.replace(b"exploratory_forecast_reconciliation", b"verified_forecast_reconciliation"))
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    report_path.write_bytes(original_report)
    checksum_path.write_bytes(original_checksum)

    imported_outcomes = client.post(f"/api/business-reconciliations/{item['id']}/import")
    assert imported_outcomes.status_code == 200, imported_outcomes.text
    assert imported_outcomes.json()["sha256"] == hashlib.sha256(outcomes).hexdigest()
    assert imported_outcomes.json()["row_count"] == 2
    assert imported_outcomes.json()["already_imported"] is False
    assert client.post(f"/api/business-reconciliations/{item['id']}/import").json()["already_imported"] is True
    assert client.get(f"/api/business-data/imports/{imported_outcomes.json()['sha256']}/raw").content == outcomes
    assert client.get(f"/api/business-reconciliations/{item['id']}").json()["business_import"]["row_count"] == 2

    prediction_path = tmp_path / "business-forecasts" / forecast_id / "predictions.csv"
    prediction_path.write_bytes(prediction_path.read_bytes() + b"changed")
    assert client.get(f"/api/business-forecasts/{forecast_id}").status_code == 409

    report_path.write_bytes(original_report + b"changed")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
    assert client.post(f"/api/business-reconciliations/{item['id']}/import").status_code == 409
    report_path.write_bytes(original_report)
    outcome_path = tmp_path / "business-reconciliations" / item["id"] / "outcomes-original.csv"
    outcome_path.write_bytes(outcomes + b"changed")
    assert client.get(f"/api/business-reconciliations/{item['id']}").status_code == 409
