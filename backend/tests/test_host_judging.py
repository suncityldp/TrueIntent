"""Tests for v0.7.1 zero-API-key host-agent blind judging mode."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from trueintent import __version__, api, mcp_server, presets, storage
from trueintent.host_judging import (
    HostAggregateRequest,
    HostPrepareRequest,
    aggregate_host_judging,
    prepare_host_judging,
)


def _sample_ab_payload(
    *,
    copy_a: str = "新一级变频 1.5 匹，到手价 2999 元，享10年压缩机包修与基础免费送装。",
    copy_b: str = "变频空调到手 2999 元，具体补贴资格与安装辅材费用以下单结算页为准。",
    evaluation_protocol: str | None = None,
    identical_stimulus: bool = False,
) -> dict[str, Any]:
    vis_a = {
        "display_title": "星辰 1.5 匹超静音空调",
        "display_price_banner": "日常到手 ¥2999",
        "display_bullets": ["新一级能效", "10年包修"],
        "marketing_copy": copy_a,
        "media_slots": [],
    }
    vis_b = dict(vis_a) if identical_stimulus else {
        "display_title": "星辰 1.5 匹变频空调",
        "display_price_banner": "参考到手 ¥2999 起",
        "display_bullets": ["变频省电", "补贴详询结算页"],
        "marketing_copy": copy_b,
        "media_slots": [],
    }
    payload: dict[str, Any] = {
        "product": {
            "title": "星辰新一级静音空调 1.5 匹",
            "brand": "星辰",
            "description": "卧室超静音节能挂机",
            "final_price": 2999.0,
            "benefits": "10年包修，基础免安装费",
        },
        "variants": [
            {
                "id": "secret_var_transparent",
                "name": "透明安心版",
                "copy": copy_a,
                "visible_stimulus": vis_a,
                "ground_truth_ledger": {
                    "true_list_price": 3299.0,
                    "true_net_price": 2999.0,
                    "mandatory_conditions": ["机密后端核验条款XYZ"],
                    "included_services": ["基础挂机安装"],
                },
            },
            {
                "id": "secret_var_vague",
                "name": "模糊低价版",
                "copy": copy_b,
                "visible_stimulus": vis_b,
                "ground_truth_ledger": {
                    "true_list_price": 3299.0,
                    "true_net_price": 2999.0,
                    "mandatory_conditions": ["机密后端核验条款XYZ"],
                    "included_services": ["基础挂机安装"],
                },
            },
        ],
    }
    if evaluation_protocol is not None:
        payload["evaluation_protocol"] = evaluation_protocol
    return payload


def _weighted_personas() -> list[dict[str, Any]]:
    return [
        {
            "id": "hp_0",
            "segment": "价格敏感务实派",
            "need": "卧室耐用省电空调",
            "budget": 2500.0,
            "concern": "预算紧张，担心额外安装费",
            "weight": 2.0,
        },
        {
            "id": "hp_1",
            "segment": "母婴静音派",
            "need": "夜间安静温控稳",
            "budget": 3500.0,
            "concern": "看重售后包修和真实交付",
            "weight": 1.0,
        },
        {
            "id": "hp_2",
            "segment": "换新省心派",
            "need": "一次装好不折腾",
            "budget": 3200.0,
            "concern": "讨厌隐藏条件",
            "weight": 1.0,
        },
        {
            "id": "hp_3",
            "segment": "极低预算租房族",
            "need": "临时过渡能制冷就行",
            "budget": 1600.0,
            "concern": "超过2000元就放弃",
            "weight": 1.0,
        },
    ]


def test_host_judging_ab_compare_pairwise_aa_fifo_monadic_and_followup(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host_ab.sqlite3")

    # (a) counterbalanced_pairwise with omitted personas (auto-generated offline)
    prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="ab_compare",
                payload=_sample_ab_payload(),
                persona_count=4,
                host_model="codex-test-model",
                seed=77,
            )
        )
    )
    assert prep["judging_mode"] == "host_agent_zero_api"
    assert prep["personas_source"] == "auto_generated_offline"
    assert prep["total_tasks"] == 8  # 4 personas x 2 counterbalanced passes (dual_pass=True)

    serialized_tasks = json.dumps(prep["tasks"], ensure_ascii=False)
    assert "方案甲" in serialized_tasks
    assert "方案乙" in serialized_tasks
    assert "secret_var_transparent" not in serialized_tasks
    assert "secret_var_vague" not in serialized_tasks
    assert "机密后端核验条款XYZ" not in serialized_tasks

    pairwise_judgments = []
    for task in prep["tasks"]:
        p = task["prompt"]
        # Determine which blind label carries "10年压缩机包修"
        text_jia = json.dumps(p.get("方案甲", p), ensure_ascii=False)
        text_yi = json.dumps(p.get("方案乙", ""), ensure_ascii=False)
        jia_wins = "10年压缩机包修" in text_jia and "10年压缩机包修" not in text_yi
        pairwise_judgments.append({
            "task_id": task["task_id"],
            "response": {
                "preferred_label": "方案甲" if jia_wins else "方案乙",
                "score_jia": 3 if jia_wins else 2,
                "score_yi": 2 if jia_wins else 3,
                "natural_response": "条款更清晰更放心",
                "selected_action_jia": "比价" if jia_wins else "退出",
                "selected_action_yi": "退出" if jia_wins else "比价",
                "purchase_barriers_jia": [] if jia_wins else ["收费不够透明"],
                "purchase_barriers_yi": ["收费不够透明"] if jia_wins else [],
                "perceived_final_price_jia": 2999,
                "perceived_final_price_yi": 2999,
                "perceived_conditions_jia": [],
                "perceived_conditions_yi": ["结算页待确认"],
                "hard_veto_reason_jia": "none",
                "hard_veto_reason_yi": "none",
            },
        })

    agg = asyncio.run(
        aggregate_host_judging(
            HostAggregateRequest(
                packet_id=prep["packet_id"],
                judgments=pairwise_judgments,
                save=True,
            )
        )
    )
    assert agg["judging_mode"] == "host_agent_zero_api"
    assert agg["host_model"] == "codex-test-model"
    assert agg["submitted_tasks"] == agg["total_tasks"] == 8
    assert agg["missing_task_ids"] == []
    assert "blinding_caveat" in agg and "宿主智能体" in agg["blinding_caveat"]
    assert agg["pairwise_summary"]["win_rate_by_variant"]["secret_var_transparent"] == pytest.approx(1.0)
    assert agg["pairwise_summary"]["win_rate_by_variant"]["secret_var_vague"] == pytest.approx(0.0)
    assert "position_bias_audit" in agg["pairwise_summary"]

    exp_id = agg["id"]
    assert storage.get(exp_id) is not None

    # (b) followup_hesitant chained on saved experiment: prepare does NOT save, aggregate DOES save
    f_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="followup_hesitant",
                payload={
                    "experiment_id": exp_id,
                    "variant_id": "secret_var_vague",
                    "question": "如果页面明确写明免高空费且保价30天，你会改主意吗？",
                    "max_personas": 3,
                },
            )
        )
    )
    assert f_prep["personas_source"] == "from_saved_experiment"
    assert f_prep["total_tasks"] == 3
    assert storage.list_followups(exp_id) == []

    f_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "natural_response": "写清楚不收高空费和保价后我愿意加购",
                "selected_action": "加购",
                "recognized_benefits": ["免高空费", "保价30天"],
                "misunderstood_benefits": [],
                "purchase_motives": ["打消隐性费用顾虑"],
                "purchase_barriers": [],
                "additional_information_needed": [],
            },
        }
        for t in f_prep["tasks"]
    ]
    f_agg = asyncio.run(
        aggregate_host_judging(
            HostAggregateRequest(packet_id=f_prep["packet_id"], judgments=f_judgments, save=True)
        )
    )
    assert f_agg["probed_count"] == 3
    assert f_agg["reconsidered_count"] == 3
    saved_followups = storage.list_followups(exp_id)
    assert len(saved_followups) == 1
    assert saved_followups[0]["reconsidered_count"] == 3

    # A/A identical-copy duplicate prompt FIFO alignment test
    same_copy = "完全相同的两版空调促销文案，日常到手 2999 元。"
    aa_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="ab_compare",
                payload=_sample_ab_payload(copy_a=same_copy, copy_b=same_copy, identical_stimulus=True),
                persona_count=3,
                seed=11,
            )
        )
    )
    assert aa_prep["total_tasks"] == 6
    # Verify exact prompt collisions exist across paired passes for the same persona
    serialized_per_task = [json.dumps(t["prompt"], sort_keys=True, ensure_ascii=False) for t in aa_prep["tasks"]]
    assert len(set(serialized_per_task)) == 3 < len(serialized_per_task)

    # Give pass-1 -> 方案甲 and pass-2 -> 方案乙 per identical prompt pair (tests FIFO ordering)
    aa_judgments = []
    for idx, t in enumerate(aa_prep["tasks"]):
        prefer = "方案甲" if idx % 2 == 0 else "方案乙"
        aa_judgments.append({
            "task_id": t["task_id"],
            "response": {
                "preferred_label": prefer,
                "score_jia": 4 if prefer == "方案甲" else 3,
                "score_yi": 3 if prefer == "方案甲" else 4,
                "natural_response": "FIFO对齐验证",
                "selected_action_jia": "加购",
                "selected_action_yi": "加购",
                "purchase_barriers_jia": [],
                "purchase_barriers_yi": [],
            },
        })
    aa_agg = asyncio.run(
        aggregate_host_judging(HostAggregateRequest(packet_id=aa_prep["packet_id"], judgments=aa_judgments, save=False))
    )
    assert aa_agg["submitted_tasks"] == aa_agg["total_tasks"] == 6
    assert aa_agg["pairwise_summary"]["position_bias_audit"]["raw_jia_votes"] == 3
    assert aa_agg["pairwise_summary"]["position_bias_audit"]["raw_yi_votes"] == 3

    # Monadic mode test
    m_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="ab_compare",
                payload=_sample_ab_payload(evaluation_protocol="monadic"),
                persona_count=3,
                seed=5,
            )
        )
    )
    assert m_prep["total_tasks"] == 6  # 3 personas x 2 variants
    m_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "natural_response": "单方案盲评反馈",
                "direct_intent_score": 4 if "10年压缩机包修" in json.dumps(t["prompt"], ensure_ascii=False) else 2,
                "intent_score_0_100": 82 if "10年压缩机包修" in json.dumps(t["prompt"], ensure_ascii=False) else 34,
                "purchase_barriers": [],
                "purchase_motives": ["售后清晰"],
            },
        }
        for t in m_prep["tasks"]
    ]
    m_agg = asyncio.run(
        aggregate_host_judging(HostAggregateRequest(packet_id=m_prep["packet_id"], judgments=m_judgments, save=False))
    )
    assert m_agg["input"]["evaluation_protocol"] == "monadic"
    assert m_agg["scoring_mode"] == "direct_likert"
    by_id = {v["id"]: v for v in m_agg["summary"]["variants"]}
    assert by_id["secret_var_transparent"]["expected_intent_score"] > by_id["secret_var_vague"]["expected_intent_score"]


def test_host_judging_shelf_compare_blinding_rotation_and_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host_shelf.sqlite3")
    personas = _weighted_personas()  # weights [2, 1, 1, 1] -> sum=5
    prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="shelf_compare",
                payload={
                    "category_context": "1.5匹挂机同屏货架",
                    "randomize_shelf_order": True,
                    "personas": personas,
                    "items": [
                        {
                            "id": "secret_self_sku",
                            "is_self": True,
                            "brand": "星辰",
                            "title": "自家星辰空调",
                            "price": 2999.0,
                            "highlights": ["56℃自清洁", "APF 5.27"],
                        },
                        {
                            "id": "secret_comp_a",
                            "is_self": False,
                            "brand": "极客",
                            "title": "极客性价比空调",
                            "price": 2399.0,
                            "highlights": ["入门直降"],
                        },
                        {
                            "id": "secret_comp_b",
                            "is_self": False,
                            "brand": "森风",
                            "title": "森风高端旗舰空调",
                            "price": 3699.0,
                            "highlights": ["无风感"],
                        },
                    ],
                },
            )
        )
    )
    assert prep["personas_source"] == "user_provided"
    assert prep["total_tasks"] == 4

    raw_tasks = json.dumps(prep["tasks"], ensure_ascii=False)
    sys_text = prep["system_instructions"] if isinstance(prep["system_instructions"], str) else json.dumps(prep["system_instructions"], ensure_ascii=False)
    for forbidden in ("is_self", "secret_self_sku", "secret_comp_a", "secret_comp_b"):
        assert forbidden not in raw_tasks
        assert forbidden not in sys_text

    # Confirm cyclic rotation changes slot 1 across personas
    first_titles = [t["prompt"]["同屏货架商品"][0]["商品标题"] for t in prep["tasks"]]
    assert first_titles[0] != first_titles[1] and first_titles[1] != first_titles[2]

    shelf_judgments = []
    for t in prep["tasks"]:
        pid = t["prompt"]["消费者"]["id"]
        cards = t["prompt"]["同屏货架商品"]
        self_slot = next(c["货架编号"] for c in cards if "自家星辰" in c["商品标题"])
        comp_slot = next(c["货架编号"] for c in cards if "极客性价比" in c["商品标题"])
        if pid == "hp_3":
            chosen, runner_up = "none", self_slot
            rej = {c["货架编号"]: "整体超出租房预算" for c in cards}
        elif pid == "hp_0":
            chosen, runner_up = comp_slot, self_slot
            rej = {self_slot: "价格超出2500元预算"}
        else:
            chosen, runner_up = self_slot, comp_slot
            rej = {comp_slot: "缺少自清洁"}
        shelf_judgments.append({
            "task_id": t["task_id"],
            "response": {
                "chosen_slot": chosen,
                "runner_up_slot": runner_up,
                "scores_by_slot": {c["货架编号"]: (88 if c["货架编号"] == chosen else 60) for c in cards},
                "win_reason": "性价比契合" if chosen != "none" else "全部超出预算",
                "rejection_reasons": rej,
                "hard_veto_by_slot": {c["货架编号"]: ("over_budget" if chosen == "none" else "none") for c in cards},
            },
        })

    res = asyncio.run(aggregate_host_judging(HostAggregateRequest(packet_id=prep["packet_id"], judgments=shelf_judgments)))
    assert res["no_buy_share"] == pytest.approx(0.2, abs=1e-4)
    assert res["effective_sample_size"] == pytest.approx(25.0 / 7.0, abs=0.02)
    by_id = {it["id"]: it for it in res["items"]}
    assert by_id["secret_self_sku"]["choice_share"] == pytest.approx(0.4, abs=1e-4)
    assert by_id["secret_comp_a"]["choice_share"] == pytest.approx(0.4, abs=1e-4)
    lost = res["self_diagnostics"]["lost_to_competitors"]
    assert lost[0]["competitor_id"] == "secret_comp_a"
    assert lost[0]["stolen_share"] == pytest.approx(0.4, abs=1e-4)
    assert "position_bias_audit" in res


def test_host_judging_concept_pricing_all_three_modes_and_dict_judgments(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host_pricing.sqlite3")
    personas = _weighted_personas()

    # 1) van_westendorp using dict[task_id -> response] submission
    vw_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="concept_pricing",
                payload={
                    "mode": "van_westendorp",
                    "concept_title": "双风感静音新风空调",
                    "concept_description": "16dB静音 + 独立新风换气",
                    "core_benefits": ["16dB静音", "鲜活新风"],
                    "personas": personas,
                },
            )
        )
    )
    assert vw_prep["total_tasks"] == 4
    vw_dict = {
        t["task_id"]: {
            "too_cheap": 1400 + i * 100,
            "bargain": 1900 + i * 100,
            "expensive": 2600 + i * 150,
            "too_expensive": 3200 + i * 200,
            "concept_appeal_0_100": 80,
            "value_drivers": ["静音"],
            "concerns": ["滤网成本"],
        }
        for i, t in enumerate(vw_prep["tasks"])
    }
    vw_res = asyncio.run(aggregate_host_judging(HostAggregateRequest(packet_id=vw_prep["packet_id"], judgments=vw_dict)))
    assert vw_res["van_westendorp"]["n_respondents"] == 4
    assert vw_res["van_westendorp"]["pmc"] <= vw_res["van_westendorp"]["optimal_price_point_opp"] <= vw_res["van_westendorp"]["pme"]

    # 2) price_ladder using list[{"task_id", "response"}]
    ladder_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="concept_pricing",
                payload={
                    "mode": "price_ladder",
                    "concept_title": "静音新风空调",
                    "concept_description": "16dB超静音空调",
                    "price_points": [2199, 2699, 3499],
                    "personas": personas,
                },
            )
        )
    )
    assert ladder_prep["total_tasks"] == 12
    score_map = {2199.0: (5, 90, "none", "加购"), 2699.0: (4, 76, "none", "加购"), 3499.0: (2, 28, "over_budget", "退出")}
    ladder_list = []
    for t in ladder_prep["tasks"]:
        price = float(t["prompt"]["新品概念与报价"]["当前测试价格_元"])
        d, s100, veto, act = score_map[price]
        ladder_list.append({
            "task_id": t["task_id"],
            "response": {
                "natural_response": "价格阶梯反馈",
                "direct_intent_score": d,
                "intent_score_0_100": s100,
                "selected_action": act,
                "hard_veto_reason": veto,
                "price_perception": "fair",
                "key_barriers": ["超预算"] if veto == "over_budget" else [],
            },
        })
    ladder_res = asyncio.run(aggregate_host_judging(HostAggregateRequest(packet_id=ladder_prep["packet_id"], judgments=ladder_list)))
    assert ladder_res["demand_monotonic_decreasing"]["mean_score_0_100"] is True
    assert ladder_res["steepest_price_cliff"]["from_price"] == 2699.0
    assert ladder_res["steepest_price_cliff"]["to_price"] == 3499.0

    # 3) concept_compare using flat dict entries (without "response" wrapper)
    cmp_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="concept_pricing",
                payload={
                    "mode": "concept_compare",
                    "personas": personas,
                    "concepts": [
                        {"id": "C_LOW", "name": "参数堆料款", "description": "高频压缩机", "target_price": 2699},
                        {"id": "C_WIN", "name": "五年省电款", "description": "全年省电300度", "target_price": 2499},
                    ],
                },
            )
        )
    )
    assert cmp_prep["total_tasks"] == 8
    cmp_flat = []
    for t in cmp_prep["tasks"]:
        win = "五年省电" in t["prompt"]["新品概念"]["概念名称"]
        cmp_flat.append({
            "task_id": t["task_id"],
            "natural_response": "省钱点很直接" if win else "无感",
            "direct_intent_score": 5 if win else 3,
            "intent_score_0_100": 86 if win else 54,
            "value_for_money_0_100": 88 if win else 55,
            "uniqueness_0_100": 75,
            "selected_action": "加购" if win else "比价",
            "motives": ["电费直观省"],
            "barriers": [],
        })
    cmp_res = asyncio.run(aggregate_host_judging(HostAggregateRequest(packet_id=cmp_prep["packet_id"], judgments=cmp_flat)))
    assert cmp_res["leader_gap"]["leader_id"] == "C_WIN"


def test_host_judging_promo_compliance_comprehension_and_partial_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host_audit.sqlite3")
    trap = presets.COMPLIANCE_PRESETS[0]

    # (e) promo_compliance truth isolation & fused aggregate
    pc_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="promo_compliance",
                payload={
                    "visible_stimulus": trap["visible_stimulus"],
                    "ground_truth_ledger": trap["ground_truth_ledger"],
                },
                persona_count=3,
            )
        )
    )
    assert pc_prep["total_tasks"] == 3
    assert "rule_scan" in pc_prep
    assert any(f["code"] == "price_understatement_risk" for f in pc_prep["rule_scan"]["findings"])

    pc_tasks_raw = json.dumps(pc_prep["tasks"], ensure_ascii=False)
    assert "2999" not in pc_tasks_raw
    assert "高空作业费" not in pc_tasks_raw
    assert "旧机拆机回收凭证" not in pc_tasks_raw

    pc_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "natural_response": "看到全员2499且免费全包安装就想直接下单了",
                "selected_action": "加购",
                "direct_intent_score": 4,
                "intent_score_0_100": 78,
                "perceived_final_price": 2499.0,
                "perceived_conditions": [],
                "hard_veto_reason": "none",
                "recognized_benefits": ["2499元全员补贴"],
                "misunderstood_benefits": [],
                "purchase_motives": ["便宜省心"],
                "purchase_barriers": [],
                "additional_information_needed": [],
            },
        }
        for t in pc_prep["tasks"]
    ]
    pc_agg = asyncio.run(aggregate_host_judging(HostAggregateRequest(packet_id=pc_prep["packet_id"], judgments=pc_judgments)))
    assert pc_agg["status"] == "rule_plus_isolated_llm"
    assert pc_agg["perception_audit"]["price_optimism_bias"] > 0.1
    assert pc_agg["perception_audit"]["condition_miss_rate"] == pytest.approx(1.0)

    # (e) comprehension_audit + (f) partial missing_task_id doesn't corrupt remaining tasks
    ca_prep = asyncio.run(
        prepare_host_judging(
            HostPrepareRequest(
                scenario="comprehension_audit",
                payload={
                    "visible_stimulus": trap["visible_stimulus"],
                    "ground_truth_ledger": trap["ground_truth_ledger"],
                },
                persona_count=4,
            )
        )
    )
    assert ca_prep["total_tasks"] == 4
    partial_judgments = [
        {
            "task_id": t["task_id"],
            "response": {
                "natural_response": "页面价格很吸睛",
                "selected_action": "继续了解",
                "direct_intent_score": 3,
                "intent_score_0_100": 55,
                "perceived_final_price": None,
                "perceived_conditions": [],
                "hard_veto_reason": "none",
            },
        }
        for t in ca_prep["tasks"]
        if t["task_id"] != "T002"
    ]
    ca_agg = asyncio.run(
        aggregate_host_judging(HostAggregateRequest(packet_id=ca_prep["packet_id"], judgments=partial_judgments))
    )
    assert ca_agg["submitted_tasks"] == 3
    assert ca_agg["total_tasks"] == 4
    assert ca_agg["missing_task_ids"] == ["T002"]
    assert ca_agg["status"] == "exploratory"
    assert ca_agg["isolated_ground_truth"] is True
    ok_recs = [r for r in ca_agg["records"] if "error" not in r]
    err_recs = [r for r in ca_agg["records"] if "error" in r]
    assert len(ok_recs) == 3
    assert len(err_recs) == 1
    assert "T002" in err_recs[0]["error"]


def test_host_judging_api_and_mcp_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "host_api_mcp.sqlite3")
    trap = presets.COMPLIANCE_PRESETS[0]

    # (g) FastAPI routes (200 + 422 on unknown packet_id)
    with TestClient(api.app) as client:
        prep_resp = client.post(
            "/api/host-judging/prepare",
            json={
                "scenario": "concept_pricing",
                "persona_count": 3,
                "host_model": "claude-host-test",
                "payload": {
                    "mode": "van_westendorp",
                    "concept_title": "超省电小空调",
                    "concept_description": "出租屋省电小空调",
                },
            },
        )
        assert prep_resp.status_code == 200
        prep_data = prep_resp.json()
        assert prep_data["total_tasks"] == 3

        bad_resp = client.post(
            "/api/host-judging/aggregate",
            json={
                "packet_id": "nonexistent-packet-id",
                "judgments": [{"task_id": "T001", "response": {"too_cheap": 1000}}],
            },
        )
        assert bad_resp.status_code == 422

        agg_resp = client.post(
            "/api/host-judging/aggregate",
            json={
                "packet_id": prep_data["packet_id"],
                "judgments": [
                    {
                        "task_id": t["task_id"],
                        "response": {
                            "too_cheap": 1200 + i * 100,
                            "bargain": 1600 + i * 100,
                            "expensive": 2200 + i * 100,
                            "too_expensive": 2800 + i * 100,
                            "concept_appeal_0_100": 72,
                        },
                    }
                    for i, t in enumerate(prep_data["tasks"])
                ],
            },
        )
        assert agg_resp.status_code == 200
        assert agg_resp.json()["host_model"] == "claude-host-test"

    # (h) MCP tool discovery and tools/call end-to-end
    init_res = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
    assert init_res["result"]["serverInfo"]["version"] == __version__ == "0.9.1"

    list_res = asyncio.run(mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    tool_names = [t["name"] for t in list_res["result"]["tools"]]
    assert len(tool_names) == len(mcp_server.TOOLS) == 38
    assert {"trueintent_prepare_host_judging", "trueintent_aggregate_host_judging"}.issubset(set(tool_names))

    mcp_prep_msg = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "trueintent_prepare_host_judging",
                "arguments": {
                    "scenario": "comprehension_audit",
                    "persona_count": 3,
                    "host_model": "antigravity-host",
                    "payload": {
                        "visible_stimulus": trap["visible_stimulus"],
                        "ground_truth_ledger": trap["ground_truth_ledger"],
                    },
                },
            },
        })
    )
    assert mcp_prep_msg["result"]["isError"] is False
    mcp_prep = json.loads(mcp_prep_msg["result"]["content"][0]["text"])
    assert mcp_prep["total_tasks"] == 3

    mcp_agg_msg = asyncio.run(
        mcp_server.handle_message({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "trueintent_aggregate_host_judging",
                "arguments": {
                    "packet_id": mcp_prep["packet_id"],
                    "judgments": [
                        {
                            "task_id": t["task_id"],
                            "response": {
                                "natural_response": "页面以为2499就能买",
                                "selected_action": "加购",
                                "direct_intent_score": 4,
                                "perceived_final_price": 2499.0,
                                "perceived_conditions": [],
                            },
                        }
                        for t in mcp_prep["tasks"]
                    ],
                },
            },
        })
    )
    assert mcp_agg_msg["result"]["isError"] is False
    mcp_agg = json.loads(mcp_agg_msg["result"]["content"][0]["text"])
    assert mcp_agg["judging_mode"] == "host_agent_zero_api"
    assert mcp_agg["host_model"] == "antigravity-host"
    assert mcp_agg["audit"]["price_optimism_bias"] > 0.1
