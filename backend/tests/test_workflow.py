import asyncio
import json
from pathlib import Path

import numpy as np
import httpx
import pytest
from fastapi.testclient import TestClient

from marketbench import storage
from marketbench.api import app
from marketbench.baseline import evaluate, train_and_evaluate
from marketbench.models import ExperimentInput, SimulationResponse
from marketbench.provider import ModelClient
from marketbench.runner import retry_failed, run, summarize
from marketbench.ssr import score
from marketbench.uci_artifact import save as save_uci_artifact


def experiment():
    return ExperimentInput.model_validate({
        "product": {"title": "空调", "description": "1.5 匹", "final_price": 2999},
        "variants": [{"id": "A", "name": "价格", "copy": "2999 元"}, {"id": "B", "name": "服务", "copy": "送装服务"}],
        "personas": [{"id": "p1", "segment": "刚需", "need": "换空调", "budget": 3500, "weight": 2}, {"id": "p2", "segment": "观望", "need": "暂时看看", "budget": 2500, "weight": 1}],
        "provider": {"base_url": "http://127.0.0.1:1234/v1", "chat_model": "mock-chat", "embedding_model": "mock-embed", "api_key": "secret"},
    })


def test_experiment_rejects_nonfinite_price_and_budget():
    payload = experiment().model_dump(by_alias=True)
    payload["product"]["final_price"] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        ExperimentInput.model_validate(payload)
    payload["product"]["final_price"] = 2999
    payload["personas"][0]["budget"] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        ExperimentInput.model_validate(payload)


def test_run_call_budget_and_request_timeout():
    payload = experiment().model_dump(by_alias=True)
    payload["provider"].update(call_budget=3, max_concurrency=2, request_timeout_seconds=45)
    with pytest.raises(ValueError, match="超过预算"):
        ExperimentInput.model_validate(payload)
    payload["provider"]["call_budget"] = 4
    configured = ExperimentInput.model_validate(payload)
    client = ModelClient(configured.provider)
    assert client.client.timeout.read == 45
    assert configured.provider.max_concurrency == 2


def test_variant_offer_changes_only_its_product_facts_and_survives_replay(tmp_path, monkeypatch):
    payload = experiment().model_dump(by_alias=True)
    payload["product"]["benefits"] = "免费送装"
    payload["variants"][1]["offer"] = {"final_price": 2599, "benefits": "免费送装及拆旧"}
    configured = ExperimentInput.model_validate(payload)
    result = asyncio.run(run(configured, FakeClient()))
    prompts = {record["variant_id"]: json.loads(record["prompt"]) for record in result["records"] if record["persona_id"] == "p1"}
    assert prompts["A"]["商品事实"]["final_price"] == 2999
    assert prompts["A"]["商品事实"]["benefits"] == "免费送装"
    assert prompts["B"]["商品事实"]["final_price"] == 2599
    assert prompts["B"]["商品事实"]["benefits"] == "免费送装及拆旧"
    assert result["input"]["variants"][1]["offer"] == payload["variants"][1]["offer"]
    assert result["summary"]["paired_persona_count"] == 2
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "offers.sqlite3")
    storage.save(result)
    stored = storage.get(result["id"])
    replayed = asyncio.run(run(ExperimentInput.model_validate(stored["input"]), FakeClient()))
    replayed_prompts = {record["variant_id"]: json.loads(record["prompt"]) for record in replayed["records"] if record["persona_id"] == "p1"}
    assert replayed_prompts == prompts
    assert replayed["summary"] == result["summary"]
    payload["variants"][1]["offer"]["final_price"] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        ExperimentInput.model_validate(payload)


def test_ssr_matches_official_formula_and_temperature():
    response = [1.0, 0.0]
    anchors = [[[0.0, 1.0], [0.5, 0.5], [1.0, 0.0], [0.8, 0.2], [-1.0, 0.0]]]
    vectors = np.asarray(anchors[0])
    similarity = (1 + vectors[:, 0] / np.linalg.norm(vectors, axis=1)) / 2
    numerator = similarity - similarity.min()
    numerator[np.argmin(similarity)] += 1e-6
    expected = numerator / numerator.sum()
    actual = score(response, anchors)
    np.testing.assert_allclose(actual["intent_distribution"], expected)
    scaled = score(response, anchors, temperature=0.5)
    expected_scaled = expected ** 2 / (expected ** 2).sum()
    np.testing.assert_allclose(scaled["intent_distribution"], expected_scaled)
    with pytest.raises(ValueError, match="不能为零"):
        score([0, 0], anchors)


