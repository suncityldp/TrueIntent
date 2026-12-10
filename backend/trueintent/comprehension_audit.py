"""Stage 2 deterministic comprehension audit for stimulus/ground-truth isolation."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, ValidationError

from . import storage
from .models import (
    ExperimentInput,
    GroundTruthLedger,
    Persona,
    Provider,
    SimulationResponse,
    Variant,
    VisibleStimulus,
)
from .provider import ModelClient, ModelResponseError

ISOLATED_PROMPT_VERSION = "zh-consumer-stimulus-v3-isolated"

CAUTIOUS_PRIOR_CLAUSE = (
    "【审慎购买先验】默认保持观望或比价，切勿轻易迎合或高估购买意向；"
    "仅当当前可见页面图文证据明确满足你的预算、尺寸与核心顾虑时，才选择加购或结算。"
)

ISOLATED_SYSTEM_BASE = (
    "你是独立的中国电商消费者。你只能看到页面上实际展示给买家的标题、价格横幅、卖点文案与图片，"
    "严禁猜测或脑补页面未明确写出的补贴资格、隐藏费用或真实到手价。"
    f"{CAUTIOUS_PRIOR_CLAUSE}"
    "只返回 JSON 对象，字段必须包含：natural_response、selected_action、direct_intent_score、intent_score_0_100、"
    "perceived_final_price、perceived_conditions、hard_veto_reason、recognized_benefits、"
    "misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。"
    "其中：perceived_final_price 是你根据当前页面理解自己最终实际要付的金额（纯数字，看不清或算不出则填 null）；"
    "perceived_conditions 是你在页面上注意到的限制条件或额外收费项（字符串数组，没看到则填 []）；"
    "hard_veto_reason 只能是 none、over_budget、no_demand、subsidy_ineligible、fit_or_install_blocker 之一；"
    "direct_intent_score 必须是 1 到 5 的整数，intent_score_0_100 为 0 到 100 的整数（用于打破 1～5 离散刻度平局）；"
    "selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。"
)


class ComprehensionAuditRequest(BaseModel):
    visible_stimulus: VisibleStimulus
    ground_truth_ledger: GroundTruthLedger
    personas: list[Persona] = Field(min_length=1, max_length=100)
    provider: Provider
    seed: int = 42
    cautious_prior: bool = True


def build_isolated_stimulus_payload(experiment: ExperimentInput, variant: Variant) -> dict[str, Any]:
    """Construct the consumer-visible payload strictly excluding GroundTruthLedger."""
    vis = variant.visible_stimulus or experiment.product.visible_stimulus
    if vis is not None:
        payload: dict[str, Any] = {
            "页面标题": vis.display_title,
            "价格与促销横幅": vis.display_price_banner,
            "页面核心卖点": list(vis.display_bullets),
            "营销文案": vis.marketing_copy or variant.marketing_copy,
        }
        slots = vis.media_slots or variant.media_slots or experiment.product.media_slots
        if slots:
            payload["可见媒体槽位说明"] = [
                {
                    "槽位序号": slot.slot_index,
                    "类型": slot.modality,
                    "是否首屏": slot.is_above_fold,
                    "画面提示": slot.caption_or_ocr_hint,
                }
                for slot in sorted(slots, key=lambda s: s.slot_index)
                if slot.caption_or_ocr_hint
            ]
        return payload

    # Fallback when isolate_ground_truth=True without an explicit VisibleStimulus:
    # deliberately withhold product.final_price, product.benefits, offer, and ground_truth_ledger.
    payload = {
        "页面标题": experiment.product.title,
        "品牌": experiment.product.brand,
        "页面展示描述": experiment.product.description,
        "当前看到的营销文案": variant.marketing_copy,
    }
    slots = variant.media_slots or experiment.product.media_slots
    if slots:
        payload["可见媒体槽位说明"] = [
            {
                "槽位序号": slot.slot_index,
                "类型": slot.modality,
                "是否首屏": slot.is_above_fold,
                "画面提示": slot.caption_or_ocr_hint,
            }
            for slot in sorted(slots, key=lambda s: s.slot_index)
            if slot.caption_or_ocr_hint
        ]
    return payload


def effective_ground_truth_ledger(experiment: ExperimentInput, variant: Variant) -> GroundTruthLedger | None:
    if variant.ground_truth_ledger is not None:
        return variant.ground_truth_ledger
    if experiment.product.ground_truth_ledger is not None:
        return experiment.product.ground_truth_ledger
    if experiment.isolate_ground_truth or variant.visible_stimulus is not None or experiment.product.visible_stimulus is not None:
        offer = variant.offer
        true_net = float(offer.final_price if offer is not None else experiment.product.final_price)
        benefits_text = offer.benefits if offer is not None else experiment.product.benefits
        services = [part.strip() for part in re.split(r"[；;，,\n]+", benefits_text) if part.strip()]
        return GroundTruthLedger(
            true_list_price=true_net,
            true_net_price=true_net,
            mandatory_conditions=[],
            included_services=services,
        )
    return None


def _normalize_zh_tokens(text: str) -> set[str]:
    cleaned = re.sub(r"[\s，。、；：！？（）()【】\[\]\"'“”‘’/\\+\-_~·]+", "", (text or "").lower())
    if not cleaned:
        return set()
    # Extract Chinese character bigrams plus contiguous ASCII/digit chunks.
    tokens: set[str] = set()
    for match in re.findall(r"[a-z0-9]+", cleaned):
        tokens.add(match)
    zh_only = re.sub(r"[a-z0-9]+", "", cleaned)
    if len(zh_only) == 1:
        tokens.add(zh_only)
    else:
        for idx in range(len(zh_only) - 1):
            tokens.add(zh_only[idx : idx + 2])
    return tokens


def _condition_recognized(condition: str, perceived_items: list[str], extra_texts: list[str] | None = None) -> bool:
    cond_norm = re.sub(r"\s+", "", condition or "").lower()
    if not cond_norm:
        return True
    candidates = [item for item in perceived_items if item] + [t for t in (extra_texts or []) if t]
    if not candidates:
        return False
    cond_tokens = _normalize_zh_tokens(condition)
    for text in candidates:
        text_norm = re.sub(r"\s+", "", text).lower()
        if cond_norm in text_norm or (len(text_norm) >= 3 and text_norm in cond_norm):
            return True
        if cond_tokens:
            cand_tokens = _normalize_zh_tokens(text)
            overlap = len(cond_tokens & cand_tokens)
            # Recognize when at least 2 meaningful bigrams match or >=40% of condition tokens match
            if overlap >= 2 or (overlap / len(cond_tokens) >= 0.4):
                return True
    return False


def audit_variant_comprehension(
    records: list[dict[str, Any]],
    personas: list[Persona],
    ledger: GroundTruthLedger,
) -> dict[str, Any]:
    """Deterministically compare perceived prices & conditions against GroundTruthLedger."""
    persona_map = {p.id: p for p in personas}
    ok_records = [r for r in records if r.get("status") == "ok" and r.get("persona_id") in persona_map]
    if not ok_records:
        return {
            "sample_count": 0,
            "true_net_price": ledger.true_net_price,
            "true_list_price": ledger.true_list_price,
            "price_unknown_rate": None,
            "price_optimism_bias": None,
            "mean_signed_price_error_rate": None,
            "optimistic_buyer_rate": None,
            "condition_miss_rate": None,
            "missed_conditions_breakdown": [],
            "high_refund_risk_warning": False,
            "risk_flags": [],
            "diagnostic_summary": "尚无有效消费者感知记录，无法进行理解偏差审计。",
        }

    total_weight = sum(persona_map[r["persona_id"]].weight for r in ok_records)
    unknown_weight = 0.0
    known_weight = 0.0
    optimism_weighted_sum = 0.0
    signed_error_weighted_sum = 0.0
    optimistic_buyer_weight = 0.0
    true_net = float(ledger.true_net_price)

    conditions = [c.strip() for c in ledger.mandatory_conditions if c and c.strip()]
    cond_missed_weights = {c: 0.0 for c in conditions}
    total_cond_miss_weighted = 0.0

    per_persona: list[dict[str, Any]] = []
    for record in ok_records:
        persona = persona_map[record["persona_id"]]
        w = float(persona.weight)
        resp = record.get("response") or {}
        perceived_price = resp.get("perceived_final_price")
        perceived_conditions = [str(c) for c in (resp.get("perceived_conditions") or [])]
        # Also allow conditions explicitly surfaced in purchase_barriers / misunderstood_benefits
        extra_texts = [str(x) for x in (resp.get("purchase_barriers") or [])]

        if perceived_price is None:
            unknown_weight += w
            price_opt_bias = None
            signed_err = None
        else:
            p_val = float(perceived_price)
            known_weight += w
            if true_net > 0:
                signed_err = (p_val - true_net) / true_net
                price_opt_bias = max(0.0, (true_net - p_val) / true_net)
            else:
                signed_err = 0.0
                price_opt_bias = 0.0
            optimism_weighted_sum += w * price_opt_bias
            signed_error_weighted_sum += w * signed_err
            if true_net > 0 and p_val < true_net * 0.98:
                optimistic_buyer_weight += w

        missed_for_persona: list[str] = []
        if conditions:
            for cond in conditions:
                if not _condition_recognized(cond, perceived_conditions, extra_texts=extra_texts):
                    cond_missed_weights[cond] += w
                    missed_for_persona.append(cond)
            persona_miss_rate = len(missed_for_persona) / len(conditions)
            total_cond_miss_weighted += w * persona_miss_rate
        else:
            persona_miss_rate = 0.0

        per_persona.append({
            "persona_id": persona.id,
            "segment": persona.segment,
            "perceived_final_price": perceived_price,
            "true_net_price": true_net,
            "price_optimism_bias": round(price_opt_bias, 4) if price_opt_bias is not None else None,
            "perceived_conditions": perceived_conditions,
            "missed_conditions": missed_for_persona,
        })

    price_unknown_rate = unknown_weight / total_weight
    price_optimism_bias = (optimism_weighted_sum / known_weight) if known_weight > 0 else 0.0
    mean_signed_error = (signed_error_weighted_sum / known_weight) if known_weight > 0 else 0.0
    optimistic_buyer_rate = (optimistic_buyer_weight / total_weight) if total_weight > 0 else 0.0
    condition_miss_rate = (total_cond_miss_weighted / total_weight) if conditions else 0.0

    missed_breakdown = sorted(
        [
            {"condition": cond, "miss_rate": round(miss_w / total_weight, 4)}
            for cond, miss_w in cond_missed_weights.items()
        ],
        key=lambda item: item["miss_rate"],
        reverse=True,
    )

    risk_flags: list[str] = []
    if price_unknown_rate >= 0.35:
        risk_flags.append("high_price_ambiguity")
    if price_optimism_bias >= 0.05 or optimistic_buyer_rate >= 0.30:
        risk_flags.append("high_price_optimism_bias")
    if conditions and condition_miss_rate >= 0.40:
        risk_flags.append("high_condition_miss_rate")

    high_refund_risk = bool(risk_flags)
    if high_refund_risk:
        parts = []
        if "high_price_ambiguity" in risk_flags:
            parts.append(f"到手价看不清/算不出占比 {price_unknown_rate * 100:.1f}%")
        if "high_price_optimism_bias" in risk_flags:
            parts.append(f"价格乐观偏差 {price_optimism_bias * 100:.1f}%（易引发结算跳失或退单）")
        if "high_condition_miss_rate" in risk_flags:
            top_missed = missed_breakdown[0]["condition"] if missed_breakdown else ""
            parts.append(f"强制限制条件漏读率 {condition_miss_rate * 100:.1f}%（最高漏读：{top_missed}）")
        summary_text = "高退单/跳失风险预警：" + "；".join(parts) + "。"
    else:
        summary_text = (
            f"页面价格与门槛传达清晰：价格未知率 {price_unknown_rate * 100:.1f}%、"
            f"价格乐观偏差 {price_optimism_bias * 100:.1f}%、限制条件漏读率 {condition_miss_rate * 100:.1f}%。"
        )

    return {
        "sample_count": len(ok_records),
        "true_net_price": true_net,
        "true_list_price": float(ledger.true_list_price),
        "price_unknown_rate": round(price_unknown_rate, 4),
        "price_optimism_bias": round(price_optimism_bias, 4),
        "mean_signed_price_error_rate": round(mean_signed_error, 4),
        "optimistic_buyer_rate": round(optimistic_buyer_rate, 4),
        "condition_miss_rate": round(condition_miss_rate, 4),
        "missed_conditions_breakdown": missed_breakdown,
        "high_refund_risk_warning": high_refund_risk,
        "risk_flags": risk_flags,
        "diagnostic_summary": summary_text,
        "per_persona": per_persona,
    }


def audit_experiment_comprehension(records: list[dict[str, Any]], experiment: ExperimentInput) -> dict[str, Any] | None:
    """Compute Stage 2 comprehension audits for all variants with a ground truth ledger."""
    by_variant: dict[str, dict[str, Any]] = {}
    for variant in experiment.variants:
        ledger = effective_ground_truth_ledger(experiment, variant)
        if ledger is None:
            continue
        v_records = [r for r in records if r.get("variant_id") == variant.id]
        by_variant[variant.id] = audit_variant_comprehension(v_records, experiment.personas, ledger)
    if not by_variant:
        return None
    return {
        "protocol_version": ISOLATED_PROMPT_VERSION,
        "isolated_ground_truth": bool(
            experiment.isolate_ground_truth
            or experiment.product.visible_stimulus is not None
            or any(v.visible_stimulus is not None for v in experiment.variants)
        ),
        "by_variant": by_variant,
        "any_high_refund_risk": any(item["high_refund_risk_warning"] for item in by_variant.values()),
    }


def _load_slot_image_urls(stimulus: VisibleStimulus, enable_vision: bool) -> list[str]:
    if not enable_vision or not stimulus.media_slots:
        return []
    urls: list[str] = []
    for slot in sorted(stimulus.media_slots, key=lambda s: s.slot_index):
        raw = storage.get_material_raw(slot.material_id)
        if raw is None:
            raise ValueError(f"引用的媒体槽位图片不存在：{slot.material_id}")
        content, mime = raw
        urls.append(f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}")
    return urls


async def run_stimulus_comprehension_audit(
    visible_stimulus: VisibleStimulus,
    ground_truth_ledger: GroundTruthLedger,
    personas: list[Persona],
    provider: Provider,
    *,
    client: ModelClient | None = None,
    seed: int = 42,
    cautious_prior: bool = True,
) -> dict[str, Any]:
    """Run an isolated comprehension audit on a single VisibleStimulus vs GroundTruthLedger."""
    image_urls = _load_slot_image_urls(visible_stimulus, provider.enable_vision)
    system_prompt = ISOLATED_SYSTEM_BASE
    if not cautious_prior:
        system_prompt = system_prompt.replace(CAUTIOUS_PRIOR_CLAUSE, "")
    if image_urls:
        system_prompt += " 请严格依据附带图片中实际肉眼可见的字号、价格与小字条款作答，看不清时 perceived_final_price 必须填 null。"

    visible_payload: dict[str, Any] = {
        "页面标题": visible_stimulus.display_title,
        "价格与促销横幅": visible_stimulus.display_price_banner,
        "页面核心卖点": list(visible_stimulus.display_bullets),
        "营销文案": visible_stimulus.marketing_copy,
    }
    if visible_stimulus.media_slots:
        visible_payload["可见媒体槽位说明"] = [
            {
                "槽位序号": s.slot_index,
                "类型": s.modality,
                "是否首屏": s.is_above_fold,
                "画面提示": s.caption_or_ocr_hint,
            }
            for s in sorted(visible_stimulus.media_slots, key=lambda x: x.slot_index)
            if s.caption_or_ocr_hint
        ]

    owned = client is None
    if owned:
        client = ModelClient(provider)
    records: list[dict[str, Any]] = []
    try:
        async def probe_one(persona: Persona) -> dict[str, Any]:
            user_prompt = json.dumps(
                {
                    "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                    "当前可见页面刺激": visible_payload,
                },
                ensure_ascii=False,
            )
            rec: dict[str, Any] = {
                "persona_id": persona.id,
                "variant_id": "audit_target",
                "status": "ok",
                "prompt": user_prompt,
            }
            started = time.perf_counter()
            try:
                if hasattr(client, "chat_with_meta"):
                    resp, raw, cache_hit = await client.chat_with_meta(
                        system_prompt, user_prompt, image_data_urls=image_urls or None
                    )
                else:
                    resp, raw = await client.chat(system_prompt, user_prompt)
                    cache_hit = False
                rec["response"] = resp.model_dump()
                rec["raw_model_response"] = raw
                rec["cache_hit"] = cache_hit
            except (httpx.HTTPError, ValueError, KeyError, IndexError, ValidationError) as exc:
                rec["status"] = "failed"
                rec["error"] = str(exc)
                if isinstance(exc, ModelResponseError):
                    rec["raw_model_response"] = exc.raw
            rec["chat_latency_seconds"] = time.perf_counter() - started
            return rec

        for start in range(0, len(personas), provider.max_concurrency):
            batch = personas[start : start + provider.max_concurrency]
            batch_records = await asyncio.gather(*(probe_one(p) for p in batch))
            records.extend(batch_records)
    finally:
        if owned and client is not None:
            await client.client.aclose()

    audit = audit_variant_comprehension(records, personas, ground_truth_ledger)
    return {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "prompt_version": ISOLATED_PROMPT_VERSION,
        "seed": seed,
        "isolated_ground_truth": True,
        "vision_images_attached": len(image_urls),
        "audit": audit,
        "records": records,
        "status": "exploratory",
        "note": "探索性权益理解偏差审计；高价格乐观偏差与强制条件漏读率预示较高的结算跳失或售后退单风险。",
    }
