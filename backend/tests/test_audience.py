from fastapi.testclient import TestClient
import pytest

from marketbench.api import app
from marketbench.models import ExperimentInput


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
