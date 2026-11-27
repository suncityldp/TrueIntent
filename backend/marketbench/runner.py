import json
import random
import time
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from pydantic import ValidationError

from .models import ExperimentInput
from .provider import ModelClient
from .ssr import ALGORITHM_VERSION, ANCHOR_SETS, score


SYSTEM = "你是独立的中国电商消费者。只根据提供的个人需求、预算、商品事实及当前看到的方案作出反应。不要假设未给出的补贴资格或额外优惠。只返回 JSON 对象，字段为 natural_response、selected_action、recognized_benefits、misunderstood_benefits、purchase_motives、purchase_barriers、additional_information_needed。除 selected_action 和 natural_response 外，其余字段均为字符串数组。selected_action 只能是：继续了解、点击、比价、等待、加购、结算、退出。natural_response 用第一人称自然表达是否愿意购买及原因，不要直接输出 1～5 分。"
PROMPT_VERSION = "zh-consumer-stimulus-v2"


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


async def run(experiment: ExperimentInput, client: ModelClient | None = None) -> dict:
    owned = client is None
    if owned:
        client = ModelClient(experiment.provider)
    run_id = str(uuid4())
    sequence = [(persona, variant) for persona in experiment.personas for variant in experiment.variants]
    random.Random(experiment.seed).shuffle(sequence)
    records = []
    try:
        for persona, variant in sequence:
            prompt = json.dumps({
                "消费者": persona.model_dump(exclude={"weight", "provenance"}),
                "商品事实": experiment.product.model_dump(),
                "当前看到的营销方案": variant.marketing_copy,
            }, ensure_ascii=False)
            record = {"persona_id": persona.id, "variant_id": variant.id, "status": "ok", "prompt": prompt}
            started = time.perf_counter()
            try:
                response, raw = await client.chat(SYSTEM, prompt)
                record["response"] = response.model_dump()
                record["raw_model_response"] = raw
                record["chat_usage"] = raw.get("usage")
            except (httpx.HTTPError, ValueError, KeyError, IndexError, ValidationError) as exc:
                record["status"] = "failed"
                record["error"] = str(exc)
            record["chat_latency_seconds"] = time.perf_counter() - started
            records.append(record)

        successful = [r for r in records if r["status"] == "ok"]
        embedding_latency_seconds = 0.0
        embedding_input_count = 0
        if successful:
            texts = [r["response"]["natural_response"] for r in successful]
            embedding_inputs = texts + [anchor for anchor_set in ANCHOR_SETS for anchor in anchor_set]
            started = time.perf_counter()
            vectors = await client.embed(embedding_inputs)
            embedding_latency_seconds = time.perf_counter() - started
            embedding_input_count = len(embedding_inputs)
            anchor_vectors = [vectors[len(texts) + i * 5:len(texts) + (i + 1) * 5] for i in range(len(ANCHOR_SETS))]
            for record, vector in zip(successful, vectors[:len(texts)]):
                record["response_embedding"] = vector
                record["ssr"] = score(vector, anchor_vectors)
        else:
            anchor_vectors = []
        return {
            "id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "input": experiment.model_dump(exclude={"provider": {"api_key", "embedding_api_key"}}, by_alias=True),
            "records": records,
            "anchor_vectors": anchor_vectors,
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
            "chat_model": experiment.provider.chat_model,
            "embedding_model": experiment.provider.embedding_model,
            "prompt_version": PROMPT_VERSION,
            "ssr_algorithm_version": ALGORITHM_VERSION,
            "seed": experiment.seed,
        }
    finally:
        if owned:
            await client.client.aclose()
