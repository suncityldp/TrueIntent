"""Traffic-grounded persona inversion from anonymized session funnel clusters & Q&A pain points."""

from __future__ import annotations

import math
import random
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .comprehension_audit import CAUTIOUS_PRIOR_CLAUSE
from .models import Persona
from .persona_tools import validate_personas


class SessionClusterStat(BaseModel):
    cluster_name: str = Field(min_length=1)
    session_share: float = Field(gt=0.0, le=1.0)
    avg_scroll_depth: float = Field(default=3.0, ge=0.0, le=20.0)
    avg_dwell_seconds: float = Field(default=45.0, ge=0.0)
    is_instant_bounce: bool = False
    price_band_min: float = Field(ge=0.0)
    price_band_max: float = Field(ge=0.0)
    archetype_hint: Literal[
        "skimmer",
        "deep_researcher",
        "returning_replacer",
        "price_hunter",
        "quality_upgrader",
        "general",
    ] = "general"

    @model_validator(mode="after")
    def check_band(self):
        if self.price_band_max < self.price_band_min:
            raise ValueError(f"分群 {self.cluster_name} 的价格带上限不能低于下限")
        return self


class PainPointFrequency(BaseModel):
    keyword: str = Field(min_length=1)
    frequency: float = Field(gt=0.0)
    category: str = ""


class PersonaGroundingRequest(BaseModel):
    scenario: str = Field(min_length=2, max_length=500)
    session_clusters: list[SessionClusterStat] = Field(min_length=1, max_length=20)
    pain_points: list[PainPointFrequency] = Field(default_factory=list, max_length=200)
    target_panel_size: int = Field(default=12, ge=3, le=60)
    product_price: float | None = Field(default=None, ge=0.0)
    seed: int = 42


_ARCHETYPE_DEFAULTS: dict[str, dict[str, Any]] = {
    "skimmer": {
        "need_tpl": "快速浏览{scenario}首屏核心利益点，若前 3 屏无明显亮点会直接比价或划走",
        "price_sensitivity": 0.68,
        "exploration_depth": 0.30,
        "quality_weight": 0.45,
        "service_weight": 0.45,
        "risk_aversion": 0.60,
    },
    "deep_researcher": {
        "need_tpl": "购买{scenario}前会逐项核对核心硬件参数、能效实测与真实差评",
        "price_sensitivity": 0.55,
        "exploration_depth": 0.90,
        "quality_weight": 0.88,
        "service_weight": 0.72,
        "risk_aversion": 0.82,
    },
    "returning_replacer": {
        "need_tpl": "家里原有设备老化准备直接换新{scenario}，重点关注以旧换新与送装拆旧省心度",
        "price_sensitivity": 0.48,
        "exploration_depth": 0.62,
        "quality_weight": 0.72,
        "service_weight": 0.92,
        "risk_aversion": 0.75,
    },
    "price_hunter": {
        "need_tpl": "对{scenario}预算严格封顶，会反复核算国补、满减与竞品到手价差",
        "price_sensitivity": 0.92,
        "exploration_depth": 0.55,
        "quality_weight": 0.48,
        "service_weight": 0.55,
        "risk_aversion": 0.70,
    },
    "quality_upgrader": {
        "need_tpl": "追求更高静音、耐用与整机质保体验的{scenario}品质升级方案",
        "price_sensitivity": 0.25,
        "exploration_depth": 0.72,
        "quality_weight": 0.94,
        "service_weight": 0.85,
        "risk_aversion": 0.68,
    },
    "general": {
        "need_tpl": "结合家庭日常刚需选购高可靠性的{scenario}",
        "price_sensitivity": 0.60,
        "exploration_depth": 0.55,
        "quality_weight": 0.65,
        "service_weight": 0.65,
        "risk_aversion": 0.65,
    },
}


def _infer_archetype(cluster: SessionClusterStat, product_price: float | None) -> str:
    if cluster.archetype_hint != "general":
        return cluster.archetype_hint
    name = cluster.cluster_name.lower()
    if any(k in name for k in ("换新", "老客", "复购", "直购")):
        return "returning_replacer"
    if any(k in name for k in ("参数", "研究", "深度", "测评", "成分")):
        return "deep_researcher"
    if any(k in name for k in ("比价", "快", "skimmer", "浅浏览")):
        return "skimmer"
    if any(k in name for k in ("预算", "省钱", "低价", "价格敏感")):
        return "price_hunter"
    if any(k in name for k in ("高端", "品质", "升级", "旗舰")):
        return "quality_upgrader"
    if cluster.avg_scroll_depth >= 4.5 or cluster.avg_dwell_seconds >= 90:
        return "deep_researcher"
    if cluster.avg_scroll_depth <= 1.5 or cluster.avg_dwell_seconds <= 20:
        return "skimmer"
    if product_price and cluster.price_band_max < product_price:
        return "price_hunter"
    return "general"