def test_pairing_excludes_incomplete_persona():
    e = experiment()
    records = [
        {"persona_id": "p1", "variant_id": v, "status": "ok", "ssr": {"intent_distribution": [0, 0, 1, 0, 0]}, "response": {"purchase_barriers": []}}
        for v in ["A", "B"]
    ]
    records.append({"persona_id": "p2", "variant_id": "A", "status": "failed"})
    summary = summarize(records, e)
    assert summary["paired_persona_count"] == 1
    assert summary["paired_weight"] == 2
    assert summary["pairing_diagnostics"]["paired_weight_fraction"] == pytest.approx(2 / 3)
    assert summary["pairing_diagnostics"]["by_segment"] == [
        {"segment": "刚需", "total_count": 1, "paired_count": 1, "total_weight": 2.0, "paired_weight": 2.0, "paired_weight_fraction": 1.0},
        {"segment": "观望", "total_count": 1, "paired_count": 0, "total_weight": 1.0, "paired_weight": 0.0, "paired_weight_fraction": 0.0},
    ]
    assert all(v["expected_intent_score"] == 3 for v in summary["variants"])


class FakeClient:
    async def chat(self, system, user):
        prompt = json.loads(user)
        good = prompt["消费者"]["id"] == "p1"
        response = SimulationResponse(
            natural_response="我有需要，可以考虑。" if good else "我暂时不需要。",
            selected_action="加购" if good else "退出",
            recognized_benefits=[], misunderstood_benefits=[], purchase_motives=[], purchase_barriers=["预算"], additional_information_needed=[],
        )
        return response, {"choices": [{"message": {"content": response.model_dump_json()}}], "usage": {"prompt_tokens": 20, "completion_tokens": 10}}

    async def embed(self, texts):
        assert len(texts) == 14
        return [[1.0, (i + 1) / 20] for i in range(len(texts))]


