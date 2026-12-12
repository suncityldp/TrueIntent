"""N-step anti-spoiler mobile App purchase journey funnel engine (v0.8.0)."""

from __future__ import annotations

import asyncio
import base64
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, ValidationError, model_validator

from . import storage
from .comprehension_audit import CAUTIOUS_PRIOR_CLAUSE
from .models import GroundTruthLedger, Persona, Provider
from .provider import ModelClient, ModelResponseError
from .uncertainty import kish_effective_sample_size

AppPlatform = Literal["taobao", "tmall", "douyin", "pdd", "jd", "xiaohongshu", "other"]
JourneyStageType = Literal[
    "entry_feed",
    "pdp_above_fold",
    "pdp_scroll",
    "coupon_or_subsidy_modal",
    "sku_picker",
    "cart_or_bundle",
    "checkout_confirm",
    "other",
]
StepAction = Literal["continue", "hesitate_continue", "backtrack", "abandon"]

VALID_STEP_ACTIONS: tuple[StepAction, ...] = ("continue", "hesitate_continue", "backtrack", "abandon")
VALID_FRICTION_TAGS: tuple[str, ...] = (
    "sku_price_jump",
    "hidden_condition",
    "extra_fee_surprise",
    "too_many_steps",
    "popup_overload",
    "info_missing",
    "trust_or_service_gap",
    "over_budget",
    "slow_or_cluttered_ui",
)

_PLATFORM_LABELS: dict[str, str] = {
    "taobao": "淘宝 App",
    "tmall": "天猫 App",
    "douyin": "抖音商城 App",
    "pdd": "拼多多 App",
    "jd": "京东 App",
    "xiaohongshu": "小红书 App",
    "other": "移动端电商 App",
}


class JourneyStep(BaseModel):
    step_index: int = Field(ge=1, le=12)
    stage_type: JourneyStageType = "other"
    user_action_taken: str = Field(default="浏览当前页", min_length=1)
    elapsed_seconds: float | None = Field(default=None, ge=0.0)
    material_id: str | None = None
    visible_price_text: str = ""
    visible_summary: str = ""

    @model_validator(mode="after")
    def require_some_stimulus(self):
        if not (self.material_id or self.visible_price_text.strip() or self.visible_summary.strip()):
            raise ValueError(f"第 {self.step_index} 步至少需要截图 material_id、可见价格或页面说明之一")
        return self


def _validate_ordered_steps(steps: list[JourneyStep]) -> list[JourneyStep]:
    indices = [s.step_index for s in steps]
    if len(set(indices)) != len(indices):
        raise ValueError("购买链路的 step_index 不能重复")
    return sorted(steps, key=lambda s: s.step_index)


