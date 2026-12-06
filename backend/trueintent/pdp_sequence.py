"""Two-stage progressive PDP sequence simulation and adjacent-slot visual redundancy diagnosis."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Literal
from uuid import uuid4

import httpx
import numpy as np
from PIL import Image
from pydantic import BaseModel, Field, ValidationError

from . import storage
from .comprehension_audit import CAUTIOUS_PRIOR_CLAUSE
from .models import MediaSlot, Persona, Provider
from .provider import ModelClient

APPLIANCE_CATEGORIES = {"appliance", "kitchen_bath", "furniture", "家电", "厨电", "卫浴", "家具"}

STAGE1_FOLD_GATE_SYSTEM = (
    "你是正在手机上浏览电商商品详情页的中国消费者。当前你刚打开页面，只看到了首屏内容（主图、标题与价格促销腰带）。"
    f"{CAUTIOUS_PRIOR_CLAUSE}"
    "请在 3 秒直觉内决定下一步动作，只返回 JSON 对象，字段为："
    "fold_action（只能是：继续下滑细看、直接划走退出、立即加购/购买）、"
    "attention_focus（你首屏第一眼注意到的 1~2 个区域或元素，字符串）、"
    "natural_response（第一人称简短说明为什么留下来细看或直接划走）、"
    "direct_intent_score（1到5整数）、purchase_barriers（字符串数组）。"
)

STAGE2_EVIDENCE_SYSTEM = (
    "你刚才决定留在商品详情页继续下滑，现在依次看到了后续轮播与详情媒体槽位（如实机演示视频关键帧、规格参数卡、送装服务说明）。"
    f"{CAUTIOUS_PRIOR_CLAUSE}"
    "请结合所有已看槽位给出最终购买意向，并指出最影响你决策的槽位序号。"
    "只返回 JSON 对象，字段为：natural_response、selected_action（继续了解、点击、比价、等待、加购、结算、退出）、"
    "direct_intent_score（1到5整数）、decisive_slot_index（最关键的槽位整数编号，若无明显触动则填 null）、"
    "hard_veto_reason（none、over_budget、no_demand、subsidy_ineligible、fit_or_install_blocker 之一）、"
    "purchase_barriers（字符串数组）、recognized_benefits（字符串数组）。"
)


class PdpSequenceRequest(BaseModel):
    title: str = Field(min_length=1)
    price_banner: str = ""
    category: str = "appliance"
    media_slots: list[MediaSlot] = Field(min_length=2, max_length=10)
    personas: list[Persona] = Field(default_factory=list, max_length=100)
    provider: Provider | None = None
    progressive_reveal: bool = True
    redundancy_threshold: float = Field(default=0.88, gt=0.0, lt=1.0)
    slot_embeddings: dict[str, list[float]] | None = None
    seed: int = 42


def _perceptual_image_vector(image_bytes: bytes) -> np.ndarray:
    """Deterministic zero-API perceptual descriptor combining spatial luminance & RGB color histograms."""
    with Image.open(BytesIO(image_bytes)) as img:
        rgb = img.convert("RGB")
        # 1. 8x8 downsampled RGB spatial signature (192 dims) captures composition & layout similarity
        small = np.asarray(rgb.resize((8, 8), Image.Resampling.BILINEAR), dtype=float).reshape(-1) / 255.0
        # 2. 16-bin normalized RGB channel histograms (48 dims) captures palette & visual tone
        arr = np.asarray(rgb.resize((64, 64), Image.Resampling.BILINEAR), dtype=float)
        hists = []
        for ch in range(3):
            hist, _ = np.histogram(arr[:, :, ch], bins=16, range=(0, 256))
            hists.append(hist.astype(float) / max(1.0, float(hist.sum())))
        vec = np.concatenate([small, np.concatenate(hists) * 2.0])
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-12 else vec


def _text_hash_vector(text: str, dim: int = 64) -> np.ndarray:
    vec = np.zeros(dim, dtype=float)
    cleaned = (text or "").strip().lower()
    if not cleaned:
        vec[0] = 1.0
        return vec
    for idx in range(max(1, len(cleaned) - 1)):
        gram = cleaned[idx : idx + 2]
        digest = int(hashlib.sha256(gram.encode("utf-8")).hexdigest()[:8], 16)
        vec[digest % dim] += 1.0
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 1e-12 else vec


def _slot_vector(slot: MediaSlot, external_embeddings: dict[str, list[float]] | None) -> tuple[np.ndarray, str]:
    if external_embeddings and slot.material_id in external_embeddings:
        arr = np.asarray(external_embeddings[slot.material_id], dtype=float)
        norm = float(np.linalg.norm(arr))
        if norm <= 1e-12 or not np.isfinite(arr).all():
            raise ValueError(f"媒体槽位 {slot.slot_index} 的外部向量无效")
        return arr / norm, "external_multimodal_embedding"
    raw = storage.get_material_raw(slot.material_id)
    if raw is not None:
        return _perceptual_image_vector(raw[0]), "local_perceptual_visual_descriptor"
    return _text_hash_vector(f"{slot.modality}:{slot.caption_or_ocr_hint}"), "caption_fallback"


def audit_media_sequence(
    media_slots: list[MediaSlot],
    *,
    category: str = "appliance",
    redundancy_threshold: float = 0.88,
    slot_embeddings: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    """Audit adjacent/prior visual cosine redundancy and category-specific top-3 evidence coverage."""
    ordered = sorted(media_slots, key=lambda s: s.slot_index)
    vectors: list[np.ndarray] = []
    sources: list[str] = []
    for slot in ordered:
        vec, src = _slot_vector(slot, slot_embeddings)
        vectors.append(vec)
        sources.append(src)

    slot_reports: list[dict[str, Any]] = []
    redundant_slots: list[int] = []
    for idx, slot in enumerate(ordered):
        if idx == 0:
            max_sim = 0.0
            most_similar_slot = None
        else:
            sims = [float(np.dot(vectors[idx], vectors[k])) for k in range(idx) if vectors[k].shape == vectors[idx].shape]
            if sims:
                best_k = int(np.argmax(sims))
                max_sim = max(-1.0, min(1.0, sims[best_k]))
                most_similar_slot = ordered[best_k].slot_index
            else:
                max_sim = 0.0
                most_similar_slot = None
        is_redundant = idx > 0 and max_sim > redundancy_threshold
        if is_redundant:
            redundant_slots.append(slot.slot_index)
        slot_reports.append({
            "slot_index": slot.slot_index,
            "modality": slot.modality,
            "material_id": slot.material_id,
            "is_above_fold": slot.is_above_fold,
            "vector_source": sources[idx],
            "max_prior_cosine_similarity": round(max_sim, 4),
            "most_similar_prior_slot": most_similar_slot,
            "visual_redundancy_alert": is_redundant,
            "novelty_score": round(max(0.0, 1.0 - max_sim), 4),
        })

    recommendations: list[str] = []
    if redundant_slots:
        recommendations.append(
            f"视觉冗余降效预警：槽位 {redundant_slots} 与前序主图余弦相似度超过 {redundancy_threshold:.2f}，"
            "建议替换重复角度渲染图，避免买家在滑动前 3 屏产生视觉疲劳而跳出。"
        )

    is_appliance_like = category.strip().lower() in APPLIANCE_CATEGORIES or any(
        k in category.lower() for k in ("家电", "空调", "冰箱", "洗衣机", "厨", "卫浴", "家具", "appliance")
    )
    top3 = ordered[:3]
    top3_modalities = {s.modality for s in top3}
    missing_evidence: list[str] = []
    if is_appliance_like:
        if "video_keyframe" not in top3_modalities:
            missing_evidence.append("动态功能/运行实测视频关键帧（video_keyframe）")
        if "spec_card" not in top3_modalities:
            missing_evidence.append("结构化能效/尺寸参数规格卡（spec_card）")
        if len(missing_evidence) == 2:
            recommendations.append(
                "家电/家居前 3 槽证据体检：前 3 槽全部为静态展示图，缺失「动态功能/安装尺寸视频关键帧」与「结构化规格对比卡」，"
                "建议将实机演示视频与核心规格卡前置到第 2～3 槽位以提升留存转化。"
            )
        elif missing_evidence:
            recommendations.append(
                f"家电/家居前 3 槽证据建议：当前前 3 槽缺少 {missing_evidence[0]}，建议补充或前移至前 3 槽。"
            )

    mean_novelty = float(np.mean([r["novelty_score"] for r in slot_reports[1:]])) if len(slot_reports) > 1 else 1.0
    return {
        "slot_count": len(ordered),
        "category": category,
        "redundancy_threshold": redundancy_threshold,
        "visual_redundancy_alert": bool(redundant_slots),
        "redundant_slot_indices": redundant_slots,
        "mean_subsequent_novelty": round(mean_novelty, 4),
        "missing_category_evidence": missing_evidence,
        "recommendations": recommendations,
        "slots": slot_reports,
    }


def _load_urls_for_slots(slots: list[MediaSlot], enable_vision: bool) -> list[str]:
    if not enable_vision:
        return []
    urls: list[str] = []
    for slot in sorted(slots, key=lambda s: s.slot_index):
        raw = storage.get_material_raw(slot.material_id)
        if raw is None:
            raise ValueError(f"引用的媒体槽位图片不存在：{slot.material_id}")
        content, mime = raw
        urls.append(f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}")
    return urls


async def evaluate_pdp_sequence(
    request: PdpSequenceRequest,
    *,
    client: ModelClient | None = None,
) -> dict[str, Any]:
    """Run visual redundancy pre-check + optional two-stage progressive survival simulation."""
    media_audit = audit_media_sequence(
        request.media_slots,
        category=request.category,
        redundancy_threshold=request.redundancy_threshold,
        slot_embeddings=request.slot_embeddings,
    )
    ordered_slots = sorted(request.media_slots, key=lambda s: s.slot_index)

    if not request.personas or (request.provider is None and client is None):
        return {
            "id": str(uuid4()),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "mode": "offline_media_audit_only",
            "title": request.title,
            "media_audit": media_audit,
            "survival_funnel": None,
            "records": [],
            "status": "exploratory",
            "note": "已完成商详多槽位视觉冗余与品类证据体检（未传入模型配置或画像，未执行两阶段渐进模拟）。",
        }

    above_fold_slots = [s for s in ordered_slots if s.is_above_fold] or ordered_slots[:1]
    above_fold_ids = {s.slot_index for s in above_fold_slots}
    below_fold_slots = [s for s in ordered_slots if s.slot_index not in above_fold_ids]

    provider = request.provider
    enable_vision = bool(provider.enable_vision) if provider is not None else False
    stage1_urls = _load_urls_for_slots(above_fold_slots, enable_vision)
    stage2_urls = _load_urls_for_slots(below_fold_slots, enable_vision)

    owned = client is None
    if owned:
        assert provider is not None
        client = ModelClient(provider)

    records: list[dict[str, Any]] = []
    stage2_calls_saved = 0
    total_latency = 0.0
    try:
        async def simulate_persona(persona: Persona) -> dict[str, Any]:
            nonlocal stage2_calls_saved
            s1_payload = {
                "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                "首屏商品标题": request.title,
                "首屏价格与优惠腰带": request.price_banner,
                "首屏可见槽位": [
                    {"槽位序号": s.slot_index, "类型": s.modality, "画面信息": s.caption_or_ocr_hint}
                    for s in above_fold_slots
                ],
            }
            s1_prompt = json.dumps(s1_payload, ensure_ascii=False)
            t0 = time.perf_counter()
            if hasattr(client, "chat_json_raw"):
                s1_parsed, _, _ = await client.chat_json_raw(
                    STAGE1_FOLD_GATE_SYSTEM, s1_prompt, cache_namespace="pdp_stage1_v1"
                )
            else:
                sim_resp, _ = await client.chat(STAGE1_FOLD_GATE_SYSTEM, s1_prompt)
                s1_parsed = {
                    "fold_action": sim_resp.fold_action or ("直接划走退出" if sim_resp.selected_action == "退出" else "继续下滑细看"),
                    "attention_focus": "首屏主图与价格",
                    "natural_response": sim_resp.natural_response,
                    "direct_intent_score": sim_resp.direct_intent_score or 3,
                    "purchase_barriers": sim_resp.purchase_barriers,
                }
            s1_latency = time.perf_counter() - t0
            fold_action = str(s1_parsed.get("fold_action") or "继续下滑细看").strip()
            if fold_action not in ("继续下滑细看", "直接划走退出", "立即加购/购买"):
                fold_action = "继续下滑细看"
            s1_score = max(1, min(5, int(round(float(s1_parsed.get("direct_intent_score", 3))))))

            rec: dict[str, Any] = {
                "persona_id": persona.id,
                "segment": persona.segment,
                "weight": float(persona.weight),
                "stage1": {
                    "fold_action": fold_action,
                    "attention_focus": str(s1_parsed.get("attention_focus") or ""),
                    "natural_response": str(s1_parsed.get("natural_response") or ""),
                    "direct_intent_score": s1_score,
                    "purchase_barriers": [str(x) for x in (s1_parsed.get("purchase_barriers") or [])],
                    "vision_images_attached": len(stage1_urls),
                    "latency_seconds": s1_latency,
                },
                "stage2": None,
                "final_score": float(s1_score),
                "decisive_slot_index": above_fold_slots[0].slot_index if fold_action == "立即加购/购买" else None,
                "bounced_above_fold": fold_action == "直接划走退出",
            }

            if request.progressive_reveal and fold_action != "继续下滑细看":
                if below_fold_slots:
                    stage2_calls_saved += 1
                return rec

            if not below_fold_slots:
                return rec

            s2_payload = {
                "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                "首屏摘要": {
                    "标题": request.title,
                    "价格腰带": request.price_banner,
                    "你的首屏印象": rec["stage1"]["natural_response"],
                },
                "后续深度浏览槽位序列": [
                    {"槽位序号": s.slot_index, "类型": s.modality, "画面信息": s.caption_or_ocr_hint}
                    for s in below_fold_slots
                ],
            }
            s2_prompt = json.dumps(s2_payload, ensure_ascii=False)
            t1 = time.perf_counter()
            if hasattr(client, "chat_json_raw"):
                s2_parsed, _, _ = await client.chat_json_raw(
                    STAGE2_EVIDENCE_SYSTEM, s2_prompt, cache_namespace="pdp_stage2_v1"
                )
            else:
                sim_resp, _ = await client.chat(STAGE2_EVIDENCE_SYSTEM, s2_prompt)
                s2_parsed = {
                    "natural_response": sim_resp.natural_response,
                    "selected_action": sim_resp.selected_action,
                    "direct_intent_score": sim_resp.direct_intent_score or 3,
                    "decisive_slot_index": sim_resp.decisive_slot_index,
                    "hard_veto_reason": sim_resp.hard_veto_reason,
                    "purchase_barriers": sim_resp.purchase_barriers,
                    "recognized_benefits": sim_resp.recognized_benefits,
                }
            s2_latency = time.perf_counter() - t1
            s2_score = max(1, min(5, int(round(float(s2_parsed.get("direct_intent_score", s1_score))))))
            decisive_raw = s2_parsed.get("decisive_slot_index")
            decisive_idx = int(decisive_raw) if isinstance(decisive_raw, (int, float)) and 1 <= int(decisive_raw) <= 10 else None
            rec["stage2"] = {
                "natural_response": str(s2_parsed.get("natural_response") or ""),
                "selected_action": str(s2_parsed.get("selected_action") or "比价"),
                "direct_intent_score": s2_score,
                "decisive_slot_index": decisive_idx,
                "hard_veto_reason": str(s2_parsed.get("hard_veto_reason") or "none"),
                "purchase_barriers": [str(x) for x in (s2_parsed.get("purchase_barriers") or [])],
                "recognized_benefits": [str(x) for x in (s2_parsed.get("recognized_benefits") or [])],
                "vision_images_attached": len(stage2_urls),
                "latency_seconds": s2_latency,
            }
            rec["final_score"] = float(s2_score)
            rec["decisive_slot_index"] = decisive_idx
            return rec

        concurrency = provider.max_concurrency if provider is not None else 2
        for start in range(0, len(request.personas), concurrency):
            batch = request.personas[start : start + concurrency]
            batch_res = await asyncio.gather(*(simulate_persona(p) for p in batch))
            records.extend(batch_res)
            total_latency += sum(
                r["stage1"]["latency_seconds"] + (r["stage2"]["latency_seconds"] if r["stage2"] else 0.0)
                for r in batch_res
            )
    finally:
        if owned and client is not None:
            await client.client.aclose()

    total_w = sum(r["weight"] for r in records) or 1.0
    bounce_w = sum(r["weight"] for r in records if r["stage1"]["fold_action"] == "直接划走退出")
    instant_w = sum(r["weight"] for r in records if r["stage1"]["fold_action"] == "立即加购/购买")
    scroll_w = sum(r["weight"] for r in records if r["stage1"]["fold_action"] == "继续下滑细看")
    survival_rate = 1.0 - (bounce_w / total_w)
    mean_final_score = sum(r["weight"] * r["final_score"] for r in records) / total_w

    decisive_counter: Counter[int] = Counter()
    for r in records:
        if r["decisive_slot_index"] is not None:
            decisive_counter[int(r["decisive_slot_index"])] += 1

    # SMEO-inspired survival-weighted marginal utility per slot
    slot_utilities = []
    for idx, slot_info in enumerate(media_audit["slots"]):
        s_idx = slot_info["slot_index"]
        # Survival probability decays after fold according to empirical stage-1 survival and slight attention decay
        surv_prob = 1.0 if slot_info["is_above_fold"] else survival_rate * (0.92 ** max(0, idx - len(above_fold_slots)))
        decisive_share = decisive_counter.get(s_idx, 0) / max(1, len(records))
        redundancy_penalty = 0.61 * slot_info["max_prior_cosine_similarity"] if idx > 0 else 0.0
        marginal_utility = max(0.0, surv_prob * (0.5 + decisive_share) * max(0.1, 1.0 - redundancy_penalty))
        slot_utilities.append({
            "slot_index": s_idx,
            "modality": slot_info["modality"],
            "estimated_survival_probability": round(surv_prob, 4),
            "decisive_trigger_count": decisive_counter.get(s_idx, 0),
            "survival_weighted_marginal_utility": round(marginal_utility, 4),
        })

    return {
        "id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "two_stage_progressive_reveal" if request.progressive_reveal else "full_sequence",
        "title": request.title,
        "media_audit": media_audit,
        "survival_funnel": {
            "total_personas": len(records),
            "above_fold_bounce_rate": round(bounce_w / total_w, 4),
            "above_fold_survival_rate": round(survival_rate, 4),
            "above_fold_instant_buy_rate": round(instant_w / total_w, 4),
            "deep_scroll_continuation_rate": round(scroll_w / total_w, 4),
            "mean_final_intent_score": round(mean_final_score, 4),
            "stage2_calls_saved_by_bounce": stage2_calls_saved,
            "decisive_slot_distribution": dict(decisive_counter),
            "slot_marginal_utilities": slot_utilities,
            "total_latency_seconds": round(total_latency, 4),
        },
        "records": records,
        "status": "exploratory",
        "note": "探索性商详多槽位渐进留存与视觉冗余诊断；结合首屏跳出率与槽位边际效用指导主图与视频重排。",
    }