def test_run_save_and_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "marketbench.sqlite3")
    result = asyncio.run(run(experiment(), FakeClient()))
    assert len(result["records"]) == 4
    assert result["summary"]["paired_persona_count"] == 2
    assert result["resource_usage"]["chat_calls_attempted"] == 4
    assert result["resource_usage"]["chat_calls_succeeded"] == 4
    assert result["resource_usage"]["chat_prompt_tokens_reported"] == 80
    assert result["resource_usage"]["chat_completion_tokens_reported"] == 40
    assert result["resource_usage"]["embedding_input_count"] == 14
    assert len({record["model_response_cache_key"] for record in result["records"]}) == 4
    assert all(record["response_origin"] == "new_model_call" for record in result["records"])
    assert result["input_snapshot_sha256"]
    assert result["cost"] == {"amount": None, "currency": None, "status": "provider_cost_not_reported"}
    assert all("chat_latency_seconds" in record for record in result["records"])
    assert result["prompt_version"] == "zh-consumer-stimulus-v2"
    prompts = {(record["persona_id"], record["variant_id"]): json.loads(record["prompt"]) for record in result["records"]}
    assert prompts[("p1", "A")]["当前看到的营销方案"] == "2999 元"
    assert prompts[("p1", "B")]["当前看到的营销方案"] == "送装服务"
    assert set(prompts[("p1", "A")]) == set(prompts[("p1", "B")])
    assert "api_key" not in result["input"]["provider"]
    assert "embedding_api_key" not in result["input"]["provider"]
    storage.save(result)
    client = TestClient(app)
    assert client.get(f"/api/experiments/{result['id']}").status_code == 200
    lock_path = f"/api/experiments/{result['id']}/lock"
    lock = client.post(lock_path).json()
    assert len(lock["snapshot_sha256"]) == 64
    assert lock["matches_current_snapshot"] is True
    assert client.post(lock_path).json() == lock
    assert client.get(f"/api/experiments/{result['id']}").json()["prediction_lock"] == lock
    replayed = client.post(f"/api/experiments/{result['id']}/replay").json()
    assert replayed["summary"] == result["summary"]
    assert replayed["prediction_lock"] == lock
    assert replayed["replay_execution"] == {"new_chat_calls": 0, "new_embedding_calls": 0, "verified_cache_keys": 4, "historical_unkeyed_records": 0}
    outcome = {
        "variant_id": "A", "data_source": "测试后台", "measurement_start": "2026-11-01",
        "measurement_end": "2026-11-07", "attribution_window": "7 天", "exposure_count": 100,
        "click_count": 10, "unique_visitors": 20, "paid_users": 2,
        "assigned_users": 100, "assignment_unit": "用户",
    }
    first = client.post(f"/api/experiments/{result['id']}/outcomes", json=outcome)
    assert first.status_code == 200
    assert first.json()["outcome_version_id"]
    loaded = client.get(f"/api/experiments/{result['id']}").json()
    assert loaded["outcomes"][0]["material_snapshot_id"] == result["id"]

    assert loaded["outcomes"][0]["prediction_lock_sha256"] == lock["snapshot_sha256"]
    assert loaded["outcomes"][0]["paid_users"] == 2
    assert loaded["outcomes"][0]["assigned_users"] == 100
    correction = client.post(f"/api/experiments/{result['id']}/outcomes", json={**outcome, "paid_users": 3})
    assert correction.status_code == 200
    history = client.get(f"/api/experiments/{result['id']}/outcomes/A/history").json()
    assert [version["paid_users"] for version in history] == [2, 3]
    assert history[0]["outcome_version_id"] != history[1]["outcome_version_id"]
    assert client.get(f"/api/experiments/{result['id']}").json()["outcomes"][0]["paid_users"] == 3
    assert client.post(f"/api/experiments/{result['id']}/outcomes", json={**outcome, "paid_users": 21}).status_code == 422
    assert client.post(f"/api/experiments/{result['id']}/outcomes", json={**outcome, "assignment_unit": None}).status_code == 422
    assert len(client.get(f"/api/experiments/{result['id']}/outcomes/A/history").json()) == 2
    assert client.post(lock_path).json() == lock


def test_replay_checks_response_key_and_accepts_older_unkeyed_records(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "replay-key.sqlite3")
    changed = asyncio.run(run(experiment(), FakeClient()))
    changed["records"][0]["prompt"] += " changed"
    storage.save(changed)
    response = TestClient(app).post(f"/api/experiments/{changed['id']}/replay")
    assert response.status_code == 409
    assert "缓存键不匹配" in response.text

    legacy = asyncio.run(run(experiment(), FakeClient()))
    del legacy["input_snapshot_sha256"]
    for record in legacy["records"]:
        del record["model_response_cache_key"]
        del record["model_response_cache_key_version"]
    storage.save(legacy)
    replayed = TestClient(app).post(f"/api/experiments/{legacy['id']}/replay")
    assert replayed.status_code == 200
    assert replayed.json()["replay_execution"]["historical_unkeyed_records"] == 4


def test_prediction_cannot_be_locked_after_outcome(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "late-lock.sqlite3")
    result = asyncio.run(run(experiment(), FakeClient()))
    storage.save(result)
    client = TestClient(app)
    outcome = {
        "variant_id": "A", "data_source": "测试后台", "measurement_start": "2026-11-01",
        "measurement_end": "2026-11-07", "attribution_window": "7 天", "exposure_count": 100,
        "click_count": 10, "unique_visitors": 20, "paid_users": 2,
    }
    assert client.post(f"/api/experiments/{result['id']}/outcomes", json=outcome).status_code == 200
    assert client.post(f"/api/experiments/{result['id']}/lock").status_code == 422
    assert client.get(f"/api/experiments/{result['id']}").json()["prediction_lock"] is None


