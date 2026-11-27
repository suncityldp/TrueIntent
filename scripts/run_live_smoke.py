"""Run one local end-to-end experiment and verify the saved replay."""

import argparse
import json
from pathlib import Path

import httpx


parser = argparse.ArgumentParser()
parser.add_argument("--api", default="http://127.0.0.1:8000/api")
API = parser.parse_args().api.rstrip("/")
payload = {
    "product": {
        "title": "家用空气净化器",
        "brand": "演示品牌",
        "description": "适用 30 平方米房间，CADR 300 立方米每小时，滤芯需定期更换。",
        "final_price": 899,
        "benefits": "提供一年保修。",
    },
    "variants": [
        {"id": "a", "name": "性能表述", "copy": "CADR 300，适合 30 平方米房间；售价 899 元。"},
        {"id": "b", "name": "使用表述", "copy": "让 30 平方米房间的空气更清新；售价 899 元。"},
    ],
    "personas": [{"id": "p1", "segment": "小户型家庭", "need": "想改善卧室空气", "budget": 1000, "concern": "滤芯成本", "weight": 1}],
    "provider": {
        "base_url": "http://127.0.0.1:1235/v1",
        "chat_model": "qwen3.8-27b-gsq-rco",
        "embedding_model": "text-embedding-nomic-embed-text-v1.5",
        "embedding_prefix": "classification: ",
        "temperature": 0.7,
    },
    "seed": 42,
}

with httpx.Client(timeout=360) as client:
    created = client.post(f"{API}/experiments", json=payload)
    created.raise_for_status()
    result = created.json()
    stored = client.get(f"{API}/experiments/{result['id']}")
    stored.raise_for_status()
    replayed = client.post(f"{API}/experiments/{result['id']}/replay")
    replayed.raise_for_status()

saved = stored.json()
replay = replayed.json()
assert saved["summary"] == replay["summary"]
assert saved["records"] == result["records"]
assert len(result["records"]) == 2
assert all(row["status"] == "ok" for row in result["records"])
assert all(len(row["response_embedding"]) > 0 for row in result["records"])
assert result["summary"]["paired_persona_count"] == 1

report = {
    "experiment_id": result["id"],
    "created_at": result["created_at"],
    "chat_model": result["chat_model"],
    "embedding_model": result["embedding_model"],
    "input": result["input"],
    "record_statuses": [row["status"] for row in result["records"]],
    "finish_reasons": [row["raw_model_response"]["choices"][0]["finish_reason"] for row in result["records"]],
    "token_usage": [row["raw_model_response"].get("usage") for row in result["records"]],
    "embedding_dimensions": [len(row["response_embedding"]) for row in result["records"]],
    "paired_persona_count": result["summary"]["paired_persona_count"],
    "variant_scores": {row["id"]: row["expected_intent_score"] for row in result["summary"]["variants"]},
    "replay_matches_saved_summary": saved["summary"] == replay["summary"],
    "ssr_algorithm_version": result["ssr_algorithm_version"],
    "scope": "Engineering smoke test with fictional materials; no behavioral validity claim.",
}
path = Path("data/live-smoke.json")
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"experiment_id": report["experiment_id"], "record_statuses": report["record_statuses"], "variant_scores": report["variant_scores"], "replay_matches_saved_summary": report["replay_matches_saved_summary"]}, ensure_ascii=True))
