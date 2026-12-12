"""Regression properties for measurement, dispatch and persisted business data."""

import asyncio
import base64
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from itertools import product
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from test_pairwise_position_bias import (
    StrongSignalPairwiseClient,
    _make_pairwise_experiment,
)
from trueintent import runner, runs, storage
from trueintent.business_data import parse, quality_report
from trueintent.journey_funnel import (
    JourneyCompareRequest,
    JourneyFunnelRequest,
    JourneySpec,
    JourneyStep,
    run_journey_compare,
    run_journey_funnel,
)
from trueintent.models import CommitteeEndpoint, ExperimentInput, MediaSlot, Outcome, SimulationResponse
from trueintent.provider import ModelClient
from trueintent.uncertainty import sequential_win_confidence_sequence


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "audit.db")
    monkeypatch.setattr(runs, "launch", lambda *args, **kwargs: None)


def panel(n, early=False):
    return _make_pairwise_experiment(n, copy_a="同一方案", copy_b="同一方案", early_stopping=early)


@pytest.mark.parametrize("shared", [False, True])
def test_wire_images_and_cache(monkeypatch, shared):
    images = {k: k.encode() for k in "ABCS"}
    monkeypatch.setattr(storage, "get_material_raw", lambda k: (images[k], "image/png"))
    exp = panel(1)
    exp.provider.enable_vision = exp.provider.use_cache = True
    if shared:
        exp.product.image_material_id = "S"
        exp.variants[0].image_material_id = "A"
    exp.variants[1].image_material_id = "B"
    exp.variants[1].media_slots = [MediaSlot(slot_index=1, modality="spec_card", material_id="C")]
    wire = []

    def respond(request):
        blocks = json.loads(request.content)["messages"][-1]["content"]
        assert isinstance(blocks, list)
        prompt = json.loads(blocks[0]["text"])
        row = [base64.b64decode(b["image_url"]["url"].split(",")[1]) for b in blocks[1:]]
        n = prompt["方案甲"]["图片数量"]
        assert len(row) == n + prompt["方案乙"]["图片数量"]
        wire.append((row[:n], row[n:]))
        msg = json.dumps({"preferred_label": "neither", "score_jia": 3, "score_yi": 3})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": msg}}], "usage": {"prompt_tokens": 7}}
        )

    async def exercise():
        async with ModelClient(exp.provider) as client:
            await client.client.aclose()
            client.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
            first = await runner.run(exp, client)
            a, b = ([b"S", b"A"], [b"S", b"B", b"C"]) if shared else ([], [b"B", b"C"])
            assert wire == [(a, b), (b, a)]
            assert first["resource_usage"]["vision_images_sent"] == 2 * (len(a) + len(b))
            assert first["resource_usage"]["chat_prompt_tokens_reported"] == 14
            warm = await runner.run(exp, client)
            assert warm["resource_usage"]["vision_images_sent"] == 0
            assert warm["resource_usage"]["chat_prompt_tokens_reported"] == 0
            images["B"] = b"changed"
            await runner.run(exp, client)
            assert len(wire) == 4 and all(b"changed" in x + y for x, y in wire[-2:])

    asyncio.run(exercise())


class Judge:
    def __init__(self, segmented=False):
        self.calls = self.active = self.peak = 0
        self.segmented = segmented

    async def chat_json_raw(self, system, user, **kwargs):
        self.calls += 1
        self.active += 1
        self.peak = max(self.active, self.peak)
        await asyncio.sleep(0)
        self.active -= 1
        second = self.segmented and json.loads(user)["消费者"]["segment"] == "Y"
        return {"preferred_label": "方案乙" if second else "方案甲", "score_jia": 3, "score_yi": 3}, {}, False


