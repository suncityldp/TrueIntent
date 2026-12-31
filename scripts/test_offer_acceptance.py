"""Keep the original validation sets as regression tests after unblinding."""

import json

import verify_offer_check as metrics
from trueintent.offer_terms import parse_offers

DATA = metrics.ROOT / "examples" / "offer-check"


def test_customer_outcomes_and_revision_coverage(tmp_path):
    samples = DATA / "holdout"
    out = tmp_path / "acceptance"
    results = metrics.run(samples / "inputs.json", samples / "gold.json", out)
    assert sum(x["methods"]["new"]["pages"] for x in results.values()) == 72
    for suite in results.values():
        r = suite["methods"]["new"]
        assert r["correct_decisions"] == r["pages"], r["failure_ids"]
        assert r["exact_positive_pages"] == r["positive_pages"]
        assert r["profiles"]["fp"] == r["profiles"]["fn"] == 0
        assert r["worst_correct"] == r["positive_pages"]
    gold = metrics.index(samples / "gold.json")
    for key, item in json.loads(
        (out / "predictions.json").read_text(encoding="utf8")
    ).items():
        truth = gold[key]
        complete = (
            set(truth["applicable"]) <= metrics.observations(item["input"]).keys()
        )
        expected = truth["decision"] == "understated" and complete
        assert bool(item["new"]["repair"]) == expected, key
        if expected:
            assert metrics.strict_repair(item, truth), key
        if truth["decision"] != "inconclusive":
            target = {
                p: v for p, v in truth["promised_by_profile"].items() if v is not None
            }
            assert item["new"]["promised_by_profile"] == target, key


def test_adversarial_price_roles():
    raw = json.loads((DATA / "field-inputs.json").read_text(encoding="utf8"))
    assert len(raw["cases"]) == 22
    checked = 0
    for item in raw["cases"]:
        outcome = parse_offers(item["text"])
        expected = item["expected_cny"]
        # The original F10 fixture omitted the member who still qualified.
        # Preserve the original, reconstruct both qualifying states from the stated condition.
        if item["id"] == "F10":
            expected = [899 if p.endswith("01") else 1099 for p in raw["states"]]
        if expected is None:
            assert outcome["unresolved"] and not outcome["promised_by_profile"], item[
                "id"
            ]
        elif not outcome["unresolved"]:
            prices = {
                p: 100 * v
                for p, v in zip(raw["states"], expected, strict=True)
                if v is not None
            }
            assert outcome["promised_by_profile"] == prices, item["id"]
            checked += 1
    assert checked >= 14
