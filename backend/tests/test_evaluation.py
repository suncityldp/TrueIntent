import hashlib
import io
import math

import pytest
from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.evaluation import evaluate


PREDICTIONS = b"id,probability,baseline_probability\na,0.9,0.5\nb,0.2,0.5\nc,0.8,0.5\nd,0.1,0.5\n"
LABELS = b"id,label\nd,0\nb,0\na,1\nc,1\n"


def test_independent_binary_metrics_join_by_id_and_paired_gain():
    report = evaluate(PREDICTIONS, LABELS)
    assert report["rows"] == 4
    assert report["positive_rows"] == 2
    assert report["prediction_sha256"] == hashlib.sha256(PREDICTIONS).hexdigest()
    assert report["metrics"]["brier_score"] == pytest.approx(0.025)
    assert report["metrics"]["roc_auc"] == 1
    assert report["baseline_metrics"]["log_loss"] == pytest.approx(math.log(2))
    assert report["log_loss_gain_vs_baseline"] > 0
    assert report["paired_bootstrap_95pct_interval"][0] > 0
    assert report["evaluation_status"] == "exploratory"


@pytest.mark.parametrize("predictions,labels,message", [
    (b"id,probability\na,0.2\na,0.3\n", b"id,label\na,0\n", "id 必须唯一"),
    (b"id,probability\na,0.2\n", b"id,label\nb,0\n", "id 不一致"),
    (b"id,probability\na,NaN\n", b"id,label\na,0\n", "有限概率"),
    (b"id,probability\na,0.2\n", b"id,label\na,2\n", "0 或 1"),
])
def test_rejects_invalid_evaluation_inputs(predictions, labels, message):
    with pytest.raises(ValueError, match=message):
        evaluate(predictions, labels)


def test_api_persists_source_files_and_report(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "evaluation.sqlite3")
    client = TestClient(app)
    response = client.post("/api/evaluations/run", files={
        "predictions": ("predictions.csv", io.BytesIO(PREDICTIONS), "text/csv"),
        "labels": ("labels.csv", io.BytesIO(LABELS), "text/csv"),
    })
    assert response.status_code == 200
    report = response.json()
    assert client.get(f"/api/evaluations/{report['id']}").json() == report
    with storage.connect() as db:
        saved = db.execute("SELECT predictions, labels FROM evaluations WHERE id = ?", (report["id"],)).fetchone()
    assert saved == (PREDICTIONS, LABELS)
    assert client.get("/api/evaluations/missing").status_code == 404
