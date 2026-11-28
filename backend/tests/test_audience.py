import asyncio

from fastapi.testclient import TestClient
import pytest

from marketbench import runs, storage
from marketbench.api import app
from marketbench.models import ExperimentInput
from test_retry import SelectiveClient


def panel():
    return [
        {"id": f"p{i}", "segment": segment, "need": "换新", "budget": 3000, "weight": 1, "attributes": {"age_group": age}}
        for i, (segment, age) in enumerate((("A", "young"), ("A", "old"), ("B", "young"), ("B", "old")), 1)
    ]


def test_ipf_matches_two_margins_and_keeps_source_in_experiment():
    request = {"personas": panel(), "margins": {"segment": {"A": 0.6, "B": 0.4}, "age_group": {"young": 0.3, "old": 0.7}}, "source": "用户调查表", "population_scope": "目标家电用户"}
    response = TestClient(app).post("/api/audiences/calibrate", json=request)
    assert response.status_code == 200
    result = response.json()
    assert result["metadata"]["algorithm_version"] == "ipf-v1"
    assert result["metadata"]["max_abs_margin_error"] <= 1e-7
    assert result["metadata"]["effective_sample_size"] <= 4
    assert sum(persona["weight"] for persona in result["personas"]) == 1.0
    assert all(persona["weight"] > 0 and persona["attributes"]["age_group"] for persona in result["personas"])
    for field, target in request["margins"].items():
        for category, share in target.items():
            assert abs(result["achieved_margins"][field][category] - share) <= 1e-7
    experiment = ExperimentInput.model_validate({
        "product": {"title": "空调", "description": "演示", "final_price": 3000},
        "variants": [{"id": "a", "name": "A", "copy": "A"}, {"id": "b", "name": "B", "copy": "B"}],
        "personas": result["personas"], "audience_calibration": result["metadata"],
        "provider": {"base_url": "http://localhost:1234/v1", "chat_model": "test", "embedding_model": "test"},
    })
    assert experiment.audience_calibration.source == "用户调查表"
    altered = experiment.model_dump(by_alias=True)
    altered["personas"][0]["weight"] = 0.8
    with pytest.raises(ValueError, match="不一致"):
        ExperimentInput.model_validate(altered)


def test_ipf_rejects_unsupported_and_incompatible_margins():
    client = TestClient(app)
    request = {"personas": panel(), "margins": {"segment": {"A": 0.6, "C": 0.4}}, "source": "调查", "population_scope": "目标人群"}
    assert client.post("/api/audiences/calibrate", json=request).status_code == 422
    request["personas"] = [panel()[0], panel()[3]]
    request["margins"] = {"segment": {"A": 0.7, "B": 0.3}, "age_group": {"young": 0.3, "old": 0.7}}
    response = client.post("/api/audiences/calibrate", json=request)
    assert response.status_code == 422
    assert "不相容" in response.json()["detail"]


def test_weighted_panel_sampling_reproduces_and_records_source(tmp_path, monkeypatch):
    client = TestClient(app)
    request = {"personas": panel(), "count": 12, "seed": 17}
    first = client.post("/api/audiences/sample", json=request)
    assert first.status_code == 200
    sampled = first.json()
    assert client.post("/api/audiences/sample", json=request).json() == sampled
    assert client.post("/api/audiences/sample", json={**request, "seed": 18}).json()["metadata"]["selected_indices"] != sampled["metadata"]["selected_indices"]
    assert len(sampled["personas"]) == 12
    assert len({persona["id"] for persona in sampled["personas"]}) == 12
    assert all(persona["weight"] == 1 / 12 for persona in sampled["personas"])
    assert sampled["metadata"]["source_personas"][0]["id"] == "p1"
    assert sampled["metadata"]["algorithm_version"] == "weighted-bootstrap-v1"

    experiment = {
        "product": {"title": "空调", "description": "演示", "final_price": 3000},
        "variants": [{"id": "a", "name": "A", "copy": "A"}, {"id": "b", "name": "B", "copy": "B"}],
        "personas": sampled["personas"], "audience_sampling": sampled["metadata"],
        "provider": {"base_url": "http://localhost:1234/v1", "chat_model": "test", "embedding_model": "test"},
    }
    configured = ExperimentInput.model_validate(experiment)
    assert configured.audience_sampling.seed == 17
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "sampled.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    created = runs.create(configured)
    assert created["audience_version"] == "weighted-bootstrap-v1"
    saved = storage.get_run(created["id"])
    assert saved["input"]["audience_sampling"]["source_panel_sha256"] == sampled["metadata"]["source_panel_sha256"]
    assert saved["input"]["audience_sampling"]["selected_indices"] == sampled["metadata"]["selected_indices"]
    fake_model = SelectiveClient()
    asyncio.run(runs.execute(created["id"], configured.provider, fake_model, claimed=True))
    finished = storage.get_run(created["id"])
    assert finished["status"] == "completed"
    assert finished["completed"] == 24
    assert storage.get(created["id"])["summary"]["paired_persona_count"] == 12
    assert len(fake_model.called) == 24
    experiment["personas"][0]["budget"] = 1
    with pytest.raises(ValueError, match="抽样结果不一致"):
        ExperimentInput.model_validate(experiment)


def test_weighted_panel_sampling_rejects_duplicate_source_ids():
    duplicate = [panel()[0], panel()[0]]
    assert TestClient(app).post("/api/audiences/sample", json={"personas": duplicate, "count": 2, "seed": 1}).status_code == 422
