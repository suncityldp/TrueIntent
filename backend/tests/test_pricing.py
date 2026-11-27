from decimal import Decimal

from fastapi.testclient import TestClient

from marketbench.api import app
from marketbench.pricing import QuoteInput, quote


def test_threshold_does_not_apply_below_current_subtotal():
    result = quote(QuoteInput.model_validate({"unit_price": "899", "quantity": 1, "rules": [{"id": "full-1000", "kind": "threshold_reduction", "source_text": "满1000减100", "eligibility": "eligible", "amount": "100", "minimum_subtotal": "1000"}]}))
    assert result["status"] == "quoted"
    assert result["applied_rules"][0]["status"] == "below_amount_threshold"
    assert result["final_price"] == Decimal("899.00")
    response = TestClient(app).post("/api/promotions/quote", json={"unit_price": "899", "quantity": 1, "rules": [{"id": "full-1000", "kind": "threshold_reduction", "source_text": "满1000减100", "eligibility": "eligible", "amount": "100", "minimum_subtotal": "1000"}]})
    assert response.json()["final_price"] == "899.00"


def test_discount_sequence_caps_bundle_trade_in_and_fees():
    request = QuoteInput.model_validate({
        "unit_price": "2000", "quantity": 2, "shipping_fee": "50", "installation_fee": "100",
        "rules": [
            {"id": "instant", "kind": "instant_reduction", "source_text": "立减100", "eligibility": "eligible", "amount": "100"},
            {"id": "percent", "kind": "percentage", "source_text": "九折最高减200", "eligibility": "eligible", "rate": "0.10", "cap": "200"},
            {"id": "coupon", "kind": "coupon", "source_text": "50元券", "eligibility": "eligible", "amount": "50"},
            {"id": "subsidy", "kind": "subsidy", "source_text": "补贴300封顶200", "eligibility": "eligible", "amount": "300", "cap": "200"},
            {"id": "bundle", "kind": "bundle", "source_text": "两件减150", "eligibility": "eligible", "amount": "150", "minimum_quantity": 2},
            {"id": "trade", "kind": "trade_in", "source_text": "旧机抵200", "eligibility": "eligible", "amount": "200"},
        ],
    })
    result = quote(request)
    assert [item["discount"] for item in result["applied_rules"]] == [100, 200, 50, 200, 150, 200]
    assert result["discounted_merchandise"] == Decimal("3100.00")
    assert result["final_price"] == Decimal("3250.00")


def test_unknown_eligibility_and_exclusive_group():
    client = TestClient(app)
    response = client.post("/api/promotions/quote", json={"unit_price": "1000", "quantity": 1, "rules": [{"id": "coupon", "kind": "coupon", "source_text": "新客券", "eligibility": "unknown", "amount": "50"}]})
    assert response.status_code == 200
    assert response.json()["status"] == "requires_eligibility"
    assert response.json()["final_price"] is None
    conflicting = {"unit_price": "1000", "quantity": 1, "rules": [
        {"id": "a", "kind": "coupon", "source_text": "券A", "eligibility": "eligible", "amount": "50", "exclusive_group": "coupon"},
        {"id": "b", "kind": "coupon", "source_text": "券B", "eligibility": "eligible", "amount": "40", "exclusive_group": "coupon"},
    ]}
    assert client.post("/api/promotions/quote", json=conflicting).status_code == 422


def test_percentage_rounds_to_cent_before_next_threshold():
    request = QuoteInput.model_validate({"unit_price": "100.05", "quantity": 1, "rules": [
        {"id": "percent", "kind": "percentage", "source_text": "减10%", "eligibility": "eligible", "rate": "0.10"},
        {"id": "threshold", "kind": "threshold_reduction", "source_text": "满90.05减5", "eligibility": "eligible", "amount": "5", "minimum_subtotal": "90.05"},
    ]})
    result = quote(request)
    assert result["applied_rules"][0]["discount"] == Decimal("10.01")
    assert result["applied_rules"][1]["status"] == "below_amount_threshold"
    assert result["final_price"] == Decimal("90.04")
