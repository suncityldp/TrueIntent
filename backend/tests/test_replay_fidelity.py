"""Replay must reproduce the primary assessment without creating a model client."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from test_pairwise_position_bias import StrongSignalPairwiseClient, _make_pairwise_experiment
from test_reliability import Scorer, monadic, panel
from trueintent import runner, storage
from trueintent.api import app


class VisionScorer(Scorer):
    async def chat_with_meta(self, system, prompt, *, image_data_urls):
        assert image_data_urls
        return *await self.chat(system, prompt), False


class PairJudge:
    async def chat_json_raw(self, system, user, **kwargs):
        return {"preferred_label": "neither", "score_jia": 4, "score_yi": 3}, {}, False


@pytest.fixture
def replay(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "offline.sqlite3")
    monkeypatch.setattr(runner, "ModelClient", lambda *args: pytest.fail("replay must stay offline"))
    client = TestClient(app)

    def post(result):
        storage.save(result)
        return client.post(f"/api/experiments/{result['id']}/replay")

    return post


@pytest.mark.parametrize("pairwise", [False, True])
def test_replay_checks_current_media_bytes(monkeypatch, replay, pairwise):
    exp, judge = (panel(2), PairJudge()) if pairwise else (monadic(2), VisionScorer())
    exp.provider.enable_vision = True
    exp.product.image_material_id = "shared"
    exp.variants[0].image_material_id = "A"
    images = {"shared": b"original", "A": b"only-A"}
    monkeypatch.setattr(storage, "get_material_raw", lambda key: (images[key], "image/png"))
    result = asyncio.run(runner.run(exp, judge))
    response = replay(result)
    assert response.status_code == 200, response.text
    restored = response.json()
    assert restored["summary"] == result["summary"]
    assert restored["replay_execution"] == {
        "new_chat_calls": 0,
        "new_embedding_calls": 0,
        "verified_cache_keys": 4,
        "historical_unkeyed_records": 0,
    }
    if pairwise:
        assert [v["expected_intent_score"] for v in restored["summary"]["variants"]] == [3.5, 3.5]
        assert restored["pairwise_summary"] == result["pairwise_summary"]
    images["A"] = b"replacement"
    assert TestClient(app).post(f"/api/experiments/{result['id']}/replay").status_code == 409


@pytest.mark.parametrize("damage", ["absent", "missing", "changed"])
def test_replay_never_refills_a_missing_or_changed_pass(replay, damage):
    result = asyncio.run(runner.run(panel(2), PairJudge()))
    if damage == "absent":
        del result["pairwise_records"]
    elif damage == "missing":
        result["pairwise_records"].pop()
    else:
        result["pairwise_records"][0]["prompt"] += "!"
    assert replay(result).status_code == 409


def test_stopped_pairwise_replays_only_executed_calls(replay):
    exp = _make_pairwise_experiment(40, copy_a="免费送装拆旧全包", copy_b="仅裸机", early_stopping=True)
    result = asyncio.run(runner.run(exp, StrongSignalPairwiseClient()))
    assert result["early_stopping"]["stopped_early"]
    restored = replay(result).json()
    assert restored["early_stopping"] == result["early_stopping"]
    assert restored["replay_execution"]["verified_cache_keys"] == len(result["pairwise_records"]) < 40


def test_legacy_pairwise_snapshot_remains_unverified(replay):
    result = asyncio.run(runner.run(panel(2), PairJudge()))
    result["prompt_version"] = "zh-pairwise-counterbalanced-v1"
    restored = replay(result).json()
    assert restored["summary"] == result["summary"]
    assert restored["replay_execution"]["verified_cache_keys"] == 0
