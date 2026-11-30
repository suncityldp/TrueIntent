import asyncio
import hashlib
import json
import random
import time
from copy import deepcopy
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from pydantic import ValidationError

from .models import ExperimentInput, Provider
from .provider import ModelClient, ModelResponseError
from .ssr import ALGORITHM_VERSION_BY_ANCHOR, anchor_sets_for, diagnose_ssr_run, score


SYSTEM = "你是独立的中国电商消费者。只根据提供的个人需求、预算、商品事实及当前看到的方案作出反应。不要假设未给出的补贴资格或额外优惠。只返回 JSON 对象，字段为 natural_response、selected_action、recognized_benefits、misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。除 selected_action 和 natural_response 外，其余字段均为字符串数组。selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。natural_response 用第一人称自然表达是否愿意购买及原因，不要直接输出 1～5 分。"
PROMPT_VERSION = "zh-consumer-stimulus-v2"
CACHE_KEY_VERSION = "consumer-model-request-v1"


def input_snapshot_sha256(public_input: dict) -> str:
    encoded = json.dumps(public_input, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def response_cache_key(input_sha256: str, provider: Provider, persona_id: str, variant_id: str, prompt: str) -> str:
    basis = {
        "version": CACHE_KEY_VERSION,
        "input_snapshot_sha256": input_sha256,
        "persona_id": persona_id,
        "variant_id": variant_id,
        "base_url": provider.base_url.rstrip("/"),
        "model": provider.chat_model,
        "temperature": provider.temperature,
        "prompt_version": PROMPT_VERSION,
        "system": SYSTEM,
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
        "status": "exploratory",
        "measurement_target": "购买意向",
    }


async def run(experiment: ExperimentInput, client: ModelClient | None = None, *, previous_records: list[dict] | None = None, progress=None, cancel_check=None, public_input: dict | None = None) -> dict:
    run_id = str(uuid4())
    if public_input is None:
        public_input = experiment.model_dump(exclude={"provider": {"api_key", "embedding_api_key"}}, by_alias=True)
    input_hash = input_snapshot_sha256(public_input)
    sequence = [(persona, variant) for persona in experiment.personas for variant in experiment.variants]
    random.Random(experiment.seed).shuffle(sequence)
    records = list(previous_records or [])
    for record in records:
        if "model_response_cache_key" in record:
            expected = response_cache_key(input_hash, experiment.provider, record["persona_id"], record["variant_id"], record["prompt"])
            if record.get("model_response_cache_key_version") != CACHE_KEY_VERSION or record["model_response_cache_key"] != expected:
                raise ValueError("已保存消费者响应的模型请求缓存键与本次输入不一致")
    completed = {(record["persona_id"], record["variant_id"]) for record in records}

    async def simulate_one(persona, variant):
        product_facts = experiment.product.model_dump()
        if variant.offer is not None:
            product_facts.update(variant.offer.model_dump())
        prompt = json.dumps({
            "消费者": persona.model_dump(exclude={"weight", "provenance"}),
            "商品事实": product_facts,
            "当前看到的营销方案": variant.marketing_copy,
        }, ensure_ascii=False)
        record = {"persona_id": persona.id, "variant_id": variant.id, "status": "ok", "prompt": prompt,
                  "model_response_cache_key_version": CACHE_KEY_VERSION,
                  "model_response_cache_key": response_cache_key(input_hash, experiment.provider, persona.id, variant.id, prompt),
                  "response_origin": "new_model_call"}
        started = time.perf_counter()
        try:
            response, raw = await client.chat(SYSTEM, prompt)
            record["response"] = response.model_dump()
            record["raw_model_response"] = raw
            record["chat_usage"] = raw.get("usage")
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
        anchor_sets = anchor_sets_for(experiment.anchor_version)
        if successful:
            texts = [r["response"]["natural_response"] for r in successful]
            embedding_inputs = texts + [anchor for anchor_set in anchor_sets for anchor in anchor_set]
            started = time.perf_counter()
            vectors = await client.embed(embedding_inputs)
            embedding_latency_seconds = time.perf_counter() - started
            embedding_input_count = len(embedding_inputs)
            anchor_vectors = [vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(anchor_sets))]
            for record, vector in zip(successful, vectors[:len(texts)]):
                record["response_embedding"] = vector
                record["ssr"] = score(vector, anchor_vectors, anchor_set_version=experiment.anchor_version)
            if cancel_check is not None:
                await cancel_check()
            ssr_diagnostics = diagnose_ssr_run(vectors[:len(texts)], anchor_vectors)
        else:
            anchor_vectors = []
            ssr_diagnostics = None
        return {
            "id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "input": public_input,
            "input_snapshot_sha256": input_hash,
            "records": records,
            "anchor_vectors": anchor_vectors,
            "ssr_diagnostics": ssr_diagnostics,
            "summary": summarize(records, experiment),
            "resource_usage": {
                "chat_calls_attempted": len(records),
                "chat_calls_succeeded": len(successful),
                "chat_usage_reported_calls": sum(isinstance(r.get("chat_usage"), dict) for r in records),
                "chat_prompt_tokens_reported": sum((r.get("chat_usage") or {}).get("prompt_tokens", 0) for r in records),
                "chat_completion_tokens_reported": sum((r.get("chat_usage") or {}).get("completion_tokens", 0) for r in records),
                "chat_latency_seconds": sum(r["chat_latency_seconds"] for r in records),
                "embedding_calls": int(bool(successful)),
                "embedding_input_count": embedding_input_count,
                "embedding_latency_seconds": embedding_latency_seconds,
            },
            "cost": {"amount": None, "currency": None, "status": "provider_cost_not_reported"},
            "resumed_saved_response_count": len(previous_records or []),
            "chat_model": experiment.provider.chat_model,
            "embedding_model": experiment.provider.embedding_model,
            "prompt_version": PROMPT_VERSION,
            "ssr_algorithm_version": ALGORITHM_VERSION_BY_ANCHOR[experiment.anchor_version],
            "seed": experiment.seed,
        }
    finally:
        if owned:
            await client.client.aclose()


