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
from .models import ExperimentInput, Provider
from .provider import ModelClient, ModelResponseError
from .ssr import (
    ALGORITHM_VERSION_BY_ANCHOR,
    anchor_sets_for,
    diagnose_ssr_run,
    measurement_target_for,
    role_prompt_prefix_for,
    score,
)
from .uncertainty import estimate_panel_uncertainty


SYSTEM = "你是独立的中国电商消费者。只根据提供的个人需求、预算、商品事实及当前看到的方案作出反应。不要假设未给出的补贴资格或额外优惠。只返回 JSON 对象，字段为 natural_response、selected_action、recognized_benefits、misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。除 selected_action 和 natural_response 外，其余字段均为字符串数组。selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。natural_response 用第一人称自然表达是否愿意购买及原因，不要直接输出 1～5 分。"
PROMPT_VERSION = "zh-consumer-stimulus-v2"
CACHE_KEY_VERSION = "consumer-model-request-v1"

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
    return "ssr"


def direct_likert_ssr(response_dict: dict, anchor_version: str) -> dict:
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


def system_prompt_for(anchor_version: str, *, direct_likert: bool = False, enable_vision: bool = False) -> str:
    prefix = role_prompt_prefix_for(anchor_version)
    if not prefix and not direct_likert and not enable_vision:
        return SYSTEM
    base = (
        f"{prefix} 不要假设未给出的额外优惠或隐性条件。"
        if prefix
        else "你是独立的中国电商消费者。只根据提供的个人需求、预算、商品事实及当前看到的方案作出反应。不要假设未给出的补贴资格或额外优惠。"
    )
    vision_clause = (
        "如果附带了商品图片或营销海报，请同时结合图片里的排版、视觉信任感、价格突出度与图文一致性作出真实判断。"
        if enable_vision
        else ""
    )
    if direct_likert:
        return (
            f"{base}{vision_clause}"
            "只返回 JSON 对象，字段为 natural_response、selected_action、direct_intent_score、recognized_benefits、"
            "misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。"
            "direct_intent_score 必须是 1 到 5 的整数（1=明确拒绝，2=大概率不会，3=犹豫中立，4=大概率会，5=非常确定立刻行动）。"
            "selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。"
        )
    return (
        f"{base}{vision_clause}"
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
) -> str:
    basis = {
        "version": CACHE_KEY_VERSION,
        "input_snapshot_sha256": input_sha256,
        "persona_id": persona_id,
        "variant_id": variant_id,
        "base_url": provider.base_url.rstrip("/"),
        "model": provider.chat_model,
        "temperature": provider.temperature,
        "prompt_version": PROMPT_VERSION,
        "system": system_prompt,
        "user": prompt,
    }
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
        variants.append({
            "id": variant.id,
            "name": variant.name,
            "intent_distribution": distribution,
            "expected_intent_score": sum((i + 1) * value for i, value in enumerate(distribution)) if distribution else None,
            "top_two_box_probability": sum(distribution[3:]) if distribution else None,
            "barriers": [list(pair) for pair in barriers.most_common(5)],
            "valid_count": sum((p.id, variant.id) in valid for p in experiment.personas),
        })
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
    winner_votes: Counter[str] = Counter()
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
        if leader:
            winner_votes[leader["id"]] += 1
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

    total_voting = sum(winner_votes.values())
    if total_voting == 0:
        return {
            "model_count": len(per_model),
            "models": [m["label"] for m in per_model],
            "consensus_status": "insufficient",
            "agreement_rate": 0.0,
            "majority_winner_id": None,
            "winner_votes": {},
            "per_model": per_model,
            "consensus_summary": "多模型评委团未能产生有效配对得分。",
        }

    majority_winner_id, majority_count = winner_votes.most_common(1)[0]
    agreement_rate = majority_count / total_voting
    max_delta = max((m["top_delta"] or 0.0) for m in per_model)
    if agreement_rate == 1.0:
        status = "high_consensus"
        summary_text = f"{total_voting}/{total_voting} 个评委模型一致支持方案 {majority_winner_id}，跨模型结论稳定。"
    elif agreement_rate >= 0.67 or max_delta < 0.12:
        status = "mixed"
        summary_text = (
            f"{majority_count}/{total_voting} 个评委模型支持方案 {majority_winner_id}，"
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
    ids = []
    for mid in (experiment.product.image_material_id, variant.image_material_id):
        if mid and mid not in ids:
            ids.append(mid)
    urls: list[str] = []
    for mid in ids:
        raw = storage.get_material_raw(mid)
        if raw is None:
            raise ValueError(f"引用的商品图片素材不存在：{mid}")
        content, mime = raw
        urls.append(f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}")
    return urls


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
    run_id = str(uuid4())
    if public_input is None:
        public_input = sanitize_public_input(experiment)
    input_hash = input_snapshot_sha256(public_input)
    scoring_mode = effective_scoring_mode(experiment.provider)
    use_direct = scoring_mode == "direct_likert"
    system_prompt = system_prompt_for(
        experiment.anchor_version,
        direct_likert=use_direct,
        enable_vision=experiment.provider.enable_vision,
    )
    sequence = [(persona, variant) for persona in experiment.personas for variant in experiment.variants]
    random.Random(experiment.seed).shuffle(sequence)
    records = list(previous_records or [])
    for record in records:
        if "model_response_cache_key" in record:
            expected = response_cache_key(
                input_hash, experiment.provider, record["persona_id"], record["variant_id"], record["prompt"],
                system_prompt=system_prompt,
            )
            if record.get("model_response_cache_key_version") != CACHE_KEY_VERSION or record["model_response_cache_key"] != expected:
                raise ValueError("已保存消费者响应的模型请求缓存键与本次输入不一致")
    completed = {(record["persona_id"], record["variant_id"]) for record in records}

    # Pre-resolve vision images per variant so missing material fails fast before calls
    vision_urls_by_variant = {v.id: _load_vision_data_urls(experiment, v) for v in experiment.variants}

    async def simulate_one(persona, variant):
        product_facts = experiment.product.model_dump(exclude={"image_material_id"})
        if variant.offer is not None:
            product_facts.update(variant.offer.model_dump())
        prompt = json.dumps({
            "消费者": persona.model_dump(exclude={"weight", "provenance"}),
            "商品事实": product_facts,
            "当前看到的营销方案": variant.marketing_copy,
        }, ensure_ascii=False)
        image_urls = vision_urls_by_variant.get(variant.id) or []
        record = {
            "persona_id": persona.id,
            "variant_id": variant.id,
            "status": "ok",
            "prompt": prompt,
            "model_response_cache_key_version": CACHE_KEY_VERSION,
            "model_response_cache_key": response_cache_key(
                input_hash, experiment.provider, persona.id, variant.id, prompt, system_prompt=system_prompt
            ),
            "response_origin": "new_model_call",
        }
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
            record["chat_usage"] = raw.get("usage")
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
        return record

    pending = [(persona, variant) for persona, variant in sequence if (persona.id, variant.id) not in completed]
    owned = client is None
    if owned:
        client = ModelClient(experiment.provider)
    try:
        for start in range(0, len(pending), experiment.provider.max_concurrency):
            if cancel_check is not None:
                await cancel_check()
            batch = pending[start:start + experiment.provider.max_concurrency]
            tasks = [asyncio.create_task(simulate_one(persona, variant)) for persona, variant in batch]
            try:
                for finished in asyncio.as_completed(tasks):
                    record = await finished
                    records.append(record)
                    if progress is not None:
                        await progress(record)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

        if cancel_check is not None:
            await cancel_check()
        successful = [r for r in records if r["status"] == "ok"]
        embedding_latency_seconds = 0.0
        embedding_input_count = 0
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
            embedding_inputs = texts + [anchor for anchor_set in anchor_sets for anchor in anchor_set]
            started = time.perf_counter()
            vectors = await client.embed(embedding_inputs)
            embedding_latency_seconds = time.perf_counter() - started
            embedding_input_count = len(embedding_inputs)
            anchor_vectors = [vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
            for record, vector in zip(successful, vectors[:len(texts)]):
                record["response_embedding"] = vector
                record["ssr"] = score(
                    vector,
                    anchor_vectors,
                    temperature=experiment.ssr_temperature,
                    anchor_set_version=experiment.anchor_version,
                )
            if cancel_check is not None:
                await cancel_check()
            ssr_diagnostics = diagnose_ssr_run(vectors[:len(texts)], anchor_vectors)
        else:
            anchor_vectors = []
            ssr_diagnostics = None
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
                "chat_calls_attempted": len(records),
                "chat_calls_succeeded": len(successful),
                "chat_cache_hits": getattr(client, "chat_cache_hits", 0),
                "chat_cache_misses": getattr(client, "chat_cache_misses", len(records)),
                "chat_usage_reported_calls": sum(isinstance(r.get("chat_usage"), dict) for r in records),
                "chat_prompt_tokens_reported": sum((r.get("chat_usage") or {}).get("prompt_tokens", 0) for r in records),
                "chat_completion_tokens_reported": sum((r.get("chat_usage") or {}).get("completion_tokens", 0) for r in records),
                "chat_latency_seconds": sum(r["chat_latency_seconds"] for r in records),
                "vision_images_sent": sum(r.get("vision_images_attached", 0) for r in records),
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
            "prompt_version": PROMPT_VERSION,
            "ssr_algorithm_version": "direct-likert-v1" if use_direct else ALGORITHM_VERSION_BY_ANCHOR[experiment.anchor_version],
            "seed": experiment.seed,
        }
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
    primary = await _run_single_model(
        experiment,
        client,
        previous_records=previous_records,
        progress=progress,
        cancel_check=cancel_check,
        public_input=public_input,
    )
    primary_key = (experiment.provider.base_url.rstrip("/"), experiment.provider.chat_model.strip())
    committee_specs: list[tuple[Provider, str | None]] = []
    seen_keys = {primary_key}

    # Same-endpoint additional chat models
    for model_name in experiment.provider.committee_chat_models:
        clean = model_name.strip()
        key = (experiment.provider.base_url.rstrip("/"), clean)
        if clean and key not in seen_keys:
            seen_keys.add(key)
            member_provider = experiment.provider.model_copy(
                update={"chat_model": clean, "committee_chat_models": [], "committee_endpoints": []}
            )
            committee_specs.append((member_provider, None))

    # Cross-endpoint additional chat models (e.g. local LM Studio + cloud DeepSeek/OpenAI)
    for ep in experiment.provider.committee_endpoints:
        ep_url = ep.base_url.strip().rstrip("/")
        ep_model = ep.chat_model.strip()
        key = (ep_url, ep_model)
        if ep_url and ep_model and key not in seen_keys:
            seen_keys.add(key)
            # Keep the primary embedding endpoint/key intact so SSR stays comparable across models
            primary_embed_url = experiment.provider.embedding_base_url or experiment.provider.base_url
            primary_embed_key = experiment.provider.embedding_api_key or experiment.provider.api_key
            member_provider = experiment.provider.model_copy(
                update={
                    "base_url": ep_url,
                    "chat_model": ep_model,
                    "api_key": ep.api_key,
                    "temperature": ep.temperature if ep.temperature is not None else experiment.provider.temperature,
                    "embedding_base_url": primary_embed_url,
                    "embedding_api_key": primary_embed_key,
                    "committee_chat_models": [],
                    "committee_endpoints": [],
                }
            )
            committee_specs.append((member_provider, ep.label.strip() or None))

    if not committee_specs:
        return primary

    members = [primary]
    for member_provider, member_label in committee_specs:
        if cancel_check is not None:
            await cancel_check()
        member_exp = experiment.model_copy(update={"provider": member_provider})
        member_client = committee_client_factory(member_provider) if committee_client_factory is not None else None
        member_result = await _run_single_model(
            member_exp,
            member_client,
            cancel_check=cancel_check,
            member_label=member_label,
        )
        members.append(member_result)
    primary["committee"] = summarize_committee(members)
    return primary


async def retry_failed(original: dict, provider: Provider, client: ModelClient | None = None) -> dict:
    saved_provider = Provider.model_validate(original["input"]["provider"])
    if provider_public_fingerprint(saved_provider) != provider_public_fingerprint(provider):
        raise RetryInputError("重跑须使用原实验的模型、接口及采样参数")
    failed = [record for record in original["records"] if record["status"] == "failed"]
    if not failed:
        raise RetryInputError("实验没有失败的消费者子任务")
    attempted = original.get("resource_usage", {}).get("chat_calls_attempted", len(original["records"]))
    if provider.call_budget is not None and attempted + len(failed) > provider.call_budget:
        raise RetryInputError(f"重跑后预计 {attempted + len(failed)} 次聊天调用超过预算 {provider.call_budget} 次")
    input_hash = original.get("input_snapshot_sha256") or input_snapshot_sha256(original["input"])
    anchor_version = original["input"].get("anchor_version", "zh-v0.1")
    ssr_temperature = float(original["input"].get("ssr_temperature", 1.0))
    use_direct = effective_scoring_mode(provider) == "direct_likert"
    system_prompt = system_prompt_for(anchor_version, direct_likert=use_direct, enable_vision=provider.enable_vision)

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
                system_prompt=system_prompt,
            )
            if "model_response_cache_key" in record:
                if record.get("model_response_cache_key_version") != CACHE_KEY_VERSION or record["model_response_cache_key"] != cache_key:
                    raise RetryInputError("失败响应的模型请求缓存键与原实验输入不一致")
            current.update(status="ok", attempts=attempts, model_response_cache_key_version=CACHE_KEY_VERSION,
                           model_response_cache_key=cache_key, response_origin="new_model_call")
            started = time.perf_counter()
            try:
                response, raw = await client.chat(system_prompt, record["prompt"])
                current["response"] = response.model_dump()
                current["raw_model_response"] = raw
                current["chat_usage"] = raw.get("usage")
            except (httpx.HTTPError, ValueError, KeyError, IndexError, ValidationError) as exc:
                current["status"] = "failed"
                current["error"] = str(exc)
                if isinstance(exc, ModelResponseError):
                    current["raw_model_response"] = exc.raw
                    current["chat_usage"] = exc.raw.get("usage")
            current["chat_latency_seconds"] = time.perf_counter() - started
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

        result["summary"] = summarize(result["records"], ExperimentInput.model_validate(result["input"]))
        if "resource_usage" in result:
            usage = result["resource_usage"]
            usage["chat_calls_attempted"] += len(retried)
            usage["chat_calls_succeeded"] += len(recovered)
            usage["chat_usage_reported_calls"] += sum(isinstance(record.get("chat_usage"), dict) for record in retried)
            usage["chat_prompt_tokens_reported"] += sum((record.get("chat_usage") or {}).get("prompt_tokens", 0) for record in retried)
            usage["chat_completion_tokens_reported"] += sum((record.get("chat_usage") or {}).get("completion_tokens", 0) for record in retried)
            usage["chat_latency_seconds"] += sum(record["chat_latency_seconds"] for record in retried)
            usage["embedding_calls"] += 0 if use_direct else int(bool(recovered))
            usage["embedding_input_count"] += embedding_inputs
            usage["embedding_latency_seconds"] += embedding_latency
        result["retry_count"] = result.get("retry_count", 0) + 1
        result["input_snapshot_sha256"] = input_hash
        result.setdefault("cost", {"amount": None, "currency": None, "status": "provider_cost_not_reported"})
        result["last_retry_at"] = datetime.now(timezone.utc).isoformat()
        return result
    finally:
        if owned:
            await client.client.aclose()
