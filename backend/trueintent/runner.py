import asyncio
import base64
import hashlib
import json
import random
import time
from copy import deepcopy
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from pydantic import ValidationError

from . import storage
from .comprehension_audit import (
    CAUTIOUS_PRIOR_CLAUSE,
    ISOLATED_PROMPT_VERSION,
    ISOLATED_SYSTEM_BASE,
    audit_experiment_comprehension,
    build_isolated_stimulus_payload,
)
from .models import ExperimentInput, Provider
from .provider import ModelClient, ModelResponseError
from .ssr import (
    ALGORITHM_VERSION_BY_ANCHOR,
    APPLIANCE_3D_DIAGNOSIS,
    APPLIANCE_3D_ORTHOGONAL_ANCHORS,
    anchor_sets_for,
    diagnose_ssr_run,
    hybrid_gated_score,
    measurement_target_for,
    role_prompt_prefix_for,
    score,
    score_appliance_3d,
)
from .uncertainty import estimate_panel_uncertainty, sequential_win_confidence_sequence


SYSTEM = "你是独立的中国电商消费者。只根据提供的个人需求、预算、商品事实及当前看到的方案作出反应。不要假设未给出的补贴资格或额外优惠。只返回 JSON 对象，字段为 natural_response、selected_action、recognized_benefits、misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。除 selected_action 和 natural_response 外，其余字段均为字符串数组。selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。natural_response 用第一人称自然表达是否愿意购买及原因，不要直接输出 1～5 分。"
PROMPT_VERSION = "zh-consumer-stimulus-v2"
PROMPT_VERSION_ISOLATED = ISOLATED_PROMPT_VERSION
PROMPT_VERSION_PAIRWISE = "zh-pairwise-counterbalanced-v2"
CACHE_KEY_VERSION = "consumer-model-request-v1"

PAIRWISE_SYSTEM = (
    "你是独立的中国电商消费者。你将同时看到同一商品的两套匿名营销方案，代号仅为「方案甲」和「方案乙」。"
    "请严格依据你自己的需求、预算与核心顾虑，仅凭页面展示内容做出真实判断；不要受展示先后顺序影响。"
    f"{CAUTIOUS_PRIOR_CLAUSE}"
    "如果两套方案都未能打动你或均不符合你的预算与顾虑，必须如实选择 neither（两版均不考虑购买），切勿强行站队。"
    "只返回 JSON 对象，字段为：preferred_label（只能是 方案甲、方案乙、neither 之一）、"
    "score_jia（1到5整数，对方案甲的购买意向）、score_yi（1到5整数，对方案乙的购买意向）、"
    "natural_response（第一人称简述比较理由与真实决定）、"
    "selected_action_jia、selected_action_yi（只能是：继续了解、点击、比价、等待、加购、结算、退出）、"
    "purchase_barriers_jia（字符串数组）、purchase_barriers_yi（字符串数组）、"
    "perceived_final_price_jia（数字或 null）、perceived_final_price_yi（数字或 null）、"
    "perceived_conditions_jia（字符串数组）、perceived_conditions_yi（字符串数组）、"
    "hard_veto_reason_jia、hard_veto_reason_yi（none、over_budget、no_demand、subsidy_ineligible、fit_or_install_blocker 之一）。"
)

_ACTION_TO_DIRECT_SCORE = {
    "退出": 1,
    "等待": 2,
    "比价": 2,
    "继续了解": 3,
    "点击": 3,
    "加购": 4,
    "结算": 5,
}


def effective_scoring_mode(provider: Provider) -> str:
    if provider.scoring_mode == "direct_likert" or not provider.embedding_model.strip():
        return "direct_likert"
    if provider.scoring_mode == "hybrid_gated":
        return "hybrid_gated"
    return "ssr"


def is_isolated_experiment(experiment: ExperimentInput) -> bool:
    if experiment.isolate_ground_truth is False:
        # Explicit legacy request; an explicit VisibleStimulus still forces isolation.
        return bool(
            experiment.product.visible_stimulus is not None
            or any(v.visible_stimulus is not None for v in experiment.variants)
        )
    return bool(
        experiment.isolate_ground_truth
        or experiment.product.visible_stimulus is not None
        or any(v.visible_stimulus is not None for v in experiment.variants)
        or experiment.product.ground_truth_ledger is not None
        or any(v.ground_truth_ledger is not None for v in experiment.variants)
    )


def effective_prompt_version(experiment: ExperimentInput) -> str:
    if experiment.evaluation_protocol == "counterbalanced_pairwise":
        return PROMPT_VERSION_PAIRWISE
    if is_isolated_experiment(experiment):
        return PROMPT_VERSION_ISOLATED
    return PROMPT_VERSION


def direct_likert_ssr(response_dict: dict, anchor_version: str) -> dict:
    raw_100 = response_dict.get("intent_score_0_100")
    if isinstance(raw_100, (int, float)) and not isinstance(raw_100, bool) and 0.0 <= float(raw_100) <= 100.0:
        val_100 = float(raw_100)
        cont = 1.0 + 4.0 * (val_100 / 100.0)
        dist = [0.0] * 5
        if cont >= 5.0:
            dist[4] = 1.0
        else:
            low = max(0, min(3, int(cont) - 1))
            frac = cont - (low + 1)
            dist[low] = round(1.0 - frac, 6)
            dist[low + 1] = round(frac, 6)
        return {
            "intent_distribution": dist,
            "expected_intent_score": round(cont, 6),
            "top_box_probability": float(dist[4]),
            "top_two_box_probability": float(sum(dist[3:])),
            "anchor_set_version": anchor_version,
            "ssr_algorithm_version": "direct-likert-v1:direct_0_100_field",
            "scoring_mode": "direct_likert",
            "intent_score_0_100": val_100,
        }
    raw_score = response_dict.get("direct_intent_score")
    if isinstance(raw_score, (int, float)) and 1 <= int(round(raw_score)) <= 5:
        level = int(round(raw_score))
        source = "direct_likert_field"
    else:
        level = _ACTION_TO_DIRECT_SCORE.get(str(response_dict.get("selected_action", "")), 3)
        source = "action_fallback"
    dist = [1.0 if idx + 1 == level else 0.0 for idx in range(5)]
    return {
        "intent_distribution": dist,
        "expected_intent_score": float(level),
        "top_box_probability": float(dist[4]),
        "top_two_box_probability": float(sum(dist[3:])),
        "anchor_set_version": anchor_version,
        "ssr_algorithm_version": f"direct-likert-v1:{source}",
        "scoring_mode": "direct_likert",
    }


def sanitize_public_input(experiment: ExperimentInput) -> dict:
    public = experiment.model_dump(exclude={"provider": {"api_key", "embedding_api_key"}}, by_alias=True)
    if isinstance(public.get("provider", {}).get("committee_endpoints"), list):
        for ep in public["provider"]["committee_endpoints"]:
            if isinstance(ep, dict):
                ep.pop("api_key", None)
    return public


def provider_public_fingerprint(provider: Provider) -> dict:
    data = provider.model_dump(exclude={"api_key", "embedding_api_key"})
    if isinstance(data.get("committee_endpoints"), list):
        for ep in data["committee_endpoints"]:
            if isinstance(ep, dict):
                ep.pop("api_key", None)
    return data


