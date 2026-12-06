"""Control tests for double-blind counterbalanced pairwise position bias & anytime-valid early stopping."""

from __future__ import annotations

import asyncio
import json
import random

from trueintent.models import ExperimentInput, Persona
from trueintent.runner import PROMPT_VERSION_PAIRWISE, run as run_experiment
from trueintent.uncertainty import sequential_win_confidence_sequence


def _make_pairwise_experiment(n_personas: int, *, copy_a: str, copy_b: str, early_stopping: bool = False) -> ExperimentInput:
    personas = [
        Persona(
            id=f"p{i:02d}",
            segment=f"分群-{i % 4}",
            need=f"家庭选购卧室空调需求-{i}",
            budget=2500.0 + (i % 5) * 300.0,
            concern="担心价格虚标与安装隐性收费",
            weight=1.0,
        ).model_dump()
        for i in range(1, n_personas + 1)
    ]
    return ExperimentInput.model_validate({
        "product": {
            "title": "1.5 匹变频空调",
            "brand": "测试品牌",
            "description": "新一级能效低噪空调",
            "final_price": 2399.0,
            "benefits": "免费送装拆旧",
        },
        "variants": [
            {"id": "A", "name": "方案A内部名不应泄露", "copy": copy_a},
            {"id": "B", "name": "方案B内部名不应泄露", "copy": copy_b},
        ],
        "personas": personas,
        "provider": {
            "base_url": "http://mock.local/v1",
            "chat_model": "mock-pairwise",
            "scoring_mode": "direct_likert",
        },
        "evaluation_protocol": "counterbalanced_pairwise",
        "early_stopping": early_stopping,
        "early_stopping_batch_size": 8,
        "early_stopping_min_delta": 0.15,
        "seed": 42,
    })


class PositionBiasedMockClient:
    """Simulates an LLM with severe 100% primacy bias (always prefers 方案甲 when stimuli are identical)."""

    def __init__(self):
        self.calls = 0
        self.seen_prompts: list[str] = []

    async def chat_json_raw(self, _system: str, user: str, *, use_cache=None, cache_namespace=""):
        self.calls += 1
        self.seen_prompts.append(user)
        return {
            "preferred_label": "方案甲",
            "score_jia": 4,
            "score_yi": 3,
            "natural_response": "位置靠前的方案甲更顺眼。",
            "selected_action_jia": "加购",
            "selected_action_yi": "比价",
            "purchase_barriers_jia": [],
            "purchase_barriers_yi": ["顺序靠后"],
        }, {"choices": [{"message": {"content": "{}"}}]}, False


class UnbiasedNullMockClient:
    """Simulates an unbiased LLM on two identical stimuli across 48 comparisons."""

    def __init__(self, seed: int = 123):
        self.rng = random.Random(seed)
        self.calls = 0

    async def chat_json_raw(self, _system: str, user: str, *, use_cache=None, cache_namespace=""):
        self.calls += 1
        pref = "方案甲" if (self.calls % 2 == 0) else "方案乙"
        return {
            "preferred_label": pref,
            "score_jia": 3,
            "score_yi": 3,
            "natural_response": "两版内容完全一致。",
            "selected_action_jia": "比价",
            "selected_action_yi": "比价",
            "purchase_barriers_jia": [],
            "purchase_barriers_yi": [],
        }, {"choices": [{"message": {"content": "{}"}}]}, False


