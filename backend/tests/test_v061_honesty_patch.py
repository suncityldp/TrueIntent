"""v0.6.1 honesty patch: stratified early-stopping order and isolation-by-default."""

from trueintent.models import Persona
from trueintent.runner import stratified_persona_order


def _panel() -> list[Persona]:
    personas = []
    for seg, count in (("学生", 6), ("家庭", 6), ("银发", 6)):
        for i in range(count):
            personas.append(Persona(id=f"{seg}-{i}", segment=seg, need="冰箱", budget=3000, weight=1.0))
    return personas


def test_stratified_order_covers_every_segment_in_first_batch():
    ordered = stratified_persona_order(_panel(), seed=7)
    assert sorted(p.id for p in ordered) == sorted(p.id for p in _panel())
    first_batch = ordered[:6]
    counts = {seg: sum(p.segment == seg for p in first_batch) for seg in ("学生", "家庭", "银发")}
    assert counts == {"学生": 2, "家庭": 2, "银发": 2}


def test_stratified_order_is_deterministic_per_seed():
    a = [p.id for p in stratified_persona_order(_panel(), seed=11)]
    b = [p.id for p in stratified_persona_order(_panel(), seed=11)]
    c = [p.id for p in stratified_persona_order(_panel(), seed=12)]
    assert a == b
    assert a != c


def test_ground_truth_isolation_auto_mode():
    from trueintent.models import ExperimentInput, GroundTruthLedger
    from trueintent.runner import is_isolated_experiment

    assert ExperimentInput.model_fields["isolate_ground_truth"].default is None
    base = {
        "product": {"title": "冰箱", "description": "一级能效", "final_price": 2999},
        "variants": [{"id": "A", "name": "A", "copy": "到手 2999"}, {"id": "B", "name": "B", "copy": "送装一体"}],
        "personas": [{"id": "p1", "segment": "家庭", "need": "换新", "budget": 3500, "weight": 1}],
        "provider": {"base_url": "http://localhost", "chat_model": "m"},
    }
    assert is_isolated_experiment(ExperimentInput.model_validate(base)) is False
    assert is_isolated_experiment(ExperimentInput.model_validate({**base, "isolate_ground_truth": True})) is True
    ledger = GroundTruthLedger(true_list_price=3299, true_net_price=2999).model_dump()
    with_ledger = {**base, "product": {**base["product"], "ground_truth_ledger": ledger}}
    assert is_isolated_experiment(ExperimentInput.model_validate(with_ledger)) is True
    assert is_isolated_experiment(ExperimentInput.model_validate({**with_ledger, "isolate_ground_truth": False})) is False


def test_direct_likert_uses_0_100_fine_score_and_breaks_ties():
    import pytest
    from trueintent.runner import direct_likert_ssr

    a = direct_likert_ssr({"direct_intent_score": 4, "intent_score_0_100": 68, "selected_action": "加购"}, "zh-v0.1")
    b = direct_likert_ssr({"direct_intent_score": 4, "intent_score_0_100": 74, "selected_action": "加购"}, "zh-v0.1")
    assert a["ssr_algorithm_version"] == "direct-likert-v1:direct_0_100_field"
    assert a["expected_intent_score"] == pytest.approx(3.72, abs=1e-6)
    assert b["expected_intent_score"] == pytest.approx(3.96, abs=1e-6)
    assert sum(a["intent_distribution"]) == pytest.approx(1.0, abs=1e-6)
    assert sum(b["intent_distribution"]) == pytest.approx(1.0, abs=1e-6)
    assert sum((i + 1) * p for i, p in enumerate(a["intent_distribution"])) == pytest.approx(3.72, abs=1e-5)
    assert b["expected_intent_score"] > a["expected_intent_score"]

    top = direct_likert_ssr({"direct_intent_score": 5, "intent_score_0_100": 100}, "zh-v0.1")
    assert top["intent_distribution"] == [0.0, 0.0, 0.0, 0.0, 1.0]
    assert top["expected_intent_score"] == 5.0


def test_direct_likert_backward_compatible_without_0_100():
    from trueintent.runner import direct_likert_ssr

    legacy = direct_likert_ssr({"direct_intent_score": 4, "selected_action": "加购"}, "zh-v0.1")
    assert legacy["ssr_algorithm_version"] == "direct-likert-v1:direct_likert_field"
    assert legacy["intent_distribution"] == [0.0, 0.0, 0.0, 1.0, 0.0]
    assert legacy["expected_intent_score"] == 4.0
    assert "intent_score_0_100" not in legacy


def test_summarize_computes_weighted_mean_intent_score_0_100():
    from trueintent.models import ExperimentInput
    from trueintent.runner import direct_likert_ssr, summarize

    exp = ExperimentInput.model_validate({
        "product": {"title": "冰箱", "description": "一级能效", "final_price": 2999},
        "variants": [{"id": "A", "name": "A", "copy": "直降"}, {"id": "B", "name": "B", "copy": "送装"}],
        "personas": [
            {"id": "p1", "segment": "家庭", "need": "换新", "budget": 3500, "weight": 1},
            {"id": "p2", "segment": "租房", "need": "省电", "budget": 2500, "weight": 3},
        ],
        "provider": {"base_url": "http://localhost", "chat_model": "m"},
    })
    resp_with = [
        ("p1", "A", {"direct_intent_score": 4, "intent_score_0_100": 80, "purchase_barriers": []}),
        ("p2", "A", {"direct_intent_score": 4, "intent_score_0_100": 60, "purchase_barriers": []}),
        ("p1", "B", {"direct_intent_score": 4, "intent_score_0_100": 72, "purchase_barriers": []}),
        ("p2", "B", {"direct_intent_score": 4, "intent_score_0_100": 76, "purchase_barriers": []}),
    ]
    records_with = [
        {"persona_id": pid, "variant_id": vid, "status": "ok", "response": r, "ssr": direct_likert_ssr(r, "zh-v0.1")}
        for pid, vid, r in resp_with
    ]
    summary_with = summarize(records_with, exp)
    assert summary_with["variants"][0]["mean_intent_score_0_100"] == 65.0  # (1*80 + 3*60) / 4
    assert summary_with["variants"][1]["mean_intent_score_0_100"] == 75.0  # (1*72 + 3*76) / 4

    records_without = [
        {
            "persona_id": r["persona_id"],
            "variant_id": r["variant_id"],
            "status": "ok",
            "response": {"direct_intent_score": 4, "purchase_barriers": []},
            "ssr": direct_likert_ssr({"direct_intent_score": 4}, "zh-v0.1"),
        }
        for r in records_with
    ]
    summary_without = summarize(records_without, exp)
    assert "mean_intent_score_0_100" not in summary_without["variants"][0]