def system_prompt_for(
    anchor_version: str,
    *,
    direct_likert: bool = False,
    enable_vision: bool = False,
    hybrid_gated: bool = False,
    isolated: bool = False,
    cautious_prior: bool = False,
) -> str:
    if isolated:
        prompt = ISOLATED_SYSTEM_BASE
        if not cautious_prior:
            prompt = prompt.replace(CAUTIOUS_PRIOR_CLAUSE, "")
        if enable_vision:
            prompt += " 如果附带了商品图片或营销海报，请严格依据图片中实际肉眼可见的字号、价格与小字条款作答，看不清时 perceived_final_price 必须填 null。"
        return prompt
    prefix = role_prompt_prefix_for(anchor_version)
    if not prefix and not direct_likert and not enable_vision and not hybrid_gated and not cautious_prior:
        return SYSTEM
    base = (
        f"{prefix} 不要假设未给出的额外优惠或隐性条件。"
        if prefix
        else "你是独立的中国电商消费者。只根据提供的个人需求、预算、商品事实及当前看到的方案作出反应。不要假设未给出的补贴资格或额外优惠。"
    )
    cautious_clause = CAUTIOUS_PRIOR_CLAUSE if cautious_prior else ""
    vision_clause = (
        "如果附带了商品图片或营销海报，请同时结合图片里的排版、视觉信任感、价格突出度与图文一致性作出真实判断。"
        if enable_vision
        else ""
    )
    if hybrid_gated:
        return (
            f"{base}{cautious_clause}{vision_clause}"
            "只返回 JSON 对象，字段为 natural_response、selected_action、direct_intent_score、intent_score_0_100、hard_veto_reason、"
            "recognized_benefits、misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。"
            "direct_intent_score 必须是 1 到 5 的整数（1=明确拒绝，2=大概率不会，3=犹豫中立，4=大概率会，5=非常确定立刻行动），"
            "intent_score_0_100 为 0 到 100 的整数（用于打破 1～5 离散刻度平局）。"
            "hard_veto_reason 只能是 none、over_budget、no_demand、subsidy_ineligible、fit_or_install_blocker 之一。"
            "selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。"
            "natural_response 用第一人称自然表达真实意愿及原因。"
        )
    if direct_likert:
        return (
            f"{base}{cautious_clause}{vision_clause}"
            "只返回 JSON 对象，字段为 natural_response、selected_action、direct_intent_score、intent_score_0_100、recognized_benefits、"
            "misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。"
            "direct_intent_score 必须是 1 到 5 的整数（1=明确拒绝，2=大概率不会，3=犹豫中立，4=大概率会，5=非常确定立刻行动），"
            "intent_score_0_100 为 0 到 100 的整数（用于打破 1～5 离散刻度平局）。"
            "selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。"
        )
    return (
        f"{base}{cautious_clause}{vision_clause}"
        "只返回 JSON 对象，字段为 natural_response、selected_action、recognized_benefits、misunderstood_benefits、"
        "purchase_motives、purchase_barriers、additional_information_needed。除 selected_action 和 natural_response 外，"
        "其余字段均为字符串数组。selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。"
        "natural_response 用第一人称自然表达真实意愿及原因，不要直接输出 1～5 分。"
    )


