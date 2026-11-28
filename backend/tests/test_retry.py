import asyncio
import json

import pytest

from fastapi.testclient import TestClient

from marketbench import api, storage
from marketbench.models import SimulationResponse
from marketbench.runner import RetryInputError, retry_failed, run

from test_workflow import experiment


class SelectiveClient:
    def __init__(self, fail_keys=()):
        self.fail_keys = set(fail_keys)
        self.called = []

    async def chat(self, system, user):
        prompt = json.loads(user)
        key = (prompt["消费者"]["id"], prompt["当前看到的营销方案"])
        self.called.append(key)
        if key in self.fail_keys:
            raise ValueError("模型临时返回无效内容")
        answer = SimulationResponse(
            natural_response="我想先了解商品。", selected_action="继续了解",
            recognized_benefits=[], misunderstood_benefits=[], purchase_motives=[], purchase_barriers=[],
            additional_information_needed=[],
        )
        return answer, {"choices": [{"message": {"content": answer.model_dump_json()}}], "usage": {"prompt_tokens": 8, "completion_tokens": 12}}

    async def embed(self, texts):
        return [[1.0, (index + 1) / 20] for index in range(len(texts))]


def test_retry_respects_total_chat_call_budget():
    payload = experiment().model_dump(by_alias=True)
    payload["provider"]["call_budget"] = 4
    configured = type(experiment()).model_validate(payload)
    original = asyncio.run(run(configured, SelectiveClient({("p2", "送装服务")})))
    with pytest.raises(RetryInputError, match="超过预算"):
        asyncio.run(retry_failed(original, configured.provider, SelectiveClient()))


def test_retry_only_failed_consumer_and_preserve_original_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "retry.sqlite3")
    configured = experiment()
    failing_key = ("p2", "送装服务")
    first_client = SelectiveClient({failing_key})
    original = asyncio.run(run(configured, first_client))
    assert original["summary"]["paired_persona_count"] == 1
    storage.save(original)

    retry_client = SelectiveClient()
    real_retry = retry_failed

    async def retry_with_client(saved, provider):
        return await real_retry(saved, provider, retry_client)

    monkeypatch.setattr(api, "retry_failed", retry_with_client)
    client = TestClient(api.app)
    response = client.post(f"/api/experiments/{original['id']}/retry-failed", json=configured.provider.model_dump())
    assert response.status_code == 200
    updated = response.json()
    assert retry_client.called == [failing_key]
    assert updated["summary"]["paired_persona_count"] == 2
    assert updated["retry_count"] == 1
    assert updated["resource_usage"]["chat_calls_attempted"] == 5
    assert updated["resource_usage"]["chat_calls_succeeded"] == 4
    assert updated["resource_usage"]["embedding_input_count"] == 14
    prior_success = next(row for row in original["records"] if row["status"] == "ok")
    assert next(row for row in updated["records"] if row["persona_id"] == prior_success["persona_id"] and row["variant_id"] == prior_success["variant_id"]) == prior_success
    retried = next(row for row in updated["records"] if row.get("attempts"))
    assert retried["status"] == "ok"
    assert retried["attempts"][0]["status"] == "failed"
    assert retried["attempts"][0]["error"] == "模型临时返回无效内容"
    assert storage.get(original["id"])["retry_count"] == 1
    assert client.post(f"/api/experiments/{original['id']}/retry-failed", json=configured.provider.model_dump()).status_code == 422
    assert client.post(f"/api/experiments/{original['id']}/lock").status_code == 200
    assert client.post(f"/api/experiments/{original['id']}/retry-failed", json=configured.provider.model_dump()).status_code == 409


def test_repeated_failure_keeps_history_without_recounting_prior_attempts():
    configured = experiment()
    failing_key = ("p2", "送装服务")
    original = asyncio.run(run(configured, SelectiveClient({failing_key})))
    still_failed = asyncio.run(retry_failed(original, configured.provider, SelectiveClient({failing_key})))
    assert still_failed["resource_usage"]["chat_calls_attempted"] == 5
    recovered = asyncio.run(retry_failed(still_failed, configured.provider, SelectiveClient()))
    assert recovered["resource_usage"]["chat_calls_attempted"] == 6
    assert recovered["resource_usage"]["chat_calls_succeeded"] == 4
    assert recovered["retry_count"] == 2
    row = next(item for item in recovered["records"] if item.get("attempts"))
    assert [attempt["status"] for attempt in row["attempts"]] == ["failed", "failed"]
    assert row["status"] == "ok"


def test_retry_after_all_chat_failures_embeds_new_anchors():
    configured = experiment()
    client = SelectiveClient({("p1", "2999 元"), ("p1", "送装服务"), ("p2", "2999 元"), ("p2", "送装服务")})
    original = asyncio.run(run(configured, client))
    assert original["anchor_vectors"] == []
    recovered = asyncio.run(retry_failed(original, configured.provider, SelectiveClient()))
    assert recovered["summary"]["paired_persona_count"] == 2
    assert len(recovered["anchor_vectors"]) == 2
    assert recovered["resource_usage"]["embedding_input_count"] == 14


def test_retry_does_not_replace_a_snapshot_locked_during_model_call(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "concurrent-lock.sqlite3")
    configured = experiment()
    original = asyncio.run(run(configured, SelectiveClient({("p2", "送装服务")})))
    storage.save(original)

    async def lock_during_retry(saved, provider):
        updated = await retry_failed(saved, provider, SelectiveClient())
        storage.lock_prediction(saved["id"])
        return updated

    monkeypatch.setattr(api, "retry_failed", lock_during_retry)
    response = TestClient(api.app).post(f"/api/experiments/{original['id']}/retry-failed", json=configured.provider.model_dump())
    assert response.status_code == 409
    assert storage.get(original["id"]) == json.loads(json.dumps(original))
    assert storage.get_prediction_lock(original["id"])["matches_current_snapshot"]
