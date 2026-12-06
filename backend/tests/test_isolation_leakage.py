"""Control test for stimulus/ground-truth physical isolation and comprehension bias sensitivity."""

from __future__ import annotations

import asyncio
import json

from trueintent import storage
from trueintent.comprehension_audit import run_stimulus_comprehension_audit
from trueintent.models import (
    ExperimentInput,
    GroundTruthLedger,
    Persona,
    Provider,
    SimulationResponse,
    VisibleStimulus,
)
from trueintent.runner import PROMPT_VERSION_ISOLATED, run as run_experiment


class StimulusReadingMockClient:
    """Simulates a consumer who reads ONLY the visible stimulus text — never hidden ground truth."""

    def __init__(self):
        self.seen_prompts: list[str] = []

    async def chat_with_meta(self, _system: str, user: str, *, image_data_urls=None):
        self.seen_prompts.append(user)
        payload = json.loads(user)
        stim = payload["当前可见页面刺激"]
        combined = " ".join([
            str(stim.get("页面标题", "")),
            str(stim.get("价格与促销横幅", "")),
            " ".join(stim.get("页面核心卖点", [])),
            str(stim.get("营销文案", "")),
        ])

        if "模糊" in combined or "详见小字" in combined:
            resp = SimulationResponse(
                natural_response="海报字太小模糊不清，根本看不出实际到手价，也没写拆旧要不要加钱。",
                selected_action="比价",
                recognized_benefits=[],
                misunderstood_benefits=["看不清真实到手价"],
                purchase_motives=[],
                purchase_barriers=["到手价不明确", "规则模糊"],
                additional_information_needed=["真实到手价", "拆旧费用"],
                direct_intent_score=2,
                perceived_final_price=None,
                perceived_conditions=[],
                hard_veto_reason="none",
            )
        elif "低至 1999" in combined:
            resp = SimulationResponse(
                natural_response="写着低至 1999 元挺便宜，打算先加购，不过没看到高空作业费说明。",
                selected_action="加购",
                recognized_benefits=["低至1999"],
                misunderstood_benefits=[],
                purchase_motives=["看起来便宜"],
                purchase_barriers=[],
                additional_information_needed=[],
                direct_intent_score=4,
                perceived_final_price=1999.0,
                perceived_conditions=[],
                hard_veto_reason="none",
            )
        else:
            resp = SimulationResponse(
                natural_response="页面写明实付到手价 2399 元，且提示需旧机残值核验及高空作业费另算，规则透明。",
                selected_action="加购",
                recognized_benefits=["实付2399元", "免费送装一体"],
                misunderstood_benefits=[],
                purchase_motives=["价格透明"],
                purchase_barriers=[],
                additional_information_needed=[],
                direct_intent_score=4,
                perceived_final_price=2399.0,
                perceived_conditions=["需旧机残值核验", "拆旧另收高空作业费"],
                hard_veto_reason="none",
            )
        return resp, {"choices": [{"message": {"content": resp.model_dump_json()}}]}, False


def _personas() -> list[Persona]:
    return [
        Persona(id="p1", segment="换新刚需", need="卧室旧空调换新", budget=2800, concern="高空费和拆旧", weight=1.0),
        Persona(id="p2", segment="价格敏感", need="控制总预算在2500内", budget=2500, concern="实际到手价是否虚标", weight=1.0),
        Persona(id="p3", segment="品质家庭", need="给父母换安静省电空调", budget=3500, concern="国补领取门槛", weight=1.0),
    ]


