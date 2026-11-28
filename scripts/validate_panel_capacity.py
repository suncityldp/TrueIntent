"""Exercise the configured 40 × 8 panel limit without external model calls."""

import asyncio
import gc
import json
import tempfile
import time
from pathlib import Path

from pydantic import ValidationError

from marketbench import runs, storage
from marketbench.models import ExperimentInput, SimulationResponse


REPORT = Path("reports/panel-capacity-40x8.json")


class DeterministicClient:
    async def chat(self, system, user):
        prompt = json.loads(user)
        response = SimulationResponse(
            natural_response=f"我会比较{prompt['消费者']['id']}看到的{prompt['当前看到的营销方案']}。",
            selected_action="比价",
            recognized_benefits=[],
            misunderstood_benefits=[],
            purchase_motives=[],
            purchase_barriers=["需要比较"],
            additional_information_needed=[],
        )
        return response, {"choices": [{"message": {"content": response.model_dump_json()}}], "usage": {"prompt_tokens": 100, "completion_tokens": 40}}

    async def embed(self, texts):
        return [[1.0, (sum(map(ord, text)) % 17 + 1) / 17] for text in texts]


def main():
    payload = {
        "product": {"title": "容量验证空调", "description": "隔离测试商品", "final_price": 2999, "benefits": "免费送装"},
        "variants": [{"id": f"v{i}", "name": f"方案{i}", "copy": f"方案{i}：2999 元，免费送装"} for i in range(8)],
        "personas": [{"id": f"p{i}", "segment": "合成测试", "need": "更换空调", "budget": 3500, "weight": 1} for i in range(40)],
        "provider": {"base_url": "http://127.0.0.1:9/v1", "chat_model": "deterministic-fake", "embedding_model": "deterministic-fake"},
    }
    experiment = ExperimentInput.model_validate(payload)
    for field, extra in (("variants", {"id": "v8", "name": "超限方案", "copy": "超限"}), ("personas", {"id": "p40", "segment": "合成测试", "need": "更换空调", "budget": 3500, "weight": 1})):
        oversized = {**payload, field: payload[field] + [extra]}
        try:
            ExperimentInput.model_validate(oversized)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"{field} 超限未被拒绝")

    capacity_dir = Path("data/capacity")
    capacity_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="panel-40x8-", dir=capacity_dir) as temp:
        storage.DB_PATH = Path(temp) / "capacity.sqlite3"
        runs.launch = lambda *args, **kwargs: None
        started = time.perf_counter()
        created = runs.create(experiment)
        asyncio.run(runs.execute(created["id"], experiment.provider, DeterministicClient(), claimed=True))
        elapsed = time.perf_counter() - started
        snapshot = storage.get_run(created["id"])
        result = storage.get(created["id"])
        if snapshot["status"] != "completed" or snapshot["completed"] != 320 or snapshot["total"] != 320:
            raise AssertionError("容量验证任务未完成 320 条子任务")
        if len(result["records"]) != 320 or result["summary"]["paired_persona_count"] != 40:
            raise AssertionError("容量验证结果未保留 40 位消费者完整配对")
        if result["resource_usage"]["chat_calls_attempted"] != 320 or result["resource_usage"]["embedding_input_count"] != 330:
            raise AssertionError("容量验证资源用量不符合计划")
        report = {
            "evaluation_status": "synthetic_engineering_capacity_check",
            "personas": 40,
            "variants": 8,
            "planned_chat_calls": 320,
            "persisted_records": snapshot["completed"],
            "paired_personas": result["summary"]["paired_persona_count"],
            "failed_records": sum(record["status"] != "ok" for record in result["records"]),
            "embedding_input_count": result["resource_usage"]["embedding_input_count"],
            "elapsed_seconds": elapsed,
            "sqlite_bytes": storage.DB_PATH.stat().st_size,
            "one_more_persona_rejected": True,
            "one_more_variant_rejected": True,
            "scope": "Deterministic fake chat and embedding calls; measures local task persistence, aggregation and SQLite size at the configured input limit, not LLM throughput or real consumer accuracy.",
        }
        gc.collect()
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
