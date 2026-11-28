import csv
import hashlib
import json
from io import StringIO
from uuid import uuid4

from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.aggregate_evaluation import evaluate
from marketbench.api import app
from test_business_features import feature_csv
from test_business_training import synthetic_rows


def test_business_model_workbench_trains_lists_and_verifies_frozen_holdout(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "marketbench.sqlite3")
    rows = synthetic_rows()
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    source = output.getvalue().encode()
    client = TestClient(app)
    imported = client.post("/api/business-data/imports", files={"file": ("synthetic.csv", source)})
    assert imported.status_code == 200, imported.text
    checksum = imported.json()["sha256"]
    assert checksum == hashlib.sha256(source).hexdigest()

    features = feature_csv(rows, "ssr", {"ssr_p1": 0.1, "ssr_p2": 0.2, "ssr_p3": 0.4,
                                         "ssr_p4": 0.2, "ssr_p5": 0.1}, source=checksum)
    trained = client.post("/api/business-models/train",
                          data={"import_sha256": checksum, "split": "sku", "calibration": "none"},
                          files={"feature_files": ("ssr.csv", features)})
    assert trained.status_code == 200, trained.text
    summary = trained.json()
    model_id = summary["id"]
    assert summary["manifest"]["source_sha256"] == checksum
    assert summary["manifest"]["evaluation_status"] == "exploratory"
    assert "logistic_plus_ssr" in summary["holdout_evaluations"]
    assert client.get("/api/business-models").json()[0]["id"] == model_id
    assert client.get(f"/api/business-models/{model_id}").json() == summary

    labels = client.get(f"/api/business-models/{model_id}/files/test-labels.csv").content
    assert client.get(f"/api/business-models/{model_id}/files/features-ssr.csv").content == features
    predictions = client.get(f"/api/business-models/{model_id}/files/logistic_plus_ssr-predictions.csv").content
    report = evaluate(predictions, labels)
    assert report["metrics"] == summary["holdout_evaluations"]["logistic_plus_ssr"]["metrics"]
    assert client.get(f"/api/business-models/{model_id}/files/unknown.csv").status_code == 404
    assert client.get(f"/api/business-models/{uuid4()}").status_code == 404
    assert client.post("/api/business-models/train", data={"import_sha256": "missing", "split": "sku"}).status_code == 422

    summary_path = tmp_path / "business-models" / model_id / "summary.json"
    changed_summary = json.loads(summary_path.read_text(encoding="utf-8"))
    changed_summary["holdout_evaluations"]["logistic_plus_ssr"]["metrics"]["log_loss_per_visitor"] = 9
    summary_path.write_text(json.dumps(changed_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    assert client.get(f"/api/business-models/{model_id}").status_code == 409
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    feature_path = tmp_path / "business-models" / model_id / "features-ssr.csv"
    feature_path.write_bytes(features + b"modified")
    assert client.get(f"/api/business-models/{model_id}").status_code == 409
    feature_path.write_bytes(features)
    model_path = tmp_path / "business-models" / model_id / "models.joblib"
    model_path.write_bytes(model_path.read_bytes() + b"modified")
    assert client.get(f"/api/business-models/{model_id}").status_code == 409
