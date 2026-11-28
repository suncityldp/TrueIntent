from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.outcome_analysis import analyze


def saved_experiment():
    return {
        "id": "outcome-reconciliation-test", "created_at": "2026-11-01T00:00:00+00:00",
        "input": {"variants": [{"id": "A", "name": "价格"}, {"id": "B", "name": "服务"}]},
        "summary": {"variants": [
            {"id": "A", "name": "价格", "expected_intent_score": 4.0},
            {"id": "B", "name": "服务", "expected_intent_score": 3.0},
        ]},
    }


def outcome(variant_id, paid_users, **changes):
    return {
        "variant_id": variant_id, "data_source": "fictional-backend",
        "measurement_start": "2026-11-02", "measurement_end": "2026-11-08",
        "attribution_window": "7 天", "exposure_count": 100, "click_count": 10,
        "unique_visitors": 20, "paid_users": paid_users, **changes,
    }


def test_outcome_analysis_recomputes_after_revision_without_changing_old_version(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "outcomes.sqlite3")
    storage.save(saved_experiment())
    client = TestClient(app)
    locked = client.post("/api/experiments/outcome-reconciliation-test/lock").json()
    initial = client.get("/api/experiments/outcome-reconciliation-test/outcome-analysis").json()
    assert initial["status"] == "incomplete_outcomes"
    assert initial["prediction_lock_sha256"] == locked["snapshot_sha256"]

    first = client.post("/api/experiments/outcome-reconciliation-test/outcomes", json=outcome("A", 2)).json()
    assert client.get("/api/experiments/outcome-reconciliation-test/outcome-analysis").json()["status"] == "incomplete_outcomes"
    client.post("/api/experiments/outcome-reconciliation-test/outcomes", json=outcome("B", 4))
    report = client.get("/api/experiments/outcome-reconciliation-test/outcome-analysis").json()
    assert report["status"] == "descriptive_comparison"
    assert report["selected_by_intent"] == "A"
    assert report["observed_paid_rate_winners"] == ["B"]
    assert report["top_choice_matches_observed"] is False
    assert report["observed_decision_regret_percentage_points"] == 10
    assert report["pairwise_direction_correct"] == 0
    assert report["pairwise_direction_compared"] == 1
    assert report["prediction_error"] is None

    revised = client.post("/api/experiments/outcome-reconciliation-test/outcomes", json=outcome("A", 6)).json()
    updated = client.get("/api/experiments/outcome-reconciliation-test/outcome-analysis").json()
    assert updated["top_choice_matches_observed"] is True
    assert updated["observed_decision_regret_percentage_points"] == 0
    assert updated["observations"][0]["outcome_version_id"] == revised["outcome_version_id"]
    history = client.get("/api/experiments/outcome-reconciliation-test/outcomes/A/history").json()
    assert [row["outcome_version_id"] for row in history] == [first["outcome_version_id"], revised["outcome_version_id"]]


def test_outcome_analysis_suppresses_incomparable_or_unscored_rankings():
    result = saved_experiment()
    rows = [outcome("A", 2), outcome("B", 4, measurement_end="2026-11-09")]
    assert analyze(result, rows, None)["status"] == "incomparable_observed_scope"
    rows[1]["measurement_end"] = "2026-11-08"
    rows[1]["unique_visitors"] = 0
    rows[1]["paid_users"] = 0
    assert analyze(result, rows, None)["status"] == "missing_paid_denominator"
    rows[1]["unique_visitors"] = 20
    result["summary"]["variants"][1]["expected_intent_score"] = None
    assert analyze(result, rows, None)["status"] == "missing_intent_score"


def test_outcome_analysis_does_not_compare_changed_locked_snapshot():
    result = saved_experiment()
    rows = [outcome("A", 2), outcome("B", 4)]
    report = analyze(result, rows, {"snapshot_sha256": "old", "locked_at": "2026-11-01T00:00:00+00:00", "matches_current_snapshot": False})
    assert report["status"] == "prediction_snapshot_mismatch"
    assert "selected_by_intent" not in report


def test_outcome_analysis_does_not_choose_between_equal_intent_scores():
    result = saved_experiment()
    result["summary"]["variants"][1]["expected_intent_score"] = 4.0
    report = analyze(result, [outcome("A", 2), outcome("B", 4)], None)
    assert report["status"] == "intent_tie"
    assert "observed_decision_regret_percentage_points" not in report
