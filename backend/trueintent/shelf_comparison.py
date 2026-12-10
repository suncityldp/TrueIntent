"""Multi-item competitive shelf comparison engine (ShoppingBench-inspired, v0.7.0)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import random
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, ValidationError, model_validator

from . import storage
from .models import Persona, Provider
from .provider import ModelClient, ModelResponseError
from .uncertainty import kish_effective_sample_size

VALID_HARD_VETOS = (
    "none",
    "over_budget",
    "weak_value",
    "trust_or_service_gap",
    "spec_mismatch",
)

SHELF_SYSTEM_BASE = (
    "你是正在电商平台浏览货架的中国真实消费者。请严格站在你的个人需求、预算和核心顾虑角度，"
    "对当前同屏展示的多个商品做横向对比并做出真实选择。"
    "注意：货架编号（货架1、货架2……）是随机打乱展示的，没有任何暗示；"
    "如果全部商品都超出预算、信息不透明或不符合需求，允许选择 \"none\"（暂不购买/继续观望）。"
    "严禁脑补未写出的优惠或参数。"
    "只返回 JSON 对象，字段必须包含："
    "chosen_slot（只能是当前给出的货架编号之一，或 \"none\"）、"
    "runner_up_slot（次选货架编号，或 \"none\"）、"
    "scores_by_slot（对象，键为每个货架编号，值为 0 到 100 的整数吸引力评分）、"
    "win_reason（简述为何优先选它或为何全部放弃）、"
    "rejection_reasons（对象，键为落选的货架编号，值为各自落选的一句话主要原因）、"
    "hard_veto_by_slot（对象，键为每个货架编号，值只能是 none、over_budget、weak_value、trust_or_service_gap、spec_mismatch 之一）。"
)

CAUTIOUS_SHELF_CLAUSE = (
    "【审慎消费先验】只有当某一商品的到手价、核心规格和售后承诺明确满足你的预算和顾虑时才下单；"
    "如有明显超预算、隐性收费疑虑或性价比不足，应直接否定或选 \"none\"。"
)


class ShelfItem(BaseModel):
    id: str = Field(min_length=1)
    is_self: bool = False
    brand: str = ""
    title: str = Field(min_length=1)
    price: float = Field(ge=0, allow_inf_nan=False)
    highlights: list[str] = Field(default_factory=list)
    promo_text: str = ""
    service_text: str = ""
    image_material_id: str | None = None


class ShelfComparisonRequest(BaseModel):
    category_context: str = "电商搜索货架"
    items: list[ShelfItem] = Field(min_length=2, max_length=6)
    personas: list[Persona] = Field(min_length=1, max_length=100)
    provider: Provider
    seed: int = 42
    cautious_prior: bool = True
    randomize_shelf_order: bool = True

    @model_validator(mode="after")
    def validate_unique_ids(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("货架商品 ID 必须唯一")
        if len({p.id for p in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        return self


def _exact_two_sided_binomial_p_prob(k: int, n: int, p0: float) -> float:
    """Exact two-sided binomial p-value for H0: p = p0 (e.g. 1/K shelf slot)."""
    if n <= 0 or not (0.0 < p0 < 1.0):
        return 1.0
    log_p0 = math.log(p0)
    log_q0 = math.log(1.0 - p0)

    def _pmf(j: int) -> float:
        return math.exp(math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * log_p0 + (n - j) * log_q0)

    p_obs = _pmf(k)
    total = sum(_pmf(j) for j in range(n + 1) if _pmf(j) <= p_obs + 1e-12)
    return min(1.0, max(0.0, total))


def _load_item_image_data_url(material_id: str | None) -> str | None:
    if not material_id:
        return None
    raw = storage.get_material_raw(material_id)
    if raw is None:
        raise ValueError(f"引用的货架图片素材不存在：{material_id}")
    content, mime = raw
    return f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"


def _ordered_items_for_persona(
    items: list[ShelfItem],
    idx: int,
    *,
    randomize: bool,
    seed: int,
) -> list[ShelfItem]:
    if not randomize:
        return list(items)
    k = len(items)
    shift = idx % k
    rotated = items[shift:] + items[:shift]
    if k > 2:
        # Deterministic per-cycle permutation after balanced cyclic slot rotation
        cycle = idx // k
        rng = random.Random(int(hashlib.sha256(f"{seed}:cycle:{cycle}:{shift}".encode()).hexdigest()[:8], 16))
        head, tail = rotated[0], rotated[1:]
        rng.shuffle(tail)
        return [head] + tail
    return rotated


def _shelf_prompt_payload(item: ShelfItem, slot_label: str) -> dict[str, Any]:
    # Strictly exclude `is_self` and internal `id` from consumer prompt
    payload: dict[str, Any] = {
        "货架编号": slot_label,
        "品牌": item.brand or "未标明",
        "商品标题": item.title,
        "展示价格": item.price,
        "核心卖点": list(item.highlights),
    }
    if item.promo_text.strip():
        payload["优惠说明"] = item.promo_text.strip()
    if item.service_text.strip():
        payload["履约与售后"] = item.service_text.strip()
    return payload


async def run_shelf_comparison(
    request: ShelfComparisonRequest,
    *,
    client: Any | None = None,
) -> dict[str, Any]:
    """Run anti-position-bias multi-item shelf comparison across a persona panel."""
    run_id = str(uuid4())
    k_items = len(request.items)
    slot_labels = [f"货架{i + 1}" for i in range(k_items)]

    system_prompt = SHELF_SYSTEM_BASE
    if request.cautious_prior:
        system_prompt += CAUTIOUS_SHELF_CLAUSE
    if request.provider.enable_vision:
        system_prompt += " 如附带商品主图，它们依次对应货架1至货架N，请结合视觉可信度与图上价格文字共同决策。"

    image_urls_by_id: dict[str, str] = {}
    if request.provider.enable_vision:
        for item in request.items:
            url = _load_item_image_data_url(item.image_material_id)
            if url:
                image_urls_by_id[item.id] = url

    owned = client is None
    if owned:
        client = ModelClient(request.provider)

    records: list[dict[str, Any]] = []

    async def evaluate_persona(idx: int, persona: Persona) -> dict[str, Any]:
        ordered = _ordered_items_for_persona(
            request.items, idx, randomize=request.randomize_shelf_order, seed=request.seed
        )
        slot_to_item = {slot_labels[i]: ordered[i] for i in range(k_items)}
        user_payload = {
            "浏览场景": request.category_context,
            "消费者": persona.model_dump(exclude={"weight", "provenance"}),
            "同屏货架商品": [_shelf_prompt_payload(ordered[i], slot_labels[i]) for i in range(k_items)],
        }
        user_prompt = json.dumps(user_payload, ensure_ascii=False)
        imgs = [image_urls_by_id[ordered[i].id] for i in range(k_items) if ordered[i].id in image_urls_by_id]
        rec: dict[str, Any] = {
            "persona_id": persona.id,
            "segment": persona.segment,
            "weight": float(persona.weight),
            "slot_order": [it.id for it in ordered],
            "prompt": user_prompt,
            "status": "ok",
        }
        started = time.perf_counter()
        try:
            if hasattr(client, "chat_json_raw"):
                if imgs:
                    parsed, raw, cache_hit = await client.chat_json_raw(
                        system_prompt, user_prompt, cache_namespace="shelf_v1", image_data_urls=imgs
                    )
                else:
                    parsed, raw, cache_hit = await client.chat_json_raw(
                        system_prompt, user_prompt, cache_namespace="shelf_v1"
                    )
            else:
                # Fallback for simple test mocks
                sim_resp, raw = await client.chat(system_prompt, user_prompt)
                parsed = {
                    "chosen_slot": "none" if sim_resp.selected_action == "退出" else slot_labels[0],
                    "runner_up_slot": "none",
                    "scores_by_slot": {sl: 50 for sl in slot_labels},
                    "win_reason": sim_resp.natural_response,
                    "rejection_reasons": {},
                    "hard_veto_by_slot": {sl: "none" for sl in slot_labels},
                }
                cache_hit = False
            if not isinstance(parsed, dict):
                raise ValueError("货架比价模型未返回 JSON 对象")

            raw_chosen = str(parsed.get("chosen_slot") or "none").strip()
            chosen_slot = raw_chosen if raw_chosen in slot_to_item else "none"
            chosen_item_id = slot_to_item[chosen_slot].id if chosen_slot != "none" else "none"

            raw_runner = str(parsed.get("runner_up_slot") or "none").strip()
            runner_slot = raw_runner if raw_runner in slot_to_item and raw_runner != chosen_slot else "none"
            runner_item_id = slot_to_item[runner_slot].id if runner_slot != "none" else "none"

            scores_raw = parsed.get("scores_by_slot") or {}
            scores_by_item: dict[str, int] = {}
            for sl, item in slot_to_item.items():
                val = scores_raw.get(sl) if isinstance(scores_raw, dict) else None
                try:
                    num = int(round(float(val))) if val is not None else 50
                except (TypeError, ValueError):
                    num = 50
                scores_by_item[item.id] = max(0, min(100, num))

            rej_raw = parsed.get("rejection_reasons") or {}
            rejection_by_item: dict[str, str] = {}
            if isinstance(rej_raw, dict):
                for sl, item in slot_to_item.items():
                    if item.id != chosen_item_id and str(rej_raw.get(sl) or "").strip():
                        rejection_by_item[item.id] = str(rej_raw[sl]).strip()

            veto_raw = parsed.get("hard_veto_by_slot") or {}
            veto_by_item: dict[str, str] = {}
            for sl, item in slot_to_item.items():
                v = str(veto_raw.get(sl) or "none").strip() if isinstance(veto_raw, dict) else "none"
                veto_by_item[item.id] = v if v in VALID_HARD_VETOS else "none"

            rec.update({
                "chosen_slot": chosen_slot,
                "chosen_item_id": chosen_item_id,
                "runner_up_item_id": runner_item_id,
                "scores_by_item": scores_by_item,
                "win_reason": str(parsed.get("win_reason") or "").strip(),
                "rejection_by_item": rejection_by_item,
                "hard_veto_by_item": veto_by_item,
                "raw_model_response": raw,
                "cache_hit": cache_hit,
                "vision_images_attached": len(imgs),
            })
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, ValidationError, ModelResponseError) as exc:
            rec["status"] = "failed"
            rec["error"] = str(exc)
        rec["chat_latency_seconds"] = time.perf_counter() - started
        return rec

    try:
        indexed_personas = list(enumerate(request.personas))
        for start in range(0, len(indexed_personas), request.provider.max_concurrency):
            batch = indexed_personas[start : start + request.provider.max_concurrency]
            batch_res = await asyncio.gather(*(evaluate_persona(i, p) for i, p in batch))
            records.extend(batch_res)
    finally:
        if owned and client is not None:
            await client.client.aclose()

    ok_records = [r for r in records if r["status"] == "ok"]
    total_w = sum(r["weight"] for r in ok_records) or 1.0
    ess = round(kish_effective_sample_size([r["weight"] for r in ok_records]), 2) if ok_records else 0.0

    # Aggregate per item
    item_map = {it.id: it for it in request.items}
    item_summaries = []
    for item in request.items:
        win_w = sum(r["weight"] for r in ok_records if r["chosen_item_id"] == item.id)
        ru_w = sum(r["weight"] for r in ok_records if r["runner_up_item_id"] == item.id)
        mean_score = (
            sum(r["weight"] * r["scores_by_item"][item.id] for r in ok_records) / total_w
            if ok_records
            else None
        )
        rej_counter = Counter(
            r["rejection_by_item"][item.id]
            for r in ok_records
            if item.id in r["rejection_by_item"]
        )
        veto_counter = Counter(
            r["hard_veto_by_item"][item.id]
            for r in ok_records
            if r["hard_veto_by_item"].get(item.id, "none") != "none"
        )
        item_summaries.append({
            "id": item.id,
            "is_self": item.is_self,
            "brand": item.brand,
            "title": item.title,
            "price": item.price,
            "choice_share": round(win_w / total_w, 4) if ok_records else 0.0,
            "runner_up_share": round(ru_w / total_w, 4) if ok_records else 0.0,
            "mean_score_0_100": round(mean_score, 2) if mean_score is not None else None,
            "win_count": sum(1 for r in ok_records if r["chosen_item_id"] == item.id),
            "top_rejection_reasons": [list(pair) for pair in rej_counter.most_common(4)],
            "hard_veto_counts": dict(veto_counter),
        })

    item_summaries.sort(key=lambda x: (-x["choice_share"], -(x["mean_score_0_100"] or 0.0)))
    no_buy_w = sum(r["weight"] for r in ok_records if r["chosen_item_id"] == "none")
    no_buy_share = round(no_buy_w / total_w, 4) if ok_records else 0.0

    # Segment breakdown
    by_segment: dict[str, list[dict]] = defaultdict(list)
    for r in ok_records:
        by_segment[r["segment"]].append(r)
    segment_breakdown = {}
    for seg, seg_recs in by_segment.items():
        seg_w = sum(r["weight"] for r in seg_recs) or 1.0
        counts = Counter(r["chosen_item_id"] for r in seg_recs)
        shares = {
            it.id: round(sum(r["weight"] for r in seg_recs if r["chosen_item_id"] == it.id) / seg_w, 4)
            for it in request.items
        }
        segment_breakdown[seg] = {
            "persona_count": len(seg_recs),
            "chosen_counts": dict(counts),
            "share_by_item": shares,
            "no_buy_share": round(sum(r["weight"] for r in seg_recs if r["chosen_item_id"] == "none") / seg_w, 4),
        }

    # Self win-loss analysis
    self_items = [it for it in request.items if it.is_self]
    self_diagnostics = None
    if self_items:
        self_it = self_items[0]
        self_w = sum(r["weight"] for r in ok_records if r["chosen_item_id"] == self_it.id)
        lost_to = []
        for comp in request.items:
            if comp.id == self_it.id:
                continue
            steal_recs = [r for r in ok_records if r["chosen_item_id"] == comp.id]
            if not steal_recs:
                continue
            stolen_w = sum(r["weight"] for r in steal_recs)
            reasons_against_self = Counter(
                r["rejection_by_item"][self_it.id]
                for r in steal_recs
                if self_it.id in r["rejection_by_item"]
            )
            win_reasons = Counter(r["win_reason"] for r in steal_recs if r["win_reason"])
            lost_to.append({
                "competitor_id": comp.id,
                "competitor_title": comp.title,
                "stolen_share": round(stolen_w / total_w, 4),
                "reasons_against_self": [list(p) for p in reasons_against_self.most_common(3)],
                "competitor_win_reasons": [list(p) for p in win_reasons.most_common(3)],
                "segments": sorted({r["segment"] for r in steal_recs}),
            })
        lost_to.sort(key=lambda x: -x["stolen_share"])
        self_diagnostics = {
            "self_item_id": self_it.id,
            "self_title": self_it.title,
            "self_choice_share": round(self_w / total_w, 4) if ok_records else 0.0,
            "no_buy_share": no_buy_share,
            "lost_to_competitors": lost_to,
        }

    # Shelf position-bias audit
    decided_recs = [r for r in ok_records if r["chosen_slot"] != "none"]
    slot_counts = Counter(r["chosen_slot"] for r in decided_recs)
    slot_1_count = slot_counts.get("货架1", 0)
    decided_n = len(decided_recs)
    pos_p = _exact_two_sided_binomial_p_prob(slot_1_count, decided_n, 1.0 / k_items) if decided_n > 0 else 1.0
    position_bias_audit = {
        "slot_count": k_items,
        "decided_choices": decided_n,
        "no_buy_choices": len(ok_records) - decided_n,
        "slot_1_choices": slot_1_count,
        "slot_1_share_among_decided": round(slot_1_count / decided_n, 4) if decided_n else None,
        "expected_uniform_share": round(1.0 / k_items, 4),
        "binomial_two_sided_p": round(pos_p, 6),
        "position_bias_alert": bool(decided_n >= 12 and pos_p < 0.05),
        "counts_by_slot": {sl: slot_counts.get(sl, 0) for sl in slot_labels},
    }

    return {
        "id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "category_context": request.category_context,
        "status": "exploratory",
        "executed_personas": len(ok_records),
        "total_personas": len(request.personas),
        "effective_sample_size": ess,
        "no_buy_share": no_buy_share,
        "items": item_summaries,
        "self_diagnostics": self_diagnostics,
        "segment_breakdown": segment_breakdown,
        "position_bias_audit": position_bias_audit,
        "records": records,
        "note": "探索性同屏货架初筛（模拟选择份额与流失归因，不可直接等同于真实市场份额或销量）。",
    }
