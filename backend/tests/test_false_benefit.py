import json
from pathlib import Path

from marketbench.models import SimulationResponse
from marketbench.runner import run as real_run
from scripts import evaluate_false_benefit as benefit_control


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


def test_false_benefit_control_changes_only_marketing_copy_and_reuses_checkpoint(tmp_path, monkeypatch):
    original = Path(__file__).resolve().parents[2] / "reports" / "false-benefit-protocol.json"
    protocol = json.loads(original.read_text(encoding="utf-8"))
    protocol["seeds"] = [101]
    protocol["calls_file"] = str(tmp_path / "calls.jsonl")
    protocol["report_file"] = str(tmp_path / "report.json")
    frozen = tmp_path / "protocol.json"
    frozen.write_text(json.dumps(protocol, ensure_ascii=False), encoding="utf-8")

    async def fake_run(experiment):
        return await real_run(experiment, FixedClient())

    monkeypatch.setattr(benefit_control, "run", fake_run)
    benefit_control.main(frozen)
    first = (tmp_path / "calls.jsonl").read_bytes()
    benefit_control.main(frozen)
    assert (tmp_path / "calls.jsonl").read_bytes() == first
    records = json.loads(first.splitlines()[0])["result"]["records"]
    pair = {record["variant_id"]: json.loads(record["prompt"]) for record in records if record["persona_id"] == "p1"}
    assert pair["A"]["当前看到的营销方案"] != pair["B"]["当前看到的营销方案"]
    pair["A"].pop("当前看到的营销方案")
    pair["B"].pop("当前看到的营销方案")
    assert pair["A"] == pair["B"]
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["resource_usage"]["chat_calls_succeeded"] == 6
    assert report["mean_false_minus_factual_expected_intent"] == 0
