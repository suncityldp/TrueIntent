"""New-product concept testing, price ladder elasticity & Van Westendorp PSM engine (v0.7.0)."""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, ValidationError, model_validator

from .models import AnchorVersion, Persona, Provider
from .provider import ModelClient, ModelResponseError
from .runner import direct_likert_ssr, effective_scoring_mode
from .ssr import anchor_sets_for, hybrid_gated_score, score as ssr_score
from .uncertainty import kish_effective_sample_size

PRICE_LADDER_SYSTEM = (
    "你是独立的中国消费品购买者。请严格基于你的个人需求、预算上限与核心顾虑，"
    "评估当前新品概念在给定价格下的真实购买意愿。"
    "只返回 JSON 对象，字段必须包含："
    "natural_response（第一人称自然表达真实看法与价格感受）、"
    "direct_intent_score（1 到 5 整数）、"
    "intent_score_0_100（0 到 100 整数，用于精细区分意愿高低）、"
    "selected_action（只能是：继续了解、点击、比价、等待、加购、结算、退出）、"
    "hard_veto_reason（只能是 none、over_budget、no_demand、subsidy_ineligible、fit_or_install_blocker 之一）、"
    "price_perception（只能是 too_cheap、bargain、fair、expensive、too_expensive 之一）、"
    "key_barriers（字符串数组，列出核心顾虑）。"
)

VAN_WESTENDORP_SYSTEM = (
    "你是独立的中国消费品购买者。请认真阅读新品概念与卖点（暂未标注售价），"
    "结合你的真实预算与日常同类消费认知，给出你心中对这款产品的四个心理价格阈值（人民币元，整数或小数）。"
    "只返回 JSON 对象，字段必须包含："
    "too_cheap（低到让你怀疑质量偷工减料的金额）、"
    "bargain（觉得非常划算、物超所值会果断入手的金额）、"
    "expensive（觉得有点贵但冲着卖点咬牙还能考虑的金额）、"
    "too_expensive（贵到彻底超出心理承受、绝对不会买的金额）、"
    "concept_appeal_0_100（忽略价格本身，单纯对概念本身打 0 到 100 分）、"
    "value_drivers（字符串数组，最吸引你的卖点）、"
    "concerns（字符串数组，你对新品的疑虑或担心）。"
)

CONCEPT_COMPARE_SYSTEM = (
    "你是独立的中国消费品潜在买家。请结合你的个人需求、预算与核心顾虑，"
    "评估眼前这款新品概念（含目标定价与核心卖点）对你的吸引力。"
    "只返回 JSON 对象，字段必须包含："
    "natural_response（第一人称真实反馈，说明最打动或最劝退你的地方）、"
    "direct_intent_score（1 到 5 整数）、"
    "intent_score_0_100（0 到 100 整数）、"
    "value_for_money_0_100（0 到 100 整数，性价比感受）、"
    "uniqueness_0_100（0 到 100 整数，差异化与新鲜感）、"
    "selected_action（只能是：继续了解、点击、比价、等待、加购、结算、退出）、"
    "motives（字符串数组）、"
    "barriers（字符串数组）。"
)

_PRICE_PERCEPTIONS = ("too_cheap", "bargain", "fair", "expensive", "too_expensive")