def test_prediction_lock_detects_changed_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "lock-integrity.sqlite3")
    result = asyncio.run(run(experiment(), FakeClient()))
    storage.save(result)
    client = TestClient(app)
    path = f"/api/experiments/{result['id']}"
    receipt = client.post(f"{path}/lock").json()
    changed = {**result, "summary": {**result["summary"], "status": "altered"}}
    with storage.connect() as db:
        db.execute("UPDATE experiments SET payload = ? WHERE id = ?", (json.dumps(changed, ensure_ascii=False), result["id"]))
    assert client.get(path).json()["prediction_lock"] == {**receipt, "matches_current_snapshot": False}
    outcome = {
        "variant_id": "A", "data_source": "测试后台", "measurement_start": "2026-11-01",
        "measurement_end": "2026-11-07", "attribution_window": "7 天", "exposure_count": 100,
        "click_count": 10, "unique_visitors": 20, "paid_users": 2,
    }
    assert client.post(f"{path}/outcomes", json=outcome).status_code == 409


def test_legacy_outcome_is_preserved_when_corrected(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "legacy.sqlite3")
    result = asyncio.run(run(experiment(), FakeClient()))
    storage.save(result)
    legacy = {
        "variant_id": "A", "data_source": "旧系统", "measurement_start": "2026-11-01",
        "measurement_end": "2026-11-07", "attribution_window": "7 天", "exposure_count": 100,
        "click_count": 10, "unique_visitors": 20, "paid_users": 2,
    }
    with storage.connect() as db:
        db.execute("INSERT INTO outcomes VALUES (?, ?, ?)", (result["id"], "A", json.dumps(legacy, ensure_ascii=False)))
    client = TestClient(app)
    path = f"/api/experiments/{result['id']}/outcomes/A/history"
    assert client.get(path).json()[0]["history_status"] == "legacy_unversioned"
    assert client.post(f"/api/experiments/{result['id']}/outcomes", json={**legacy, "paid_users": 3}).status_code == 200
    history = client.get(path).json()
    assert [version["paid_users"] for version in history] == [2, 3]
    assert history[0]["history_status"] == "legacy_unversioned"
    assert history[0]["saved_at"] is None


def test_same_copy_has_same_consumer_stimulus_despite_internal_labels():
    configured = experiment()
    configured.variants[1].marketing_copy = configured.variants[0].marketing_copy
    result = asyncio.run(run(configured, FakeClient()))
    prompts = {record["variant_id"]: record["prompt"] for record in result["records"] if record["persona_id"] == "p1"}
    assert prompts["A"] == prompts["B"]


def test_uci_baseline_real_file():
    path = Path(__file__).resolve().parents[2] / "data" / "uci" / "online_shoppers_intention.csv"
    if not path.exists():
        pytest.skip("UCI CSV not downloaded")
    result = evaluate(path.read_bytes())
    assert result["rows"] == 12330
    assert "PageValues" in result["excluded_columns"]
    assert result["logistic_regression"]["log_loss"] < result["historical_frequency"]["log_loss"]
    assert result["catboost"]["log_loss"] < result["historical_frequency"]["log_loss"]
    assert result["catboost_vs_logistic_log_loss_gain"]["sampling_unit"] == "held-out shopping session"
    assert result["logistic_platt_cv5"]["log_loss"] > 0
    assert "training partition only" in result["calibration"]


def test_uci_model_artifact_roundtrip(tmp_path):
    import joblib
    import pandas as pd

    path = Path(__file__).resolve().parents[2] / "data" / "uci" / "online_shoppers_intention.csv"
    if not path.exists():
        pytest.skip("UCI CSV not downloaded")
    saved = save_uci_artifact(path, tmp_path)
    model_path = Path(saved["model_path"])
    metadata = json.loads(Path(saved["metadata_path"]).read_text(encoding="utf-8"))
    report, original = train_and_evaluate(path.read_bytes())
    assert metadata["training_data_sha256"] == report["sha256"]
    assert metadata["model_file_sha256"]
    model = joblib.load(model_path)
    sample = pd.read_csv(path).loc[:9, metadata["feature_columns"]]
    predictions = model.predict_proba(sample)[:, 1]
    np.testing.assert_allclose(predictions, original.predict_proba(sample)[:, 1])
    assert len(predictions) == 10
    assert np.isfinite(predictions).all()