def input_snapshot_sha256(public_input: dict) -> str:
    encoded = json.dumps(public_input, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def response_cache_key(
    input_sha256: str,
    provider: Provider,
    persona_id: str,
    variant_id: str,
    prompt: str,
    *,
    system_prompt: str = SYSTEM,
    prompt_version: str = PROMPT_VERSION,
    media_hashes=(),
) -> str:
    basis = {
        "version": CACHE_KEY_VERSION,
        "input_snapshot_sha256": input_sha256,
        "persona_id": persona_id,
        "variant_id": variant_id,
        "base_url": provider.base_url.rstrip("/"),
        "model": provider.chat_model,
        "temperature": provider.temperature,
        "prompt_version": prompt_version,
        "system": system_prompt,
        "user": prompt,
    }
    if media_hashes:
        basis["media_sha256"] = media_hashes
    encoded = json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class RetryInputError(ValueError):
    pass


def summarize(records: list[dict], experiment: ExperimentInput) -> dict:
    valid = {(r["persona_id"], r["variant_id"]): r for r in records if r["status"] == "ok"}
    paired = [p for p in experiment.personas if all((p.id, v.id) in valid for v in experiment.variants)]
    total_weight = sum(p.weight for p in paired)
    paired_ids = {p.id for p in paired}
    segments = {}
    for persona in experiment.personas:
        row = segments.setdefault(persona.segment, {"total_count": 0, "paired_count": 0, "total_weight": 0.0, "paired_weight": 0.0})
        row["total_count"] += 1
        row["total_weight"] += persona.weight
        if persona.id in paired_ids:
            row["paired_count"] += 1
            row["paired_weight"] += persona.weight
    variants = []
    for variant in experiment.variants:
        rows = [valid[(p.id, variant.id)] for p in paired]
        distribution = [sum(p.weight * row["ssr"]["intent_distribution"][i] for p, row in zip(paired, rows)) / total_weight for i in range(5)] if paired else None
        barriers = Counter(barrier for row in rows for barrier in row["response"]["purchase_barriers"])
        v_entry = {
            "id": variant.id,
            "name": variant.name,
            "intent_distribution": distribution,
            "expected_intent_score": sum((i + 1) * value for i, value in enumerate(distribution)) if distribution else None,
            "top_two_box_probability": sum(distribution[3:]) if distribution else None,
            "barriers": [list(pair) for pair in barriers.most_common(5)],
            "valid_count": sum((p.id, variant.id) in valid for p in experiment.personas),
        }
        if paired and all(
            isinstance(row["response"].get("intent_score_0_100"), (int, float))
            and not isinstance(row["response"].get("intent_score_0_100"), bool)
            for row in rows
        ):
            v_entry["mean_intent_score_0_100"] = round(
                sum(p.weight * float(row["response"]["intent_score_0_100"]) for p, row in zip(paired, rows))
                / total_weight,
                2,
            )
        if paired and all(isinstance(row.get("appliance_3d"), dict) for row in rows):
            v_val = sum(p.weight * row["appliance_3d"]["value_appeal_score"] for p, row in zip(paired, rows)) / total_weight
            u_val = sum(p.weight * row["appliance_3d"]["action_urgency_score"] for p, row in zip(paired, rows)) / total_weight
            f_val = sum(p.weight * row["appliance_3d"]["fulfillment_confidence_score"] for p, row in zip(paired, rows)) / total_weight
            eff_val = sum(p.weight * row["appliance_3d"]["effective_conversion_potential"] for p, row in zip(paired, rows)) / total_weight
            dim_map = {"value_appeal": v_val, "action_urgency": u_val, "fulfillment_confidence": f_val}
            bottleneck = min(dim_map, key=lambda k: dim_map[k])
            v_entry["appliance_3d"] = {
                "value_appeal_score": round(v_val, 4),
                "action_urgency_score": round(u_val, 4),
                "fulfillment_confidence_score": round(f_val, 4),
                "effective_conversion_potential": round(eff_val, 4),
                "bottleneck_dimension": bottleneck,
                "bottleneck_diagnosis": APPLIANCE_3D_DIAGNOSIS[bottleneck],
            }
        variants.append(v_entry)
    return {
        "paired_persona_count": len(paired),
        "total_persona_count": len(experiment.personas),
        "paired_weight": total_weight,
        "pairing_diagnostics": {
            "total_weight": sum(p.weight for p in experiment.personas),
            "paired_weight_fraction": total_weight / sum(p.weight for p in experiment.personas),
            "by_segment": [{"segment": segment, **row, "paired_weight_fraction": row["paired_weight"] / row["total_weight"]} for segment, row in segments.items()],
        },
        "variants": variants,
        "uncertainty": estimate_panel_uncertainty(records, experiment),
        "scoring_mode": effective_scoring_mode(experiment.provider),
        "status": "exploratory",
        "measurement_target": measurement_target_for(experiment.anchor_version),
    }


def _endpoint_display_label(item: dict) -> str:
    explicit = item.get("committee_member_label")
    if explicit:
        return str(explicit)
    model_name = item["chat_model"]
    base_url = item.get("input", {}).get("provider", {}).get("base_url", "")
    host = urlparse(base_url).netloc if base_url else ""
    return f"{model_name} ({host})" if host else model_name


def summarize_committee(member_results: list[dict]) -> dict:
    """Aggregate cross-model agreement across a multi-model evaluation committee."""
    per_model = []
    for item in member_results:
        model_name = item["chat_model"]
        label = _endpoint_display_label(item)
        scored = [
            v for v in item["summary"]["variants"]
            if v.get("expected_intent_score") is not None
        ]
        scored.sort(key=lambda v: v["expected_intent_score"], reverse=True)
        leader = scored[0] if scored else None
        runner_up = scored[1] if len(scored) >= 2 else None
        delta = (
            round(leader["expected_intent_score"] - runner_up["expected_intent_score"], 4)
            if (leader and runner_up) else None
        )
        pair = item.get("pairwise_summary")
        incomplete = any(r["status"] == "failed" for r in item["records"])
        if not delta or incomplete:
            leader = None
        if pair and leader:
            direction = pair["net_win_delta_a_minus_b"]
            sign = 1 if leader["id"] == pair["variants"][0] else -1
            if (pair["unbalanced_segments"] or pair["valid_personas"] != pair["executed_personas"]
                    or direction * sign <= 0):
                leader = None
        per_model.append({
            "chat_model": model_name,
            "label": label,
            "base_url": item.get("input", {}).get("provider", {}).get("base_url", ""),
            "paired_persona_count": item["summary"]["paired_persona_count"],
            "leader_variant_id": leader["id"] if leader else None,
            "leader_variant_name": leader["name"] if leader else None,
            "leader_score": round(leader["expected_intent_score"], 4) if leader else None,
            "top_delta": delta,
            "variant_scores": {
                v["id"]: (round(v["expected_intent_score"], 4) if v.get("expected_intent_score") is not None else None)
                for v in item["summary"]["variants"]
            },
            "chat_cache_hits": item.get("resource_usage", {}).get("chat_cache_hits", 0),
        })

    return _consensus(per_model)


def _consensus(per_model):
    winner_votes = Counter(m["leader_variant_id"] for m in per_model if m["leader_variant_id"] is not None)
    total_voting = sum(winner_votes.values())
    if total_voting < 2:
        return {
            "model_count": len(per_model),
            "models": [m["label"] for m in per_model],
            "consensus_status": "insufficient",
            "agreement_rate": 0.0,
            "majority_winner_id": None,
            "winner_votes": dict(winner_votes),
            "per_model": per_model,
            "consensus_summary": "有效且有明确偏好的评委不足两位。",
        }

    majority_winner_id, majority_count = winner_votes.most_common(1)[0]
    agreement_rate = majority_count / len(per_model)
    if agreement_rate <= 0.5:
        majority_winner_id = None
    max_delta = max((m["top_delta"] or 0.0) for m in per_model)
    if agreement_rate == 1.0:
        status = "high_consensus"
        summary_text = f"{total_voting}/{total_voting} 个评委模型一致支持方案 {majority_winner_id}，跨模型结论稳定。"
    elif majority_winner_id is None:
        status = "conflict"
        summary_text = f"没有方案获得全体评委过半支持（票数 {dict(winner_votes)}）。"
    elif agreement_rate >= 2 / 3 or max_delta < 0.12:
        status = "mixed"
        summary_text = (
            f"{majority_count}/{len(per_model)} 个评委模型支持方案 {majority_winner_id}，"
            "模型间存在温和分歧，建议结合人工抽检或扩大面板复核。"
        )
    else:
        status = "conflict"
        summary_text = (
            f"跨模型预警：{total_voting} 个评委模型对领先方案存在明显分歧（票数 {dict(winner_votes)}），"
            "说明当前方案对比对底层模型偏见高度敏感，请勿直接据此拍板。"
        )

    return {
        "model_count": len(per_model),
        "models": [m["label"] for m in per_model],
        "consensus_status": status,
        "agreement_rate": round(agreement_rate, 4),
        "majority_winner_id": majority_winner_id,
        "winner_votes": dict(winner_votes),
        "per_model": per_model,
        "consensus_summary": summary_text,
    }


def _load_vision_data_urls(experiment: ExperimentInput, variant) -> list[str]:
    if not experiment.provider.enable_vision:
        return []
    ids: list[str] = []
    for mid in (experiment.product.image_material_id, variant.image_material_id):
        if mid and mid not in ids:
            ids.append(mid)
    slot_sources = []
    if variant.visible_stimulus and variant.visible_stimulus.media_slots:
        slot_sources.extend(variant.visible_stimulus.media_slots)
    if variant.media_slots:
        slot_sources.extend(variant.media_slots)
    if experiment.product.visible_stimulus and experiment.product.visible_stimulus.media_slots:
        slot_sources.extend(experiment.product.visible_stimulus.media_slots)
    if experiment.product.media_slots:
        slot_sources.extend(experiment.product.media_slots)
    for slot in sorted(slot_sources, key=lambda s: s.slot_index):
        if slot.material_id and slot.material_id not in ids:
            ids.append(slot.material_id)
    urls: list[str] = []
    for mid in ids:
        raw = storage.get_material_raw(mid)
        if raw is None:
            raise ValueError(f"引用的商品图片素材不存在：{mid}")
        content, mime = raw
        urls.append(f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}")
    return urls


def stratified_persona_order(personas: list, seed: int) -> list:
    """Seeded, segment-stratified round-robin order for sequential early stopping.

    Panels are usually authored grouped by segment; batching them in input order means an
    early stop silently drops the trailing segments. Interleaving shuffled segments makes
    every batch prefix approximately representative of the full panel composition.
    """
    rng = random.Random(seed)
    by_segment: dict[str, list] = {}
    for persona in personas:
        by_segment.setdefault(str(getattr(persona, "segment", "")), []).append(persona)
    segments = list(by_segment)
    rng.shuffle(segments)
    queues = []
    for name in segments:
        members = list(by_segment[name])
        rng.shuffle(members)
        queues.append(members)
    ordered: list = []
    while any(queues):
        for queue in queues:
            if queue:
                ordered.append(queue.pop(0))
    return ordered


def _exact_two_sided_binomial_p(k: int, n: int) -> float:
    if n <= 0:
        return 1.0
    from math import comb

    m = min(k, n - k)
    tail = sum(comb(n, i) for i in range(m + 1)) / (2 ** n)
    return float(min(1.0, 2.0 * tail))


def _pairwise_stimulus_for(experiment: ExperimentInput, variant, isolated: bool) -> dict:
    if isolated:
        return build_isolated_stimulus_payload(experiment, variant)
    product_facts = experiment.product.model_dump(
        exclude={"image_material_id", "media_slots", "visible_stimulus", "ground_truth_ledger"}
    )
    if variant.offer is not None:
        product_facts.update(variant.offer.model_dump())
    return {
        "商品事实": product_facts,
        "营销文案": variant.marketing_copy,
    }


class RunCancelled(Exception):
    pass


async def _dispatch(jobs, call, limit, cancel_check):
    """Refill free slots within one look. Preserve plan order, drain in-flight calls on user cancellation."""
    pending = iter(enumerate(jobs))
    results = [None] * len(jobs)
    cancelled = False

    async def worker():
        nonlocal cancelled
        for index, args in pending:
            if cancelled:
                return
            if cancel_check is not None:
                try:
                    await cancel_check()
                except RunCancelled:
                    cancelled = True
                    return
            results[index] = await call(*args)

    tasks = [asyncio.create_task(worker()) for _ in range(min(limit, len(jobs)))]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    if cancelled:
        raise RunCancelled
    return results


def _chat_usage(records):
    sent = [r for r in records if not r.get("cache_hit")]
    usage = [r["chat_usage"] for r in sent if isinstance(r.get("chat_usage"), dict)]
    return {
        "chat_calls_attempted": len(records),
        "chat_calls_succeeded": sum(r["status"] == "ok" for r in records),
        "chat_cache_hits": len(records) - len(sent),
        "chat_cache_misses": len(sent),
        "chat_usage_reported_calls": len(usage),
        "chat_prompt_tokens_reported": sum(u.get("prompt_tokens", 0) for u in usage),
        "chat_completion_tokens_reported": sum(u.get("completion_tokens", 0) for u in usage),
        "chat_latency_seconds": sum(r["chat_latency_seconds"] for r in records),
        "vision_images_sent": sum(r.get("vision_images_attached", 0) for r in sent),
    }


async def _run_counterbalanced_pairwise(
    experiment: ExperimentInput,
    client: ModelClient | None = None,
    *,
    cancel_check=None,
    progress=None,
    previous_records=None,
    replay_only=False,
    public_input: dict | None = None,
    member_label: str | None = None,
) -> dict:
    """Double-blind counterbalanced pairwise comparison with neutral 方案甲/方案乙 labels & sequential stopping."""
    run_id = str(uuid4())
    if public_input is None:
        public_input = sanitize_public_input(experiment)
    input_hash = input_snapshot_sha256(public_input)
    isolated = is_isolated_experiment(experiment)
    scoring_mode = effective_scoring_mode(experiment.provider)
    v_a, v_b = experiment.variants[0], experiment.variants[1]
    vision_urls_a = _load_vision_data_urls(experiment, v_a)
    vision_urls_b = _load_vision_data_urls(experiment, v_b)

    personas = list(experiment.personas)
    if experiment.early_stopping:
        personas = stratified_persona_order(personas, experiment.seed)
    else:
        random.Random(experiment.seed).shuffle(personas)
    dual_pass = experiment.calls_per_persona == 2
    # Alternate within each segment, including when the panel itself is interleaved.
    segment_counts = Counter(p.segment for p in personas)
    # Alternating first positions among odd-sized segments also bounds overall count imbalance by one.
    segments = sorted(segment_counts, key=lambda s: segment_counts[s] % 2)
    start_forward = {segment: i % 2 == 0 for i, segment in enumerate(segments)}
    seen = Counter()
    persona_orders = []
    for persona in personas:
        forward = start_forward[persona.segment] == (seen[persona.segment] % 2 == 0)
        seen[persona.segment] += 1
        orders = [(v_a, v_b), (v_b, v_a)] if dual_pass else ([(v_a, v_b)] if forward else [(v_b, v_a)])
        persona_orders.append((persona, orders))

    saved = {(r["persona_id"], r["jia_variant_id"]): r for r in previous_records or []}
    planned = {(p.id, j.id) for p, orders in persona_orders for j, _ in orders}
    if len(saved) != len(previous_records or []) or not saved.keys() <= planned:
        raise ValueError("已保存的双盲任务与本次顺序计划不一致")

    owned = client is None and not replay_only
    if owned:
        client = ModelClient(experiment.provider)

    pairwise_records: list[dict] = []
    monadic_compat_records: list[dict] = []
    persona_win_deltas: list[float] = []
    persona_weights_done: list[float] = []
    raw_jia_votes = 0
    raw_yi_votes = 0
    raw_neither_votes = 0
    stopped_early = False

    system_prompt = PAIRWISE_SYSTEM
    media = {v_a.id: vision_urls_a, v_b.id: vision_urls_b}
    media_hashes = {vid: _media_hashes(urls) for vid, urls in media.items()}
    if vision_urls_a or vision_urls_b:
        system_prompt += " 图片按方案甲、方案乙排列，分别按各自图片数量读取。"

    async def call_pair(persona, jia_v, yi_v) -> dict:
        stim_jia = _pairwise_stimulus_for(experiment, jia_v, isolated)
        stim_yi = _pairwise_stimulus_for(experiment, yi_v, isolated)
        images = media[jia_v.id] + media[yi_v.id]
        if images:
            stim_jia = {**stim_jia, "图片数量": len(media[jia_v.id])}
            stim_yi = {**stim_yi, "图片数量": len(media[yi_v.id])}
        user_prompt = json.dumps(
            {
                "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                "方案甲": stim_jia,
                "方案乙": stim_yi,
            },
            ensure_ascii=False,
        )
        started = time.perf_counter()
        rec: dict = {
            "persona_id": persona.id,
            "order": f"{jia_v.id}_as_jia__{yi_v.id}_as_yi",
            "jia_variant_id": jia_v.id,
            "yi_variant_id": yi_v.id,
            "prompt": user_prompt,
            "status": "ok",
            "model_response_cache_key_version": CACHE_KEY_VERSION,
            "model_response_cache_key": response_cache_key(
                input_hash,
                experiment.provider,
                persona.id,
                json.dumps([jia_v.id, yi_v.id, media_hashes[jia_v.id], media_hashes[yi_v.id]]),
                user_prompt,
                system_prompt=system_prompt,
                prompt_version=PROMPT_VERSION_PAIRWISE,
            ),
        }
        previous = saved.get((persona.id, jia_v.id))
        if previous is not None:
            if any(previous.get(k) != rec[k] for k in (
                "model_response_cache_key_version", "model_response_cache_key", "prompt", "yi_variant_id",
            )):
                raise ValueError("已保存双盲提示词、素材或模型参数与当前任务不一致")
            return previous
        if replay_only:
            raise ValueError("双盲回放缺少已保存的原始评判")
        try:
            if hasattr(client, "chat_json_raw"):
                kwargs = {"image_data_urls": images} if images else {}
                parsed, raw, cache_hit = await client.chat_json_raw(
                    system_prompt, user_prompt, cache_namespace="pairwise_v1", **kwargs
                )
                rec["cache_hit"] = cache_hit
                rec["vision_images_attached"] = len(images)
                rec["chat_usage"] = None if cache_hit else raw.get("usage")
            else:
                if images:
                    raise ValueError("双盲图片比较需要支持图片的模型客户端")
                sim_resp, raw = await client.chat(system_prompt, user_prompt)
                parsed = {
                    "preferred_label": "neither",
                    "score_jia": sim_resp.direct_intent_score or _ACTION_TO_DIRECT_SCORE.get(sim_resp.selected_action, 3),
                    "score_yi": sim_resp.direct_intent_score or _ACTION_TO_DIRECT_SCORE.get(sim_resp.selected_action, 3),
                    "natural_response": sim_resp.natural_response,
                    "selected_action_jia": sim_resp.selected_action,
                    "selected_action_yi": sim_resp.selected_action,
                    "purchase_barriers_jia": sim_resp.purchase_barriers,
                    "purchase_barriers_yi": sim_resp.purchase_barriers,
                }
                cache_hit = False
            if not isinstance(parsed, dict):
                raise ValueError("双盲成对比较模型未返回 JSON 对象")
            pref = str(parsed.get("preferred_label", "")).strip()
            if pref not in ("方案甲", "方案乙", "neither"):
                raise ValueError("双盲比较缺少有效的 preferred_label")
            score_jia = max(1, min(5, int(round(float(parsed["score_jia"])))))
            score_yi = max(1, min(5, int(round(float(parsed["score_yi"])))))
            winner_variant_id = jia_v.id if pref == "方案甲" else (yi_v.id if pref == "方案乙" else "neither")
            rec.update({
                "preferred_label": pref,
                "winner_variant_id": winner_variant_id,
                "score_jia": score_jia,
                "score_yi": score_yi,
                "scores_by_variant": {jia_v.id: score_jia, yi_v.id: score_yi},
                "response": parsed,
                "raw_model_response": raw,
                "cache_hit": cache_hit,
            })
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
            if isinstance(exc, ModelResponseError):
                rec["chat_usage"] = exc.raw.get("usage")
                rec["raw_model_response"] = exc.raw
                rec["vision_images_attached"] = len(images)
            rec["status"] = "failed"
            rec["error"] = str(exc)
        rec["chat_latency_seconds"] = time.perf_counter() - started
        if progress is not None:
            await progress(rec)
        return rec

    async def batches():
        cap = experiment.provider.max_concurrency
        size = experiment.early_stopping_batch_size if experiment.early_stopping else len(persona_orders)
        for offset in range(0, len(persona_orders), size):
            group = persona_orders[offset:offset + size]
            jobs = [(p, j, y) for p, orders in group for j, y in orders]
            results = await _dispatch(jobs, call_pair, cap, cancel_check)
            for i, (persona, orders) in enumerate(group):
                start = i * len(orders)
                yield persona, results[start:start + len(orders)]

    position_weights = Counter()
    try:
        executed_personas = 0
        async for persona, pass_results in batches():
            executed_personas += 1
            valid_passes = []
            for res in pass_results:
                pairwise_records.append(res)
                if res["status"] == "ok":
                    valid_passes.append(res)
                    if res["preferred_label"] == "方案甲":
                        raw_jia_votes += 1
                    elif res["preferred_label"] == "方案乙":
                        raw_yi_votes += 1
                    else:
                        raw_neither_votes += 1

            if len(valid_passes) == len(pass_results):
                for r in valid_passes:
                    position_weights[persona.segment] += persona.weight * (1 if r["jia_variant_id"] == v_a.id else -1)
                # Average directional win indicator (+1 for v_a, -1 for v_b, 0 for neither) across passes
                dir_votes = [
                    1.0 if r["winner_variant_id"] == v_a.id else (-1.0 if r["winner_variant_id"] == v_b.id else 0.0)
                    for r in valid_passes
                ]
                mean_vote = sum(dir_votes) / len(dir_votes)
                persona_win_deltas.append(mean_vote)
                persona_weights_done.append(float(persona.weight))

                # Synthesize per-variant records so summarize(), uncertainty, & comprehension_audit work seamlessly
                for variant in (v_a, v_b):
                    v_scores = [r["scores_by_variant"][variant.id] for r in valid_passes]
                    avg_score = sum(v_scores) / len(v_scores)
                    first_pass = valid_passes[0]
                    is_jia = first_pass["jia_variant_id"] == variant.id
                    suffix = "jia" if is_jia else "yi"
                    resp_obj = first_pass["response"]
                    action_val = str(resp_obj.get(f"selected_action_{suffix}") or "比价")
                    if action_val not in _ACTION_TO_DIRECT_SCORE:
                        action_val = "加购" if avg_score >= 4 else ("退出" if avg_score <= 1.5 else "比价")
                    barriers = resp_obj.get(f"purchase_barriers_{suffix}") or []
                    if not isinstance(barriers, list):
                        barriers = []
                    veto = str(resp_obj.get(f"hard_veto_reason_{suffix}") or "none")
                    if veto not in ("none", "over_budget", "no_demand", "subsidy_ineligible", "fit_or_install_blocker"):
                        veto = "none"
                    p_price = resp_obj.get(f"perceived_final_price_{suffix}")
                    p_conds = resp_obj.get(f"perceived_conditions_{suffix}") or []
                    level_int = max(1, min(5, int(round(avg_score))))
                    dist = [0.0] * 5
                    low_i = max(0, min(4, int(avg_score) - 1))
                    high_i = min(4, low_i + 1)
                    frac = avg_score - int(avg_score)
                    if low_i == high_i:
                        dist[low_i] = 1.0
                    else:
                        dist[low_i] = round(1.0 - frac, 6)
                        dist[high_i] = round(frac, 6)
                    monadic_compat_records.append({
                        "persona_id": persona.id,
                        "variant_id": variant.id,
                        "status": "ok",
                        "prompt": first_pass["prompt"],
                        "response": {
                            "natural_response": str(resp_obj.get("natural_response") or "已完成双盲方案对比。"),
                            "selected_action": action_val,
                            "recognized_benefits": [],
                            "misunderstood_benefits": [],
                            "purchase_motives": [],
                            "purchase_barriers": [str(b) for b in barriers],
                            "additional_information_needed": [],
                            "direct_intent_score": level_int,
                            "perceived_final_price": float(p_price) if isinstance(p_price, (int, float)) else None,
                            "perceived_conditions": [str(c) for c in p_conds] if isinstance(p_conds, list) else [],
                            "hard_veto_reason": veto,
                        },
                        "ssr": {
                            "intent_distribution": dist,
                            "expected_intent_score": float(avg_score),
                            "top_box_probability": float(dist[4]),
                            "top_two_box_probability": float(sum(dist[3:])),
                            "anchor_set_version": experiment.anchor_version,
                            "ssr_algorithm_version": "counterbalanced-pairwise-v2",
                            "scoring_mode": "counterbalanced_pairwise",
                        },
                        "chat_latency_seconds": sum(r["chat_latency_seconds"] for r in valid_passes) / 2.0,
                    })

            if (
                experiment.early_stopping
                and len(persona_win_deltas) == executed_personas
                and len(position_weights) == len(segment_counts)
                and not any(position_weights.values())
                and executed_personas >= experiment.early_stopping_batch_size
                and executed_personas % experiment.early_stopping_batch_size == 0
                and executed_personas < len(persona_orders)
            ):
                early_stop_cs = sequential_win_confidence_sequence(
                    persona_win_deltas,
                    persona_weights_done,
                    alpha=experiment.early_stopping_alpha,
                    min_delta=experiment.early_stopping_min_delta,
                    min_samples=experiment.early_stopping_batch_size,
                    variance_floor=0.08,
                )
                if early_stop_cs["should_stop"]:
                    stopped_early = True
                    break

        if replay_only and len(saved) != len(pairwise_records):
            raise ValueError("双盲回放记录超过早停位置")
        final_cs = sequential_win_confidence_sequence(
            persona_win_deltas,
            persona_weights_done,
            alpha=experiment.early_stopping_alpha,
            min_delta=experiment.early_stopping_min_delta,
            min_samples=experiment.early_stopping_batch_size,
            variance_floor=0.08,
        )
        unbalanced = [s for s, delta in position_weights.items() if delta]
        if unbalanced or len(persona_win_deltas) < executed_personas:
            final_cs.update(decision="continue", should_stop=False, convergence_tier="insufficient_sample",
                            reason="分群顺序权重不平衡或存在不完整评判，仅报告有效画像的描述统计。")
        total_w = sum(persona_weights_done) or 1.0
        a_win_w = sum(w for d, w in zip(persona_win_deltas, persona_weights_done) if d > 0)
        b_win_w = sum(w for d, w in zip(persona_win_deltas, persona_weights_done) if d < 0)
        tie_or_neither_w = sum(w for d, w in zip(persona_win_deltas, persona_weights_done) if d == 0)
        decided_pos = raw_jia_votes + raw_yi_votes
        pos_p = _exact_two_sided_binomial_p(raw_jia_votes, decided_pos)
        planned_total_calls = sum(len(orders) for _, orders in persona_orders)
        calls_saved = planned_total_calls - len(pairwise_records)

        pairwise_summary = {
            "protocol": "counterbalanced_pairwise",
            "dual_pass_counterbalanced": dual_pass,
            "variants": [v_a.id, v_b.id],
            "executed_personas": executed_personas,
            "total_personas": len(personas),
            "valid_personas": len(persona_win_deltas),
            "unbalanced_segments": unbalanced,
            "win_rate_by_variant": {
                v_a.id: round(a_win_w / total_w, 4) if persona_win_deltas else None,
                v_b.id: round(b_win_w / total_w, 4) if persona_win_deltas else None,
            },
            "neither_or_tie_rate": round(tie_or_neither_w / total_w, 4) if persona_win_deltas else None,
            "net_win_delta_a_minus_b": final_cs["mean_delta"],
            "confidence_sequence": final_cs,
            "position_bias_audit": {
                "raw_jia_votes": raw_jia_votes,
                "raw_yi_votes": raw_yi_votes,
                "raw_neither_votes": raw_neither_votes,
                "jia_share_among_decided": round(raw_jia_votes / decided_pos, 4) if decided_pos else None,
                "two_sided_binomial_p_value": round(pos_p, 4),
                "position_bias_alert": bool(decided_pos >= 12 and pos_p < 0.05),
            },
        }
        early_stopping_info = {
            "enabled": experiment.early_stopping,
            "stopped_early": stopped_early,
            "executed_personas": executed_personas,
            "total_personas": len(personas),
            "calls_saved": calls_saved,
            "convergence_tier": final_cs["convergence_tier"],
            "confidence_sequence": final_cs,
            "persona_order": "segment_stratified_seeded" if experiment.early_stopping else "seeded_shuffle",
            "stopping_statistic": "persona_mean_directional_vote",
            "stopping_statistic_note": "置信序列只覆盖 LLM 采样噪声，不代表真实人群差异。",
        }
        summary = summarize(monadic_compat_records, experiment)
        if unbalanced or len(persona_win_deltas) < executed_personas:
            summary["uncertainty"].update(confidence_level="insufficient_sample", top_pair=None,
                                          verdict_text=final_cs["reason"])
        comp_audit = audit_experiment_comprehension(monadic_compat_records, experiment)
        output = {
            "id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "input": public_input,
            "input_snapshot_sha256": input_hash,
            "records": monadic_compat_records,
            "pairwise_records": pairwise_records,
            "pairwise_summary": pairwise_summary,
            "early_stopping": early_stopping_info,
            "anchor_vectors": [],
            "ssr_diagnostics": {
                "status": "counterbalanced_pairwise_mode",
                "anchor_set_count": 0,
                "embedding_dim": 0,
                "mean_polar_cosine_l1_l5": 0.0,
                "max_polar_cosine_l1_l5": 0.0,
                "ordinal_monotonicity_rate": 1.0,
                "response_count": len(pairwise_records),
                "mean_similarity_spread": None,
                "mean_anchor_set_disagreement": None,
                "health_flags": (["position_bias_alert"] if pairwise_summary["position_bias_audit"]["position_bias_alert"] else [])
        + ([] if isolated else ["ground_truth_exposed_legacy"]),
                "note": "已启用双盲顺序对冲成对比较（方案甲/方案乙 + neither 第三选项）。",
            },
            "scoring_mode": scoring_mode,
            "evaluation_protocol": "counterbalanced_pairwise",
            "summary": summary,
            "resource_usage": {
                **_chat_usage(pairwise_records),
                "embedding_calls": 0,
                "embedding_input_count": 0,
                "embedding_cache_hits": 0,
                "embedding_cache_misses": 0,
                "embedding_latency_seconds": 0.0,
                "calls_saved_by_early_stopping": calls_saved,
            },
            "cost": {"amount": None, "currency": None, "status": "provider_cost_not_reported"},
            "resumed_saved_response_count": len(saved),
            "chat_model": experiment.provider.chat_model,
            "embedding_model": experiment.provider.embedding_model,
            "prompt_version": PROMPT_VERSION_PAIRWISE,
            "ssr_algorithm_version": "counterbalanced-pairwise-v2",
            "seed": experiment.seed,
        }
        if comp_audit is not None:
            output["comprehension_audit"] = comp_audit
        if member_label:
            output["committee_member_label"] = member_label
        return output
    finally:
        if owned and client is not None:
            await client.client.aclose()


def _media_hashes(urls):
    return [hashlib.sha256(url.encode()).hexdigest() for url in urls]


def _monadic_system(experiment):
    mode = effective_scoring_mode(experiment.provider)
    isolated = is_isolated_experiment(experiment)
    return system_prompt_for(
        experiment.anchor_version,
        direct_likert=mode == "direct_likert",
        enable_vision=experiment.provider.enable_vision,
        hybrid_gated=mode == "hybrid_gated",
        isolated=isolated,
        cautious_prior=experiment.cautious_prior or isolated,
    )


async def _submit_monadic(client, record, system_prompt, image_urls):
    prompt = record["prompt"]
    if image_urls:
        record["vision_images_attached"] = len(image_urls)
    started = time.perf_counter()
    try:
        if hasattr(client, "chat_with_meta"):
            response, raw, cache_hit = await client.chat_with_meta(
                system_prompt, prompt, image_data_urls=image_urls or None
            )
        else:
            response, raw = await client.chat(system_prompt, prompt)
            cache_hit = False
        record["response"] = response.model_dump()
        record["raw_model_response"] = raw
        record["chat_usage"] = None if cache_hit else raw.get("usage")
        if cache_hit:
            record["cache_hit"] = True
            record["response_origin"] = "model_cache_hit"
    except (httpx.HTTPError, ValueError, KeyError, IndexError, ValidationError) as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
        if isinstance(exc, ModelResponseError):
            record["raw_model_response"] = exc.raw
            record["chat_usage"] = exc.raw.get("usage")
    record["chat_latency_seconds"] = time.perf_counter() - started


def _verify_monadic_requests(records, provider, input_hash, system_prompt, prompt_version, hashes):
    verified = 0
    for record in records:
        if "model_response_cache_key" not in record:
            continue
        if record["variant_id"] not in hashes:
            raise ValueError("已保存响应与本次方案不一致")
        expected = response_cache_key(
            input_hash, provider, record["persona_id"], record["variant_id"], record["prompt"],
            system_prompt=system_prompt, prompt_version=prompt_version, media_hashes=hashes[record["variant_id"]],
        )
        if record.get("model_response_cache_key_version") != CACHE_KEY_VERSION or record["model_response_cache_key"] != expected:
            raise ValueError("已保存响应的模型请求缓存键不匹配")
        verified += 1
    return verified


def verify_monadic_replay(result, experiment, input_hash):
    if not any("model_response_cache_key" in r for r in result["records"]):
        return 0
    hashes = {v.id: _media_hashes(_load_vision_data_urls(experiment, v)) for v in experiment.variants}
    return _verify_monadic_requests(
        result["records"], experiment.provider, input_hash, _monadic_system(experiment),
        result.get("prompt_version") or effective_prompt_version(experiment), hashes,
    )


def replay_pairwise(result, experiment):
    """Rebuild fractional scores and uncertainty from raw passes, never from rounded compatibility records."""
    if not result.get("pairwise_records"):
        raise ValueError("双盲回放缺少已保存的原始评判")
    if result.get("prompt_version") == "zh-pairwise-counterbalanced-v1":
        # The v1 protocol did not bind image bytes. Keep its original snapshot unverified.
        return 0
    if result.get("prompt_version") != PROMPT_VERSION_PAIRWISE:
        raise ValueError("不支持此版本的双盲评判回放")
    rebuilt = asyncio.run(_run_counterbalanced_pairwise(
        experiment, previous_records=result["pairwise_records"], public_input=result["input"], replay_only=True,
    ))
    for key in ("records", "summary", "pairwise_summary", "early_stopping", "ssr_diagnostics", "comprehension_audit"):
        if key in rebuilt:
            result[key] = rebuilt[key]
    return len(rebuilt["pairwise_records"])


async def _run_single_model(
    experiment: ExperimentInput,
    client: ModelClient | None = None,
    *,
    previous_records: list[dict] | None = None,
    progress=None,
    cancel_check=None,
    public_input: dict | None = None,
    member_label: str | None = None,
) -> dict:
    if experiment.evaluation_protocol == "counterbalanced_pairwise":
        return await _run_counterbalanced_pairwise(
            experiment,
            client,
            cancel_check=cancel_check,
            previous_records=previous_records,
            progress=progress,
            public_input=public_input,
            member_label=member_label,
        )
    run_id = str(uuid4())
    if public_input is None:
        public_input = sanitize_public_input(experiment)
    input_hash = input_snapshot_sha256(public_input)
    scoring_mode = effective_scoring_mode(experiment.provider)
    use_direct = scoring_mode == "direct_likert"
    use_hybrid = scoring_mode == "hybrid_gated"
    isolated = is_isolated_experiment(experiment)
    prompt_ver = effective_prompt_version(experiment)
    system_prompt = _monadic_system(experiment)
    sequential = experiment.early_stopping and len(experiment.variants) == 2
    personas = stratified_persona_order(list(experiment.personas), experiment.seed) if sequential else experiment.personas
    sequence = [(p, v) for p in personas for v in experiment.variants]
    if not sequential:
        random.Random(experiment.seed).shuffle(sequence)
    saved = {(r["persona_id"], r["variant_id"]): r for r in previous_records or []}
    if len(saved) != len(previous_records or []) or not saved.keys() <= {(p.id, v.id) for p, v in sequence}:
        raise ValueError("已保存的消费者响应与本次方案计划不一致")
    records = []
    images = {v.id: _load_vision_data_urls(experiment, v) for v in experiment.variants}
    hashes = {vid: _media_hashes(urls) for vid, urls in images.items()}
    _verify_monadic_requests(saved.values(), experiment.provider, input_hash, system_prompt, prompt_ver, hashes)

    async def simulate_one(persona, variant):
        if (persona.id, variant.id) in saved:
            return saved[(persona.id, variant.id)]
        if isolated:
            prompt = json.dumps({
                "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                "当前可见页面刺激": build_isolated_stimulus_payload(experiment, variant),
            }, ensure_ascii=False)
        else:
            product_facts = experiment.product.model_dump(
                exclude={"image_material_id", "media_slots", "visible_stimulus", "ground_truth_ledger"}
            )
            if variant.offer is not None:
                product_facts.update(variant.offer.model_dump())
            prompt = json.dumps({
                "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                "商品事实": product_facts,
                "当前看到的营销方案": variant.marketing_copy,
            }, ensure_ascii=False)
        record = {
            "persona_id": persona.id,
            "variant_id": variant.id,
            "status": "ok",
            "prompt": prompt,
            "model_response_cache_key_version": CACHE_KEY_VERSION,
            "model_response_cache_key": response_cache_key(
                input_hash,
                experiment.provider,
                persona.id,
                variant.id,
                prompt,
                system_prompt=system_prompt,
                prompt_version=prompt_ver, media_hashes=hashes[variant.id],
            ),
            "response_origin": "new_model_call",
        }
        await _submit_monadic(client, record, system_prompt, images[variant.id])
        if progress is not None:
            await progress(record)
        return record

    owned = client is None
    if owned:
        client = ModelClient(experiment.provider)
    stopped_early = False
    early_stop_cs: dict | None = None
    calls_saved = 0
    try:
        # Fix look boundaries before removing saved calls, including a crash just after the last save.
        size = experiment.early_stopping_batch_size * 2 if sequential else len(sequence)
        deltas, weights = [], []
        for start in range(0, len(sequence), size):
            jobs = sequence[start:start + size]
            batch = await _dispatch(jobs, simulate_one, experiment.provider.max_concurrency, cancel_check)
            records.extend(batch)
            if not sequential or len(records) == len(sequence):
                break
            for i in range(0, len(batch), 2):
                a, b = batch[i:i + 2]
                if a["status"] == b["status"] == "ok":
                    sa = direct_likert_ssr(a["response"], experiment.anchor_version)["expected_intent_score"]
                    sb = direct_likert_ssr(b["response"], experiment.anchor_version)["expected_intent_score"]
                    deltas.append(sa - sb)
                    weights.append(float(jobs[i][0].weight))
            if 2 * len(deltas) != len(records) or not saved.keys() <= {(r["persona_id"], r["variant_id"]) for r in records}:
                continue
            early_stop_cs = sequential_win_confidence_sequence(
                deltas, weights,
                alpha=experiment.early_stopping_alpha,
                min_delta=experiment.early_stopping_min_delta,
                min_samples=experiment.early_stopping_batch_size,
                bound=4.0,
            )
            if early_stop_cs["should_stop"]:
                stopped_early = True
                calls_saved = len(sequence) - len(records)
                break

        if cancel_check is not None:
            await cancel_check()
        successful = [r for r in records if r["status"] == "ok"]
        embedding_latency_seconds = 0.0
        embedding_input_count = 0
        use_3d = experiment.anchor_version == "appliance_3d_zh_v1"
        if successful and use_direct:
            anchor_vectors = []
            for record in successful:
                record["ssr"] = direct_likert_ssr(record["response"], experiment.anchor_version)
            ssr_diagnostics = {
                "status": "direct_likert_mode",
                "anchor_set_count": 0,
                "embedding_dim": 0,
                "mean_polar_cosine_l1_l5": 0.0,
                "max_polar_cosine_l1_l5": 0.0,
                "ordinal_monotonicity_rate": 1.0,
                "response_count": len(successful),
                "mean_similarity_spread": None,
                "mean_anchor_set_disagreement": None,
                "health_flags": [],
                "note": "未配置向量模型或启用免向量 Direct Likert 模式，已使用结构化 1–5 级直接打分。",
            }
        elif successful:
            anchor_sets = anchor_sets_for(experiment.anchor_version)
            texts = [r["response"]["natural_response"] for r in successful]
            primary_anchor_texts = [anchor for anchor_set in anchor_sets for anchor in anchor_set]
            dim_anchor_texts: list[str] = []
            dim_slices: dict[str, tuple[int, int, int]] = {}
            if use_3d:
                cursor = len(texts) + len(primary_anchor_texts)
                for dim_name, dim_sets in APPLIANCE_3D_ORTHOGONAL_ANCHORS.items():
                    flat = [anchor for s in dim_sets for anchor in s]
                    dim_slices[dim_name] = (cursor, len(dim_sets), 5)
                    dim_anchor_texts.extend(flat)
                    cursor += len(flat)
            embedding_inputs = texts + primary_anchor_texts + dim_anchor_texts
            started = time.perf_counter()
            vectors = await client.embed(embedding_inputs)
            embedding_latency_seconds = time.perf_counter() - started
            embedding_input_count = len(embedding_inputs)
            anchor_vectors = [vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
            dim_anchor_vectors: dict[str, list[list[list[float]]]] = {}
            if use_3d:
                for dim_name, (start_i, n_sets, k_lvls) in dim_slices.items():
                    dim_anchor_vectors[dim_name] = [
                        vectors[start_i + j * k_lvls : start_i + (j + 1) * k_lvls]
                        for j in range(n_sets)
                    ]

            gate_events: list[dict] = []
            for record, vector in zip(successful, vectors[:len(texts)]):
                record["response_embedding"] = vector
                if use_hybrid:
                    scored = hybrid_gated_score(
                        vector,
                        anchor_vectors,
                        record["response"],
                        temperature=experiment.ssr_temperature,
                        anchor_set_version=experiment.anchor_version,
                    )
                    record["ssr"] = scored
                    if scored["gate_triggered"]:
                        gate_events.append({
                            "persona_id": record["persona_id"],
                            "variant_id": record["variant_id"],
                            "gate_reason": scored["gate_reason"],
                            "raw_ssr_score": scored["raw_ssr_score"],
                            "gated_score": round(scored["expected_intent_score"], 4),
                            "direct_intent_level": scored["direct_intent_level"],
                        })
                else:
                    record["ssr"] = score(
                        vector,
                        anchor_vectors,
                        temperature=experiment.ssr_temperature,
                        anchor_set_version=experiment.anchor_version,
                    )
                if use_3d:
                    record["appliance_3d"] = score_appliance_3d(
                        vector,
                        dim_anchor_vectors,
                        temperature=experiment.ssr_temperature,
                    )
            if cancel_check is not None:
                await cancel_check()
            ssr_diagnostics = diagnose_ssr_run(vectors[:len(texts)], anchor_vectors)
            if use_hybrid:
                ssr_diagnostics["hybrid_gate_diagnostics"] = {
                    "gate_triggered_count": len(gate_events),
                    "gate_triggered_rate": round(len(gate_events) / len(successful), 4),
                    "events": gate_events,
                }
        else:
            anchor_vectors = []
            ssr_diagnostics = None
        ssr_alg_ver = (
            "direct-likert-v1"
            if use_direct
            else (f"hybrid-gated-v1:{ALGORITHM_VERSION_BY_ANCHOR[experiment.anchor_version]}" if use_hybrid else ALGORITHM_VERSION_BY_ANCHOR[experiment.anchor_version])
        )
        output = {
            "id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "input": public_input,
            "input_snapshot_sha256": input_hash,
            "records": records,
            "anchor_vectors": anchor_vectors,
            "ssr_diagnostics": ssr_diagnostics,
            "scoring_mode": scoring_mode,
            "summary": summarize(records, experiment),
            "resource_usage": {
                **_chat_usage(records),
                "embedding_calls": 0 if use_direct else int(bool(successful)),
                "embedding_input_count": embedding_input_count,
                "embedding_cache_hits": getattr(client, "embedding_cache_hits", 0),
                "embedding_cache_misses": getattr(client, "embedding_cache_misses", embedding_input_count),
                "embedding_latency_seconds": embedding_latency_seconds,
            },
            "cost": {"amount": None, "currency": None, "status": "provider_cost_not_reported"},
            "resumed_saved_response_count": len(previous_records or []),
            "chat_model": experiment.provider.chat_model,
            "embedding_model": experiment.provider.embedding_model,
            "prompt_version": prompt_ver,
            "ssr_algorithm_version": ssr_alg_ver,
            "seed": experiment.seed,
        }
        output["ground_truth_isolation"] = {
            "isolated": isolated,
            "mode": "isolated" if isolated else "legacy_unisolated",
            "note": (
                "消费者提示词仅包含页面可见刺激；后台到手价/补贴规则保留在 ground_truth_ledger 中用于理解审计。"
                if isolated
                else "isolate_ground_truth=False：后台商品事实（到手价、权益规则）直接注入消费者提示词，存在真值泄漏，结果仅用于复现旧版运行。"
            ),
        }
        if not isolated:
            output["health_flags"] = ["ground_truth_exposed_legacy"]
        if experiment.early_stopping:
            executed_persona_count = len({r["persona_id"] for r in records})
            output["early_stopping"] = {
                "enabled": True,
                "stopped_early": stopped_early,
                "executed_personas": executed_persona_count,
                "total_personas": len(experiment.personas),
                "calls_saved": calls_saved,
                "convergence_tier": early_stop_cs["convergence_tier"] if early_stop_cs else "full_panel_completed",
                "confidence_sequence": early_stop_cs,
                "persona_order": "segment_stratified_seeded",
                "stopping_statistic": "direct_likert_or_action_proxy",
                "stopping_statistic_note": "早停判据使用 Direct Likert / 动作代理分；若最终报告为 SSR 或 hybrid_gated 分数，二者口径可能不一致。置信序列只覆盖 LLM 采样噪声，不代表真实人群差异。",
            }
            output["resource_usage"]["calls_saved_by_early_stopping"] = calls_saved
        comp_audit = audit_experiment_comprehension(records, experiment)
        if comp_audit is not None:
            output["comprehension_audit"] = comp_audit
        if member_label:
            output["committee_member_label"] = member_label
        return output
    finally:
        if owned:
            await client.client.aclose()


async def run(
    experiment: ExperimentInput,
    client: ModelClient | None = None,
    *,
    previous_records: list[dict] | None = None,
    progress=None,
    cancel_check=None,
    public_input: dict | None = None,
    committee_client_factory=None,
) -> dict:
    specs = [(experiment.provider, None), *experiment.provider.committee_members()]
    checkpoints = [[] for _ in specs]
    for record in previous_records or []:
        index = record.get("committee_index", 0)
        if not 0 <= index < len(specs):
            raise ValueError("已保存的评委与当前任务不一致")
        checkpoints[index].append(record)

    members = []
    for index, (provider, label) in enumerate(specs):
        if index and cancel_check is not None:
            await cancel_check()

        async def save(record, member=index):
            await progress({**record, "committee_index": member})

        member_client = client if not index else (committee_client_factory(provider) if committee_client_factory else None)
        members.append(await _run_single_model(
            experiment if not index else experiment.model_copy(update={"provider": provider}),
            member_client,
            previous_records=checkpoints[index],
            progress=save if index and progress is not None else progress,
            cancel_check=cancel_check,
            public_input=public_input if not index else None,
            member_label=label,
        ))
    primary = members[0]
    if len(members) > 1:
        primary["committee"] = summarize_committee(members)
        usage = Counter()
        for member in members:
            usage.update(member["resource_usage"])
        primary["committee"]["resource_usage"] = dict(usage)
    return primary


async def retry_failed(original: dict, provider: Provider, client: ModelClient | None = None) -> dict:
    saved_provider = Provider.model_validate(original["input"]["provider"])
    if provider_public_fingerprint(saved_provider) != provider_public_fingerprint(provider):
        raise RetryInputError("重跑须使用原实验的模型、接口及采样参数")
    failed = [record for record in original["records"] if record["status"] == "failed"]
    if not failed:
        raise RetryInputError("实验没有失败的消费者子任务")
    attempted = original.get("committee", original).get("resource_usage", {}).get("chat_calls_attempted")
    experiment = ExperimentInput.model_validate(original["input"])
    if attempted is None:
        attempted = experiment.planned_calls if "committee" in original else len(original["records"])
    if provider.call_budget is not None and attempted + len(failed) > provider.call_budget:
        raise RetryInputError(f"重跑后预计 {attempted + len(failed)} 次聊天调用超过预算 {provider.call_budget} 次")
    input_hash = original.get("input_snapshot_sha256") or input_snapshot_sha256(original["input"])
    anchor_version = original["input"].get("anchor_version", "zh-v0.1")
    ssr_temperature = float(original["input"].get("ssr_temperature", 1.0))
    use_direct = effective_scoring_mode(provider) == "direct_likert"
    system_prompt = _monadic_system(experiment)
    images = {v.id: _load_vision_data_urls(experiment, v) for v in experiment.variants
              if any(r["variant_id"] == v.id for r in failed)}

    result = deepcopy(original)
    owned = client is None
    if owned:
        client = ModelClient(provider.model_copy(update={"use_cache": False}))
    recovered = []
    retried = []
    try:
        for record in result["records"]:
            if record["status"] != "failed":
                continue
            previous = {key: value for key, value in record.items() if key != "attempts"}
            attempts = record.get("attempts", []) + [previous]
            current = {key: record[key] for key in ("persona_id", "variant_id", "prompt")}
            cache_key = response_cache_key(
                input_hash, provider, record["persona_id"], record["variant_id"], record["prompt"],
                system_prompt=system_prompt, prompt_version=effective_prompt_version(experiment),
                media_hashes=_media_hashes(images[record["variant_id"]]),
            )
            if "model_response_cache_key" in record:
                if record.get("model_response_cache_key_version") != CACHE_KEY_VERSION or record["model_response_cache_key"] != cache_key:
                    raise RetryInputError("失败响应的模型请求缓存键与原实验输入不一致")
            current.update(status="ok", attempts=attempts, model_response_cache_key_version=CACHE_KEY_VERSION,
                           model_response_cache_key=cache_key, response_origin="new_model_call")
            await _submit_monadic(client, current, system_prompt, images[record["variant_id"]])
            record.clear()
            record.update(current)
            retried.append(record)
            if record["status"] == "ok":
                recovered.append(record)

        embedding_latency = 0.0
        embedding_inputs = 0
        if recovered and use_direct:
            for record in recovered:
                record["ssr"] = direct_likert_ssr(record["response"], anchor_version)
        elif recovered:
            anchor_sets = anchor_sets_for(anchor_version)
            texts = [record["response"]["natural_response"] for record in recovered]
            had_anchors = bool(result["anchor_vectors"])
            inputs = texts if had_anchors else texts + [anchor for anchor_set in anchor_sets for anchor in anchor_set]
            started = time.perf_counter()
            vectors = await client.embed(inputs)
            embedding_latency = time.perf_counter() - started
            embedding_inputs = len(inputs)
            if not had_anchors:
                result["anchor_vectors"] = [vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
            for record, vector in zip(recovered, vectors[:len(texts)]):
                record["response_embedding"] = vector
                record["ssr"] = score(vector, result["anchor_vectors"], temperature=ssr_temperature, anchor_set_version=anchor_version)
        if not use_direct and result.get("anchor_vectors"):
            ok_vectors = [r["response_embedding"] for r in result["records"] if r["status"] == "ok" and "response_embedding" in r]
            result["ssr_diagnostics"] = diagnose_ssr_run(ok_vectors, result["anchor_vectors"])

        result["summary"] = summarize(result["records"], experiment)
        if "resource_usage" in result:
            extra = _chat_usage(retried)
            extra.update(embedding_calls=int(bool(embedding_inputs)), embedding_input_count=embedding_inputs,
                         embedding_latency_seconds=embedding_latency)
            for section in [result] + ([result["committee"]] if "committee" in result else []):
                if "resource_usage" in section:
                    for key, value in extra.items():
                        section["resource_usage"][key] = section["resource_usage"].get(key, 0) + value
        if "committee" in result:
            committee = result["committee"]
            primary = summarize_committee([result])["per_model"][0]
            committee.update(_consensus([primary, *committee["per_model"][1:]]))
        result["retry_count"] = result.get("retry_count", 0) + 1
        result["input_snapshot_sha256"] = input_hash
        result.setdefault("cost", {"amount": None, "currency": None, "status": "provider_cost_not_reported"})
        result["last_retry_at"] = datetime.now(timezone.utc).isoformat()
        return result
    finally:
        if owned:
            await client.client.aclose()