def _is_noise_bounce(cluster: SessionClusterStat) -> bool:
    if cluster.is_instant_bounce:
        return True
    name = cluster.cluster_name.lower()
    if any(k in name for k in ("秒跳", "bounce", "误点", "无交互")):
        return True
    return cluster.avg_scroll_depth <= 0.25 and cluster.avg_dwell_seconds < 6.0


def _clamp01(value: float) -> float:
    return round(max(0.05, min(0.99, value)), 3)


def _derive_continuous_params(
    cluster: SessionClusterStat,
    archetype: str,
    product_price: float | None,
    rng: random.Random,
) -> dict[str, float]:
    base = _ARCHETYPE_DEFAULTS[archetype]
    # Modulate continuous behavioral parameters smoothly from observed clickstream stats
    depth_signal = min(1.0, cluster.avg_scroll_depth / 6.0)
    dwell_signal = min(1.0, cluster.avg_dwell_seconds / 120.0)
    exploration = 0.5 * base["exploration_depth"] + 0.3 * depth_signal + 0.2 * dwell_signal + rng.uniform(-0.05, 0.05)

    mid_price = 0.5 * (cluster.price_band_min + cluster.price_band_max)
    if product_price and product_price > 0:
        ratio = mid_price / product_price
        # Lower mid_price relative to product_price implies higher price sensitivity
        price_sens = 0.55 * base["price_sensitivity"] + 0.45 * max(0.05, min(0.98, 1.35 - 0.55 * ratio)) + rng.uniform(-0.04, 0.04)
    else:
        price_sens = base["price_sensitivity"] + rng.uniform(-0.06, 0.06)

    quality_w = base["quality_weight"] + 0.08 * (depth_signal - 0.5) + rng.uniform(-0.05, 0.05)
    service_w = base["service_weight"] + rng.uniform(-0.05, 0.05)
    risk_av = base["risk_aversion"] + 0.06 * (dwell_signal - 0.5) + rng.uniform(-0.05, 0.05)

    return {
        "price_sensitivity": _clamp01(price_sens),
        "exploration_depth": _clamp01(exploration),
        "quality_weight": _clamp01(quality_w),
        "service_weight": _clamp01(service_w),
        "risk_aversion": _clamp01(risk_av),
    }


def _sample_pain_points(pain_points: list[PainPointFrequency], k: int, rng: random.Random) -> list[str]:
    if not pain_points:
        return []
    k = min(k, len(pain_points))
    pool = list(pain_points)
    chosen: list[str] = []
    for _ in range(k):
        total = sum(p.frequency for p in pool)
        pick = rng.uniform(0.0, total)
        acc = 0.0
        selected_idx = 0
        for idx, item in enumerate(pool):
            acc += item.frequency
            if acc >= pick:
                selected_idx = idx
                break
        chosen.append(pool.pop(selected_idx).keyword.strip())
    return chosen


