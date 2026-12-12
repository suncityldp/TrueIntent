"""Compare checkouts using the same PYTHONPATH=backend and this file. No network or cache."""

import asyncio
import hashlib
import json
from statistics import median
from time import perf_counter

from trueintent.models import ExperimentInput
from trueintent.runner import run


class LatencyFixture:
    def __init__(self, mixed):
        self.mixed = mixed
        self.calls = self.active = self.peak = 0

    async def chat_json_raw(self, system, prompt, **kwargs):
        slow = self.mixed and self.calls % 4 == 0
        self.calls += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(0.080 if slow else 0.010)
        self.active -= 1
        return {"preferred_label": "neither", "score_jia": 3, "score_yi": 3}, {}, False


async def main():
    experiment = ExperimentInput.model_validate(
        {
            "product": {
                "title": "空调",
                "brand": "样例",
                "description": "卧室空调",
                "final_price": 2300,
                "benefits": "送装",
            },
            "variants": [{"id": v, "name": v, "copy": "免费安装"} for v in "AB"],
            "personas": [
                {
                    "id": str(i),
                    "need": "换新空调",
                    "concern": "安装费",
                    "weight": 1.0,
                    "budget": 2500,
                    "segment": str(i % 4),
                }
                for i in range(48)
            ],
            "provider": {
                "base_url": "http://mock.local/v1",
                "chat_model": "mock",
                "max_concurrency": 4,
                "scoring_mode": "direct_likert",
            },
            "evaluation_protocol": "counterbalanced_pairwise",
        }
    )
    for mixed in [False, True]:
        times = []
        for _ in range(6):
            client = LatencyFixture(mixed)
            start = perf_counter()
            result = await run(experiment, client)
            times.append(perf_counter() - start)
            assert client.peak == 4 and client.calls == result["resource_usage"]["chat_calls_succeeded"] == 48
            digest = hashlib.sha256(json.dumps(result["pairwise_summary"], sort_keys=True).encode()).hexdigest()
        print("mixed" if mixed else "uniform", round(median(times[1:]), 4), digest)


if __name__ == "__main__":
    asyncio.run(main())
