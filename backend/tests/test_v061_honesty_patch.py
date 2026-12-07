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