class ConceptOption(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    tagline: str = ""
    description: str = Field(min_length=1)
    target_price: float = Field(ge=0, allow_inf_nan=False)
    core_benefits: list[str] = Field(default_factory=list)


class ConceptPricingRequest(BaseModel):
    mode: Literal["price_ladder", "van_westendorp", "concept_compare"] = "price_ladder"
    concept_title: str = ""
    concept_description: str = ""
    core_benefits: list[str] = Field(default_factory=list)
    price_points: list[float] = Field(default_factory=list)
    concepts: list[ConceptOption] = Field(default_factory=list)
    personas: list[Persona] = Field(min_length=1, max_length=100)
    provider: Provider
    anchor_version: AnchorVersion = "zh-v0.2"
    seed: int = 42
    cautious_prior: bool = True

    @model_validator(mode="after")
    def validate_mode_inputs(self):
        if len({p.id for p in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        if self.mode in ("price_ladder", "van_westendorp"):
            if not self.concept_title.strip() or not self.concept_description.strip():
                raise ValueError(f"{self.mode} 模式必须提供 concept_title 与 concept_description")
        if self.mode == "price_ladder":
            cleaned = sorted({round(float(p), 2) for p in self.price_points if math.isfinite(float(p)) and float(p) > 0})
            if not (2 <= len(cleaned) <= 6):
                raise ValueError("price_ladder 模式需要 2 到 6 个不重复的正数价格档位")
            self.price_points = cleaned
        elif self.mode == "concept_compare":
            if not (2 <= len(self.concepts) <= 6):
                raise ValueError("concept_compare 模式需要 2 到 6 个对比概念")
            if len({c.id for c in self.concepts}) != len(self.concepts):
                raise ValueError("对比概念 ID 必须唯一")
        return self


def _find_crossing(xs: list[float], curve_a: list[float], curve_b: list[float]) -> float | None:
    """Linearly interpolate the intersection of two curves defined on ascending `xs`."""
    if len(xs) < 2 or len(curve_a) != len(xs) or len(curve_b) != len(xs):
        return None
    for i in range(len(xs) - 1):
        d0 = curve_a[i] - curve_b[i]
        d1 = curve_a[i + 1] - curve_b[i + 1]
        if abs(d0) <= 1e-9:
            return round(xs[i], 2)
        if d0 * d1 <= 0:
            denom = d0 - d1
            if abs(denom) <= 1e-12:
                return round(0.5 * (xs[i] + xs[i + 1]), 2)
            t = max(0.0, min(1.0, d0 / denom))
            return round(xs[i] + t * (xs[i + 1] - xs[i]), 2)
    return None


def compute_van_westendorp_curves(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically compute weighted Van Westendorp PSM curves and PMC/OPP/IDP/PME."""
    if not rows:
        return {
            "n_respondents": 0,
            "acceptable_price_range": None,
            "pmc": None,
            "pme": None,
            "optimal_price_point_opp": None,
            "indifference_price_point_idp": None,
            "curve_points": [],
            "inconsistent_order_count": 0,
            "diagnostic_note": "无有效 Van Westendorp 样本。",
        }

    normalized = []
    inconsistent_count = 0
    for row in rows:
        raw_vals = [float(row["too_cheap"]), float(row["bargain"]), float(row["expensive"]), float(row["too_expensive"])]
        if not (raw_vals[0] <= raw_vals[1] <= raw_vals[2] <= raw_vals[3]):
            inconsistent_count += 1
        s_vals = sorted(max(0.0, v) for v in raw_vals)
        w = max(1e-9, float(row.get("weight", 1.0)))
        normalized.append({
            "too_cheap": s_vals[0],
            "bargain": s_vals[1],
            "expensive": s_vals[2],
            "too_expensive": s_vals[3],
            "weight": w,
        })

    total_w = sum(r["weight"] for r in normalized)
    grid = sorted({
        v
        for r in normalized
        for v in (r["too_cheap"], r["bargain"], r["expensive"], r["too_expensive"])
    })
    if len(grid) == 1:
        p0 = round(grid[0], 2)
        return {
            "n_respondents": len(normalized),
            "acceptable_price_range": [p0, p0],
            "pmc": p0,
            "pme": p0,
            "optimal_price_point_opp": p0,
            "indifference_price_point_idp": p0,
            "curve_points": [{
                "price": p0, "pct_too_cheap": 1.0, "pct_not_bargain": 0.0,
                "pct_expensive": 1.0, "pct_too_expensive": 1.0, "pct_not_expensive": 0.0, "pct_bargain": 1.0,
            }],
            "inconsistent_order_count": inconsistent_count,
            "diagnostic_note": "所有受访者阈值重合在单一价格点。",
        }

    # Add small padding edges so crossings near boundaries resolve cleanly
    span = grid[-1] - grid[0]
    padded = [max(0.0, round(grid[0] - 0.05 * span, 2))] + grid + [round(grid[-1] + 0.05 * span, 2)]
    padded = sorted(set(padded))

    curve_points = []
    arr_tc, arr_nb, arr_te, arr_ne, arr_b, arr_e = [], [], [], [], [], []
    for p in padded:
        pct_tc = sum(r["weight"] for r in normalized if r["too_cheap"] >= p) / total_w
        pct_b = sum(r["weight"] for r in normalized if r["bargain"] >= p) / total_w
        pct_nb = 1.0 - pct_b
        pct_e = sum(r["weight"] for r in normalized if r["expensive"] <= p) / total_w
        pct_ne = 1.0 - pct_e
        pct_te = sum(r["weight"] for r in normalized if r["too_expensive"] <= p) / total_w
        arr_tc.append(pct_tc)
        arr_b.append(pct_b)
        arr_nb.append(pct_nb)
        arr_e.append(pct_e)
        arr_ne.append(pct_ne)
        arr_te.append(pct_te)
        curve_points.append({
            "price": round(p, 2),
            "pct_too_cheap": round(pct_tc, 4),
            "pct_bargain": round(pct_b, 4),
            "pct_not_bargain": round(pct_nb, 4),
            "pct_expensive": round(pct_e, 4),
            "pct_not_expensive": round(pct_ne, 4),
            "pct_too_expensive": round(pct_te, 4),
        })

    pmc = _find_crossing(padded, arr_tc, arr_nb)
    pme = _find_crossing(padded, arr_te, arr_ne)
    opp = _find_crossing(padded, arr_tc, arr_te)
    idp = _find_crossing(padded, arr_b, arr_e)

    note = ""
    if pmc is None or pme is None:
        note = "部分曲线在样本范围内未形成标准交叉点，请结合各档位分位数综合判断。"
    elif pmc > pme:
        note = "PMC 高于 PME，表示群体对新品价格区间分歧较大，可接受价带较窄。"

    return {
        "n_respondents": len(normalized),
        "acceptable_price_range": [pmc, pme] if pmc is not None and pme is not None else None,
        "pmc": pmc,
        "pme": pme,
        "optimal_price_point_opp": opp,
        "indifference_price_point_idp": idp,
        "curve_points": curve_points,
        "inconsistent_order_count": inconsistent_count,
        "diagnostic_note": note,
    }


def _apply_cautious(prompt: str, enabled: bool) -> str:
    if not enabled:
        return prompt
    return prompt + " 【审慎评估】切勿虚高迎合，如认为不够吸引或超预算应如实打低分。"


async def run_concept_pricing(
    request: ConceptPricingRequest,
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run price_ladder, van_westendorp, or concept_compare across the persona panel."""
    run_id = str(uuid4())
    owned = client is None
    if owned:
        client = ModelClient(request.provider)

    try:
        if request.mode == "van_westendorp":
            return await _run_van_westendorp(run_id, request, client)
        if request.mode == "price_ladder":
            return await _run_price_ladder(run_id, request, client)
        return await _run_concept_compare(run_id, request, client)
    finally:
        if owned and client is not None:
            await client.client.aclose()


async def _run_van_westendorp(run_id: str, request: ConceptPricingRequest, client: Any) -> dict[str, Any]:
    sys_prompt = _apply_cautious(VAN_WESTENDORP_SYSTEM, request.cautious_prior)
    records: list[dict[str, Any]] = []

    async def probe(persona: Persona) -> dict[str, Any]:
        user_prompt = json.dumps({
            "消费者": persona.model_dump(exclude={"weight", "provenance"}),
            "新品概念": {
                "产品名称": request.concept_title,
                "概念描述": request.concept_description,
                "核心卖点": list(request.core_benefits),
            },
        }, ensure_ascii=False)
        rec: dict[str, Any] = {"persona_id": persona.id, "segment": persona.segment, "weight": float(persona.weight), "status": "ok"}
        started = time.perf_counter()
        try:
            parsed, raw, _ = await client.chat_json_raw(sys_prompt, user_prompt, cache_namespace="psm_v1")
            if not isinstance(parsed, dict):
                raise ValueError("Van Westendorp 模型未返回 JSON 对象")
            rec.update({
                "too_cheap": float(parsed["too_cheap"]),
                "bargain": float(parsed["bargain"]),
                "expensive": float(parsed["expensive"]),
                "too_expensive": float(parsed["too_expensive"]),
                "concept_appeal_0_100": max(0, min(100, int(round(float(parsed.get("concept_appeal_0_100", 50)))))),
                "value_drivers": [str(x) for x in (parsed.get("value_drivers") or [])],
                "concerns": [str(x) for x in (parsed.get("concerns") or [])],
                "raw_model_response": raw,
            })
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ValidationError, ModelResponseError) as exc:
            rec["status"] = "failed"
            rec["error"] = str(exc)
        rec["chat_latency_seconds"] = time.perf_counter() - started
        return rec

    for start in range(0, len(request.personas), request.provider.max_concurrency):
        batch = request.personas[start : start + request.provider.max_concurrency]
        records.extend(await asyncio.gather(*(probe(p) for p in batch)))

    ok = [r for r in records if r["status"] == "ok"]
    ess = round(kish_effective_sample_size([r["weight"] for r in ok]), 2) if ok else 0.0
    total_w = sum(r["weight"] for r in ok) or 1.0
    curves = compute_van_westendorp_curves(ok)
    mean_appeal = round(sum(r["weight"] * r["concept_appeal_0_100"] for r in ok) / total_w, 2) if ok else None

    drivers = Counter(d for r in ok for d in r["value_drivers"])
    concerns = Counter(c for r in ok for c in r["concerns"])

    return {
        "id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "van_westendorp",
        "status": "exploratory",
        "concept_title": request.concept_title,
        "executed_personas": len(ok),
        "total_personas": len(request.personas),
        "effective_sample_size": ess,
        "mean_concept_appeal_0_100": mean_appeal,
        "van_westendorp": curves,
        "top_value_drivers": [list(p) for p in drivers.most_common(5)],
        "top_concerns": [list(p) for p in concerns.most_common(5)],
        "records": records,
        "note": "探索性 Van Westendorp 心理价格带初筛（PMC-PME / OPP / IDP），非真实价格弹性实测。",
    }


async def _run_price_ladder(run_id: str, request: ConceptPricingRequest, client: Any) -> dict[str, Any]:
    sys_prompt = _apply_cautious(PRICE_LADDER_SYSTEM, request.cautious_prior)
    scoring_mode = effective_scoring_mode(request.provider)
    use_embed = bool(request.provider.embedding_model.strip() and scoring_mode != "direct_likert")
    tasks_in = [(p, price) for p in request.personas for price in request.price_points]
    records: list[dict[str, Any]] = []

    async def probe(persona: Persona, price: float) -> dict[str, Any]:
        user_prompt = json.dumps({
            "消费者": persona.model_dump(exclude={"weight", "provenance"}),
            "新品概念与报价": {
                "产品名称": request.concept_title,
                "概念描述": request.concept_description,
                "核心卖点": list(request.core_benefits),
                "当前测试价格_元": price,
            },
        }, ensure_ascii=False)
        rec: dict[str, Any] = {
            "persona_id": persona.id,
            "segment": persona.segment,
            "weight": float(persona.weight),
            "price": float(price),
            "status": "ok",
        }
        started = time.perf_counter()
        try:
            parsed, raw, _ = await client.chat_json_raw(sys_prompt, user_prompt, cache_namespace="ladder_v1")
            if not isinstance(parsed, dict):
                raise ValueError("阶梯定价模型未返回 JSON 对象")
            d_score = max(1, min(5, int(round(float(parsed.get("direct_intent_score", 3))))))
            s_100 = max(0, min(100, int(round(float(parsed.get("intent_score_0_100", (d_score - 1) * 25))))))
            veto = str(parsed.get("hard_veto_reason") or "none").strip()
            if veto not in ("none", "over_budget", "no_demand", "subsidy_ineligible", "fit_or_install_blocker"):
                veto = "none"
            perc = str(parsed.get("price_perception") or "fair").strip()
            if perc not in _PRICE_PERCEPTIONS:
                perc = "fair"
            resp_dict = {
                "natural_response": str(parsed.get("natural_response") or "已完成价格评估。"),
                "direct_intent_score": d_score,
                "intent_score_0_100": s_100,
                "selected_action": str(parsed.get("selected_action") or "比价"),
                "hard_veto_reason": veto,
                "price_perception": perc,
                "key_barriers": [str(x) for x in (parsed.get("key_barriers") or [])],
            }
            rec["response"] = resp_dict
            rec["raw_model_response"] = raw
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ValidationError, ModelResponseError) as exc:
            rec["status"] = "failed"
            rec["error"] = str(exc)
        rec["chat_latency_seconds"] = time.perf_counter() - started
        return rec

    for start in range(0, len(tasks_in), request.provider.max_concurrency):
        batch = tasks_in[start : start + request.provider.max_concurrency]
        records.extend(await asyncio.gather(*(probe(p, pr) for p, pr in batch)))

    ok = [r for r in records if r["status"] == "ok"]
    if ok and use_embed:
        anchor_sets = anchor_sets_for(request.anchor_version)
        texts = [r["response"]["natural_response"] for r in ok]
        flat_anchors = [a for s in anchor_sets for a in s]
        vecs = await client.embed(texts + flat_anchors)
        anchor_vecs = [vecs[len(texts) + i * 5 : len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
        for r, vec in zip(ok, vecs[: len(texts)]):
            r["ssr"] = (
                hybrid_gated_score(vec, anchor_vecs, r["response"], anchor_set_version=request.anchor_version)
                if scoring_mode == "hybrid_gated"
                else ssr_score(vec, anchor_vecs, anchor_set_version=request.anchor_version)
            )
    else:
        for r in ok:
            r["ssr"] = direct_likert_ssr(r["response"], request.anchor_version)

    ess = round(kish_effective_sample_size([float(p.weight) for p in request.personas if any(r["persona_id"] == p.id for r in ok)]), 2) if ok else 0.0
    points_summary = []
    for price in request.price_points:
        p_recs = [r for r in ok if abs(r["price"] - float(price)) < 1e-6]
        pw = sum(r["weight"] for r in p_recs) or 1.0
        mean_100 = sum(r["weight"] * r["response"]["intent_score_0_100"] for r in p_recs) / pw if p_recs else 0.0
        exp_1_5 = sum(r["weight"] * r["ssr"]["expected_intent_score"] for r in p_recs) / pw if p_recs else 0.0
        t2b = sum(r["weight"] * r["ssr"]["top_two_box_probability"] for r in p_recs) / pw if p_recs else 0.0
        veto_rate = sum(r["weight"] for r in p_recs if r["response"]["hard_veto_reason"] == "over_budget") / pw if p_recs else 0.0
        barriers = Counter(b for r in p_recs for b in r["response"]["key_barriers"])
        points_summary.append({
            "price": float(price),
            "n_responses": len(p_recs),
            "expected_intent_score": round(exp_1_5, 4),
            "mean_score_0_100": round(mean_100, 2),
            "top_two_box_probability": round(t2b, 4),
            "over_budget_veto_rate": round(veto_rate, 4),
            "exploratory_revenue_index": round(float(price) * t2b, 2),
            "top_barriers": [list(x) for x in barriers.most_common(3)],
        })

    # Monotonicity & steepest price cliff
    scores_100 = [pt["mean_score_0_100"] for pt in points_summary]
    t2bs = [pt["top_two_box_probability"] for pt in points_summary]
    mono_100 = all(scores_100[i] >= scores_100[i + 1] - 1e-6 for i in range(len(scores_100) - 1))
    mono_t2b = all(t2bs[i] >= t2bs[i + 1] - 1e-6 for i in range(len(t2bs) - 1))

    steepest_cliff = None
    if len(points_summary) >= 2:
        cliffs = []
        for i in range(len(points_summary) - 1):
            p_lo, p_hi = points_summary[i], points_summary[i + 1]
            drop_100 = round(p_lo["mean_score_0_100"] - p_hi["mean_score_0_100"], 2)
            drop_t2b = round(p_lo["top_two_box_probability"] - p_hi["top_two_box_probability"], 4)
            affected_segs = sorted({
                r["segment"]
                for r in ok
                if abs(r["price"] - p_hi["price"]) < 1e-6 and r["response"]["hard_veto_reason"] == "over_budget"
            })
            cliffs.append({
                "from_price": p_lo["price"],
                "to_price": p_hi["price"],
                "drop_score_0_100": drop_100,
                "drop_top_two_box": drop_t2b,
                "over_budget_segments_at_upper": affected_segs,
            })
        steepest_cliff = max(cliffs, key=lambda c: (c["drop_top_two_box"], c["drop_score_0_100"]))

    return {
        "id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "price_ladder",
        "status": "exploratory",
        "scoring_mode": scoring_mode,
        "concept_title": request.concept_title,
        "effective_sample_size": ess,
        "price_points": points_summary,
        "demand_monotonic_decreasing": {"mean_score_0_100": mono_100, "top_two_box": mono_t2b},
        "steepest_price_cliff": steepest_cliff,
        "records": records,
        "note": "探索性阶梯价格阻力测试（exploratory_revenue_index 仅为高意向代理乘积，绝非真实 GMV 或需求曲线）。",
    }


async def _run_concept_compare(run_id: str, request: ConceptPricingRequest, client: Any) -> dict[str, Any]:
    sys_prompt = _apply_cautious(CONCEPT_COMPARE_SYSTEM, request.cautious_prior)
    scoring_mode = effective_scoring_mode(request.provider)
    use_embed = bool(request.provider.embedding_model.strip() and scoring_mode != "direct_likert")
    tasks_in = [(p, c) for p in request.personas for c in request.concepts]
    records: list[dict[str, Any]] = []

    async def probe(persona: Persona, concept: ConceptOption) -> dict[str, Any]:
        user_prompt = json.dumps({
            "消费者": persona.model_dump(exclude={"weight", "provenance"}),
            "新品概念": {
                "概念名称": concept.name,
                "一句话卖点": concept.tagline,
                "详细描述": concept.description,
                "目标售价_元": concept.target_price,
                "核心利益点": list(concept.core_benefits),
            },
        }, ensure_ascii=False)
        rec: dict[str, Any] = {
            "persona_id": persona.id,
            "segment": persona.segment,
            "weight": float(persona.weight),
            "concept_id": concept.id,
            "status": "ok",
        }
        started = time.perf_counter()
        try:
            parsed, raw, _ = await client.chat_json_raw(sys_prompt, user_prompt, cache_namespace="concept_cmp_v1")
            if not isinstance(parsed, dict):
                raise ValueError("新品概念对比模型未返回 JSON 对象")
            d_score = max(1, min(5, int(round(float(parsed.get("direct_intent_score", 3))))))
            s_100 = max(0, min(100, int(round(float(parsed.get("intent_score_0_100", (d_score - 1) * 25))))))
            vfm = max(0, min(100, int(round(float(parsed.get("value_for_money_0_100", s_100))))))
            uniq = max(0, min(100, int(round(float(parsed.get("uniqueness_0_100", 50))))))
            resp_dict = {
                "natural_response": str(parsed.get("natural_response") or "已完成新品概念评估。"),
                "direct_intent_score": d_score,
                "intent_score_0_100": s_100,
                "value_for_money_0_100": vfm,
                "uniqueness_0_100": uniq,
                "selected_action": str(parsed.get("selected_action") or "继续了解"),
                "motives": [str(x) for x in (parsed.get("motives") or [])],
                "barriers": [str(x) for x in (parsed.get("barriers") or [])],
            }
            rec["response"] = resp_dict
            rec["raw_model_response"] = raw
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ValidationError, ModelResponseError) as exc:
            rec["status"] = "failed"
            rec["error"] = str(exc)
        rec["chat_latency_seconds"] = time.perf_counter() - started
        return rec

    for start in range(0, len(tasks_in), request.provider.max_concurrency):
        batch = tasks_in[start : start + request.provider.max_concurrency]
        records.extend(await asyncio.gather(*(probe(p, c) for p, c in batch)))

    ok = [r for r in records if r["status"] == "ok"]
    if ok and use_embed:
        anchor_sets = anchor_sets_for(request.anchor_version)
        texts = [r["response"]["natural_response"] for r in ok]
        flat_anchors = [a for s in anchor_sets for a in s]
        vecs = await client.embed(texts + flat_anchors)
        anchor_vecs = [vecs[len(texts) + i * 5 : len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
        for r, vec in zip(ok, vecs[: len(texts)]):
            r["ssr"] = (
                hybrid_gated_score(vec, anchor_vecs, r["response"], anchor_set_version=request.anchor_version)
                if scoring_mode == "hybrid_gated"
                else ssr_score(vec, anchor_vecs, anchor_set_version=request.anchor_version)
            )
    else:
        for r in ok:
            r["ssr"] = direct_likert_ssr(r["response"], request.anchor_version)

    paired_personas = [
        p for p in request.personas if all(any(r["persona_id"] == p.id and r["concept_id"] == c.id for r in ok) for c in request.concepts)
    ]
    ess = round(kish_effective_sample_size([float(p.weight) for p in paired_personas]), 2) if paired_personas else 0.0

    summaries = []
    for concept in request.concepts:
        c_recs = [r for r in ok if r["concept_id"] == concept.id]
        cw = sum(r["weight"] for r in c_recs) or 1.0
        mean_100 = sum(r["weight"] * r["response"]["intent_score_0_100"] for r in c_recs) / cw if c_recs else 0.0
        exp_1_5 = sum(r["weight"] * r["ssr"]["expected_intent_score"] for r in c_recs) / cw if c_recs else 0.0
        vfm = sum(r["weight"] * r["response"]["value_for_money_0_100"] for r in c_recs) / cw if c_recs else 0.0
        uniq = sum(r["weight"] * r["response"]["uniqueness_0_100"] for r in c_recs) / cw if c_recs else 0.0
        t2b = sum(r["weight"] * r["ssr"]["top_two_box_probability"] for r in c_recs) / cw if c_recs else 0.0
        motives = Counter(m for r in c_recs for m in r["response"]["motives"])
        barriers = Counter(b for r in c_recs for b in r["response"]["barriers"])
        summaries.append({
            "id": concept.id,
            "name": concept.name,
            "tagline": concept.tagline,
            "target_price": concept.target_price,
            "mean_score_0_100": round(mean_100, 2),
            "expected_intent_score": round(exp_1_5, 4),
            "top_two_box_probability": round(t2b, 4),
            "value_for_money_0_100": round(vfm, 2),
            "uniqueness_0_100": round(uniq, 2),
            "top_motives": [list(x) for x in motives.most_common(4)],
            "top_barriers": [list(x) for x in barriers.most_common(4)],
        })

    summaries.sort(key=lambda x: (-x["mean_score_0_100"], -x["expected_intent_score"]))
    leader_gap = None
    if len(summaries) >= 2 and paired_personas:
        top_id, sec_id = summaries[0]["id"], summaries[1]["id"]
        ok_map = {(r["persona_id"], r["concept_id"]): r for r in ok}
        diffs = [
            float(ok_map[(p.id, top_id)]["response"]["intent_score_0_100"] - ok_map[(p.id, sec_id)]["response"]["intent_score_0_100"])
            for p in paired_personas
        ]
        weights = [float(p.weight) for p in paired_personas]
        w_sum = sum(weights) or 1.0
        w_norm = [w / w_sum for w in weights]
        mean_d = sum(wn * d for wn, d in zip(w_norm, diffs))
        var_d = sum(wn * (d - mean_d) ** 2 for wn, d in zip(w_norm, diffs))
        se_d = math.sqrt(var_d / max(1.0, ess)) if ess > 1.0 else None
        leader_gap = {
            "leader_id": top_id,
            "runner_up_id": sec_id,
            "mean_diff_0_100": round(mean_d, 2),
            "paired_se_0_100": round(se_d, 2) if se_d is not None else None,
        }

    return {
        "id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "concept_compare",
        "status": "exploratory",
        "scoring_mode": scoring_mode,
        "effective_sample_size": ess,
        "concepts": summaries,
        "leader_gap": leader_gap,
        "records": records,
        "note": "探索性新品概念调研对比（测的是概念吸引力与顾虑诊断，不可直接等同于真实新品销量）。",
    }
