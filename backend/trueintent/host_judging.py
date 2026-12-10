"""Zero-API-key host-agent blind judging orchestration (v0.7.1)."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from . import persona_tools, runner, storage
from .comprehension_audit import run_stimulus_comprehension_audit
from .concept_pricing import ConceptPricingRequest, run_concept_pricing
from .models import ExperimentInput, GroundTruthLedger, Persona, Provider, SimulationResponse, VisibleStimulus
from .promo_compliance import PromoComplianceRequest, run_promo_compliance_scan, scan_promo_rules
from .shelf_comparison import ShelfComparisonRequest, run_shelf_comparison

HostScenario = Literal[
    "ab_compare",
    "shelf_compare",
    "concept_pricing",
    "comprehension_audit",
    "promo_compliance",
    "followup_hesitant",
]

_VALID_ACTIONS = ("继续了解", "点击", "比价", "等待", "加购", "结算", "退出")
_VALID_HARD_VETOS = ("none", "over_budget", "no_demand", "subsidy_ineligible", "fit_or_install_blocker")
_MISSING_SENTINEL = object()

BLINDING_CAVEAT_ZH = (
    "本结果由宿主智能体自身模型（零本地模型 / 零外部 API Key）完成评判，TrueIntent 引擎负责真值隔离、"
    "顺位轮换及精确统计聚合。若所有任务在同一会话上下文内串行作答，可能存在跨题记忆或聊天气氛串味；"
    "如需更严格盲测，建议由宿主智能体通过独立无工具子代理分批评判。结果仍属探索性初筛，不等同真实成交率/GMV。"
)

HOST_EXECUTION_GUIDE_ZH = (
    "请严格扮演 tasks 中每条任务的『消费者』画像，只依据提示中展示的页面信息独立打分并输出符合 expected_response_schema 的 JSON。"
    "条件允许时优先分批调用独立无工具子代理作答；单上下文顺序作答时，每题之间务必互相独立、避免跨题记忆泄漏。"
    "全部作答完成后，将 [{"
    "\"task_id\": \"T001\", \"response\": {...}}] 传入 trueintent_aggregate_host_judging。"
)


class HostPrepareRequest(BaseModel):
    scenario: HostScenario
    payload: dict[str, Any] = Field(default_factory=dict)
    persona_count: int = Field(default=6, ge=3, le=48)
    host_model: str = "host-agent"
    seed: int = 42


class HostAggregateRequest(BaseModel):
    packet_id: str = Field(min_length=1)
    judgments: list[dict[str, Any]] | dict[str, dict[str, Any]]
    host_model: str | None = None
    save: bool = True


class _NoopAsyncClient:
    async def aclose(self) -> None:
        return None


def _host_provider(host_model: str) -> Provider:
    return Provider(
        base_url="host://agent-zero-api",
        chat_model=(host_model or "host-agent").strip() or "host-agent",
        embedding_model="",
        api_key="",
        scoring_mode="direct_likert",
        max_concurrency=1,
        use_cache=False,
        enable_vision=False,
    )


def _prompt_hash(call_kind: str, cache_namespace: str, system_prompt: str, user_prompt: str) -> str:
    raw = f"{call_kind}\0{cache_namespace}\0{system_prompt}\0{user_prompt}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse_prompt_obj(user_prompt: str) -> Any:
    try:
        return json.loads(user_prompt)
    except (TypeError, json.JSONDecodeError):
        return user_prompt


def _stub_json_for_namespace(cache_namespace: str) -> dict[str, Any]:
    if cache_namespace == "psm_v1":
        return {
            "too_cheap": 1000,
            "bargain": 1500,
            "expensive": 2000,
            "too_expensive": 2500,
            "concept_appeal_0_100": 50,
            "value_drivers": [],
            "concerns": [],
        }
    if cache_namespace == "ladder_v1":
        return {
            "natural_response": "capture_stub",
            "direct_intent_score": 3,
            "intent_score_0_100": 50,
            "selected_action": "比价",
            "hard_veto_reason": "none",
            "price_perception": "fair",
            "key_barriers": [],
        }
    if cache_namespace == "concept_cmp_v1":
        return {
            "natural_response": "capture_stub",
            "direct_intent_score": 3,
            "intent_score_0_100": 50,
            "value_for_money_0_100": 50,
            "uniqueness_0_100": 50,
            "selected_action": "比价",
            "motives": [],
            "barriers": [],
        }
    if cache_namespace == "pairwise_v1":
        return {
            "preferred_label": "neither",
            "score_jia": 3,
            "score_yi": 3,
            "natural_response": "capture_stub",
            "selected_action_jia": "比价",
            "selected_action_yi": "比价",
            "purchase_barriers_jia": [],
            "purchase_barriers_yi": [],
        }
    return {
        "chosen_slot": "none",
        "runner_up_slot": "none",
        "scores_by_slot": {},
        "win_reason": "capture_stub",
        "rejection_reasons": {},
        "hard_veto_by_slot": {},
    }


def _stub_sim_response() -> SimulationResponse:
    return SimulationResponse(
        natural_response="capture_stub",
        selected_action="比价",
        recognized_benefits=[],
        misunderstood_benefits=[],
        purchase_motives=[],
        purchase_barriers=[],
        additional_information_needed=[],
        direct_intent_score=3,
        intent_score_0_100=50,
    )


class _CapturePromptClient:
    """Drop-in async client recording blinded consumer prompts without calling an LLM."""

    def __init__(self) -> None:
        self.client = _NoopAsyncClient()
        self.chat_cache_hits = 0
        self.chat_cache_misses = 0
        self.embedding_cache_hits = 0
        self.embedding_cache_misses = 0
        self.tasks: list[dict[str, Any]] = []

    async def chat_json_raw(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        cache_namespace: str = "",
        **_kwargs,
    ) -> tuple[dict[str, Any], dict[str, Any], bool]:
        p_hash = _prompt_hash("chat_json_raw", cache_namespace, system_prompt, user_prompt)
        self.tasks.append({
            "task_id": f"T{len(self.tasks) + 1:03d}",
            "call_kind": "chat_json_raw",
            "cache_namespace": cache_namespace,
            "prompt_hash": p_hash,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
        })
        self.chat_cache_misses += 1
        stub = _stub_json_for_namespace(cache_namespace)
        return stub, {"capture": True, "usage": None}, False

    async def chat_with_meta(
        self,
        system_prompt: str,
        user_prompt: str,
        **_kwargs,
    ) -> tuple[SimulationResponse, dict[str, Any], bool]:
        p_hash = _prompt_hash("chat_with_meta", "", system_prompt, user_prompt)
        self.tasks.append({
            "task_id": f"T{len(self.tasks) + 1:03d}",
            "call_kind": "chat_with_meta",
            "cache_namespace": "",
            "prompt_hash": p_hash,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
        })
        self.chat_cache_misses += 1
        return _stub_sim_response(), {"capture": True, "usage": None}, False

    async def embed(self, _texts: list[str]) -> list[list[float]]:
        raise RuntimeError("host_agent_zero_api 模式跳过外部向量请求")


def _coerce_str_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    return [str(x).strip() for x in val if str(x).strip()]


def _normalize_simulation_response(raw_resp: dict[str, Any]) -> SimulationResponse:
    score_int: int | None = None
    if raw_resp.get("direct_intent_score") is not None:
        try:
            score_int = max(1, min(5, int(round(float(raw_resp["direct_intent_score"])))))
        except (TypeError, ValueError):
            score_int = None

    score_100: int | None = None
    if raw_resp.get("intent_score_0_100") is not None:
        try:
            score_100 = max(0, min(100, int(round(float(raw_resp["intent_score_0_100"])))))
        except (TypeError, ValueError):
            score_100 = None

    if score_int is None and score_100 is not None:
        score_int = max(1, min(5, int(round(1.0 + 4.0 * (score_100 / 100.0)))))

    action = str(raw_resp.get("selected_action") or "").strip()
    if action not in _VALID_ACTIONS:
        if score_int is not None:
            action = {5: "结算", 4: "加购", 3: "继续了解", 2: "比价", 1: "退出"}[score_int]
        else:
            action = "比价"

    veto = str(raw_resp.get("hard_veto_reason") or "none").strip()
    if veto not in _VALID_HARD_VETOS:
        veto = "none"

    p_price = raw_resp.get("perceived_final_price")
    if p_price is not None:
        try:
            p_price_val = max(0.0, float(p_price))
        except (TypeError, ValueError):
            p_price_val = None
    else:
        p_price_val = None

    natural = str(raw_resp.get("natural_response") or "").strip() or "已完成模拟评估。"

    return SimulationResponse(
        natural_response=natural,
        selected_action=action,  # type: ignore[arg-type]
        recognized_benefits=_coerce_str_list(raw_resp.get("recognized_benefits")),
        misunderstood_benefits=_coerce_str_list(raw_resp.get("misunderstood_benefits")),
        purchase_motives=_coerce_str_list(raw_resp.get("purchase_motives")),
        purchase_barriers=_coerce_str_list(raw_resp.get("purchase_barriers")),
        additional_information_needed=_coerce_str_list(raw_resp.get("additional_information_needed")),
        direct_intent_score=score_int,
        intent_score_0_100=score_100,
        perceived_final_price=p_price_val,
        perceived_conditions=_coerce_str_list(raw_resp.get("perceived_conditions")),
        hard_veto_reason=veto,  # type: ignore[arg-type]
    )


class _ReplayHostClient:
    """Replay host-agent blind judgments aligned via FIFO queues keyed by prompt_hash."""

    def __init__(self, task_specs: list[dict[str, Any]], judgments_by_task_id: dict[str, dict[str, Any]]) -> None:
        self.client = _NoopAsyncClient()
        self.chat_cache_hits = 0
        self.chat_cache_misses = 0
        self.embedding_cache_hits = 0
        self.embedding_cache_misses = 0
        self._queues: dict[str, deque[tuple[str, Any]]] = {}
        for spec in task_specs:
            tid = spec["task_id"]
            p_hash = spec["prompt_hash"]
            payload = judgments_by_task_id.get(tid, _MISSING_SENTINEL)
            self._queues.setdefault(p_hash, deque()).append((tid, payload))

    def _pop_judgment(self, call_kind: str, cache_namespace: str, system_prompt: str, user_prompt: str) -> tuple[str, dict[str, Any]]:
        p_hash = _prompt_hash(call_kind, cache_namespace, system_prompt, user_prompt)
        q = self._queues.get(p_hash)
        if not q:
            raise ValueError(f"宿主聚合同步校验失败：未找到与提示词匹配的任务队列（{cache_namespace or call_kind}）")
        tid, payload = q.popleft()
        if payload is _MISSING_SENTINEL:
            raise ValueError(f"宿主智能体未提交任务 {tid} 的评判结果")
        if not isinstance(payload, dict):
            raise ValueError(f"任务 {tid} 的评判结果必须是 JSON 对象")
        return tid, payload

    async def chat_json_raw(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        cache_namespace: str = "",
        **_kwargs,
    ) -> tuple[dict[str, Any], dict[str, Any], bool]:
        tid, payload = self._pop_judgment("chat_json_raw", cache_namespace, system_prompt, user_prompt)
        self.chat_cache_misses += 1
        return payload, {"source": "host_agent_zero_api", "task_id": tid, "usage": None}, False

    async def chat_with_meta(
        self,
        system_prompt: str,
        user_prompt: str,
        **_kwargs,
    ) -> tuple[SimulationResponse, dict[str, Any], bool]:
        tid, payload = self._pop_judgment("chat_with_meta", "", system_prompt, user_prompt)
        self.chat_cache_misses += 1
        sim = _normalize_simulation_response(payload)
        return sim, {"source": "host_agent_zero_api", "task_id": tid, "usage": None}, False

    async def embed(self, _texts: list[str]) -> list[list[float]]:
        raise RuntimeError("host_agent_zero_api 模式跳过外部向量请求")


async def _ensure_personas(raw_payload: dict[str, Any], scenario_text: str, price_hint: float | None, count: int) -> tuple[list[dict[str, Any]], str]:
    existing = raw_payload.get("personas")
    if isinstance(existing, list) and len(existing) > 0:
        return existing, "user_provided"
    generated = await persona_tools.generate_personas(
        scenario=scenario_text or "电商品类购买决策",
        count=count,
        product_price=price_hint if (price_hint is not None and price_hint > 0) else None,
        use_llm=False,
    )
    return generated["personas"], "auto_generated_offline"


def _expected_schema_for(scenario: HostScenario, normalized: dict[str, Any]) -> dict[str, Any]:
    if scenario == "ab_compare":
        if normalized.get("evaluation_protocol") == "counterbalanced_pairwise":
            return {
                "preferred_label": "方案甲 | 方案乙 | neither",
                "score_jia": "1..5 整数",
                "score_yi": "1..5 整数",
                "natural_response": "第一人称简述比较理由与真实决定",
                "selected_action_jia": "继续了解|点击|比价|等待|加购|结算|退出",
                "selected_action_yi": "继续了解|点击|比价|等待|加购|结算|退出",
                "purchase_barriers_jia": ["字符串数组"],
                "purchase_barriers_yi": ["字符串数组"],
                "perceived_final_price_jia": "数字或 null",
                "perceived_final_price_yi": "数字或 null",
                "perceived_conditions_jia": ["字符串数组"],
                "perceived_conditions_yi": ["字符串数组"],
                "hard_veto_reason_jia": "none|over_budget|no_demand|subsidy_ineligible|fit_or_install_blocker",
                "hard_veto_reason_yi": "none|over_budget|no_demand|subsidy_ineligible|fit_or_install_blocker",
            }
        return {
            "natural_response": "第一人称真实表达是否愿意购买及原因",
            "selected_action": "继续了解|点击|比价|等待|加购|结算|退出",
            "direct_intent_score": "1..5 整数",
            "intent_score_0_100": "0..100 整数",
            "purchase_barriers": ["字符串数组"],
            "purchase_motives": ["字符串数组"],
            "perceived_final_price": "数字或 null（如存在价格模糊时填写）",
            "perceived_conditions": ["注意到的限制条件"],
            "hard_veto_reason": "none|over_budget|no_demand|subsidy_ineligible|fit_or_install_blocker",
        }
    if scenario == "shelf_compare":
        return {
            "chosen_slot": "货架1 | 货架2 | ... | none（全部放弃）",
            "runner_up_slot": "货架编号 | none",
            "scores_by_slot": {"货架1": "0..100 整数", "货架2": "0..100 整数"},
            "win_reason": "简述为何优先选它或为何全部放弃",
            "rejection_reasons": {"落选货架编号": "一句话落选原因"},
            "hard_veto_by_slot": {"货架1": "none|over_budget|weak_value|trust_or_service_gap|spec_mismatch"},
        }
    if scenario == "concept_pricing":
        mode = normalized.get("mode", "price_ladder")
        if mode == "van_westendorp":
            return {
                "too_cheap": "数字（低到怀疑质量的金额）",
                "bargain": "数字（非常划算的金额）",
                "expensive": "数字（有点贵但仍考虑的金额）",
                "too_expensive": "数字（贵到绝对不买的金额）",
                "concept_appeal_0_100": "0..100 整数",
                "value_drivers": ["字符串数组"],
                "concerns": ["字符串数组"],
            }
        if mode == "price_ladder":
            return {
                "natural_response": "第一人称评价当前价位",
                "direct_intent_score": "1..5 整数",
                "intent_score_0_100": "0..100 整数",
                "selected_action": "继续了解|点击|比价|等待|加购|结算|退出",
                "hard_veto_reason": "none|over_budget|no_demand|subsidy_ineligible|fit_or_install_blocker",
                "price_perception": "too_cheap|bargain|fair|expensive|too_expensive",
                "key_barriers": ["字符串数组"],
            }
        return {
            "natural_response": "第一人称说明最打动或最劝退的点",
            "direct_intent_score": "1..5 整数",
            "intent_score_0_100": "0..100 整数",
            "value_for_money_0_100": "0..100 整数",
            "uniqueness_0_100": "0..100 整数",
            "selected_action": "继续了解|点击|比价|等待|加购|结算|退出",
            "motives": ["字符串数组"],
            "barriers": ["字符串数组"],
        }
    if scenario == "followup_hesitant":
        return {
            "natural_response": "收到补充承诺/新条件后的诚实态度回应",
            "selected_action": "继续了解|点击|比价|等待|加购|结算|退出",
            "recognized_benefits": ["字符串数组"],
            "misunderstood_benefits": ["字符串数组"],
            "purchase_motives": ["字符串数组"],
            "purchase_barriers": ["字符串数组"],
            "additional_information_needed": ["字符串数组"],
        }
    # comprehension_audit / promo_compliance
    return {
        "natural_response": "第一人称反馈",
        "selected_action": "继续了解|点击|比价|等待|加购|结算|退出",
        "direct_intent_score": "1..5 整数",
        "intent_score_0_100": "0..100 整数",
        "perceived_final_price": "纯数字（仅凭可见页面理解到的最终实付价；看不清或算不出必须填 null）",
        "perceived_conditions": ["仅从可见页面读到的前置限制条件或另计费项"],
        "hard_veto_reason": "none|over_budget|no_demand|subsidy_ineligible|fit_or_install_blocker",
        "recognized_benefits": ["字符串数组"],
        "misunderstood_benefits": ["字符串数组"],
        "purchase_motives": ["字符串数组"],
        "purchase_barriers": ["字符串数组"],
        "additional_information_needed": ["字符串数组"],
    }


async def _normalize_scenario_payload(
    scenario: HostScenario,
    raw_payload: dict[str, Any],
    *,
    persona_count: int,
    host_model: str,
    seed: int,
) -> tuple[dict[str, Any], str]:
    payload = deepcopy(raw_payload or {})
    personas_source = "user_provided"
    provider_dict = _host_provider(host_model).model_dump()

    if scenario == "ab_compare":
        if "product" not in payload and isinstance(payload.get("experiment"), dict):
            payload = deepcopy(payload["experiment"])
        prod = payload.get("product") or {}
        variants = payload.get("variants") or []
        price_hint = float(prod["final_price"]) if isinstance(prod.get("final_price"), (int, float)) else None
        personas, personas_source = await _ensure_personas(
            payload, str(prod.get("title") or prod.get("description") or "商品营销方案"), price_hint, persona_count
        )
        payload["personas"] = personas
        payload["provider"] = provider_dict
        payload["seed"] = int(payload.get("seed", seed))
        payload["early_stopping"] = False
        if payload.get("isolate_ground_truth") is None:
            payload["isolate_ground_truth"] = True
        if "evaluation_protocol" not in payload or not payload["evaluation_protocol"]:
            payload["evaluation_protocol"] = "counterbalanced_pairwise" if len(variants) == 2 else "monadic"
        ExperimentInput.model_validate(payload)
        return payload, personas_source

    if scenario == "shelf_compare":
        items = payload.get("items") or []
        prices = [float(it["price"]) for it in items if isinstance(it, dict) and isinstance(it.get("price"), (int, float))]
        avg_price = (sum(prices) / len(prices)) if prices else None
        title_hint = f"{payload.get('category_context', '电商品类货架')} {(items[0].get('title', '') if items and isinstance(items[0], dict) else '')}"
        personas, personas_source = await _ensure_personas(payload, title_hint, avg_price, persona_count)
        payload["personas"] = personas
        payload["provider"] = provider_dict
        payload["seed"] = int(payload.get("seed", seed))
        ShelfComparisonRequest.model_validate(payload)
        return payload, personas_source

    if scenario == "concept_pricing":
        mode = payload.get("mode", "price_ladder")
        price_points = [float(p) for p in (payload.get("price_points") or []) if isinstance(p, (int, float))]
        concepts = payload.get("concepts") or []
        c_prices = [float(c["target_price"]) for c in concepts if isinstance(c, dict) and isinstance(c.get("target_price"), (int, float))]
        price_hint = (sum(price_points) / len(price_points)) if price_points else ((sum(c_prices) / len(c_prices)) if c_prices else 1999.0)
        title_hint = str(payload.get("concept_title") or (concepts[0].get("name") if concepts and isinstance(concepts[0], dict) else "") or "新品概念定价")
        personas, personas_source = await _ensure_personas(payload, title_hint, price_hint, persona_count)
        payload["mode"] = mode
        payload["personas"] = personas
        payload["provider"] = provider_dict
        payload["seed"] = int(payload.get("seed", seed))
        ConceptPricingRequest.model_validate(payload)
        return payload, personas_source

    if scenario in ("comprehension_audit", "promo_compliance"):
        vis_raw = payload.get("visible_stimulus")
        ledger_raw = payload.get("ground_truth_ledger")
        if vis_raw is None or ledger_raw is None:
            raise ValueError(f"{scenario} 必须提供 visible_stimulus 与 ground_truth_ledger")
        vis = VisibleStimulus.model_validate(vis_raw)
        ledger = GroundTruthLedger.model_validate(ledger_raw)
        personas_raw, personas_source = await _ensure_personas(
            payload, vis.display_title, float(ledger.true_net_price), persona_count
        )
        normalized: dict[str, Any] = {
            "visible_stimulus": vis.model_dump(),
            "ground_truth_ledger": ledger.model_dump(),
            "personas": personas_raw,
            "provider": provider_dict,
            "seed": int(payload.get("seed", seed)),
            "cautious_prior": bool(payload.get("cautious_prior", True)),
        }
        if scenario == "promo_compliance":
            normalized["run_llm_audit"] = True
            PromoComplianceRequest.model_validate(normalized)
        return normalized, personas_source

    if scenario == "followup_hesitant":
        exp_id = str(payload.get("experiment_id") or "").strip()
        question = str(payload.get("question") or "").strip()
        if not exp_id or not question:
            raise ValueError("followup_hesitant 必须提供 experiment_id 与 question")
        if storage.get(exp_id) is None:
            raise ValueError(f"引用的实验不存在：{exp_id}")
        normalized = {
            "experiment_id": exp_id,
            "question": question,
            "variant_id": payload.get("variant_id"),
            "persona_ids": payload.get("persona_ids"),
            "max_personas": max(1, min(10, int(payload.get("max_personas", 5)))),
            "provider": provider_dict,
        }
        return normalized, "from_saved_experiment"

    raise ValueError(f"不支持的宿主代评场景：{scenario}")


async def _execute_scenario(
    scenario: HostScenario,
    normalized: dict[str, Any],
    *,
    client: Any,
    save: bool = False,
) -> dict[str, Any]:
    if scenario == "ab_compare":
        exp = ExperimentInput.model_validate(normalized)
        res = await runner.run(exp, client=client)
        if save:
            storage.save(res)
        return res

    if scenario == "shelf_compare":
        req = ShelfComparisonRequest.model_validate(normalized)
        return await run_shelf_comparison(req, client=client)

    if scenario == "concept_pricing":
        req = ConceptPricingRequest.model_validate(normalized)
        return await run_concept_pricing(req, client=client)

    if scenario == "comprehension_audit":
        vis = VisibleStimulus.model_validate(normalized["visible_stimulus"])
        ledger = GroundTruthLedger.model_validate(normalized["ground_truth_ledger"])
        personas = [Persona.model_validate(p) for p in normalized["personas"]]
        provider = Provider.model_validate(normalized["provider"])
        return await run_stimulus_comprehension_audit(
            vis,
            ledger,
            personas,
            provider,
            client=client,
            seed=int(normalized.get("seed", 42)),
            cautious_prior=bool(normalized.get("cautious_prior", True)),
        )

    if scenario == "promo_compliance":
        req = PromoComplianceRequest.model_validate({**normalized, "run_llm_audit": True})
        return await run_promo_compliance_scan(req, client=client)

    if scenario == "followup_hesitant":
        saved_exp = storage.get(str(normalized["experiment_id"]))
        if saved_exp is None:
            raise ValueError(f"引用的实验不存在：{normalized['experiment_id']}")
        provider = Provider.model_validate(normalized["provider"])
        return await persona_tools.run_followup(
            saved_exp,
            str(normalized["question"]),
            provider,
            variant_id=normalized.get("variant_id"),
            persona_ids=normalized.get("persona_ids"),
            max_personas=int(normalized.get("max_personas", 5)),
            client=client,
            save=save,
        )

    raise ValueError(f"不支持的宿主代评场景：{scenario}")


async def prepare_host_judging(request: HostPrepareRequest) -> dict[str, Any]:
    """Generate a blinded zero-API-key task packet for host agent judging."""
    normalized, personas_source = await _normalize_scenario_payload(
        request.scenario,
        request.payload,
        persona_count=request.persona_count,
        host_model=request.host_model,
        seed=request.seed,
    )
    capture = _CapturePromptClient()
    await _execute_scenario(request.scenario, normalized, client=capture, save=False)
    if not capture.tasks:
        raise ValueError("当前场景配置未生成任何待评判任务")

    packet_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    task_specs = [
        {
            "task_id": t["task_id"],
            "call_kind": t["call_kind"],
            "cache_namespace": t["cache_namespace"],
            "prompt_hash": t["prompt_hash"],
        }
        for t in capture.tasks
    ]
    storage.save_host_judging_packet({
        "id": packet_id,
        "created_at": created_at,
        "scenario": request.scenario,
        "normalized_payload": normalized,
        "host_model": request.host_model,
        "seed": request.seed,
        "task_specs": task_specs,
    })

    # Deduplicate system instructions cleanly to avoid bloating token context
    unique_sys = list(dict.fromkeys(t["system_prompt"] for t in capture.tasks))
    multi_sys = len(unique_sys) > 1
    sys_to_key = {s: f"S{i + 1}" for i, s in enumerate(unique_sys)}
    system_instructions: str | dict[str, str] = (
        unique_sys[0] if not multi_sys else {key: s for s, key in sys_to_key.items()}
    )

    public_tasks = []
    for t in capture.tasks:
        item: dict[str, Any] = {
            "task_id": t["task_id"],
            "prompt": _parse_prompt_obj(t["user_prompt"]),
        }
        if multi_sys:
            item["instruction_key"] = sys_to_key[t["system_prompt"]]
        public_tasks.append(item)

    response: dict[str, Any] = {
        "packet_id": packet_id,
        "created_at": created_at,
        "scenario": request.scenario,
        "judging_mode": "host_agent_zero_api",
        "total_tasks": len(public_tasks),
        "personas_source": personas_source,
        "system_instructions": system_instructions,
        "expected_response_schema": _expected_schema_for(request.scenario, normalized),
        "host_execution_guide": HOST_EXECUTION_GUIDE_ZH,
        "tasks": public_tasks,
    }
    if request.scenario == "promo_compliance":
        vis = VisibleStimulus.model_validate(normalized["visible_stimulus"])
        ledger = GroundTruthLedger.model_validate(normalized["ground_truth_ledger"])
        response["rule_scan"] = scan_promo_rules(vis, ledger)
    return response


def _normalize_judgments(judgments: list[dict[str, Any]] | dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    if isinstance(judgments, dict):
        for tid, val in judgments.items():
            if not isinstance(val, dict):
                raise ValueError(f"任务 {tid} 的评判结果必须是 JSON 对象")
            inner = val.get("response") if isinstance(val.get("response"), dict) else val
            by_id[str(tid)] = inner
        return by_id

    for entry in judgments:
        if not isinstance(entry, dict) or not entry.get("task_id"):
            raise ValueError("judgments 列表每项必须包含 task_id 与评判字段或 response 对象")
        tid = str(entry["task_id"])
        if isinstance(entry.get("response"), dict):
            by_id[tid] = entry["response"]
        else:
            by_id[tid] = {k: v for k, v in entry.items() if k != "task_id"}
    return by_id


async def aggregate_host_judging(request: HostAggregateRequest) -> dict[str, Any]:
    """Aggregate host-agent judgments through the matching TrueIntent engine."""
    packet = storage.get_host_judging_packet(request.packet_id)
    if packet is None:
        raise ValueError(f"宿主盲评任务包不存在：{request.packet_id}")

    scenario: HostScenario = packet["scenario"]
    normalized = deepcopy(packet["normalized_payload"])
    effective_host_model = (request.host_model or packet.get("host_model") or "host-agent").strip() or "host-agent"
    normalized["provider"] = _host_provider(effective_host_model).model_dump()

    task_specs: list[dict[str, Any]] = packet["task_specs"]
    judgments_by_id = _normalize_judgments(request.judgments)
    valid_ids = [spec["task_id"] for spec in task_specs]
    submitted_ids = [tid for tid in valid_ids if tid in judgments_by_id]
    missing_ids = [tid for tid in valid_ids if tid not in judgments_by_id]

    if not submitted_ids:
        raise ValueError("未匹配到任何有效 task_id 的宿主评判结果，请检查 packet_id 与 task_id 是否对应")

    replay = _ReplayHostClient(task_specs, judgments_by_id)
    result = await _execute_scenario(scenario, normalized, client=replay, save=request.save)
    result["judging_mode"] = "host_agent_zero_api"
    result["packet_id"] = request.packet_id
    result["host_model"] = effective_host_model
    result["submitted_tasks"] = len(submitted_ids)
    result["total_tasks"] = len(task_specs)
    result["missing_task_ids"] = missing_ids
    result["blinding_caveat"] = BLINDING_CAVEAT_ZH
    return result
