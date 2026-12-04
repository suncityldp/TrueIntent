"""Tests for request caching, scenario anchor packs, SSR temperature tuning, ESS,
persona factory/validator, targeted What-if follow-up, multi-model committee, and MCP server."""

import asyncio
import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from trueintent import mcp_server, persona_tools, storage
from trueintent.api import app
from trueintent.models import ExperimentInput, Persona, Provider, SimulationResponse
from trueintent.provider import ModelClient
from trueintent.runner import run as run_experiment
from trueintent.ssr import anchor_sets_for, list_anchor_packs, optimize_ssr_temperature
from trueintent.uncertainty import equivalent_human_sample_size, estimate_panel_uncertainty, kish_effective_sample_size


def _make_experiment(anchor_version: str = "zh-v0.1", committee: list[str] | None = None) -> ExperimentInput:
    return ExperimentInput.model_validate({
        "product": {
            "title": "家用变频空调",
            "brand": "示例品牌",
            "description": "1.5 匹新一级能效卧室空调",
            "final_price": 2999,
            "benefits": "免费送装与旧机拆卸",
        },
        "variants": [
            {"id": "A", "name": "突出价格", "copy": "到手价 2999 元，新一级能效。"},
            {"id": "B", "name": "突出省心送装", "copy": "2999 元含免费送装拆旧，6 年质保。"},
        ],
        "personas": [
            {"id": "p1", "segment": "刚需换新", "need": "旧空调坏了急需换新", "budget": 3500, "concern": "安装费和拆旧", "weight": 1},
            {"id": "p2", "segment": "价格敏感", "need": "想找高性价比卧室空调", "budget": 2600, "concern": "到手总价超预算", "weight": 1},
            {"id": "p3", "segment": "品质升级", "need": "升级静音省电卧室机", "budget": 4500, "concern": "噪音与售后", "weight": 1},
        ],
        "provider": {
            "base_url": "http://mock.local/v1",
            "chat_model": "model-main",
            "embedding_model": "bge-m3",
            "use_cache": True,
            "committee_chat_models": committee or [],
        },
        "anchor_version": anchor_version,
        "seed": 42,
    })