def test_openai_compatible_requests_and_result():
    calls = []

    def transport(request):
        assert request.headers["authorization"] == "Bearer secret"
        body = json.loads(request.content)
        calls.append((request.url.path, body))
        if request.url.path.endswith("/chat/completions"):
            answer = SimulationResponse(
                natural_response="我有需求，想了解一下。", selected_action="继续了解",
                recognized_benefits=[], misunderstood_benefits=[], purchase_motives=["满足需求"], purchase_barriers=[], additional_information_needed=[],
            )
            return httpx.Response(200, json={"choices": [{"message": {"content": answer.model_dump_json()}}]})
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [1.0, (i + 1) / 20]} for i in range(len(body["input"]))]})

    async def execute():
        model = ModelClient(experiment().provider)
        await model.client.aclose()
        model.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        try:
            return await run(experiment(), model)
        finally:
            await model.client.aclose()

    result = asyncio.run(execute())
    assert len(result["records"]) == 4
    assert all(row["status"] == "ok" for row in result["records"])
    assert len([path for path, _ in calls if path.endswith("/chat/completions")]) == 4
    assert len([path for path, _ in calls if path.endswith("/embeddings")]) == 1


def test_separate_embedding_endpoint_does_not_receive_chat_key():
    config = experiment().provider.model_copy(update={"embedding_base_url": "http://127.0.0.1:9999/v1"})
    seen = []

    def transport(request):
        seen.append((str(request.url), request.headers.get("authorization")))
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]})

    async def execute():
        model = ModelClient(config)
        await model.client.aclose()
        model.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        try:
            await model.embed(["测试"])
        finally:
            await model.client.aclose()

    asyncio.run(execute())
    assert seen == [("http://127.0.0.1:9999/v1/embeddings", None)]


def test_invalid_chat_reply_keeps_reported_usage_through_retry():
    calls = 0
    valid = SimulationResponse(
        natural_response="我会比较后再决定。", selected_action="比价",
        recognized_benefits=[], misunderstood_benefits=[], purchase_motives=[],
        purchase_barriers=[], additional_information_needed=[],
    )

    def transport(request):
        nonlocal calls
        if request.url.path.endswith("/chat/completions"):
            calls += 1
            return httpx.Response(200, json={
                "choices": [{"message": {"content": "{invalid" if calls <= 4 else valid.model_dump_json()}}],
                "usage": {"prompt_tokens": 3 if calls <= 4 else 7,
                          "completion_tokens": 5 if calls <= 4 else 4},
            })
        body = json.loads(request.content)
        return httpx.Response(200, json={"data": [
            {"index": index, "embedding": [1.0, (index + 1) / 20]}
            for index in range(len(body["input"]))]})

    async def execute():
        model = ModelClient(experiment().provider)
        await model.client.aclose()
        model.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        try:
            first = await run(experiment(), model)
            assert first["resource_usage"]["chat_calls_succeeded"] == 0
            assert first["resource_usage"]["chat_usage_reported_calls"] == 4
            assert first["resource_usage"]["chat_prompt_tokens_reported"] == 12
            assert first["resource_usage"]["chat_completion_tokens_reported"] == 20
            assert all(record["raw_model_response"]["choices"][0]["message"]["content"] == "{invalid"
                       for record in first["records"])
            retried = await retry_failed(first, experiment().provider, model)
            return retried
        finally:
            await model.client.aclose()

    result = asyncio.run(execute())
    assert calls == 8
    assert result["resource_usage"]["chat_calls_succeeded"] == 4
    assert result["resource_usage"]["chat_usage_reported_calls"] == 8
    assert result["resource_usage"]["chat_prompt_tokens_reported"] == 40
    assert result["resource_usage"]["chat_completion_tokens_reported"] == 36
    assert all(record["attempts"][0]["chat_usage"]["completion_tokens"] == 5 for record in result["records"])


def test_embedding_prefix_applies_to_response_and_anchor_text():
    config = experiment().provider.model_copy(update={"embedding_prefix": "classification: "})
    sent = []

    def transport(request):
        sent.extend(json.loads(request.content)["input"])
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}, {"index": 1, "embedding": [0.0, 1.0]}]})

    async def execute():
        model = ModelClient(config)
        await model.client.aclose()
        model.client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        try:
            await model.embed(["回答", "锚点"])
        finally:
            await model.client.aclose()

    asyncio.run(execute())
    assert sent == ["classification: 回答", "classification: 锚点"]