@pytest.mark.parametrize("seed", [0, 42])
def test_segment_order_does_not_choose_winner(seed):
    exp = panel(24, True)
    exp.seed = seed
    for i, p in enumerate(exp.personas):
        p.segment = "X" if i < 12 else "Y"
    result = asyncio.run(runner.run(exp, Judge(segmented=True)))
    s = result["pairwise_summary"]
    assert s["net_win_delta_a_minus_b"] == 0
    assert s["confidence_sequence"]["decision"] != "stop_winner"
    for group in (exp.personas[:12], exp.personas[12:]):
        ids = {p.id for p in group}
        orders = [r["jia_variant_id"] for r in result["pairwise_records"] if r["persona_id"] in ids]
        assert orders.count("A") == orders.count("B") > 0


@pytest.mark.parametrize("n,cap,expected", [(12, 1, 24), (13, 8, 13), (24, 8, 24)])
def test_persisted_pairwise_plan(n, cap, expected):
    exp = panel(n)
    exp.provider.max_concurrency = cap
    exp.provider.call_budget = expected
    exp = ExperimentInput.model_validate(exp.model_dump(by_alias=True))
    judge = Judge()
    snap = runs.create(exp)
    asyncio.run(runs.execute(snap["id"], exp.provider, judge, claimed=True))
    done = storage.get_run(snap["id"])
    assert judge.peak == cap
    assert done["status"] == "completed", done["error"]
    assert done["completed"] == done["total"] == judge.calls == expected
    assert storage.get(snap["id"])["summary"]["paired_persona_count"] == n


def test_pairwise_resume():
    exp = panel(2)
    saved = asyncio.run(runner.run(exp, Judge()))["pairwise_records"]
    judge = Judge()
    res = asyncio.run(runner.run(exp, judge, previous_records=saved[:3]))
    assert judge.calls == 1
    assert res["resumed_saved_response_count"] == 3
    assert res["summary"]["paired_persona_count"] == 2
    saved[0]["model_response_cache_key"] = "bad"
    with pytest.raises(ValueError):
        asyncio.run(runner.run(exp, judge, previous_records=saved))


def test_missing_pass_does_not_vote():
    class Incomplete(Judge):
        async def chat_json_raw(self, system, user, **kwargs):
            if self.calls:
                raise httpx.ReadTimeout("test")
            return await super().chat_json_raw(system, user, **kwargs)

    incomplete = asyncio.run(runner.run(panel(1), Incomplete()))
    assert incomplete["summary"]["paired_persona_count"] == 0
    assert incomplete["pairwise_summary"]["net_win_delta_a_minus_b"] is None


def test_early_stop_persists_only_executed_tasks():
    exp = _make_pairwise_experiment(40, copy_a="免费送装拆旧全包", copy_b="仅裸机", early_stopping=True)
    snap = runs.create(exp)
    judge = StrongSignalPairwiseClient()
    asyncio.run(runs.execute(snap["id"], exp.provider, judge, claimed=True))
    done = storage.get_run(snap["id"])
    assert done["status"] == "completed", done["error"]
    assert done["completed"] == judge.calls < done["total"]
    assert done["completed"] + done["skipped"] == done["total"]


def test_no_false_winner_on_two_fair_votes():
    for pair in product([-1, 1], repeat=2):
        cs = sequential_win_confidence_sequence(pair, min_samples=2, variance_floor=0.08)
        assert cs["cs_low"] <= 0 <= cs["cs_high"]
        assert not cs["should_stop"]


class JourneyJudge:
    def __init__(self, mode):
        self.mode = mode

    async def chat_json_raw(self, system, user, **kwargs):
        data = json.loads(user)
        if self.mode == "empty":
            return {}, {}, False
        if self.mode == "failure" or (self.mode == "partial" and data["消费者"]["id"] == "p01"):
            raise httpx.ReadTimeout("synthetic timeout")
        if self.mode == "compare" and data["当前正在经历的步骤"]["本步页面说明与可见信息"] == "B":
            raise httpx.ReadTimeout("synthetic timeout")
        low = self.mode == "mix" and data["消费者"]["id"] == "p01"
        return (
            {
                "step_action": "abandon" if low else "continue",
                "direct_intent_score": 4,
                "perceived_price_now": 100 if low else 300,
                "natural_response": "mock",
            },
            {},
            False,
        )


