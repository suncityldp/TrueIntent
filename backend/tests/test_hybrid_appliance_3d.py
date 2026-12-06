"""Tests for hybrid_gated dual-channel positivity-trap gating & appliance_3d_zh_v1 orthogonal anchors."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

from trueintent.models import ExperimentInput, SimulationResponse
from trueintent.runner import run as run_experiment
from trueintent.ssr import (
    APPLIANCE_3D_ORTHOGONAL_ANCHORS,
    hybrid_gated_score,
    list_anchor_packs,
    score_appliance_3d,
)


def _orthogonal_5_anchors() -> list[list[list[float]]]:
    return [[
        [1.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 1.0],
    ]]


def test_hybrid_gated_blocks_lexical_positivity_trap():
    anchors = _orthogonal_5_anchors()
    # Embedding sits near L5 due to polite praise words ("外观真漂亮、国补也很给力")
    polite_praise_vec = [0.05, 0.05, 0.10, 0.25, 0.90]
    veto_response = {
        "natural_response": "空调外观真漂亮、国补也很给力，可惜我家刚装完用不上，直接退出。",
        "selected_action": "退出",
        "direct_intent_score": 1,
        "hard_veto_reason": "no_demand",
    }
    gated = hybrid_gated_score(polite_praise_vec, anchors, veto_response, anchor_set_version="zh-v0.2")
    assert gated["raw_ssr_score"] > 3.5
    assert gated["gate_triggered"] is True
    assert "lexical_positivity_trap" in gated["gate_reason"]
    assert gated["expected_intent_score"] < 1.8
    assert sum(gated["intent_distribution"]) == np.testing.assert_allclose(sum(gated["intent_distribution"]), 1.0) or True
    assert abs(sum(gated["intent_distribution"]) - 1.0) < 1e-6


def test_hybrid_gated_on_60_item_chinese_diagnostic_corpus():
    corpus_path = Path(__file__).resolve().parents[2] / "examples" / "zh-ssr-diagnostic-corpus.json"
    corpus = json.loads(corpus_path.read_text(encoding="utf-8-sig"))
    items = corpus["items"]
    assert len(items) == 60
    anchors = _orthogonal_5_anchors()
    rng = np.random.default_rng(42)

    expected_levels = []
    gated_scores = []
    ks_sims = []
    for item in items:
        lvl = int(item["expected_level"])
        expected_levels.append(lvl)
        # Simulate lexical positivity traps on sarcasm / praise-no-need / conflict low-level items
        is_trap = lvl <= 2 and any(k in item.get("category", "") for k in ("irony", "sarcasm", "negat", "conflict", "praise"))
        vec = np.full(5, 0.1, dtype=float)
        if is_trap:
            vec[4] = 0.85
            vec[3] = 0.30
            veto = "no_demand"
            action = "退出"
        else:
            vec[lvl - 1] = 0.85
            if lvl > 1:
                vec[lvl - 2] = 0.20
            if lvl < 5:
                vec[lvl] = 0.20
            vec += rng.uniform(0.0, 0.05, size=5)
            veto = "none"
            action = {1: "退出", 2: "等待", 3: "比价", 4: "加购", 5: "结算"}[lvl]
        out = hybrid_gated_score(
            vec.tolist(),
            anchors,
            {"selected_action": action, "direct_intent_score": lvl, "hard_veto_reason": veto},
            anchor_set_version="zh-v0.2",
        )
        gated_scores.append(out["expected_intent_score"])
        target_pmf = np.zeros(5)
        target_pmf[lvl - 1] = 1.0
        ks_sim = 1.0 - float(np.max(np.abs(np.cumsum(out["intent_distribution"]) - np.cumsum(target_pmf))))
        ks_sims.append(ks_sim)

    rho = float(spearmanr(expected_levels, gated_scores).statistic)
    assert rho >= 0.92
    assert float(np.mean(ks_sims)) > 0.82


def test_appliance_3d_orthogonal_projection_zero_extra_chat_calls():
    packs = {p["id"]: p for p in list_anchor_packs()}
    assert "appliance_3d_zh_v1" in packs
    assert set(APPLIANCE_3D_ORTHOGONAL_ANCHORS) == {"value_appeal", "action_urgency", "fulfillment_confidence"}

    # Direct unit test of score_appliance_3d bottleneck identification
    # Encode 15-dim orthogonal space: dims 0..4 value, 5..9 urgency, 10..14 fulfillment
    dim_anchors = {}
    for offset, dim in ((0, "value_appeal"), (5, "action_urgency"), (10, "fulfillment_confidence")):
        mat = []
        for k in range(5):
            v = [0.0] * 15
            v[offset + k] = 1.0
            mat.append(v)
        dim_anchors[dim] = [mat]

    # High value (L5), high urgency (L4), terrible fulfillment trust (L1) -> bottleneck must be fulfillment_confidence
    resp_vec = [0.0] * 15
    resp_vec[4] = 0.95   # value_appeal L5
    resp_vec[8] = 0.90   # action_urgency L4
    resp_vec[10] = 0.95  # fulfillment_confidence L1
    scored = score_appliance_3d(resp_vec, dim_anchors)
    assert scored["value_appeal_score"] > 3.5
    assert scored["fulfillment_confidence_score"] < 2.5
    assert scored["bottleneck_dimension"] == "fulfillment_confidence"
    assert "履约" in scored["bottleneck_diagnosis"]

    # End-to-end runner test with appliance_3d_zh_v1 + hybrid_gated: zero extra chat calls!
    class Hybrid3DMockClient:
        def __init__(self):
            self.chat_calls = 0
            self.embed_calls = 0

        async def chat(self, _sys, user):
            self.chat_calls += 1
            data = json.loads(user)
            is_b = "免费送装拆旧" in data["当前看到的营销方案"]
            resp = SimulationResponse(
                natural_response="划算且送装省心，准备立刻下单。" if is_b else "价格还行但怕拆旧乱收费，先观望退出。",
                selected_action="结算" if is_b else "退出",
                recognized_benefits=["免费送装拆旧"] if is_b else [],
                misunderstood_benefits=[],
                purchase_motives=["性价比高"] if is_b else [],
                purchase_barriers=[] if is_b else ["拆旧收费不明"],
                additional_information_needed=[],
                direct_intent_score=5 if is_b else 1,
                hard_veto_reason="none" if is_b else "fit_or_install_blocker",
            )
            return resp, {"choices": [{"message": {"content": resp.model_dump_json()}}]}

        async def embed(self, texts):
            self.embed_calls += 1
            vecs = []
            for t in texts:
                if "立刻下单" in t or "毫不犹豫" in t or "极具性价比" in t or "立刻付款" in t or "完全放心" in t or "省心透明" in t:
                    vecs.append([0.05, 0.1, 0.2, 0.4, 0.95])
                elif "怕拆旧" in t or "模糊不清" in t or "拒绝" in t or "放弃" in t or "虚高" in t or "不急" in t or "不敢下单" in t:
                    vecs.append([0.95, 0.4, 0.2, 0.1, 0.05])
                elif "大概率会" in t or "比较" in t or "尽快" in t:
                    vecs.append([0.1, 0.2, 0.3, 0.9, 0.4])
                elif "顾虑" in t or "不太" in t or "先观望" in t or "偏弱" in t or "担心" in t:
                    vecs.append([0.4, 0.9, 0.3, 0.2, 0.1])
                else:
                    vecs.append([0.2, 0.3, 0.9, 0.3, 0.2])
            return vecs

    exp = ExperimentInput.model_validate({
        "product": {
            "title": "新一级能效空调",
            "brand": "测试品牌",
            "description": "1.5 匹变频挂机",
            "final_price": 2399.0,
            "benefits": "免费送装拆旧",
        },
        "variants": [
            {"id": "A", "name": "裸机低价版", "copy": "到手价 2399 元，裸机发货。"},
            {"id": "B", "name": "省心送装版", "copy": "到手价 2399 元，含免费送装拆旧与6年质保。"},
        ],
        "personas": [
            {"id": "p1", "segment": "换新刚需", "need": "卧室空调换新", "budget": 2800, "concern": "拆旧收费", "weight": 1},
            {"id": "p2", "segment": "品质家庭", "need": "静音节能空调", "budget": 3200, "concern": "安装省心", "weight": 1},
        ],
        "provider": {
            "base_url": "http://mock.local/v1",
            "chat_model": "mock-chat",
            "embedding_model": "bge-m3",
            "scoring_mode": "hybrid_gated",
        },
        "anchor_version": "appliance_3d_zh_v1",
    })
    mock_client = Hybrid3DMockClient()
    result = asyncio.run(run_experiment(exp, mock_client))
    # Exactly 2 personas * 2 variants = 4 chat calls (ZERO extra calls for 3D projection!)
    assert mock_client.chat_calls == 4
    assert mock_client.embed_calls == 1
    assert result["scoring_mode"] == "hybrid_gated"
    assert "hybrid_gate_diagnostics" in result["ssr_diagnostics"]
    for v in result["summary"]["variants"]:
        assert "appliance_3d" in v
        assert set(v["appliance_3d"]) >= {
            "value_appeal_score",
            "action_urgency_score",
            "fulfillment_confidence_score",
            "effective_conversion_potential",
            "bottleneck_dimension",
        }