class JourneySpec(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    app_platform: AppPlatform = "other"
    steps: list[JourneyStep] = Field(min_length=2, max_length=12)
    ground_truth_ledger: GroundTruthLedger | None = None

    @model_validator(mode="after")
    def validate_steps(self):
        self.steps = _validate_ordered_steps(self.steps)
        return self


class JourneyFunnelRequest(BaseModel):
    app_platform: AppPlatform = "other"
    journey_name: str = Field(default="移动端 App 购买链路", min_length=1)
    steps: list[JourneyStep] = Field(min_length=2, max_length=12)
    ground_truth_ledger: GroundTruthLedger | None = None
    personas: list[Persona] = Field(min_length=1, max_length=100)
    provider: Provider | None = None
    cautious_prior: bool = True
    seed: int = 42

    @model_validator(mode="after")
    def validate_inputs(self):
        self.steps = _validate_ordered_steps(self.steps)
        if len({p.id for p in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        return self


class JourneyCompareRequest(BaseModel):
    journey_a: JourneySpec
    journey_b: JourneySpec
    personas: list[Persona] = Field(min_length=1, max_length=100)
    provider: Provider | None = None
    cautious_prior: bool = True
    seed: int = 42

    @model_validator(mode="after")
    def validate_inputs(self):
        if len({p.id for p in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        if self.journey_a.id == self.journey_b.id:
            raise ValueError("对比两条链路时 id 不能相同")
        return self


def initial_persona_memory() -> dict[str, Any]:
    return {
        "prior_steps": [],
        "initial_perceived_price": None,
        "last_perceived_price": None,
        "accumulated_conditions": [],
        "accumulated_frictions": [],
    }


def build_journey_system_prompt(app_platform: str, cautious_prior: bool = True) -> str:
    label = _PLATFORM_LABELS.get(app_platform, "移动端电商 App")
    cautious = CAUTIOUS_PRIOR_CLAUSE if cautious_prior else ""
    return (
        f"你是一位正在手机上浏览{label}的中国真实消费者。你只能看到截至当前一步已经加载出的页面与操作反馈，"
        "严禁提前假定或脑补后面尚未打开的页面。如果当前步出现突然涨价、隐藏门槛、弹窗骚扰、关键参数缺失或步骤过于繁琐，"
        "你可以犹豫、想点返回，甚至直接退出不再继续。"
        f"{cautious}"
        "只返回一个合法 JSON 对象，必须包含以下字段："
        "step_action（只能是 continue、hesitate_continue、backtrack、abandon 之一；"
        "continue=愿意继续点下一步，hesitate_continue=有点犹豫但勉强继续点看看，backtrack=想返回上一屏或再核实，"
        "abandon=失去耐心或感觉不值直接划走退出）、"
        "direct_intent_score（1到5整数，1=完全放弃，5=极强购买/结算意愿）、"
        "intent_score_0_100（0到100整数）、"
        "perceived_price_now（截至这一步你以为最终要实付的金额纯数字；看不清或算不出则填 null）、"
        "new_conditions_noticed（本步新发现的前置条件、限制或附加费，字符串数组）、"
        f"friction_tags（只能从 {', '.join(VALID_FRICTION_TAGS)} 中选出的字符串数组，无摩擦则为空数组 []）、"
        "natural_response（第一人称简短说明这一步的心智感受与去留理由）。"
    )


def build_journey_step_prompt(
    persona: Persona,
    step: JourneyStep,
    total_steps: int,
    app_platform: str,
    memory_state: dict[str, Any],
) -> str:
    # Strictly exclude future steps and ground_truth_ledger
    payload = {
        "当前所在App平台": _PLATFORM_LABELS.get(app_platform, app_platform),
        "消费者": persona.model_dump(exclude={"weight", "provenance"}),
        "此前步骤心智记忆": {
            "已看步骤摘要": memory_state.get("prior_steps", []),
            "首屏最初以为价格_元": memory_state.get("initial_perceived_price"),
            "上一步以为价格_元": memory_state.get("last_perceived_price"),
            "累计注意到的限制条件": memory_state.get("accumulated_conditions", []),
            "累计遇到的摩擦点": memory_state.get("accumulated_frictions", []),
        },
        "当前正在经历的步骤": {
            "当前步序号": step.step_index,
            "预计流程总步数": total_steps,
            "页面环节类型": step.stage_type,
            "刚刚执行的操作": step.user_action_taken,
            "录屏耗时秒数": step.elapsed_seconds,
            "本步可见价格文字": step.visible_price_text or "（见截图或未标明）",
            "本步页面说明与可见信息": step.visible_summary or "（请直接结合所附当前屏幕截图判断）",
        },
    }
    return json.dumps(payload, ensure_ascii=False)


def normalize_journey_step_response(raw: dict[str, Any]) -> dict[str, Any]:
    d_score: int | None = None
    if raw.get("direct_intent_score") is not None:
        try:
            d_score = max(1, min(5, int(round(float(raw["direct_intent_score"])))))
        except (TypeError, ValueError, OverflowError):
            d_score = None

    s100: int | None = None
    if raw.get("intent_score_0_100") is not None:
        try:
            s100 = max(0, min(100, int(round(float(raw["intent_score_0_100"])))))
        except (TypeError, ValueError, OverflowError):
            s100 = None

    if d_score is None and s100 is not None:
        d_score = max(1, min(5, int(round(1.0 + 4.0 * (s100 / 100.0)))))
    elif s100 is None and d_score is not None:
        s100 = int(round((d_score - 1) * 25.0))
    elif d_score is None and s100 is None:
        raise ValueError("购买链路步骤缺少有效意向分数")

    action = str(raw.get("step_action") or "").strip()
    if action not in VALID_STEP_ACTIONS:
        raise ValueError("购买链路步骤缺少有效的 step_action")

    p_val: float | None = None
    if raw.get("perceived_price_now") is not None:
        try:
            parsed_price = float(raw["perceived_price_now"])
            if math.isfinite(parsed_price) and parsed_price >= 0:
                p_val = round(parsed_price, 2)
        except (TypeError, ValueError):
            p_val = None

    conditions = [str(x).strip() for x in (raw.get("new_conditions_noticed") or []) if str(x).strip()] if isinstance(raw.get("new_conditions_noticed"), list) else []
    frictions_raw = raw.get("friction_tags") if isinstance(raw.get("friction_tags"), list) else []
    frictions: list[str] = []
    for tag in frictions_raw:
        clean = str(tag).strip()
        if clean in VALID_FRICTION_TAGS and clean not in frictions:
            frictions.append(clean)

    natural = str(raw.get("natural_response") or "").strip() or "已完成当前步骤交互评估。"
    return {
        "step_action": action,
        "direct_intent_score": d_score,
        "intent_score_0_100": s100,
        "perceived_price_now": p_val,
        "new_conditions_noticed": conditions,
        "friction_tags": frictions,
        "natural_response": natural,
    }


def advance_persona_memory(
    memory: dict[str, Any],
    step: JourneyStep,
    resp: dict[str, Any],
) -> dict[str, Any]:
    prior = list(memory.get("prior_steps") or [])
    prior.append({
        "step_index": step.step_index,
        "stage_type": step.stage_type,
        "action_taken": step.user_action_taken,
        "step_decision": resp["step_action"],
        "perceived_price": resp["perceived_price_now"],
        "thought": resp["natural_response"][:120],
    })
    init_price = memory.get("initial_perceived_price")
    if init_price is None and resp["perceived_price_now"] is not None:
        init_price = resp["perceived_price_now"]
    last_price = resp["perceived_price_now"] if resp["perceived_price_now"] is not None else memory.get("last_perceived_price")

    conds = list(memory.get("accumulated_conditions") or [])
    for c in resp["new_conditions_noticed"]:
        if c not in conds:
            conds.append(c)

    frics = list(memory.get("accumulated_frictions") or [])
    for f in resp["friction_tags"]:
        if f not in frics:
            frics.append(f)

    return {
        "prior_steps": prior,
        "initial_perceived_price": init_price,
        "last_perceived_price": last_price,
        "accumulated_conditions": conds,
        "accumulated_frictions": frics,
    }


def _material_data_url(material_id: str | None) -> str | None:
    if not material_id:
        return None
    raw = storage.get_material_raw(material_id)
    if raw is None:
        return None
    content, mime = raw
    return f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"


def aggregate_journey_records(
    records: list[dict[str, Any]],
    steps: list[JourneyStep],
    personas: list[Persona],
    *,
    journey_name: str,
    app_platform: str,
    ground_truth_ledger: GroundTruthLedger | None,
    seed: int,
    chat_model: str,
    id_override: str | None = None,
) -> dict[str, Any]:
    """Compute step retention funnel, price shock curve, friction tags, Kish ESS, and trajectories."""
    ordered_steps = sorted(steps, key=lambda s: s.step_index)
    weights_map = {p.id: float(p.weight) for p in personas}
    total_panel_weight = sum(weights_map.values()) or 1.0
    ess = kish_effective_sample_size(list(weights_map.values()))

    ok_by_step: dict[int, list[dict[str, Any]]] = {s.step_index: [] for s in ordered_steps}
    failed_count = 0
    by_persona: dict[str, list[dict[str, Any]]] = {p.id: [] for p in personas}
    overall_frictions: Counter[str] = Counter()

    for rec in records:
        pid = rec["persona_id"]
        if pid in by_persona:
            by_persona[pid].append(rec)
        if rec.get("status") == "ok" and rec.get("response"):
            sidx = int(rec["step_index"])
            if sidx in ok_by_step:
                ok_by_step[sidx].append(rec)
            for tag in rec["response"].get("friction_tags", []):
                overall_frictions[tag] += 1
        else:
            failed_count += 1

    first_prices: dict[str, float] = {}
    step1_mean_price: float | None = None
    step_metrics: list[dict[str, Any]] = []
    for idx_pos, step in enumerate(ordered_steps):
        rows = ok_by_step[step.step_index]
        entered_w = sum(weights_map.get(r["persona_id"], float(r.get("weight", 1.0))) for r in rows)
        cont_w = sum(
            weights_map.get(r["persona_id"], float(r.get("weight", 1.0)))
            for r in rows
            if r["response"]["step_action"] != "abandon"
        )
        aband_rows = [r for r in rows if r["response"]["step_action"] == "abandon"]
        aband_w = sum(weights_map.get(r["persona_id"], float(r.get("weight", 1.0))) for r in aband_rows)
        hes_rows = [r for r in rows if r["response"]["step_action"] in ("hesitate_continue", "backtrack")]
        hes_w = sum(weights_map.get(r["persona_id"], float(r.get("weight", 1.0))) for r in hes_rows)

        mean_100 = (
            round(
                sum(weights_map.get(r["persona_id"], 1.0) * float(r["response"]["intent_score_0_100"]) for r in rows)
                / entered_w,
                2,
            )
            if entered_w > 0
            else None
        )
        mean_5 = (
            round(
                sum(weights_map.get(r["persona_id"], 1.0) * float(r["response"]["direct_intent_score"]) for r in rows)
                / entered_w,
                4,
            )
            if entered_w > 0
            else None
        )

        price_rows = [r for r in rows if r["response"].get("perceived_price_now") is not None]
        price_w = sum(weights_map.get(r["persona_id"], 1.0) for r in price_rows)
        mean_price = (
            round(
                sum(weights_map.get(r["persona_id"], 1.0) * float(r["response"]["perceived_price_now"]) for r in price_rows)
                / price_w,
                2,
            )
            if price_w > 0
            else None
        )
        if idx_pos == 0:
            step1_mean_price = mean_price
            first_prices = {r["persona_id"]: r["response"]["perceived_price_now"] for r in price_rows}

        # Compare the same people at both steps. New quotes are excluded from both means.
        paired_prices = [
            (weights_map[r["persona_id"]], first_prices[r["persona_id"]], r["response"]["perceived_price_now"])
            for r in price_rows if r["persona_id"] in first_prices
        ]
        paired_w = sum(w for w, _, _ in paired_prices)
        price_shock = price_shock_pct = composition = None
        if paired_w:
            base = sum(w * x for w, x, _ in paired_prices) / paired_w
            change = sum(w * (y - x) for w, x, y in paired_prices) / paired_w
            price_shock = round(change, 2)
            price_shock_pct = round(change / base, 4) if base > 0 else None
            composition = round(base - step1_mean_price, 2)

        step_fric: Counter[str] = Counter(
            tag for r in rows for tag in r["response"].get("friction_tags", [])
        )
        quote_source = aband_rows if aband_rows else hes_rows
        quotes = [
            {
                "persona_id": r["persona_id"],
                "segment": r.get("segment", ""),
                "step_action": r["response"]["step_action"],
                "quote": r["response"]["natural_response"],
            }
            for r in quote_source[:3]
        ]

        step_metrics.append({
            "step_index": step.step_index,
            "stage_type": step.stage_type,
            "user_action_taken": step.user_action_taken,
            "elapsed_seconds": step.elapsed_seconds,
            "material_id": step.material_id,
            "raw_url": f"/api/materials/images/{step.material_id}/raw" if step.material_id else None,
            "visible_price_text": step.visible_price_text,
            "entered_count": len(rows),
            "entered_share": round(entered_w / total_panel_weight, 4),
            "continued_count": len(rows) - len(aband_rows),
            "continued_share": round(cont_w / total_panel_weight, 4),
            "abandoned_count": len(aband_rows),
            "step_dropoff_rate": round(aband_w / entered_w, 4) if entered_w > 0 else None,
            "panel_dropoff_share": round(aband_w / total_panel_weight, 4),
            "hesitate_or_backtrack_rate": round(hes_w / entered_w, 4) if entered_w > 0 else None,
            "mean_intent_score_0_100": mean_100,
            "mean_direct_intent_score": mean_5,
            "mean_perceived_price": mean_price,
            "price_shock_vs_step1": price_shock,
            "price_pair_count": len(paired_prices),
            "price_composition_change": composition,
            "price_shock_pct_vs_step1": price_shock_pct,
            "top_friction_tags": [list(pair) for pair in step_fric.most_common(5)],
            "sample_quotes": quotes,
        })

    last_step_idx = ordered_steps[-1].step_index
    trajectories: list[dict[str, Any]] = []
    completed_w = abandoned_w = unknown_w = 0.0
    terminal_prices: list[tuple[float, float]] = []
    for p in personas:
        p_recs = sorted(
            [r for r in by_persona.get(p.id, []) if r.get("status") == "ok" and r.get("response")],
            key=lambda r: int(r["step_index"]),
        )
        init_p: float | None = None
        last_p: float | None = None
        aband_step: int | None = None
        frics: list[str] = []
        for r in p_recs:
            resp = r["response"]
            if resp.get("perceived_price_now") is not None:
                if init_p is None:
                    init_p = float(resp["perceived_price_now"])
                last_p = float(resp["perceived_price_now"])
            for f in resp.get("friction_tags", []):
                if f not in frics:
                    frics.append(f)
            if resp["step_action"] == "abandon" and aband_step is None:
                aband_step = int(r["step_index"])
        completed = bool(p_recs and int(p_recs[-1]["step_index"]) == last_step_idx and aband_step is None)
        if completed:
            completed_w += p.weight
        elif aband_step is not None:
            abandoned_w += p.weight
        else:
            unknown_w += p.weight
        if p_recs and p_recs[-1]["step_index"] == last_step_idx and p_recs[-1]["response"]["perceived_price_now"] is not None:
            terminal_prices.append((p.weight, last_p))
        trajectories.append({
            "persona_id": p.id,
            "segment": p.segment,
            "weight": float(p.weight),
            "reached_steps": [int(r["step_index"]) for r in p_recs],
            "completed": completed,
            "unknown": not completed and aband_step is None,
            "abandoned_at_step": aband_step,
            "initial_perceived_price": init_p,
            "last_perceived_price": last_p,
            "final_intent_0_100": int(p_recs[-1]["response"]["intent_score_0_100"]) if p_recs else None,
            "frictions": frics,
        })

    terminal_completion_share = round(completed_w / total_panel_weight, 4)
    overall_abandon_share = round(abandoned_w / total_panel_weight, 4)

    drop_candidates = [m for m in step_metrics if m["abandoned_count"] > 0]
    top_dropoff = (
        max(
            drop_candidates,
            key=lambda m: (m["panel_dropoff_share"], m["step_dropoff_rate"] or 0.0, -m["step_index"]),
        )
        if drop_candidates
        else None
    )

    shock_candidates = [
        m for m in step_metrics if m["step_index"] > ordered_steps[0].step_index and (m["price_shock_vs_step1"] or 0.0) > 0
    ]
    max_shock = (
        max(shock_candidates, key=lambda m: float(m["price_shock_vs_step1"] or 0.0))
        if shock_candidates
        else None
    )

    gt_gap: dict[str, Any] | None = None
    if ground_truth_ledger is not None:
        tp_w = sum(w for w, _ in terminal_prices)
        term_mean = round(sum(w * val for w, val in terminal_prices) / tp_w, 2) if tp_w > 0 else None
        true_net = float(ground_truth_ledger.true_net_price)
        gt_gap = {
            "true_net_price": true_net,
            "step1_mean_perceived_price": step1_mean_price,
            "terminal_mean_perceived_price": term_mean,
            "initial_optimism_gap": round(true_net - step1_mean_price, 2) if step1_mean_price is not None else None,
            "terminal_gap": round(true_net - term_mean, 2) if term_mean is not None else None,
        }

    return {
        "id": id_override or str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "journey_name": journey_name,
        "app_platform": app_platform,
        "step_count": len(ordered_steps),
        "total_personas": len(personas),
        "total_panel_weight": round(total_panel_weight, 4),
        "effective_sample_size": round(ess, 4),
        "failed_calls": failed_count,
        "terminal_completion_share": terminal_completion_share,
        "overall_abandon_share": overall_abandon_share,
        "unknown_share": round(unknown_w / total_panel_weight, 4),
        "completion_bounds": [terminal_completion_share, round((completed_w + unknown_w) / total_panel_weight, 4)],
        "top_dropoff_step": (
            {
                "step_index": top_dropoff["step_index"],
                "stage_type": top_dropoff["stage_type"],
                "user_action_taken": top_dropoff["user_action_taken"],
                "panel_dropoff_share": top_dropoff["panel_dropoff_share"],
                "step_dropoff_rate": top_dropoff["step_dropoff_rate"],
            }
            if top_dropoff
            else None
        ),
        "max_price_shock_step": (
            {
                "step_index": max_shock["step_index"],
                "stage_type": max_shock["stage_type"],
                "price_shock_vs_step1": max_shock["price_shock_vs_step1"],
                "price_shock_pct_vs_step1": max_shock["price_shock_pct_vs_step1"],
            }
            if max_shock
            else None
        ),
        "ground_truth_price_gap": gt_gap,
        "top_frictions_overall": [list(pair) for pair in overall_frictions.most_common(6)],
        "steps": step_metrics,
        "persona_trajectories": trajectories,
        "chat_model": chat_model,
        "seed": seed,
        "status": "exploratory",
        "note": (
            "探索性 App 长流程防剧透漏斗诊断（严格按步骤递增揭示信息）；"
            "步级留存率与终端完成份额反映模拟人群心理阻力，不等同真实 App 转化率。"
        ),
    }


async def run_journey_funnel(
    request: JourneyFunnelRequest,
    *,
    client: Any | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """Execute N-step sequential anti-spoiler App purchase journey simulation."""
    if client is None and request.provider is None:
        raise ValueError("请先配置聊天/多模态模型，或使用零 API Key 宿主代评模式（host_agent_zero_api）")

    owned = client is None
    active_client = client if client is not None else ModelClient(request.provider)  # type: ignore[arg-type]
    ordered_steps = sorted(request.steps, key=lambda s: s.step_index)
    sys_prompt = build_journey_system_prompt(request.app_platform, cautious_prior=request.cautious_prior)
    enable_vision = bool(request.provider.enable_vision) if request.provider is not None else False
    step_img_urls = {
        s.step_index: (_material_data_url(s.material_id) if enable_vision else None)
        for s in ordered_steps
    }
    concurrency = request.provider.max_concurrency if request.provider is not None else 2

    records: list[dict[str, Any]] = []
    try:
        async def run_persona(persona: Persona) -> list[dict[str, Any]]:
            memory = initial_persona_memory()
            p_records: list[dict[str, Any]] = []
            for step in ordered_steps:
                user_prompt = build_journey_step_prompt(
                    persona, step, len(ordered_steps), request.app_platform, memory
                )
                img_url = step_img_urls.get(step.step_index)
                rec: dict[str, Any] = {
                    "persona_id": persona.id,
                    "segment": persona.segment,
                    "weight": float(persona.weight),
                    "step_index": step.step_index,
                    "prompt": user_prompt,
                    "status": "ok",
                }
                started = time.perf_counter()
                try:
                    if hasattr(active_client, "chat_json_raw"):
                        kwargs: dict[str, Any] = {"cache_namespace": "journey_step_v1"}
                        if img_url:
                            kwargs["image_data_urls"] = [img_url]
                        parsed, raw, cache_hit = await active_client.chat_json_raw(sys_prompt, user_prompt, **kwargs)
                    else:
                        sim, raw = await active_client.chat(sys_prompt, user_prompt)
                        parsed = {
                            "step_action": "abandon" if sim.selected_action == "退出" else "continue",
                            "direct_intent_score": sim.direct_intent_score or 3,
                            "intent_score_0_100": sim.intent_score_0_100 or 50,
                            "perceived_price_now": sim.perceived_final_price,
                            "new_conditions_noticed": sim.perceived_conditions,
                            "friction_tags": [],
                            "natural_response": sim.natural_response,
                        }
                        cache_hit = False
                    if not isinstance(parsed, dict):
                        raise ValueError("购买链路步骤模型未返回 JSON 对象")
                    norm = normalize_journey_step_response(parsed)
                    rec["response"] = norm
                    rec["raw_model_response"] = raw
                    rec["cache_hit"] = cache_hit
                    memory = advance_persona_memory(memory, step, norm)
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ValidationError, ModelResponseError) as exc:
                    rec["status"] = "failed"
                    rec["error"] = str(exc)
                    rec["chat_latency_seconds"] = time.perf_counter() - started
                    p_records.append(rec)
                    break
                rec["chat_latency_seconds"] = time.perf_counter() - started
                p_records.append(rec)
                if rec["response"]["step_action"] == "abandon":
                    break
            return p_records

        for start in range(0, len(request.personas), max(1, concurrency)):
            batch = request.personas[start : start + max(1, concurrency)]
            batch_lists = await asyncio.gather(*(run_persona(p) for p in batch))
            for lst in batch_lists:
                records.extend(lst)
    finally:
        if owned:
            await active_client.client.aclose()

    chat_model = request.provider.chat_model if request.provider is not None else "custom-client"
    result = aggregate_journey_records(
        records,
        ordered_steps,
        request.personas,
        journey_name=request.journey_name,
        app_platform=request.app_platform,
        ground_truth_ledger=request.ground_truth_ledger,
        seed=request.seed,
        chat_model=chat_model,
    )
    if save:
        storage.save_journey_eval(result)
    return result


def _weighted_paired_diff_se(values: list[float], weights: list[float]) -> tuple[float, float | None]:
    if not values or not weights:
        return 0.0, None
    w = [float(x) for x in weights]
    total_w = sum(w)
    if total_w <= 0:
        return 0.0, None
    mean_d = sum(wi * vi for wi, vi in zip(w, values)) / total_w
    ess = kish_effective_sample_size(w)
    if ess <= 1.0:
        return round(mean_d, 4), None
    var = sum(wi * ((vi - mean_d) ** 2) for wi, vi in zip(w, values)) / total_w
    # Bessel-style small-sample ESS correction
    se = math.sqrt(max(0.0, var) / max(1.0, ess - 1.0))
    return round(mean_d, 4), round(se, 4)


async def run_journey_compare(
    request: JourneyCompareRequest,
    *,
    client: Any | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """Compare two mobile App purchase journeys side-by-side on the same persona panel."""
    if client is None and request.provider is None:
        raise ValueError("对比两条购买链路前请先配置聊天/多模态模型")

    req_a = JourneyFunnelRequest(
        app_platform=request.journey_a.app_platform,
        journey_name=request.journey_a.name,
        steps=request.journey_a.steps,
        ground_truth_ledger=request.journey_a.ground_truth_ledger,
        personas=request.personas,
        provider=request.provider,
        cautious_prior=request.cautious_prior,
        seed=request.seed,
    )
    req_b = JourneyFunnelRequest(
        app_platform=request.journey_b.app_platform,
        journey_name=request.journey_b.name,
        steps=request.journey_b.steps,
        ground_truth_ledger=request.journey_b.ground_truth_ledger,
        personas=request.personas,
        provider=request.provider,
        cautious_prior=request.cautious_prior,
        seed=request.seed,
    )

    res_a = await run_journey_funnel(req_a, client=client, save=False)
    res_b = await run_journey_funnel(req_b, client=client, save=False)

    traj_a = {t["persona_id"]: t for t in res_a["persona_trajectories"]}
    traj_b = {t["persona_id"]: t for t in res_b["persona_trajectories"]}

    comp_deltas: list[float] = []
    intent_deltas: list[float] = []
    weights: list[float] = []
    for p in request.personas:
        ta = traj_a.get(p.id)
        tb = traj_b.get(p.id)
        if ta and tb and not ta["unknown"] and not tb["unknown"]:
            comp_deltas.append((1.0 if ta["completed"] else 0.0) - (1.0 if tb["completed"] else 0.0))
            intent_deltas.append(float(ta["final_intent_0_100"] - tb["final_intent_0_100"]))
            weights.append(float(p.weight))

    comp_diff, comp_se = _weighted_paired_diff_se(comp_deltas, weights)
    intent_diff, intent_se = _weighted_paired_diff_se(intent_deltas, weights)
    signal_above_noise = bool(comp_se is not None and comp_se > 0 and abs(comp_diff) > 1.96 * comp_se)
    noise_verdict = "signal_above_noise" if signal_above_noise else "noisy_indeterminate"

    if not weights:
        leader_id = comp_diff = intent_diff = None
        noise_verdict = "insufficient_data"
        summary_zh = "没有两条链路均可判定的画像，无法比较。"
    elif abs(comp_diff) < 1e-6:
        leader_id = "tie"
        summary_zh = "两条链路终端模拟完成率持平，可重点对比各步价格落差与犹豫原话。"
    elif comp_diff > 0:
        leader_id = request.journey_a.id
        summary_zh = f"「{request.journey_a.name}」终端模拟留存领先 +{comp_diff * 100:.1f}%（{'高于噪声带' if signal_above_noise else '仍处模拟噪声带内'}）。"
    else:
        leader_id = request.journey_b.id
        summary_zh = f"「{request.journey_b.name}」终端模拟留存领先 +{-comp_diff * 100:.1f}%（{'高于噪声带' if signal_above_noise else '仍处模拟噪声带内'}）。"

    out = {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "journey_compare",
        "journey_a_id": request.journey_a.id,
        "journey_b_id": request.journey_b.id,
        "journey_a": res_a,
        "journey_b": res_b,
        "effective_sample_size": round(kish_effective_sample_size(weights), 4) if weights else 0.0,
        "comparison": {
            "leader_id": leader_id,
            "paired_count": len(weights),
            "paired_weight_share": round(sum(weights) / sum(p.weight for p in request.personas), 4),
            "terminal_completion_diff_a_minus_b": comp_diff,
            "terminal_completion_paired_se": comp_se,
            "final_intent_diff_a_minus_b": intent_diff,
            "final_intent_paired_se": intent_se,
            "noise_verdict": noise_verdict,
            "summary_zh": summary_zh,
        },
        "status": "exploratory",
        "note": (
            "配对探索性 App 链路 A/B 对比；若差异未超出 1.96×配对标准误（noisy_indeterminate），"
            "请勿仅凭当前样本下确定性结论，不等同真实转化率提升。"
        ),
    }
    if save:
        storage.save_journey_eval({
            "id": out["id"],
            "created_at": out["created_at"],
            "journey_name": f"{request.journey_a.name} vs {request.journey_b.name}",
            "app_platform": request.journey_a.app_platform,
            "step_count": max(res_a["step_count"], res_b["step_count"]),
            "terminal_completion_share": res_a["terminal_completion_share"],
            "chat_model": res_a["chat_model"],
            **out,
        })
    return out