def ground_personas_from_logs(request: PersonaGroundingRequest) -> dict[str, Any]:
    """Invert anonymized clickstream funnel clusters & Q&A pain points into a weighted persona panel."""
    rng = random.Random(request.seed)
    filtered_bounce: list[dict[str, Any]] = []
    retained: list[SessionClusterStat] = []
    for cluster in request.session_clusters:
        if _is_noise_bounce(cluster):
            filtered_bounce.append({
                "cluster_name": cluster.cluster_name,
                "session_share": cluster.session_share,
                "reason": "瞬时秒跳或无有效页面交互信号，已自动过滤以避免污染详情页评估面板",
            })
        else:
            retained.append(cluster)

    if not retained:
        raise ValueError("过滤秒跳分群后无剩余有效访客分群，请至少提供一个有效浏览分群")

    retained_share_sum = sum(c.session_share for c in retained)
    normalized_shares = [c.session_share / retained_share_sum for c in retained]

    # Allocate integer persona slots per retained cluster (at least 1 per cluster when panel allows)
    n_target = request.target_panel_size
    raw_counts = [share * n_target for share in normalized_shares]
    if len(retained) <= n_target:
        counts = [max(1, int(math.floor(x))) for x in raw_counts]
        while sum(counts) > n_target:
            idx = max(range(len(counts)), key=lambda i: counts[i] - raw_counts[i] if counts[i] > 1 else -1e9)
            counts[idx] -= 1
        while sum(counts) < n_target:
            idx = max(range(len(counts)), key=lambda i: raw_counts[i] - counts[i])
            counts[idx] += 1
    else:
        # More clusters than target slots: take top clusters by session_share
        top_indices = sorted(range(len(retained)), key=lambda i: retained[i].session_share, reverse=True)[:n_target]
        retained = [retained[i] for i in top_indices]
        retained_share_sum = sum(c.session_share for c in retained)
        normalized_shares = [c.session_share / retained_share_sum for c in retained]
        counts = [1] * len(retained)

    personas: list[Persona] = []
    cluster_summaries: list[dict[str, Any]] = []
    p_idx = 0
    for cluster, share, count in zip(retained, normalized_shares, counts):
        archetype = _infer_archetype(cluster, request.product_price)
        base_need = _ARCHETYPE_DEFAULTS[archetype]["need_tpl"].format(scenario=request.scenario)
        per_persona_weight = round((share * n_target) / count, 4)
        cluster_params_acc = {k: [] for k in ("price_sensitivity", "exploration_depth", "quality_weight", "service_weight", "risk_aversion")}

        for sub_i in range(count):
            p_idx += 1
            frac = (sub_i + 0.5) / count
            budget = round(cluster.price_band_min + frac * (cluster.price_band_max - cluster.price_band_min))
            if budget <= 0:
                budget = round(request.product_price or 1000.0)
            params = _derive_continuous_params(cluster, archetype, request.product_price, rng)
            for k, v in params.items():
                cluster_params_acc[k].append(v)

            sampled_pains = _sample_pain_points(request.pain_points, k=2, rng=rng)
            if sampled_pains:
                concern_text = f"重点核验：{'；'.join(sampled_pains)}（并警惕隐性收费与真实到手价差异）"
            else:
                concern_text = f"重点核验真实到手价、核心规格真实性与送装售后规则（分群特征：{cluster.cluster_name}）"

            need_variant = f"{base_need}（预算区间 ¥{int(cluster.price_band_min)}~¥{int(cluster.price_band_max)}，典型浏览深度 {cluster.avg_scroll_depth:.1f} 屏）"
            if count > 1:
                need_variant += f" [细分子态 #{sub_i + 1}]"

            personas.append(Persona(
                id=f"grounded_{p_idx:02d}",
                segment=cluster.cluster_name,
                need=need_variant,
                budget=float(budget),
                concern=concern_text,
                weight=per_persona_weight,
                provenance="点击流与客服问答日志反演（探索性）",
                attributes={
                    "archetype": archetype,
                    "empirical_cluster_share": f"{share:.4f}",
                    "price_sensitivity": f"{params['price_sensitivity']:.3f}",
                    "exploration_depth": f"{params['exploration_depth']:.3f}",
                    "quality_weight": f"{params['quality_weight']:.3f}",
                    "service_weight": f"{params['service_weight']:.3f}",
                    "risk_aversion": f"{params['risk_aversion']:.3f}",
                    "verification_checklist": " | ".join(sampled_pains) if sampled_pains else "",
                },
            ))

        cluster_summaries.append({
            "cluster_name": cluster.cluster_name,
            "archetype": archetype,
            "raw_session_share": cluster.session_share,
            "normalized_panel_weight_share": round(share, 4),
            "allocated_personas": count,
            "mean_behavioral_params": {
                k: round(sum(vals) / len(vals), 3) for k, vals in cluster_params_acc.items()
            },
        })

    validation = validate_personas(personas, product_price=request.product_price)
    return {
        "source": "traffic_and_qa_log_grounding",
        "scenario": request.scenario,
        "seed": request.seed,
        "filtered_bounce_clusters": filtered_bounce,
        "retained_session_share": round(retained_share_sum, 4),
        "pain_points_supplied": len(request.pain_points),
        "cluster_summaries": cluster_summaries,
        "cautious_prior_instruction": CAUTIOUS_PRIOR_CLAUSE,
        "personas": [p.model_dump() for p in personas],
        "validation": validation,
        "note": "已基于脱敏会话漏斗分群与近 90 天客服/评论痛点频次反演连续行为参数与核验清单；探索性面板仍需业务回流校准。",
    }
