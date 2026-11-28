import json
from pathlib import Path

from marketbench.models import SimulationResponse
from marketbench.runner import run as real_run
from scripts import evaluate_price_sensitivity as price_control


class FixedClient:
    async def chat(self, system, user):
        return SimulationResponse(
            natural_response="我会进一步了解，但还没决定购买。",
            selected_action="继续了解",
            recognized_benefits=[], misunderstood_benefits=[], purchase_motives=[],
            purchase_barriers=[], additional_information_needed=[],
        ), {"usage": {"prompt_tokens": 20, "completion_tokens": 10}}

    async def embed(self, texts):
        return [[1.0, (len(text) % 7) / 10] for text in texts]


def test_price_control_changes_only_product_price_and_reuses_checkpoints(tmp_path, monkeypatch):
    original = Path(__file__).resolve().parents[2] / "reports" / "price-sensitivity-protocol.json"
    protocol = json.loads(original.read_text(encoding="utf-8"))
    protocol["seeds"] = [101]
    protocol["calls_file"] = str(tmp_path / "calls.jsonl")
    protocol["report_file"] = str(tmp_path / "report.json")
    frozen = tmp_path / "protocol.json"
    frozen.write_text(json.dumps(protocol, ensure_ascii=False), encoding="utf-8")

    async def fake_run(experiment):
        return await real_run(experiment, FixedClient())

    monkeypatch.setattr(price_control, "run", fake_run)
    price_control.main(frozen)
    first = (tmp_path / "calls.jsonl").read_bytes()
    price_control.main(frozen)
    assert (tmp_path / "calls.jsonl").read_bytes() == first
    records = [json.loads(line) for line in first.splitlines()]
    assert len(records) == 2
    prompts = [json.loads(row["result"]["records"][0]["prompt"]) for row in records]
    assert {prompt["商品事实"]["final_price"] for prompt in prompts} == {2999, 2599}
    prompts[0]["商品事实"].pop("final_price")
    prompts[1]["商品事实"].pop("final_price")
    assert prompts[0] == prompts[1]
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["completed_runs"] == 2
    assert report["resource_usage"]["chat_calls_succeeded"] == 12
    assert report["mean_lower_minus_base"] == 0
