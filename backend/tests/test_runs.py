import asyncio
import hashlib
import json

from fastapi.testclient import TestClient

from marketbench import runs, storage
from marketbench.api import app

from test_retry import SelectiveClient
from test_workflow import experiment


class PausedClient(SelectiveClient):
    def __init__(self):
        super().__init__()
        self.second_started = asyncio.Event()
        self.release = asyncio.Event()

    async def chat(self, system, user):
        if len(self.called) == 1:
            self.second_started.set()
            await self.release.wait()
        return await super().chat(system, user)


def test_run_api_rejects_work_above_chat_call_budget():
    payload = experiment().model_dump(by_alias=True)
    payload["provider"]["call_budget"] = 3
    response = TestClient(app).post("/api/runs", json=payload)
    assert response.status_code == 422
    assert "超过预算" in response.text


def test_run_offer_snapshot_tracks_effective_variant_facts(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "offers.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    original = experiment()
    first = runs.create(original)
    assert first["offer_snapshot_version"] == "effective-offers-v1"
    assert first["product_snapshot_version"] == "product-input-v1"
    assert first["input_snapshot_sha256"]
    assert first["cost"]["amount"] is None
    expected = {variant.id: {"final_price": original.product.final_price, "benefits": original.product.benefits} for variant in original.variants}
    canonical = json.dumps(expected, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert first["offer_snapshot_sha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    payload = original.model_dump(by_alias=True)
    payload["variants"][1]["offer"] = {"final_price": 2599, "benefits": "免费送装"}
    changed = type(original).model_validate(payload)
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "changed.sqlite3")
    second = runs.create(changed)
    assert second["product_snapshot_sha256"] == first["product_snapshot_sha256"]
    assert second["offer_snapshot_sha256"] != first["offer_snapshot_sha256"]
    assert second["input_snapshot_sha256"] != first["input_snapshot_sha256"]
    assert storage.get_run(second["id"])["offer_snapshot_sha256"] == second["offer_snapshot_sha256"]


def test_unfinished_run_list_finds_interrupted_without_exposing_input(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "history.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    created = runs.create(experiment())
    storage.recover_interrupted_runs()
    response = TestClient(app).get("/api/runs")
    assert response.status_code == 200
    assert response.json() == [{
        "id": created["id"], "created_at": created["created_at"], "product": "空调",
        "status": "interrupted", "completed": 0, "total": 4,
        "error": "服务中断；已完成的消费者响应已保存，可提交原模型配置继续",
    }]
    storage.update_run(created["id"], lambda payload: payload.update(status="completed"))
    assert TestClient(app).get("/api/runs").json() == []


def test_running_records_survive_interruption_and_resume_without_recalling_success(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "runs.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    configured = experiment()
    created = runs.create(configured)
    assert created["status"] == "running"

    async def exercise():
        first_client = PausedClient()
        task = asyncio.create_task(runs.execute(created["id"], configured.provider, first_client, claimed=True))
        await first_client.second_started.wait()
        partial = storage.get_run(created["id"])
        assert partial["completed"] == 1
        assert partial["records"][0]["status"] == "ok"
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        storage.recover_interrupted_runs()
        interrupted = storage.get_run(created["id"])
        assert interrupted["status"] == "interrupted"
        assert interrupted["completed"] == 1
        storage.claim_run(created["id"])
        remaining_client = SelectiveClient()
        await runs.execute(created["id"], configured.provider, remaining_client, claimed=True)
        assert len(remaining_client.called) == 3
        finished = storage.get_run(created["id"])
        assert finished["status"] == "completed"
        assert finished["completed"] == 4
        result = storage.get(created["id"])
        assert finished["input_snapshot_sha256"] == result["input_snapshot_sha256"]
        assert finished["cost"] == result["cost"]
        assert result["summary"]["paired_persona_count"] == 2
        assert result["resource_usage"]["chat_calls_attempted"] == 4
        assert result["records"][0]["raw_model_response"] == partial["records"][0]["raw_model_response"]

    asyncio.run(exercise())


def test_cancel_saves_inflight_response_and_stops_before_next_call(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "cancel.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    configured = experiment()
    created = runs.create(configured)

    async def exercise():
        client = PausedClient()
        task = asyncio.create_task(runs.execute(created["id"], configured.provider, client, claimed=True))
        await client.second_started.wait()
        requested = runs.cancel(created["id"])
        assert requested["cancel_requested"]
        client.release.set()
        await task
        saved = storage.get_run(created["id"])
        assert saved["status"] == "cancelled"
        assert saved["completed"] == 2
        assert len(client.called) == 2
        assert storage.get(created["id"]) is None

    asyncio.run(exercise())


def test_parallel_cancel_saves_both_inflight_responses(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "parallel-cancel.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    payload = experiment().model_dump(by_alias=True)
    payload["provider"]["max_concurrency"] = 2
    configured = type(experiment()).model_validate(payload)
    created = runs.create(configured)
    assert created["input"]["provider"]["max_concurrency"] == 2

    class ParallelClient(SelectiveClient):
        def __init__(self):
            super().__init__()
            self.started = 0
            self.both_started = asyncio.Event()
            self.release = asyncio.Event()

        async def chat(self, system, user):
            self.started += 1
            if self.started == 2:
                self.both_started.set()
            await self.release.wait()
            return await super().chat(system, user)

    async def exercise():
        client = ParallelClient()
        task = asyncio.create_task(runs.execute(created["id"], configured.provider, client, claimed=True))
        await asyncio.wait_for(client.both_started.wait(), 2)
        assert storage.get_run(created["id"])["completed"] == 0
        runs.cancel(created["id"])
        client.release.set()
        await task
        saved = storage.get_run(created["id"])
        assert saved["status"] == "cancelled"
        assert saved["completed"] == 2
        assert len(client.called) == 2

    asyncio.run(exercise())


def test_embedding_failure_preserves_chat_records_and_resume_skips_chat(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "embedding.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    configured = experiment()
    created = runs.create(configured)

    class BrokenEmbeddingClient(SelectiveClient):
        async def embed(self, texts):
            raise ValueError("向量服务暂不可用")

    async def exercise():
        await runs.execute(created["id"], configured.provider, BrokenEmbeddingClient(), claimed=True)
        failed = storage.get_run(created["id"])
        assert failed["status"] == "failed"
        assert failed["finished_at"] is not None
        assert failed["failure_summary"]["run_error"] == "向量服务暂不可用"
        assert failed["completed"] == 4
        assert len(failed["records"]) == 4
        assert storage.get(created["id"]) is None
        storage.claim_run(created["id"])
        resumed = SelectiveClient()
        await runs.execute(created["id"], configured.provider, resumed, claimed=True)
        assert resumed.called == []
        assert storage.get_run(created["id"])["status"] == "completed"
        assert storage.get_run(created["id"])["failure_summary"] == {"failed_chat_records": 0}
        assert storage.get(created["id"])["summary"]["paired_persona_count"] == 2

    asyncio.run(exercise())


def test_failed_chat_record_is_saved_and_final_pairing_excludes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "failed-chat.sqlite3")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)
    configured = experiment()
    created = runs.create(configured)

    async def exercise():
        await runs.execute(created["id"], configured.provider, SelectiveClient({("p2", "送装服务")}), claimed=True)
        snapshot = storage.get_run(created["id"])
        assert snapshot["status"] == "completed"
        assert snapshot["completed"] == 4
        assert sum(record["status"] == "failed" for record in snapshot["records"]) == 1
        assert snapshot["failure_summary"] == {"failed_chat_records": 1}
        result = storage.get(created["id"])
        assert result["summary"]["paired_persona_count"] == 1
        assert result["resource_usage"]["chat_calls_succeeded"] == 3

    asyncio.run(exercise())
