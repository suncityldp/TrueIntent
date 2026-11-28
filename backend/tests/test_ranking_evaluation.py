import io

import pytest
from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.ranking_evaluation import evaluate


PREDICTIONS = b"id,choice\np1,A\np2,B\n"
LABELS = b"id,impressions_a,clicks_a,impressions_b,clicks_b\np2,100,10,100,20\np1,100,20,100,10\n"


def test_ranking_metrics_join_by_pair_id():
    report = evaluate(PREDICTIONS, LABELS)
    assert report["pairs"] == 2
    assert report["observed_pair_accuracy"] == 1
    assert report["macro_observed_regret_percentage_points"] == 0
    assert report["random_expected_regret_percentage_points"] == pytest.approx(5)
    assert report["regret_gain_vs_random_95pct_pair_bootstrap_interval_pp"] == pytest.approx([5, 5])
    assert report["evaluation_status"] == "exploratory"


@pytest.mark.parametrize("predictions,labels,message", [
    (b"id,choice\np1,C\np2,B\n", LABELS, "A 或 B"),
    (PREDICTIONS, b"id,impressions_a,clicks_a,impressions_b,clicks_b\np1,100,20,100,10\n", "id 不一致"),
    (PREDICTIONS, b"id,impressions_a,clicks_a,impressions_b,clicks_b\np1,100,120,100,10\np2,100,10,100,20\n", "点击不得超过曝光"),
])
def test_ranking_rejects_invalid_inputs(predictions, labels, message):
    with pytest.raises(ValueError, match=message):
        evaluate(predictions, labels)


def test_ranking_api_saves_raw_files_and_report(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "ranking.sqlite3")
    client = TestClient(app)
    response = client.post("/api/evaluations/ranking/run", files={
        "predictions": ("choices.csv", io.BytesIO(PREDICTIONS), "text/csv"),
        "labels": ("counts.csv", io.BytesIO(LABELS), "text/csv"),
    })
    assert response.status_code == 200
    report = response.json()
    assert client.get(f"/api/evaluations/{report['id']}").json() == report
    with storage.connect() as db:
        saved = db.execute("SELECT predictions, labels FROM evaluations WHERE id = ?", (report["id"],)).fetchone()
    assert saved == (PREDICTIONS, LABELS)