def steps(label):
    return [JourneyStep(step_index=i, visible_summary=label) for i in [1, 2]]


@pytest.mark.parametrize("label", ["empty", "failure", "partial", "mix"])
def test_journey_conservation_and_composition(label):
    people = panel(2).personas
    people[0].weight = 3
    req = JourneyFunnelRequest(personas=people, steps=steps(label))
    r = asyncio.run(run_journey_funnel(req, client=JourneyJudge(label), save=False))
    assert r["terminal_completion_share"] + r["overall_abandon_share"] + r["unknown_share"] == 1
    if label == "mix":
        assert r["steps"][1]["price_shock_vs_step1"] == 0
        assert r["steps"][1]["price_composition_change"] == 150
        assert r["overall_abandon_share"] == 0.75
    else:
        assert r["unknown_share"] == (0.75 if label == "partial" else 1)
        assert r["overall_abandon_share"] == 0
        assert r["failed_calls"] == (1 if label == "partial" else 2)


@pytest.mark.parametrize("label", ["compare", "partial"])
def test_journey_comparison_requires_valid_pairs(label):
    req = JourneyCompareRequest(
        personas=panel(2).personas,
        journey_a=JourneySpec(id="A", name="A", steps=steps("A")),
        journey_b=JourneySpec(id="B", name="B", steps=steps("B")),
    )
    c = asyncio.run(run_journey_compare(req, client=JourneyJudge(label), save=False))["comparison"]
    if label == "compare":
        assert c["leader_id"] is None
        assert c["terminal_completion_diff_a_minus_b"] is c["final_intent_diff_a_minus_b"] is None
    else:
        assert c["paired_count"] == 1 and c["paired_weight_share"] == 0.5
        assert c["terminal_completion_diff_a_minus_b"] == 0


def test_pairing_dimensions():
    # ecfaf12, 17a30b4: changing any grouping dimension must separate the two arms.
    a, b = parse(Path("examples/business-data-example.csv").read_bytes())["rows"]
    changes = {
        "experiment_id": "exp2",
        "measurement_unit": "visitor",
        "attribution_window": "14 days",
        "segment_id": "new",
        "audience_id": "other",
        "channel": "app",
    }
    for flags in product([0, 1], repeat=len(changes)):
        updated = dict(b)
        for flag, k in zip(flags, changes):
            if flag:
                updated[k] = changes[k]
        for rows in ([a, updated], [updated, a]):
            assert quality_report(rows)["groups_with_multiple_variants"] == int(not any(flags))


def test_nonfinite_inputs():
    # cf2bbc1: nonfinite price and budget must be rejected at the input boundary.
    exp = panel(1)
    for bad in [float("inf"), -float("inf"), float("nan")]:
        for obj, key in [(exp.product, "final_price"), (exp.personas[0], "budget")]:
            try:
                type(obj).model_validate({**obj.model_dump(), key: bad})
            except ValidationError:
                continue
            raise AssertionError(key)


def test_transaction_sequences():
    # 5d8394d: generated commit/rollback sequences. Every completed scope closes its connection.
    committed = set()
    for i, seq in enumerate(product([0, 1], repeat=3)):
        for j, commit in enumerate(seq):
            rid = f"review-{i}-{j}"
            try:
                with storage.connect() as db:
                    db.execute("INSERT INTO runs VALUES (?, ?, ?)", (rid, "2026-01-01", "{}"))
                    if not commit:
                        raise RuntimeError("test rollback")
                committed.add(rid)
            except RuntimeError as e:
                if str(e) != "test rollback":
                    raise
            try:
                db.execute("select 1")
            except sqlite3.ProgrammingError:
                pass
            else:
                raise AssertionError("open connection")
            with storage.connect() as reader:
                assert {r[0] for r in reader.execute("select id from runs")} == committed


