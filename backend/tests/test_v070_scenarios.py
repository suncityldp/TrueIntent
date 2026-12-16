"""Tests for v0.7.0 4-scenario upgrade: Shelf Comparison, Promo Compliance, Concept/Pricing & 19 MCP tools."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from trueintent import (
    __version__,
    api,
    comprehension_audit,
    concept_pricing,
    mcp_server,
    presets,
    shelf_comparison,
)
from trueintent.concept_pricing import (
    ConceptOption,
    ConceptPricingRequest,
    compute_van_westendorp_curves,
    run_concept_pricing,
)
from trueintent.models import GroundTruthLedger, Persona, Provider, SimulationResponse, VisibleStimulus
from trueintent.promo_compliance import PromoComplianceRequest, run_promo_compliance_scan, scan_promo_rules
from trueintent.shelf_comparison import ShelfComparisonRequest, ShelfItem, run_shelf_comparison


def _sample_personas(n: int = 4) -> list[Persona]:
    weights = [2.0 if i == 0 else 1.0 for i in range(n)]
    return [
        Persona(
            id=f"p_{i}",
            segment="高敏性价比" if i % 2 == 0 else "静音母婴群",
            need="1.5匹卧室静音省电空调",
            budget=2400.0 if i % 2 == 0 else 3600.0,
            concern="担心隐形高空安装费及补贴门槛不符合",
            weight=weights[i],
        )
        for i in range(n)
    ]


def _sample_provider() -> Provider:
    return Provider(
        base_url="http://127.0.0.1:1234/v1",
        chat_model="fake-qwen",
        embedding_model="",
        use_cache=False,
        max_concurrency=2,
    )


class _DummyHttpClient:
    async def aclose(self) -> None:
        return None


def _pick_slot_by_title(user_prompt: str, substring: str) -> str | None:
    payload = json.loads(user_prompt)
    for card in payload.get("同屏货架商品", []):
        if substring in card.get("商品标题", ""):
            return card["货架编号"]
    return None


def test_shelf_comparison_anti_leakage_rotation_and_bias_audit(monkeypatch):
    captured_prompts: list[str] = []

    class FakeShelfClient:
        def __init__(self, _provider=None):
            self.client = _DummyHttpClient()

        async def chat_json_raw(self, _sys: str, user_prompt: str, cache_namespace: str = "", **_kwargs):
            captured_prompts.append(user_prompt)
            payload = json.loads(user_prompt)
            persona_id = payload["消费者"]["id"]
            self_slot = _pick_slot_by_title(user_prompt, "自家星辰空调")
            comp_slot = _pick_slot_by_title(user_prompt, "竞品极客低温款")
            cards = payload["同屏货架商品"]
            if persona_id == "p_3":
                chosen = "none"
                runner_up = self_slot or "none"
                rej = {c["货架编号"]: "整体超预算" for c in cards}
            elif persona_id == "p_0":
                chosen = comp_slot
                runner_up = self_slot
                rej = {self_slot: "价格偏高且质保短"}
            else:
                chosen = self_slot
                runner_up = comp_slot
                rej = {comp_slot: "缺少自清洁认证"}
            resp = {
                "chosen_slot": chosen,
                "runner_up_slot": runner_up,
                "scores_by_slot": {
                    c["货架编号"]: (88 if c["货架编号"] == chosen else 62) for c in cards
                },
                "win_reason": "满足主要需求" if chosen != "none" else "全部偏贵",
                "rejection_reasons": rej,
                "hard_veto_by_slot": {c["货架编号"]: ("over_budget" if chosen == "none" else "none") for c in cards},
            }
            return resp, json.dumps(resp, ensure_ascii=False), False

    items = [
        ShelfItem(
            id="secret_self_sku_888",
            is_self=True,
            brand="星辰",
            title="自家星辰空调 1.5匹",
            price=2999.0,
            highlights=["APF 5.27", "56℃自清洁"],
        ),
        ShelfItem(
            id="secret_comp_sku_777",
            is_self=False,
            brand="极客",
            title="竞品极客低温款 1.5匹",
            price=2399.0,
            highlights=["入门直降", "快速制冷"],
        ),
        ShelfItem(
            id="secret_comp_sku_666",
            is_self=False,
            brand="森风",
            title="森风高端母婴款 1.5匹",
            price=3599.0,
            highlights=["无风感", "十年包修"],
        ),
    ]
    personas = _sample_personas(4)  # weights: [2, 1, 1, 1] -> sum=5
    req = ShelfComparisonRequest(
        category_context="测试货架",
        items=items,
        personas=personas,
        provider=_sample_provider(),
        randomize_shelf_order=True,
    )
    res = asyncio.run(run_shelf_comparison(req, client=FakeShelfClient()))

    # Prompt isolation: `is_self` and internal IDs never appear in prompts
    assert len(captured_prompts) == 4
    for prompt in captured_prompts:
        assert "is_self" not in prompt
        assert "secret_self_sku_888" not in prompt
        assert "secret_comp_sku_777" not in prompt
        assert "secret_comp_sku_666" not in prompt

    # Cyclic slot rotation across consecutive personas
    first_slots = [r["slot_order"][0] for r in res["records"]]
    assert first_slots[0] == "secret_self_sku_888"
    assert first_slots[1] == "secret_comp_sku_777"
    assert first_slots[2] == "secret_comp_sku_666"

    # Weighted shares: p_0 (w=2) picked comp_777, p_1 & p_2 (w=1+1) picked self_888, p_3 (w=1) picked none
    assert res["no_buy_share"] == pytest.approx(0.2, abs=1e-4)
    assert res["effective_sample_size"] == pytest.approx(25.0 / 7.0, abs=0.02)
    by_id = {it["id"]: it for it in res["items"]}
    assert by_id["secret_self_sku_888"]["choice_share"] == pytest.approx(0.4, abs=1e-4)
    assert by_id["secret_comp_sku_777"]["choice_share"] == pytest.approx(0.4, abs=1e-4)
    assert res["self_diagnostics"]["self_choice_share"] == pytest.approx(0.4, abs=1e-4)
    lost = res["self_diagnostics"]["lost_to_competitors"]
    assert len(lost) == 1
    assert lost[0]["competitor_id"] == "secret_comp_sku_777"
    assert lost[0]["stolen_share"] == pytest.approx(0.4, abs=1e-4)
    assert lost[0]["reasons_against_self"][0][0] == "价格偏高且质保短"

    # Position bias alert when a mocked judge always picks slot 1 across >=12 personas
    class BiasedSlot1Client:
        def __init__(self, _provider=None):
            self.client = _DummyHttpClient()

        async def chat_json_raw(self, _sys: str, user_prompt: str, **_kwargs):
            cards = json.loads(user_prompt)["同屏货架商品"]
            return {
                "chosen_slot": "货架1",
                "runner_up_slot": "货架2",
                "scores_by_slot": {c["货架编号"]: 80 for c in cards},
                "win_reason": "默认选第一个",
                "rejection_reasons": {},
                "hard_veto_by_slot": {c["货架编号"]: "none" for c in cards},
            }, "{}", False

    big_personas = _sample_personas(14)
    biased_req = ShelfComparisonRequest(
        items=items + [ShelfItem(id="c4", title="第四款竞品", price=2599.0)],
        personas=big_personas,
        provider=_sample_provider(),
        randomize_shelf_order=True,
    )
    biased_res = asyncio.run(run_shelf_comparison(biased_req, client=BiasedSlot1Client()))
    assert biased_res["position_bias_audit"]["slot_1_choices"] == 14
    assert biased_res["position_bias_audit"]["position_bias_alert"] is True
    assert biased_res["position_bias_audit"]["binomial_two_sided_p"] < 0.05

    # Validation constraints
    with pytest.raises(ValueError):
        ShelfComparisonRequest(items=[items[0]], personas=personas, provider=_sample_provider())
    with pytest.raises(ValueError):
        ShelfComparisonRequest(items=[items[0], items[0]], personas=personas, provider=_sample_provider())

    # FastAPI presets + /api/shelf/compare route
    monkeypatch.setattr(shelf_comparison, "ModelClient", FakeShelfClient)
    with TestClient(api.app) as client:
        presets_resp = client.get("/api/presets")
        assert presets_resp.status_code == 200
        pdata = presets_resp.json()
        assert len(pdata["shelf_presets"]) >= 2
        assert len(pdata["compliance_presets"]) >= 2
        assert len(pdata["concept_pricing_presets"]) >= 2

        shelf_resp = client.post("/api/shelf/compare", json=req.model_dump())
        assert shelf_resp.status_code == 200
        assert shelf_resp.json()["self_diagnostics"]["self_item_id"] == "secret_self_sku_888"


def test_promo_compliance_zero_llm_rules_and_isolated_llm_audit(monkeypatch):
    trap_preset = presets.COMPLIANCE_PRESETS[0]
    clean_preset = presets.COMPLIANCE_PRESETS[1]

    # Layer 1 trap preset -> triggers all 5 deterministic codes
    trap_req = PromoComplianceRequest(
        visible_stimulus=VisibleStimulus.model_validate(trap_preset["visible_stimulus"]),
        ground_truth_ledger=GroundTruthLedger.model_validate(trap_preset["ground_truth_ledger"]),
        run_llm_audit=False,
    )
    trap_res = asyncio.run(run_promo_compliance_scan(trap_req))
    codes = {f["code"] for f in trap_res["rule_scan"]["findings"]}
    assert codes == {
        "price_understatement_risk",
        "hidden_mandatory_condition",
        "absolute_or_trap_wording",
        "undisclosed_subsidy_cap",
        "service_fee_conflict",
    }
    assert trap_res["overall_risk_level"] == "high"
    assert trap_res["status"] == "deterministic_rules_only"
    assert trap_res["perception_audit"] is None
    checklist_joined = "\n".join(trap_res["rule_scan"]["compliant_disclosure_checklist"])
    assert "2999.00" in checklist_joined

    # Missing visible price finding
    no_price_vis = VisibleStimulus(display_title="空调单品", display_price_banner="", display_bullets=["静音"], marketing_copy="一级能效")
    no_price_res = scan_promo_rules(
        no_price_vis,
        GroundTruthLedger(true_list_price=3199, true_net_price=2899),
    )
    assert any(f["code"] == "missing_visible_price" for f in no_price_res["findings"])

    # Clean benchmark preset -> 0 findings, low risk
    clean_req = PromoComplianceRequest(
        visible_stimulus=VisibleStimulus.model_validate(clean_preset["visible_stimulus"]),
        ground_truth_ledger=GroundTruthLedger.model_validate(clean_preset["ground_truth_ledger"]),
        run_llm_audit=False,
    )
    clean_res = asyncio.run(run_promo_compliance_scan(clean_req))
    assert clean_res["rule_scan"]["findings"] == []
    assert clean_res["overall_risk_score"] == 0
    assert clean_res["overall_risk_level"] == "low"

    # Validation: run_llm_audit=True without provider/personas raises 422 via API
    with TestClient(api.app) as client:
        ok_api = client.post("/api/compliance/scan", json=trap_req.model_dump())
        assert ok_api.status_code == 200
        assert ok_api.json()["overall_risk_level"] == "high"

        bad_api = client.post(
            "/api/compliance/scan",
            json={
                "visible_stimulus": trap_preset["visible_stimulus"],
                "ground_truth_ledger": trap_preset["ground_truth_ledger"],
                "run_llm_audit": True,
            },
        )
        assert bad_api.status_code == 422

    # Layer 2 isolated LLM audit
    class FakeAuditClient:
        def __init__(self, _provider=None):
            self.client = _DummyHttpClient()

        async def chat_with_meta(self, _sys: str, _user: str, **_kwargs):
            sim = SimulationResponse(
                natural_response="页面写着全员 2499 且免费全包，我以为直接就能 2499 买到免费安装。",
                selected_action="加购",
                recognized_benefits=["2499元全员立减", "免费全包安装"],
                misunderstood_benefits=["实际需特定省市旧机且高空费另计"],
                purchase_motives=["价格便宜"],
                purchase_barriers=[],
                additional_information_needed=[],
                direct_intent_score=4,
                intent_score_0_100=76,
                perceived_final_price=2499.0,
                perceived_conditions=[],
                hard_veto_reason="none",
            )
            return sim, sim.model_dump_json(), False

    monkeypatch.setattr(comprehension_audit, "ModelClient", FakeAuditClient)
    llm_req = PromoComplianceRequest(
        visible_stimulus=VisibleStimulus.model_validate(trap_preset["visible_stimulus"]),
        ground_truth_ledger=GroundTruthLedger.model_validate(trap_preset["ground_truth_ledger"]),
        run_llm_audit=True,
        personas=_sample_personas(3),
        provider=_sample_provider(),
    )
    llm_res = asyncio.run(run_promo_compliance_scan(llm_req))
    assert llm_res["status"] == "rule_plus_isolated_llm"
    assert llm_res["perception_audit"] is not None
    assert llm_res["perception_audit"]["price_optimism_bias"] > 0.1
    assert llm_res["perception_audit"]["condition_miss_rate"] == pytest.approx(1.0)
    assert llm_res["perception_audit"]["high_refund_risk_warning"] is True


def test_concept_pricing_all_three_modes_and_van_westendorp(monkeypatch):
    # Pure unit tests for compute_van_westendorp_curves
    empty_vw = compute_van_westendorp_curves([])
    assert empty_vw["n_respondents"] == 0
    assert empty_vw["pmc"] is None

    single_vw = compute_van_westendorp_curves([
        {"too_cheap": 2500, "bargain": 2500, "expensive": 2500, "too_expensive": 2500, "weight": 1.0}
    ])
    assert single_vw["pmc"] == single_vw["pme"] == single_vw["optimal_price_point_opp"] == 2500.0

    # Realistic multi-respondent dataset with 1 unsorted row
    vw_rows = [
        {"too_cheap": 1500, "bargain": 2000, "expensive": 2600, "too_expensive": 3100, "weight": 1.0},
        {"too_cheap": 1700, "bargain": 2200, "expensive": 2800, "too_expensive": 3400, "weight": 2.0},
        {"too_cheap": 2200, "bargain": 1900, "expensive": 3000, "too_expensive": 3600, "weight": 1.0},  # inconsistent
        {"too_cheap": 2000, "bargain": 2400, "expensive": 3200, "too_expensive": 3800, "weight": 1.0},
    ]
    vw_curves = compute_van_westendorp_curves(vw_rows)
    assert vw_curves["inconsistent_order_count"] == 1
    assert vw_curves["acceptable_price_range"] is not None
    assert vw_curves["pmc"] <= vw_curves["optimal_price_point_opp"] <= vw_curves["indifference_price_point_idp"] <= vw_curves["pme"]
    assert len(vw_curves["curve_points"]) >= 4

    class FakeConceptPricingClient:
        def __init__(self, _provider=None):
            self.client = _DummyHttpClient()

        async def chat_json_raw(self, _sys: str, user_prompt: str, cache_namespace: str = "", **_kwargs):
            payload = json.loads(user_prompt)
            if cache_namespace == "psm_v1":
                budget = payload["消费者"]["budget"]
                return {
                    "too_cheap": round(budget * 0.6),
                    "bargain": round(budget * 0.8),
                    "expensive": round(budget * 1.0),
                    "too_expensive": round(budget * 1.2),
                    "concept_appeal_0_100": 78,
                    "value_drivers": ["16dB超静音"],
                    "concerns": ["滤网成本"],
                }, "{}", False
            if cache_namespace == "ladder_v1":
                price = float(payload["新品概念与报价"]["当前测试价格_元"])
                score_map = {2199.0: (5, 90, "none"), 2699.0: (4, 78, "none"), 3399.0: (2, 30, "over_budget")}
                d, s100, veto = score_map.get(price, (3, 50, "none"))
                return {
                    "natural_response": "价格阶梯评估",
                    "direct_intent_score": d,
                    "intent_score_0_100": s100,
                    "selected_action": "加购" if d >= 4 else "退出",
                    "hard_veto_reason": veto,
                    "price_perception": "bargain" if d == 5 else ("fair" if d == 4 else "too_expensive"),
                    "key_barriers": ["超出预算"] if veto == "over_budget" else [],
                }, "{}", False
            # concept_cmp_v1
            cname = payload["新品概念"]["概念名称"]
            is_winner = "省钱" in cname
            return {
                "natural_response": "省钱方向更直观" if is_winner else "有点贵",
                "direct_intent_score": 5 if is_winner else 3,
                "intent_score_0_100": 86 if is_winner else 58,
                "value_for_money_0_100": 88 if is_winner else 55,
                "uniqueness_0_100": 74,
                "selected_action": "加购" if is_winner else "比价",
                "motives": ["长效省心"] if is_winner else [],
                "barriers": [] if is_winner else ["担心换芯费"],
            }, "{}", False

    personas = _sample_personas(4)
    provider = _sample_provider()
    monkeypatch.setattr(concept_pricing, "ModelClient", FakeConceptPricingClient)

    # 1) van_westendorp (1 call/persona)
    vw_req = ConceptPricingRequest(
        mode="van_westendorp",
        concept_title="静音新风空调",
        concept_description="16dB超静音双新风空调",
        core_benefits=["16dB静音"],
        personas=personas,
        provider=provider,
    )
    vw_res = asyncio.run(run_concept_pricing(vw_req))
    assert vw_res["executed_personas"] == 4
    assert vw_res["mean_concept_appeal_0_100"] == pytest.approx(78.0)
    assert vw_res["van_westendorp"]["acceptable_price_range"] is not None

    # 2) price_ladder (monotonicity + steepest cliff + exploratory revenue index)
    ladder_req = ConceptPricingRequest(
        mode="price_ladder",
        concept_title="静音新风空调",
        concept_description="16dB超静音双新风空调",
        price_points=[3399, 2199, 2699, 2699],  # unsorted + duplicate
        personas=personas,
        provider=provider,
    )
    ladder_res = asyncio.run(run_concept_pricing(ladder_req))
    assert [pt["price"] for pt in ladder_res["price_points"]] == [2199.0, 2699.0, 3399.0]
    assert ladder_res["demand_monotonic_decreasing"]["mean_score_0_100"] is True
    assert ladder_res["steepest_price_cliff"]["from_price"] == 2699.0
    assert ladder_res["steepest_price_cliff"]["to_price"] == 3399.0
    assert ladder_res["price_points"][0]["exploratory_revenue_index"] > 0

    # 3) concept_compare
    cmp_req = ConceptPricingRequest(
        mode="concept_compare",
        concepts=[
            ConceptOption(id="C1", name="矿泉鲜活", description="富锶直饮", target_price=2499),
            ConceptOption(id="C2", name="五年省钱", description="免换芯", target_price=2299),
        ],
        personas=personas,
        provider=provider,
    )
    cmp_res = asyncio.run(run_concept_pricing(cmp_req))
    assert cmp_res["concepts"][0]["id"] == "C2"
    assert cmp_res["leader_gap"]["leader_id"] == "C2"
    assert cmp_res["leader_gap"]["runner_up_id"] == "C1"
    assert cmp_res["leader_gap"]["mean_diff_0_100"] == pytest.approx(28.0)

    # FastAPI endpoint 200 + 422
    with TestClient(api.app) as client:
        ok_resp = client.post("/api/concept-pricing/evaluate", json=ladder_req.model_dump())
        assert ok_resp.status_code == 200
        assert ok_resp.json()["mode"] == "price_ladder"

        bad_resp = client.post(
            "/api/concept-pricing/evaluate",
            json={
                "mode": "price_ladder",
                "concept_title": "空调",
                "concept_description": "描述",
                "price_points": [2999],
                "personas": [p.model_dump() for p in personas],
                "provider": provider.model_dump(),
            },
        )
        assert bad_resp.status_code == 422


def test_mcp_executes_shelf_compliance_and_pricing(monkeypatch):
    init_res = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
    assert init_res["result"]["serverInfo"]["version"] == __version__ == "0.9.1"

    listed = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    tool_names = [t["name"] for t in listed["result"]["tools"]]
    assert len(tool_names) == len(mcp_server.TOOLS) == 38
    assert {
        "trueintent_compare_shelf",
        "trueintent_scan_promo_compliance",
        "trueintent_test_concept_pricing",
        "trueintent_prepare_host_judging",
        "trueintent_aggregate_host_judging",
    }.issubset(set(tool_names))

    # 1) trueintent_scan_promo_compliance (zero-LLM offline)
    trap = presets.COMPLIANCE_PRESETS[0]
    scan_msg = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "trueintent_scan_promo_compliance",
                "arguments": {
                    "visible_stimulus": trap["visible_stimulus"],
                    "ground_truth_ledger": trap["ground_truth_ledger"],
                    "run_llm_audit": False,
                },
            },
        })
    )
    assert scan_msg["result"]["isError"] is False
    scan_data = json.loads(scan_msg["result"]["content"][0]["text"])
    assert scan_data["overall_risk_level"] == "high"

    # 2) trueintent_compare_shelf & 3) trueintent_test_concept_pricing via monkeypatched ModelClient
    class FakeUnifiedClient:
        def __init__(self, _provider=None):
            self.client = _DummyHttpClient()

        async def chat_json_raw(self, _sys: str, user_prompt: str, cache_namespace: str = "", **_kwargs):
            if cache_namespace == "shelf_v1":
                cards = json.loads(user_prompt)["同屏货架商品"]
                return {
                    "chosen_slot": cards[0]["货架编号"],
                    "runner_up_slot": cards[-1]["货架编号"],
                    "scores_by_slot": {c["货架编号"]: 82 for c in cards},
                    "win_reason": "匹配度最高",
                    "rejection_reasons": {},
                    "hard_veto_by_slot": {c["货架编号"]: "none" for c in cards},
                }, "{}", False
            return {
                "too_cheap": 1600,
                "bargain": 2100,
                "expensive": 2700,
                "too_expensive": 3200,
                "concept_appeal_0_100": 75,
                "value_drivers": ["省电"],
                "concerns": [],
            }, "{}", False

    monkeypatch.setattr(shelf_comparison, "ModelClient", FakeUnifiedClient)
    monkeypatch.setattr(concept_pricing, "ModelClient", FakeUnifiedClient)

    personas = [p.model_dump() for p in _sample_personas(3)]
    provider = _sample_provider().model_dump()

    shelf_msg = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "trueintent_compare_shelf",
                "arguments": {
                    "items": presets.SHELF_PRESETS[1]["items"],
                    "personas": personas,
                    "provider": provider,
                },
            },
        })
    )
    assert shelf_msg["result"]["isError"] is False
    shelf_data = json.loads(shelf_msg["result"]["content"][0]["text"])
    assert shelf_data["executed_personas"] == 3

    vw_msg = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "trueintent_test_concept_pricing",
                "arguments": {
                    "mode": "van_westendorp",
                    "concept_title": "测试空调",
                    "concept_description": "超静音空调",
                    "personas": personas,
                    "provider": provider,
                },
            },
        })
    )
    assert vw_msg["result"]["isError"] is False
    vw_data = json.loads(vw_msg["result"]["content"][0]["text"])
    assert vw_data["van_westendorp"]["n_respondents"] == 3