async def retry_failed(original: dict, provider: Provider, client: ModelClient | None = None) -> dict:
    saved_provider = Provider.model_validate(original["input"]["provider"])
    public = {"api_key", "embedding_api_key"}
    if saved_provider.model_dump(exclude=public) != provider.model_dump(exclude=public):
        raise RetryInputError("重跑须使用原实验的模型、接口及采样参数")
    failed = [record for record in original["records"] if record["status"] == "failed"]
    if not failed:
        raise RetryInputError("实验没有失败的消费者子任务")
    attempted = original.get("resource_usage", {}).get("chat_calls_attempted", len(original["records"]))
    if provider.call_budget is not None and attempted + len(failed) > provider.call_budget:
        raise RetryInputError(f"重跑后预计 {attempted + len(failed)} 次聊天调用超过预算 {provider.call_budget} 次")
    input_hash = original.get("input_snapshot_sha256") or input_snapshot_sha256(original["input"])

    result = deepcopy(original)
    owned = client is None
    if owned:
        client = ModelClient(provider)
    recovered = []
    retried = []
    try:
        for record in result["records"]:
            if record["status"] != "failed":
                continue
            previous = {key: value for key, value in record.items() if key != "attempts"}
            attempts = record.get("attempts", []) + [previous]
            current = {key: record[key] for key in ("persona_id", "variant_id", "prompt")}
            cache_key = response_cache_key(input_hash, provider, record["persona_id"], record["variant_id"], record["prompt"])
            if "model_response_cache_key" in record:
                if record.get("model_response_cache_key_version") != CACHE_KEY_VERSION or record["model_response_cache_key"] != cache_key:
                    raise RetryInputError("失败响应的模型请求缓存键与原实验输入不一致")
            current.update(status="ok", attempts=attempts, model_response_cache_key_version=CACHE_KEY_VERSION,
                           model_response_cache_key=cache_key, response_origin="new_model_call")
            started = time.perf_counter()
            try:
                response, raw = await client.chat(SYSTEM, record["prompt"])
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
        anchor_version = result["input"].get("anchor_version", "zh-v0.1")
        anchor_sets = anchor_sets_for(anchor_version)
        if recovered:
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
                record["ssr"] = score(vector, result["anchor_vectors"], anchor_set_version=anchor_version)
        if result["anchor_vectors"]:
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
            usage["embedding_calls"] += int(bool(recovered))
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