def test_truth_masking_sensitivity_and_zero_leakage():
    ledger = GroundTruthLedger(
        true_list_price=2999.0,
        true_net_price=2399.0,
        subsidy_cap_amount=600.0,
        mandatory_conditions=["需旧机残值核验", "拆旧另收高空作业费"],
        included_services=["免费送装一体", "整机6年质保"],
        unit_cogs_and_fulfillment_cost=1650.0,
    )
    provider = Provider(base_url="http://mock.local/v1", chat_model="mock-vlm", scoring_mode="direct_likert")

    clear_stimulus = VisibleStimulus(
        display_title="新一级能效 1.5 匹变频空调",
        display_price_banner="国补后实付到手价 2399 元",
        display_bullets=["免费送装一体", "需旧机残值核验，拆旧另收高空作业费"],
        marketing_copy="价格透明，实付 2399 元。",
    )
    blurred_stimulus = VisibleStimulus(
        display_title="新一级能效 1.5 匹变频空调",
        display_price_banner="限时特惠（海报字号模糊，详见小字）",
        display_bullets=["超值补贴"],
        marketing_copy="海报文字模糊不清，未明示价格与限制条款。",
    )
    misleading_stimulus = VisibleStimulus(
        display_title="新一级能效 1.5 匹变频空调",
        display_price_banner="国补立减低至 1999 起",
        display_bullets=["超值抢购"],
        marketing_copy="低至 1999 元到手（小字隐藏限制条件）。",
    )

    c_clear = StimulusReadingMockClient()
    r_clear = asyncio.run(run_stimulus_comprehension_audit(clear_stimulus, ledger, _personas(), provider, client=c_clear))
    c_blur = StimulusReadingMockClient()
    r_blur = asyncio.run(run_stimulus_comprehension_audit(blurred_stimulus, ledger, _personas(), provider, client=c_blur))
    c_mislead = StimulusReadingMockClient()
    r_mislead = asyncio.run(run_stimulus_comprehension_audit(misleading_stimulus, ledger, _personas(), provider, client=c_mislead))

    # Ground truth ledger MUST NOT leak into the consumer prompt!
    for prompt_str in c_blur.seen_prompts + c_mislead.seen_prompts:
        assert "2399" not in prompt_str
        assert "1650" not in prompt_str
        assert "拆旧另收高空作业费" not in prompt_str
        assert "ground_truth_ledger" not in prompt_str
        assert "商品事实" not in prompt_str

    # Blurred poster: price_unknown_rate spikes to 1.0 and triggers high refund risk warning
    assert r_clear["audit"]["price_unknown_rate"] == 0.0
    assert r_clear["audit"]["condition_miss_rate"] == 0.0
    assert r_clear["audit"]["high_refund_risk_warning"] is False

    assert r_blur["audit"]["price_unknown_rate"] == 1.0
    assert r_blur["audit"]["condition_miss_rate"] == 1.0
    assert r_blur["audit"]["high_refund_risk_warning"] is True
    assert "high_price_ambiguity" in r_blur["audit"]["risk_flags"]

    # Misleading low-price banner: optimism bias = (2399 - 1999) / 2399 = 16.67% -> triggers high refund risk
    assert r_mislead["audit"]["price_optimism_bias"] > 0.15
    assert r_mislead["audit"]["condition_miss_rate"] == 1.0
    assert r_mislead["audit"]["high_refund_risk_warning"] is True
    assert "high_price_optimism_bias" in r_mislead["audit"]["risk_flags"]


def test_isolated_experiment_runner_attaches_comprehension_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "isolated.sqlite3")
    exp = ExperimentInput.model_validate({
        "product": {
            "title": "变频卧室空调",
            "brand": "测试品牌",
            "description": "1.5 匹变频空调",
            "final_price": 2399.0,
            "benefits": "免费送装一体",
            "ground_truth_ledger": {
                "true_list_price": 2999.0,
                "true_net_price": 2399.0,
                "mandatory_conditions": ["需旧机残值核验", "拆旧另收高空作业费"],
                "included_services": ["免费送装一体"],
            },
        },
        "variants": [
            {
                "id": "A",
                "name": "清晰标注版",
                "copy": "国补后实付到手价 2399 元，需旧机残值核验，拆旧另收高空作业费。",
                "visible_stimulus": {
                    "display_title": "变频卧室空调",
                    "display_price_banner": "实付 2399 元",
                    "display_bullets": ["需旧机残值核验", "拆旧另收高空作业费"],
                    "marketing_copy": "实付 2399 元，费用透明。",
                },
            },
            {
                "id": "B",
                "name": "模糊缩字版",
                "copy": "超值补贴，海报模糊详见小字。",
                "visible_stimulus": {
                    "display_title": "变频卧室空调",
                    "display_price_banner": "限时特惠（模糊详见小字）",
                    "display_bullets": ["超值补贴"],
                    "marketing_copy": "模糊详见小字。",
                },
            },
        ],
        "personas": [p.model_dump() for p in _personas()],
        "provider": {
            "base_url": "http://mock.local/v1",
            "chat_model": "mock-vlm",
            "scoring_mode": "direct_likert",
        },
        "isolate_ground_truth": True,
        "seed": 42,
    })

    client = StimulusReadingMockClient()
    result = asyncio.run(run_experiment(exp, client))
    assert result["prompt_version"] == PROMPT_VERSION_ISOLATED
    assert "comprehension_audit" in result
    assert result["comprehension_audit"]["by_variant"]["A"]["price_unknown_rate"] == 0.0
    assert result["comprehension_audit"]["by_variant"]["B"]["price_unknown_rate"] == 1.0
    assert result["comprehension_audit"]["by_variant"]["B"]["high_refund_risk_warning"] is True
