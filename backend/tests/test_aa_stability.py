import json
from pathlib import Path

from marketbench.models import SimulationResponse
from marketbench.runner import run as real_run
from scripts import evaluate_aa_stability as aa


class FixedClient:
    async def chat(self, system, user):
        response = SimulationResponse(
            natural_response="我会进一步了解，但还没决定购买。", selected_action="继续了解",
            recognized_benefits=[], misunderstood_benefits=[], purchase_motives=[],
            purchase_barriers=[], additional_information_needed=[],
        )
        return response, {"usage": {"prompt_tokens": 20, "completion_tokens": 10}}

    async def embed(self, texts):
        return [[1.0, (len(text) % 7) / 10] for text in texts]


def test_aa_study_saves_and_reuses_same_copy_runs(tmp_path, monkeypatch):
    original = Path(__file__).resolve().parents[2] / "reports" / "aa-stability-protocol.json"
    protocol = json.loads(original.read_text(encoding="utf-8"))
    protocol["calls_file"] = str(tmp_path / "calls.jsonl")
    protocol["report_file"] = str(tmp_path / "report.json")
    frozen = tmp_path / "protocol.json"
    frozen.write_text(json.dumps(protocol, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(aa, "PROTOCOL", frozen)

    async def fake_run(experiment):
        return await real_run(experiment, FixedClient())

    monkeypatch.setattr(aa, "run", fake_run)
    aa.main()
    first = (tmp_path / "calls.jsonl").read_bytes()
    aa.main()
    assert (tmp_path / "calls.jsonl").read_bytes() == first
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["evaluation_status"] == "exploratory_aa_complete"
    assert report["complete_paired_runs"] == len(protocol["seeds"])
    assert report["resource_usage"]["chat_calls_succeeded"] == protocol["planned_chat_calls"]
    assert report["summary"]["mean_signed_expected_intent_score_difference"] == 0
    assert report["summary"]["selected_action_agreement"] == 1


def test_semantic_equivalence_control_changes_only_visible_copy(tmp_path, monkeypatch):
    original = Path(__file__).resolve().parents[2] / "reports" / "semantic-equivalence-protocol.json"
    protocol = json.loads(original.read_text(encoding="utf-8"))
    protocol["calls_file"] = str(tmp_path / "semantic-calls.jsonl")
    protocol["report_file"] = str(tmp_path / "semantic-report.json")
    frozen = tmp_path / "semantic-protocol.json"
    frozen.write_text(json.dumps(protocol, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(aa, "PROTOCOL", frozen)

    async def fake_run(experiment):
        return await real_run(experiment, FixedClient())

    monkeypatch.setattr(aa, "run", fake_run)
    aa.main()
    first = (tmp_path / "semantic-calls.jsonl").read_bytes()
    aa.main()
    assert (tmp_path / "semantic-calls.jsonl").read_bytes() == first
    report = json.loads((tmp_path / "semantic-report.json").read_text(encoding="utf-8"))
    assert report["copy_relation"] == "semantic_equivalent_candidate"
    assert report["evaluation_status"] == "exploratory_semantic_equivalence_complete"
    assert report["resource_usage"]["chat_calls_succeeded"] == protocol["planned_chat_calls"]
    records = json.loads(first.splitlines()[0])["result"]["records"]
    pair = {record["variant_id"]: json.loads(record["prompt"]) for record in records if record["persona_id"] == "p1"}
    assert pair["A"]["当前看到的营销方案"] != pair["B"]["当前看到的营销方案"]
    assert {key: value for key, value in pair["A"].items() if key != "当前看到的营销方案"} == {key: value for key, value in pair["B"].items() if key != "当前看到的营销方案"}