def test_request_level_llm_and_embedding_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "cache.sqlite3")
    calls = {"chat": 0, "embed": 0, "embed_texts": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if request.url.path.endswith("/chat/completions"):
            calls["chat"] += 1
            resp = SimulationResponse(
                natural_response=f"回复-{body['model']}-{calls['chat']}",
                selected_action="加购",
                recognized_benefits=["免费送装"],
                misunderstood_benefits=[],
                purchase_motives=["刚需"],
                purchase_barriers=["安装细节"],
                additional_information_needed=[],
            )
            return httpx.Response(200, json={
                "choices": [{"message": {"content": resp.model_dump_json()}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            })
        if request.url.path.endswith("/embeddings"):
            calls["embed"] += 1
            inputs = body["input"]
            calls["embed_texts"] += len(inputs)
            return httpx.Response(200, json={
                "data": [{"index": i, "embedding": [1.0, 0.1 * (i + 1)]} for i in range(len(inputs))],
            })
        raise AssertionError(f"Unexpected path {request.url.path}")

    async def exercise():
        exp = _make_experiment()
        provider = exp.provider
        transport = httpx.MockTransport(handler)
        c1 = ModelClient(provider)
        c1.client = httpx.AsyncClient(transport=transport)
        r1 = await run_experiment(exp, c1)
        await c1.client.aclose()

        assert calls["chat"] == 6
        assert r1["resource_usage"]["chat_cache_hits"] == 0
        assert r1["resource_usage"]["embedding_cache_hits"] == 0

        # Modify ONLY variant B; variant A (3 chat calls) and all 10 anchor embeddings must hit cache!
        exp2 = exp.model_copy(deep=True)
        exp2.variants[1].marketing_copy = "2999 元立送十年保修与免费拆旧安装。"
        c2 = ModelClient(provider)
        c2.client = httpx.AsyncClient(transport=transport)
        r2 = await run_experiment(exp2, c2)
        await c2.client.aclose()

        assert calls["chat"] == 9  # 6 + 3 (variant A skipped!)
        assert r2["resource_usage"]["chat_cache_hits"] == 3
        assert r2["resource_usage"]["chat_cache_misses"] == 3
        assert r2["resource_usage"]["embedding_cache_hits"] == 13  # 3 cached A responses + 10 cached anchors
        assert r2["resource_usage"]["embedding_cache_misses"] == 3  # only 3 new B responses

    asyncio.run(exercise())
    api_client = TestClient(app)
    stats = api_client.get("/api/cache/stats").json()
    assert stats["chat_entries"] == 9
    assert stats["embedding_entries"] >= 16
    cleared = api_client.post("/api/cache/clear").json()
    assert cleared["deleted"] == stats["total_entries"]
    assert api_client.get("/api/cache/stats").json()["total_entries"] == 0


def test_anchor_packs_and_ssr_temperature_optimization():
    packs = list_anchor_packs()
    pack_ids = {p["id"] for p in packs}
    assert {"zh-v0.1", "zh-v0.2", "ecommerce_zh_v2", "content_click_zh_v1", "saas_trial_zh_v1", "event_signup_zh_v1", "resume_interview_zh_v1"}.issubset(pack_ids)
    for pid in pack_ids:
        sets = anchor_sets_for(pid)
        assert len(sets) >= 2
        assert all(len(s) == 5 for s in sets)

    # Synthetic orthogonal-ish 5 anchors where sharper temperature matches near-one-hot targets better
    anchors = [[
        [1.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 1.0],
    ]]
    responses = [
        [0.8, 0.2, 0.1, 0.05, 0.02],
        [0.02, 0.05, 0.1, 0.2, 0.8],
    ]
    targets_dist = [
        [0.95, 0.05, 0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 0.05, 0.95],
    ]
    opt = optimize_ssr_temperature(responses, anchors, target_distributions=targets_dist)
    assert opt["best_temperature"] < 1.0
    assert opt["best_loss"] < opt["default_temperature_loss"]

    opt_scalar = optimize_ssr_temperature(responses, anchors, target_scores=[1.05, 4.95])
    assert opt_scalar["best_temperature"] < 1.0
    assert opt_scalar["metric"] == "mse"


def test_uncertainty_ess_and_multi_model_committee(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "committee.sqlite3")
    assert round(kish_effective_sample_size([1, 1, 1, 1]), 2) == 4.0
    assert equivalent_human_sample_size([1] * 24, intra_model_correlation=0.25) < 4.0

    class BiasClient:
        def __init__(self, prefer_variant: str):
            self.prefer = prefer_variant

        async def chat(self, _system, user):
            data = json.loads(user)
            copy_text = data["当前看到的营销方案"]
            is_b = "送装" in copy_text
            favored = (is_b and self.prefer == "B") or (not is_b and self.prefer == "A")
            resp = SimulationResponse(
                natural_response="非常想买" if favored else "完全不想买",
                selected_action="结算" if favored else "退出",
                recognized_benefits=[],
                misunderstood_benefits=[],
                purchase_motives=["合适"] if favored else [],
                purchase_barriers=[] if favored else ["太贵"],
                additional_information_needed=[],
            )
            return resp, {"choices": [{"message": {"content": resp.model_dump_json()}}]}

        async def embed(self, texts):
            # Map "非常想买" near L5 [0, 1], "完全不想买" near L1 [1, 0], anchors spread L1..L5
            vecs = []
            for t in texts:
                if t == "非常想买":
                    vecs.append([0.05, 0.99])
                elif t == "完全不想买":
                    vecs.append([0.99, 0.05])
                elif any(k in t for k in ("不会", "不适合")):
                    vecs.append([1.0, 0.0])
                elif any(k in t for k in ("不太", "不够", "大概率不")):
                    vecs.append([0.8, 0.2])
                elif any(k in t for k in ("还没有", "更多信息", "中立")):
                    vecs.append([0.5, 0.5])
                elif any(k in t for k in ("基本", "大概率会")):
                    vecs.append([0.2, 0.8])
                else:
                    vecs.append([0.0, 1.0])
            return vecs

    exp = _make_experiment(committee=["model-critic"])
    result = asyncio.run(run_experiment(
        exp,
        BiasClient("B"),
        committee_client_factory=lambda _prov: BiasClient("A"),
    ))
    assert "uncertainty" in result["summary"]
    assert result["summary"]["uncertainty"]["equivalent_human_sample_size"] > 0
    constant_delta = [
        {"persona_id": persona.id, "variant_id": variant.id, "status": "ok",
         "ssr": {"expected_intent_score": float(i + 2)}}
        for persona in exp.personas for i, variant in enumerate(exp.variants)
    ]
    uncertainty = estimate_panel_uncertainty(constant_delta, exp, intra_model_correlation=0.25)
    assert uncertainty["confidence_level"] == "noisy_indeterminate"
    assert result["committee"]["model_count"] == 2
    assert result["committee"]["consensus_status"] == "conflict"
    assert result["committee"]["winner_votes"] == {"B": 1, "A": 1}


def test_persona_validator_generator_and_followup(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "persona.sqlite3")
    bad_personas = [
        Persona(id="p1", segment="矛盾人", need="只买顶配不差钱", budget=500, concern="极度缺钱只买最便宜", weight=1),
        Persona(id="p2", segment="矛盾人", need="只买顶配不差钱", budget=500, concern="极度缺钱只买最便宜", weight=1),
        Persona(id="p3", segment="单薄人", need="想买", budget=500, concern="", weight=10),
    ]
    report = persona_tools.validate_personas(bad_personas, product_price=2999)
    assert report["status"] == "high_risk"
    codes = {issue["code"] for issue in report["issues"]}
    assert "self_contradictory_price_stance" in codes
    assert "duplicate_persona" in codes
    assert "missing_concern" in codes
    assert "zero_budget_variance" in codes

    gen = asyncio.run(persona_tools.generate_personas("199元无谷猫粮", count=6, use_llm=False))
    assert gen["source"] == "offline_template"
    assert gen["domain"] == "pet"
    assert len(gen["personas"]) == 6
    assert gen["validation"]["status"] == "healthy"

    # Follow-up probe on saved experiment
    class FakeFollowupClient:
        async def chat(self, _sys, _user):
            resp = SimulationResponse(
                natural_response="有免打孔和7天包运费退换，那我现在准备加购下单。",
                selected_action="加购",
                recognized_benefits=["免打孔", "包运费退换"],
                misunderstood_benefits=[],
                purchase_motives=["打消安装顾虑"],
                purchase_barriers=[],
                additional_information_needed=[],
            )
            return resp, {"choices": [{"message": {"content": resp.model_dump_json()}}]}

        async def embed(self, texts):
            return [[0.05, 0.99] for _ in texts]

    exp = _make_experiment()
    saved_result = {
        "id": "exp-follow-1",
        "created_at": "2026-12-01T00:00:00Z",
        "input": exp.model_dump(by_alias=True),
        "anchor_vectors": [[[1.0, 0.0], [0.8, 0.2], [0.5, 0.5], [0.2, 0.8], [0.0, 1.0]]],
        "records": [
            {
                "persona_id": "p2",
                "variant_id": "A",
                "status": "ok",
                "response": {
                    "natural_response": "太贵且担心安装费，先观望。",
                    "selected_action": "等待",
                    "purchase_barriers": ["安装费"],
                },
                "ssr": {"expected_intent_score": 2.0},
            }
        ],
        "summary": {"variants": []},
    }
    storage.save(saved_result)
    followup = asyncio.run(persona_tools.run_followup(
        saved_result,
        "承诺免打孔安装且 7 天无理由包运费退换",
        exp.provider,
        variant_id="A",
        client=FakeFollowupClient(),
    ))
    assert followup["probed_count"] == 1
    assert followup["reconsidered_count"] == 1
    assert followup["mean_delta"] > 1.0
    assert len(storage.list_followups("exp-follow-1")) == 1


def test_mcp_server_and_plugin_manifests(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "mcp.sqlite3")
    init_reply = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
    assert init_reply["result"]["serverInfo"]["name"] == "trueintent"

    tools_reply = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    tool_names = {t["name"] for t in tools_reply["result"]["tools"]}
    assert {
        "trueintent_list_anchor_packs",
        "trueintent_validate_personas",
        "trueintent_generate_personas",
        "trueintent_compare_offers",
        "trueintent_followup_hesitant",
        "trueintent_cache_status",
        "trueintent_optimize_ssr_temperature",
    }.issubset(tool_names)

    gen_reply = asyncio.run(mcp_server.handle_message({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "trueintent_generate_personas", "arguments": {"scenario": "299元AI办公SaaS", "count": 6}},
    }))
    assert gen_reply["result"]["isError"] is False
    gen_data = json.loads(gen_reply["result"]["content"][0]["text"])
    assert gen_data["domain"] == "saas"
    assert len(gen_data["personas"]) == 6

    root = Path(__file__).resolve().parents[2]
    assert (root / ".agents" / "plugins" / "trueintent" / "plugin.json").exists()
    assert (root / ".agents" / "plugins" / "trueintent" / "mcp_config.json").exists()
    assert (root / ".agents" / "plugins" / "trueintent" / "rules" / "AGENTS.md").exists()
    assert (root / ".agents" / "plugins" / "trueintent" / "skills" / "trueintent" / "SKILL.md").exists()
    assert (root / ".agents" / "skills" / "trueintent" / "SKILL.md").exists()
    assert (root / "Dockerfile").exists()
    assert (root / "docker-compose.yml").exists()
    assert (root / "extensions" / "chrome-sidebar" / "manifest.json").exists()


def test_direct_likert_embedding_free_mode_and_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "direct.sqlite3")
    calls = {"chat": 0, "embed": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/embeddings"):
            calls["embed"] += 1
            raise AssertionError("Direct Likert mode must not call /embeddings")
        calls["chat"] += 1
        body = json.loads(request.content.decode("utf-8"))
        is_b = "6 年质保" in body["messages"][1]["content"]
        resp = SimulationResponse(
            natural_response="免费送装很省心，我会下单。" if is_b else "有点贵，再观望。",
            selected_action="结算" if is_b else "等待",
            direct_intent_score=5 if is_b else 2,
            recognized_benefits=["免费送装"] if is_b else [],
            misunderstood_benefits=[],
            purchase_motives=["省心"] if is_b else [],
            purchase_barriers=[] if is_b else ["价格"],
            additional_information_needed=[],
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": resp.model_dump_json()}}]})

    exp = _make_experiment()
    exp.provider.embedding_model = ""  # blank triggers automatic direct_likert mode
    exp.provider.use_cache = False

    async def exercise():
        c = ModelClient(exp.provider)
        await c.client.aclose()
        c.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            return await run_experiment(exp, c)
        finally:
            await c.client.aclose()

    result = asyncio.run(exercise())
    assert calls["chat"] == 6
    assert calls["embed"] == 0
    assert result["scoring_mode"] == "direct_likert"
    assert result["ssr_diagnostics"]["status"] == "direct_likert_mode"
    scores = {v["id"]: v["expected_intent_score"] for v in result["summary"]["variants"]}
    assert scores["B"] == 5.0
    assert scores["A"] == 2.0

    storage.save(result)
    api_client = TestClient(app)
    replayed = api_client.post(f"/api/experiments/{result['id']}/replay")
    assert replayed.status_code == 200
    assert replayed.json()["summary"]["variants"][1]["expected_intent_score"] == 5.0


def test_cross_endpoint_committee_and_secret_sanitization(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "cross.sqlite3")
    seen_endpoints: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_endpoints.append((str(request.url), body["model"], request.headers.get("authorization")))
        is_cloud = "cloud.example" in str(request.url)
        is_b = "6 年质保" in body["messages"][1]["content"]
        # Both local & cloud agree variant B is stronger -> high_consensus
        score_val = 5 if is_b else (2 if is_cloud else 3)
        resp = SimulationResponse(
            natural_response="支持 B" if is_b else "犹豫 A",
            selected_action="结算" if is_b else "等待",
            direct_intent_score=score_val,
            recognized_benefits=[],
            misunderstood_benefits=[],
            purchase_motives=[],
            purchase_barriers=[],
            additional_information_needed=[],
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": resp.model_dump_json()}}]})

    from trueintent.models import CommitteeEndpoint

    exp = _make_experiment()
    exp.provider.embedding_model = ""
    exp.provider.api_key = "local-secret"
    exp.provider.committee_endpoints = [
        CommitteeEndpoint(
            base_url="https://cloud.example/v1",
            chat_model="deepseek-chat",
            api_key="cloud-secret-key",
            label="云端 DeepSeek",
        )
    ]

    def factory(prov: Provider) -> ModelClient:
        c = ModelClient(prov)
        c.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return c

    async def exercise():
        primary_client = factory(exp.provider)
        try:
            return await run_experiment(exp, primary_client, committee_client_factory=factory)
        finally:
            await primary_client.client.aclose()

    result = asyncio.run(exercise())
    assert result["committee"]["model_count"] == 2
    assert result["committee"]["consensus_status"] == "high_consensus"
    assert any(m["label"] == "云端 DeepSeek" for m in result["committee"]["per_model"])
    assert any("cloud.example" in url and auth == "Bearer cloud-secret-key" for url, _, auth in seen_endpoints)
    # Secrets MUST be stripped from saved public_input!
    assert "api_key" not in result["input"]["provider"]
    assert all("api_key" not in ep for ep in result["input"]["provider"]["committee_endpoints"])


def test_empirical_ess_rho_calibration_and_vision_simulation(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "vision_ess.sqlite3")
    from io import BytesIO
    from PIL import Image
    from trueintent.uncertainty import calibrate_rho_from_history, estimate_empirical_rho_from_storage

    # 1. Exploratory residual-variance-share rho bound from reconciled outcomes
    # Fewer than MIN_CALIBRATION_PAIRS (5) must strictly remain conservative_default
    too_few = [
        (
            {"summary": {"variants": [{"id": "A", "expected_intent_score": 2.5}, {"id": "B", "expected_intent_score": 4.2}]}},
            [
                {"variant_id": "A", "unique_visitors": 1000, "paid_users": 20},
                {"variant_id": "B", "unique_visitors": 1000, "paid_users": 45},
            ],
        )
        for _ in range(3)
    ]
    assert calibrate_rho_from_history(too_few)["source"] == "conservative_default"
    four_variants = [{"id": name, "expected_intent_score": i + 1} for i, name in enumerate("ABCD")]
    four_outcomes = [
        {"variant_id": name, "unique_visitors": 100, "paid_users": i + 1, "exposure_count": 200, "click_count": i + 2}
        for i, name in enumerate("ABCD")
    ]
    purchase_run = {"summary": {"variants": four_variants}}
    click_run = {"summary": {"variants": four_variants, "measurement_target": "点击阅读意愿"}}
    assert calibrate_rho_from_history([(purchase_run, four_outcomes)])["calibrated_pairs"] == 1
    assert calibrate_rho_from_history([(click_run, four_outcomes)])["calibrated_pairs"] == 0
    assert calibrate_rho_from_history([(click_run, four_outcomes)], "click_rate")["calibrated_pairs"] == 1

    # Varying paired contrasts (>= 5 pairs): strong positive correlation -> low unexplained variance -> lower rho
    high_corr_history = [
        (
            {"summary": {"variants": [{"id": "A", "expected_intent_score": 2.0 + 0.1 * i}, {"id": "B", "expected_intent_score": 2.4 + 0.35 * i}]}},
            [
                {"variant_id": "A", "unique_visitors": 1000, "paid_users": 20},
                {"variant_id": "B", "unique_visitors": 1000, "paid_users": 25 + 8 * i},
            ],
        )
        for i in range(6)
    ]
    # Negative correlation -> 0 positive explained variance (unexplained share = 1.0) -> higher rho
    neg_corr_history = [
        (
            {"summary": {"variants": [{"id": "A", "expected_intent_score": 2.0 + 0.1 * i}, {"id": "B", "expected_intent_score": 2.4 + 0.35 * i}]}},
            [
                {"variant_id": "A", "unique_visitors": 1000, "paid_users": 60},
                {"variant_id": "B", "unique_visitors": 1000, "paid_users": 55 - 8 * i},
            ],
        )
        for i in range(6)
    ]
    cal_good = calibrate_rho_from_history(high_corr_history)
    cal_bad = calibrate_rho_from_history(neg_corr_history)
    assert cal_good["source"] == "exploratory_variance_bound"
    assert cal_good["method"] == "residual_variance_share_1_minus_r2"
    assert cal_good["pearson_r"] > 0.9
    assert cal_bad["pearson_r"] < -0.9
    assert cal_good["rho"] < 0.25 < cal_bad["rho"]

    # 2. Upload real PNG via /api/materials/upload & run VLM multimodal simulation
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=(40, 120, 220)).save(buf, format="PNG")
    api_client = TestClient(app)
    up = api_client.post("/api/materials/upload", files={"file": ("poster-b.png", buf.getvalue(), "image/png")})
    assert up.status_code == 200
    material_id = up.json()["id"]

    seen_multimodal = []

    def vlm_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_content = body["messages"][1]["content"]
        seen_multimodal.append(isinstance(user_content, list))
        resp = SimulationResponse(
            natural_response="海报视觉清晰。",
            selected_action="加购",
            direct_intent_score=4,
            recognized_benefits=[],
            misunderstood_benefits=[],
            purchase_motives=[],
            purchase_barriers=[],
            additional_information_needed=[],
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": resp.model_dump_json()}}]})

    exp = _make_experiment()
    exp.provider.embedding_model = ""
    exp.provider.enable_vision = True
    exp.variants[1].image_material_id = material_id

    async def exercise_vlm():
        c = ModelClient(exp.provider)
        await c.client.aclose()
        c.client = httpx.AsyncClient(transport=httpx.MockTransport(vlm_handler))
        try:
            return await run_experiment(exp, c)
        finally:
            await c.client.aclose()

    res = asyncio.run(exercise_vlm())
    assert res["resource_usage"]["vision_images_sent"] == 3  # 3 personas x variant B poster
    assert sum(seen_multimodal) == 3
    assert api_client.get("/api/uncertainty/calibration").status_code == 200
    assert estimate_empirical_rho_from_storage()["source"] == "conservative_default"


def test_mcp_full_business_pipeline_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "mcp_biz.sqlite3")
    root = Path(__file__).resolve().parents[2]
    demo_csv = root / "examples" / "open-source-synthetic-business-demo.csv"
    assert demo_csv.exists()

    # 1. Import synthetic business demo CSV via MCP
    imp_reply = asyncio.run(mcp_server.handle_message({
        "jsonrpc": "2.0",
        "id": 10,
        "method": "tools/call",
        "params": {"name": "trueintent_import_business_data", "arguments": {"file_path": str(demo_csv)}},
    }))
    assert imp_reply["result"]["isError"] is False
    imp_data = json.loads(imp_reply["result"]["content"][0]["text"])
    assert imp_data["imported"] is True
    sha = imp_data["sha256"]

    # 2. Train grouped holdout business models via MCP
    train_reply = asyncio.run(mcp_server.handle_message({
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {
            "name": "trueintent_train_business_model",
            "arguments": {"import_sha256": sha, "split": "experiment", "calibration": "none"},
        },
    }))
    assert train_reply["result"]["isError"] is False
    train_data = json.loads(train_reply["result"]["content"][0]["text"])
    model_id = train_data["model_id"]
    assert "logistic" in train_data["models"]

    # 3. Freeze the separate example for an experiment absent from the training CSV.
    prelaunch_csv = (root / "examples" / "synthetic-business-demo-prediction.csv").read_text(encoding="utf-8")
    freeze_reply = asyncio.run(mcp_server.handle_message({
        "jsonrpc": "2.0",
        "id": 12,
        "method": "tools/call",
        "params": {
            "name": "trueintent_freeze_business_forecast",
            "arguments": {"model_id": model_id, "model_name": "logistic", "input_csv_text": prelaunch_csv},
        },
    }))
    assert freeze_reply["result"]["isError"] is False
    freeze_data = json.loads(freeze_reply["result"]["content"][0]["text"])
    forecast_id = freeze_data["id"]

    # 4. Reconcile frozen forecast against actual outcomes via MCP
    outcome_subset = (root / "examples" / "synthetic-business-demo-outcomes.csv").read_text(encoding="utf-8")
    rec_reply = asyncio.run(mcp_server.handle_message({
        "jsonrpc": "2.0",
        "id": 13,
        "method": "tools/call",
        "params": {
            "name": "trueintent_reconcile_business_forecast",
            "arguments": {"forecast_id": forecast_id, "outcome_csv_text": outcome_subset, "outcome_filename": "demo-out.csv"},
        },
    }))
    assert rec_reply["result"]["isError"] is False
    rec_data = json.loads(rec_reply["result"]["content"][0]["text"])
    assert rec_data["report"]["forecast_id"] == freeze_data["forecast"]["forecast_id"]
    assert rec_data["report"]["rows"] == 2
    by_variant = {row["variant_id"]: row for row in rec_data["report"]["observed_funnel_metrics"]["rows"]}
    assert by_variant["A"]["observed_contribution_profit"] == "1998.00"
    assert by_variant["B"]["observed_contribution_profit"] == "3196.75"