def test_outcome_retraction():
    # 50badd8: last correction must agree with the last element of the immutable history.
    storage.save({"id": "history", "created_at": "2026-01-01"})
    for i, net in enumerate([1, 2, None]):
        out = Outcome(
            variant_id="A",
            data_source="fixture",
            measurement_start="2026-01-01",
            measurement_end="2026-01-02",
            attribution_window="1d",
            exposure_count=8,
            click_count=6,
            unique_visitors=4,
            paid_users=3,
            net_paid_users=net,
        )
        storage.save_outcome("history", out.model_dump(mode="json"))
        versions = storage.get_outcome_history("history", "A")
        assert len(versions) == i + 1 and storage.get_outcomes("history") == [versions[-1]]
    with storage.connect() as db:
        side = db.execute(
            "SELECT net_outcomes FROM outcome_net_metrics WHERE experiment_id=? AND variant_id=?", ("history", "A")
        ).fetchone()
    assert side is None


def test_vector_cache_mixed_hits_duplicates_and_order():
    exp = panel(1)
    exp.provider.use_cache = True
    exp.provider.embedding_model = "fixture"
    batches = []

    def respond(request):
        texts = json.loads(request.content)["input"]
        batches.append(texts)
        return httpx.Response(
            200,
            json={
                "data": [{"index": i, "embedding": [float(len(t))]} for i, t in reversed(list(enumerate(texts)))]
            },
        )

    async def exercise():
        async with ModelClient(exp.provider) as client:
            await client.client.aclose()
            client.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
            assert await client.embed(["a", "bb", "a"]) == [[1], [2], [1]]
            assert await client.embed(["bb", "ccc", "a"]) == [[2], [3], [1]]
            assert await client.embed(["ccc", "ccc"]) == [[3], [3]]
            assert batches == [["a", "bb"], ["ccc"]]

    asyncio.run(exercise())


def test_vector_cache_rolls_back_batch_on_error():
    storage.cache_vectors({"a": [1.0]})
    with pytest.raises(TypeError):
        storage.cache_vectors({"a": [2.0], "b": [object()]})
    assert storage.get_cached_vectors(["a", "b"]) == {"a": [1.0]}


def test_unequal_segment_weights_block_early_winner():
    exp = _make_pairwise_experiment(24, copy_a="免费送装拆旧全包", copy_b="仅裸机", early_stopping=True)
    for i, p in enumerate(exp.personas):
        p.weight = 1.0 + 2.0 ** (-i)
    result = asyncio.run(runner.run(exp, StrongSignalPairwiseClient()))
    assert result["pairwise_summary"]["unbalanced_segments"]
    assert not result["early_stopping"]["stopped_early"]
    assert result["summary"]["uncertainty"]["top_pair"] is None


def test_pairwise_partial_failure_preserves_usage():
    def respond(request):
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "{"}}], "usage": {"prompt_tokens": 9}}
        )

    async def exercise():
        exp = panel(1)
        async with ModelClient(exp.provider) as client:
            await client.client.aclose()
            client.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
            result = await runner.run(exp, client)
            usage = result["resource_usage"]
            assert usage["chat_prompt_tokens_reported"] == 18
            assert usage["chat_calls_succeeded"] == 0
            assert result["pairwise_summary"]["neither_or_tie_rate"] is None

    asyncio.run(exercise())


class Scorer:
    def __init__(self, preferred="strong"):
        self.calls = 0
        self.preferred = preferred

    async def chat(self, system, user):
        self.calls += 1
        high = json.loads(user)["当前看到的营销方案"] == self.preferred
        response = SimulationResponse(
            natural_response="喜欢" if high else "拒绝",
            selected_action="结算" if high else "退出",
            direct_intent_score=5 if high else 1,
            recognized_benefits=[],
            misunderstood_benefits=[],
            purchase_motives=[],
            purchase_barriers=[],
            additional_information_needed=[],
        )
        return response, {"usage": {"prompt_tokens": 7}}


def monadic(n):
    exp = _make_pairwise_experiment(n, copy_a="strong", copy_b="weak", early_stopping=True)
    exp.evaluation_protocol = "monadic"
    return exp


