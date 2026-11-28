import io

import pytest
from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.uplift_evaluation import evaluate


PREDICTIONS = b"id,choice\na,1\nb,0\nc,1\nd,0\n"
LABELS = b"id,treatment,outcome,propensity\nd,1,1,0.5\nb,0,1,0.5\na,1,1,0.5\nc,0,0,0.5\n"


def test_randomized_policy_value_joins_by_unit_id():
    report = evaluate(PREDICTIONS, LABELS)
    assert report["units"] == 4
    assert report["assigned_treatment"] == 2
    assert report["policy_value"] == pytest.approx(1)
    assert report["all_control_value"] == pytest.approx(0.5)
    assert report["all_treatment_value"] == pytest.approx(1)
    assert report["policy_minus_all_control_percentage_points"] == pytest.approx(50)
    assert len(report["policy_minus_all_control_95pct_unit_bootstrap_interval_pp"]) == 2
    assert report["evaluation_status"] == "exploratory"


def test_policy_value_uses_row_specific_assignment_probability():
    labels = LABELS.replace(b"a,1,1,0.5", b"a,1,1,0.25")
    report = evaluate(PREDICTIONS, labels)
    assert report["policy_value"] == pytest.approx(1.5)
    assert report["all_control_value"] == pytest.approx(0.5)
    assert report["policy_minus_all_control_percentage_points"] == pytest.approx(100)


@pytest.mark.parametrize("predictions,labels,message", [
    (b"id,choice\na,2\nb,0\n", b"id,treatment,outcome,propensity\na,1,1,0.5\nb,0,0,0.5\n", "choice 必须"),
    (b"id,choice\na,1\nb,0\n", b"id,treatment,outcome,propensity\na,1,1,1\nb,0,0,0.5\n", "严格介于"),
    (b"id,choice\na,1\nb,0\n", b"id,treatment,outcome,propensity\na,1,1,0.5\nb,1,0,0.5\n", "同时包含"),
    (b"id,choice\na,1\n", b"id,treatment,outcome,propensity\nb,1,1,0.5\n", "id 不一致"),
])
def test_uplift_rejects_invalid_inputs(predictions, labels, message):
    with pytest.raises(ValueError, match=message):
        evaluate(predictions, labels)


def test_uplift_api_persists_original_files(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "uplift.sqlite3")
    client = TestClient(app)
    response = client.post("/api/evaluations/uplift/run", files={
        "predictions": ("choices.csv", io.BytesIO(PREDICTIONS), "text/csv"),
        "labels": ("outcomes.csv", io.BytesIO(LABELS), "text/csv"),
    })
    assert response.status_code == 200
    report = response.json()
    assert client.get(f"/api/evaluations/{report['id']}").json() == report
    with storage.connect() as db:
        saved = db.execute("SELECT predictions, labels FROM evaluations WHERE id = ?", (report["id"],)).fetchone()
    assert saved == (PREDICTIONS, LABELS)