class StrongSignalPairwiseClient:
    """Consistently prefers the variant containing '免费送装拆旧全包' regardless of 甲/乙 position."""

    def __init__(self):
        self.calls = 0

    async def chat_json_raw(self, _system: str, user: str, *, use_cache=None, cache_namespace=""):
        self.calls += 1
        data = json.loads(user)
        jia_txt = json.dumps(data["方案甲"], ensure_ascii=False)
        yi_txt = json.dumps(data["方案乙"], ensure_ascii=False)
        if "免费送装拆旧全包" in jia_txt and "免费送装拆旧全包" not in yi_txt:
            pref, sj, sy = "方案甲", 5, 2
        elif "免费送装拆旧全包" in yi_txt and "免费送装拆旧全包" not in jia_txt:
            pref, sj, sy = "方案乙", 2, 5
        else:
            pref, sj, sy = "neither", 2, 2
        return {
            "preferred_label": pref,
            "score_jia": sj,
            "score_yi": sy,
            "natural_response": "免费送装拆旧全包明显更省心。",
            "selected_action_jia": "结算" if sj == 5 else "退出",
            "selected_action_yi": "结算" if sy == 5 else "退出",
            "purchase_barriers_jia": [],
            "purchase_barriers_yi": [],
        }, {"choices": [{"message": {"content": "{}"}}]}, False


def test_counterbalanced_pairwise_cancels_position_bias_and_hides_internal_names():
    # 1. Dual-pass counterbalancing on N <= 12 cancels even a 100% position-biased LLM!
    exp_small = _make_pairwise_experiment(10, copy_a="到手价2399元", copy_b="到手价2399元")
    biased_client = PositionBiasedMockClient()
    res_small = asyncio.run(run_experiment(exp_small, biased_client))
    assert res_small["prompt_version"] == PROMPT_VERSION_PAIRWISE
    assert res_small["pairwise_summary"]["dual_pass_counterbalanced"] is True
    assert res_small["pairwise_summary"]["net_win_delta_a_minus_b"] == 0.0
    assert res_small["pairwise_summary"]["win_rate_by_variant"]["A"] == 0.0
    assert res_small["pairwise_summary"]["win_rate_by_variant"]["B"] == 0.0
    assert res_small["pairwise_summary"]["position_bias_audit"]["position_bias_alert"] is True
    # Double-blind check: internal variant names must not leak into prompt!
    for prompt_str in biased_client.seen_prompts:
        assert "方案A内部名不应泄露" not in prompt_str
        assert "方案B内部名不应泄露" not in prompt_str
        assert "方案甲" in prompt_str and "方案乙" in prompt_str

    # 2. 48-run identical-stimulus null bias test (p > 0.5)
    exp_48 = _make_pairwise_experiment(48, copy_a="到手价2399元", copy_b="到手价2399元")
    null_client = UnbiasedNullMockClient()
    res_48 = asyncio.run(run_experiment(exp_48, null_client))
    audit = res_48["pairwise_summary"]["position_bias_audit"]
    assert audit["raw_jia_votes"] + audit["raw_yi_votes"] == 48
    assert audit["two_sided_binomial_p_value"] > 0.5
    assert audit["position_bias_alert"] is False


def test_anytime_valid_early_stopping_cuts_calls_over_half_on_clear_winner():
    exp = _make_pairwise_experiment(
        40,
        copy_a="到手价2399元，免费送装拆旧全包，6年整机质保",
        copy_b="到手价2399元，仅含裸机",
        early_stopping=True,
    )
    client = StrongSignalPairwiseClient()
    result = asyncio.run(run_experiment(exp, client))
    es = result["early_stopping"]
    assert es["enabled"] is True
    assert es["stopped_early"] is True
    assert es["convergence_tier"] == "fast_high_confidence"
    assert es["executed_personas"] < 40
    assert es["calls_saved"] >= 16
    assert result["pairwise_summary"]["win_rate_by_variant"]["A"] == 1.0


def test_sequential_confidence_sequence_futility_stopping():
    # Alternating tiny zero-mean noise should trigger futility stopping inside [-0.25, +0.25]
    deltas = [0.05 if i % 2 == 0 else -0.05 for i in range(64)]
    cs = sequential_win_confidence_sequence(deltas, alpha=0.05, min_delta=0.25, min_samples=8, variance_floor=0.04)
    assert cs["should_stop"] is True
    assert cs["decision"] == "stop_futility"
    assert cs["convergence_tier"] == "futility_equivalent"