def test_monadic_resume_keeps_original_looks():
    exp = monadic(40)
    original = asyncio.run(runner.run(exp, Scorer()))
    rows = original["records"]
    assert len(rows) < 80
    for i in (1, 2, 9, len(rows) - 1, len(rows)):
        client = Scorer()
        resumed = asyncio.run(runner.run(exp, client, previous_records=rows[:i]))
        assert client.calls + i == len(rows)
        assert resumed["early_stopping"] == original["early_stopping"]
        assert resumed["summary"] == original["summary"]
    with pytest.raises(ValueError):
        asyncio.run(runner.run(exp, Scorer(), previous_records=rows[:2] * 2))


@pytest.mark.parametrize("pairwise", [True, False])
def test_committee_restart_keeps_secondary_progress(pairwise, monkeypatch):
    exp = (
        _make_pairwise_experiment(40, copy_a="免费送装拆旧全包", copy_b="仅裸机", early_stopping=True)
        if pairwise
        else monadic(40)
    )
    exp.provider.committee_chat_models = ["other", " other ", exp.provider.chat_model]
    exp.provider.committee_endpoints = [
        CommitteeEndpoint(
            base_url="https://second.example/v1/", chat_model=exp.provider.chat_model, api_key="do-not-save"
        )
    ]
    exp.provider.max_concurrency = 1
    Client = StrongSignalPairwiseClient if pairwise else Scorer
    primary = Client()
    secondary = Client()
    created = runs.create(exp)
    key = created["id"]
    original = runner._run_single_model

    async def inject(experiment, client, **options):
        if client is None:
            client = secondary
            save = options["progress"]

            async def interrupt(record):
                await save(record)
                if secondary.calls == 3:
                    raise asyncio.CancelledError

            options["progress"] = interrupt
        return await original(experiment, client, **options)

    monkeypatch.setattr(runner, "_run_single_model", inject)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(runs.execute(key, exp.provider, primary, claimed=True))
    partial = storage.get_run(key)
    assert partial["completed"] == primary.calls + 3
    assert "do-not-save" not in json.dumps(partial)
    storage.recover_interrupted_runs()
    asyncio.run(runs.execute(key, exp.provider, primary))
    done = storage.get_run(key)
    assert done["status"] == "completed", done["error"]
    assert done["total"] == 3 * 40 * exp.calls_per_persona
    assert done["completed"] == primary.calls + secondary.calls == 3 * primary.calls
    assert done["completed"] + done["skipped"] == done["total"]
    assert done["resource_usage"]["chat_calls_attempted"] == done["completed"]
    assert done["skipped"] > 0
    assert storage.get(key)["committee"]["model_count"] == 3


@pytest.mark.parametrize("a,b", [("strong", "weak"), ("none", "none"), ("strong", "none")])
def test_committee_no_artificial_majority(a, b):
    exp = monadic(4)
    exp.provider.committee_chat_models = ["other"]
    result = asyncio.run(runner.run(exp, Scorer(a), committee_client_factory=lambda _: Scorer(b)))
    vote = result["committee"]
    assert vote["majority_winner_id"] is None
    assert vote["consensus_status"] != "high_consensus"


def test_concurrent_revisions_have_one_commit_order():
    storage.save({"id": "parallel", "created_at": "2026-01-01"})
    barrier = Barrier(4)

    def update(i):
        barrier.wait(timeout=10)
        return storage.save_outcome("parallel", {"variant_id": "B", "net_paid_users": i})

    with ThreadPoolExecutor(4) as pool:
        written = list(pool.map(update, [0, 1, 2, None]))
    versions = storage.get_outcome_history("parallel", "B")
    assert len(versions) == 4
    assert {r["outcome_version_id"] for r in versions} == {r["outcome_version_id"] for r in written}
    assert storage.get_outcomes("parallel") == [versions[-1]]
    with storage.connect() as db:
        row = db.execute("SELECT net_outcomes FROM outcome_net_metrics WHERE experiment_id='parallel'").fetchone()
    last = versions[-1]["net_paid_users"]
    assert (json.loads(row[0]) if row else None) == ({"net_paid_users": last} if last is not None else None)


