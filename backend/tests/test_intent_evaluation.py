import io

import pytest
from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.intent_evaluation import evaluate


PREDICTIONS = b"id,p1,p2,p3,p4,p5\na,1,0,0,0,0\nb,1,0,0,0,0\n"
LABELS = b"id,count_1,count_2,count_3,count_4,count_5\nb,0,0,0,0,2\na,2,0,0,0,0\n"


def test_intent_distribution_metrics_join_by_stimulus_id():
    report = evaluate(PREDICTIONS, LABELS)
    assert report["stimuli"] == 2
    assert report["human_ratings"] == 4
    assert report["macro_wasserstein_1_to_5"] == pytest.approx(2)
    assert report["macro_ks_similarity"] == pytest.approx(0.5)
    assert report["items"][0]["wasserstein_1_to_5"] == 0
    assert report["items"][1]["wasserstein_1_to_5"] == 4
    assert report["macro_wasserstein_95pct_stimulus_bootstrap_interval"] == pytest.approx([0, 4])
    assert report["evaluation_status"] == "exploratory"


@pytest.mark.parametrize("predictions,labels,message", [
    (b"id,p1,p2,p3,p4,p5\na,0.8,0,0,0,0\n", b"id,count_1,count_2,count_3,count_4,count_5\na,1,0,0,0,0\n", "概率之和"),
    (b"id,p1,p2,p3,p4,p5\na,1,0,0,0,0\n", b"id,count_1,count_2,count_3,count_4,count_5\na,0,0,0,0,0\n", "至少有一份标签"),
    (b"id,p1,p2,p3,p4,p5\na,1,0,0,0,0\n", b"id,count_1,count_2,count_3,count_4,count_5\nb,1,0,0,0,0\n", "id 不一致"),
])
def test_intent_rejects_invalid_inputs(predictions, labels, message):
    with pytest.raises(ValueError, match=message):
        evaluate(predictions, labels)


def test_intent_api_persists_separate_files(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "intent.sqlite3")
    client = TestClient(app)
    response = client.post("/api/evaluations/intent/run", files={
        "predictions": ("probabilities.csv", io.BytesIO(PREDICTIONS), "text/csv"),
        "labels": ("human-counts.csv", io.BytesIO(LABELS), "text/csv"),
    })
    assert response.status_code == 200
    report = response.json()
    assert client.get(f"/api/evaluations/{report['id']}").json() == report
    with storage.connect() as db:
        saved = db.execute("SELECT predictions, labels FROM evaluations WHERE id = ?", (report["id"],)).fetchone()
    assert saved == (PREDICTIONS, LABELS)