def test_offer_snapshot_and_blind_labels():
    exp = panel(1)
    first = runs.create(exp)
    prompts = [r["prompt"] for r in asyncio.run(runner.run(exp, Judge()))["pairwise_records"]]
    for name, price in product(["内部方案", "control"], [exp.product.final_price, 3588]):
        exp.variants[0].name = name
        data = exp.model_dump(by_alias=True)
        data["variants"][0]["offer"] = {"final_price": price, "benefits": exp.product.benefits}
        changed = ExperimentInput.model_validate(data)
        storage.recover_interrupted_runs()
        snap = runs.create(changed)
        assert (snap["offer_snapshot_sha256"] == first["offer_snapshot_sha256"]) == (
            price == exp.product.final_price
        )
        assert snap["product_snapshot_sha256"] == first["product_snapshot_sha256"]
        assert [r["prompt"] for r in asyncio.run(runner.run(exp, Judge()))["pairwise_records"]] == prompts


def test_resume_and_retry_bind_media_and_isolated_system(monkeypatch):
    exp = monadic(1)
    exp.isolate_ground_truth = exp.provider.enable_vision = True
    exp.product.image_material_id = "img"
    images = {"img": b"original"}
    monkeypatch.setattr(storage, "get_material_raw", lambda key: (images[key], "image/png"))
    requests = []

    class Vision:
        async def chat_with_meta(self, system, user, *, image_data_urls):
            requests.append((system, user, image_data_urls))
            if len(requests) == 1:
                raise ValueError("fail once")
            response, _ = await Scorer().chat(system, json.dumps({"当前看到的营销方案": "strong"}))
            return response, {"usage": {"prompt_tokens": 7}}, len(requests) == 2

    client = Vision()
    first = asyncio.run(runner.run(exp, client))
    assert first["resource_usage"]["chat_prompt_tokens_reported"] == 0
    recovered = asyncio.run(runner.retry_failed(first, exp.provider, client))
    assert requests[0] == requests[-1] and requests[0][2]
    assert recovered["resource_usage"]["vision_images_sent"] == 2
    assert recovered["resource_usage"]["chat_prompt_tokens_reported"] == 7
    images["img"] = b"different"
    with pytest.raises(ValueError):
        asyncio.run(runner.run(exp, client, previous_records=first["records"]))
    with pytest.raises(runner.RetryInputError):
        asyncio.run(runner.retry_failed(first, exp.provider, client))
    assert len(requests) == 3


def test_committee_retry_budget_includes_other_judges():
    exp = monadic(1)
    exp.provider.committee_chat_models = ["second"]
    exp.provider.call_budget = 4

    class Failed:
        async def chat(self, system, user):
            raise ValueError("invalid")

    result = asyncio.run(runner.run(exp, Failed(), committee_client_factory=lambda _: Scorer()))
    with pytest.raises(runner.RetryInputError, match="预算"):
        asyncio.run(runner.retry_failed(result, exp.provider, Scorer()))


def test_refill_preserves_order_and_respects_cap():
    async def exercise():
        release = asyncio.Event()
        active = 0

        async def job(i):
            nonlocal active
            active += 1
            assert active <= 2
            if i == 0:
                await asyncio.wait_for(release.wait(), 2)
            if i == 2:
                release.set()
            active -= 1
            return i

        assert await runner._dispatch([(i,) for i in range(5)], job, 2, None) == list(range(5))

    asyncio.run(exercise())


def test_pairwise_committee_rejects_disagreement_between_direction_and_scores():
    exp = monadic(2)
    exp.evaluation_protocol = "counterbalanced_pairwise"
    exp.provider.committee_chat_models = ["second"]

    class Inconsistent:
        async def chat_json_raw(self, system, user, **kwargs):
            a_first = "strong" in json.dumps(json.loads(user)["方案甲"])
            return (
                {"preferred_label": "neither", "score_jia": 5 if a_first else 1, "score_yi": 1 if a_first else 5},
                {},
                False,
            )

    result = asyncio.run(runner.run(exp, Inconsistent(), committee_client_factory=lambda _: Inconsistent()))
    assert result["committee"]["winner_votes"] == {}
