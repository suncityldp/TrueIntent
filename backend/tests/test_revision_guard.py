"""A revision must be safe on its own, even when every retained line is supported."""

import asyncio
import json

import httpx
import pytest
from trueintent.scan_v2 import scan_v2
from trueintent.variant_generation import GenerationRequest, generate


def page(text="到手价2499元", conditions=(), candidate="", price=299900):
    stamp = "2026-05-01T12:00:00+08:00"
    scope = {
        "platform": "jd",
        "shop": "store",
        "product_id": "product",
        "sku_id": "AC",
        "specs": "1.5匹",
        "region": "北京",
        "channel": "web",
        "eligibility": "selected",
        "service": "standard",
        "period": "2026-05-01",
        "quantity": 1,
    }
    return {
        "scan_version": 2,
        "visible_stimulus": {"display_title": text},
        "scope": scope,
        "source_ref": "page-1",
        "observed_at": stamp,
        "candidate_copy": candidate,
        "evidence": [
            {
                "source_kind": "verified_checkout",
                "source_ref": "settlement",
                "evidence_id": "receipt-id",
                "scope": scope,
                "observed_at": stamp,
                "amount_fen": price,
                "mandatory_conditions": list(conditions),
                "review_state": "confirmed",
            }
        ],
    }


def assert_held(result, code, status="blocked"):
    assert not result["usable_copy"]
    check = result["revision_check"]
    assert check["status"] == status and code in check["reasons"], check


@pytest.mark.parametrize(
    "condition",
    ["须交旧", "须领券", "仅限会员", "高空作业另收100元/台", "仅限北京"],
)
def test_omitted_conditions_on_verified_pages(condition):
    # Same controls for each price so that disabling all suggestions cannot pass.
    for value in range(2996, 3000):
        price = f"到手价{value}元"
        original = f"{price}，{condition}"
        request = page(original, [condition], price, value * 100)
        request["qualifications"] = {"trade_in": True, "coupon": True, "member": True}
        result = scan_v2(request)
        assert not result["findings"] and not result["unsupported_claims"]
        assert_held(result, "hidden_mandatory_condition")
        assert result["revision_check"]["text"] == price
        for text in ("", original):
            fixed = scan_v2(request | {"candidate_copy": text})
            assert fixed["revision_check"]["status"] == "ready"
            assert fixed["revision_check"]["reasons"] == []
            assert fixed["usable_copy"] == fixed["revision_check"]["text"] == original


@pytest.mark.parametrize("sep", ["，", "；", "。", "\n", ",", ";"])
def test_safe_revision_keeps_punctuation_and_independent_original_findings(sep):
    content = f"到手价 2,999.00 元{sep}仅限北京。"
    result = scan_v2(page(conditions=["仅限北京"], candidate=content))
    assert result["gap_fen"] == 50000
    assert "price_understatement_risk" in result["blockers"]
    assert not result["revision_check"]["findings"]
    assert result["revision_check"]["text"] == result["usable_copy"] == content
    assert result["revision_check"]["gap_fen"] == 0


def test_never_split_a_qualified_benefit_into_independent_claims():
    req = page(candidate="到手价2999元，基础安装免费")
    req["evidence"][0]["included_services"] = ["基础安装免费，仅限首台"]
    assert_held(scan_v2(req), "unsupported_claims")
    complete = req["candidate_copy"] + "，仅限首台"
    assert scan_v2(req | {"candidate_copy": complete})["usable_copy"] == complete


@pytest.mark.parametrize("candidate", ["到手价2998.99元", "到手价2999.01元"])
def test_one_cent_mismatch_in_either_direction(candidate):
    assert_held(scan_v2(page(candidate=candidate)), "price_mismatch")


def test_draft_price_basis_and_independent_price_are_required():
    req = page(conditions=["仅限北京"], candidate="仅限北京")
    assert_held(scan_v2(req), "missing_verified_price")
    req = page(candidate="到手价2999元")
    req["price_basis"] = req["evidence"][0]["price_basis"] = "pay_now"
    assert_held(scan_v2(req), "unsupported_claims")
    assert scan_v2(req | {"candidate_copy": ""})["usable_copy"] == "本次需付2999元"
    assert_held(scan_v2(page(candidate="；。")), "empty_revision")


def test_unverified_synthetic_and_conflicting_evidence_never_release_a_revision():
    req = page()
    receipt = req["evidence"][0]
    for change in (
        {"source_kind": "local_ocr"},
        {"original_source_ref": req["source_ref"]},
        {"review_state": "pending"},
        {"observed_at": "2026-05-01T12:00:01+08:00"},
        {"price_basis": "installment"},
    ):
        assert_held(
            scan_v2(req | {"evidence": [receipt | change]}), "unverified", "review"
        )
    assert_held(scan_v2(req | {"source_kind": "synthetic"}), "unverified", "review")
    assert_held(scan_v2(req | {"evidence": []}), "unverified", "review")
    merchant = receipt | {
        "source_kind": "merchant_rule",
        "included_services": ["基础安装免费"],
    }
    assert_held(scan_v2(req | {"evidence": [merchant]}), "rule_based", "review")
    conflict = receipt | {"evidence_id": "other", "amount_fen": 299901}
    assert_held(scan_v2(req | {"evidence": [receipt, conflict]}), "conflict")


@pytest.mark.parametrize(
    ("condition", "flag"),
    [
        ("须交旧", "trade_in"),
        ("交旧后可享", "trade_in"),
        ("仅限有旧机用户", "trade_in"),
        ("须以旧换新", "trade_in"),
        ("须领券", "coupon"),
        ("须领取优惠券", "coupon"),
        ("仅限会员", "member"),
        ("非会员不可用", "member"),
    ],
)
def test_known_and_unknown_eligibility_on_page_and_revision(condition, flag):
    for req in (page(conditions=[condition]), page(text="到手价2999元，" + condition)):
        assert_held(scan_v2(req), "eligibility_unknown", "review")
        req["qualifications"] = {flag: False}
        assert_held(scan_v2(req), "eligibility_not_met")


def test_either_qualification_is_sufficient_but_not_when_both_are_false():
    req = page(conditions=["会员或已领券"])
    req["qualifications"] = {"member": False, "coupon": True}
    assert scan_v2(req)["usable_copy"] == "到手价2999元，会员或已领券"
    req["qualifications"]["coupon"] = False
    assert_held(scan_v2(req), "eligibility_not_met")


def test_optional_membership_does_not_override_a_separate_coupon_requirement():
    req = page(conditions=["会员或已领券", "须领券"])
    req["qualifications"] = {"member": True, "coupon": False}
    assert_held(scan_v2(req), "eligibility_not_met")


def test_exemptions_and_reversed_alternatives():
    req = page(conditions=["无须交旧", "领券或会员"])
    req["qualifications"] = {"trade_in": False, "member": True, "coupon": False}
    assert scan_v2(req)["revision_check"]["status"] == "ready"


def test_verified_basis_cannot_be_replaced_by_evidence_free_text():
    req = page(candidate="到手价2999元")
    req["price_basis"] = req["evidence"][0]["price_basis"] = "pay_now"
    req["evidence"][0]["included_services"] = ["到手价2999元"]
    assert_held(scan_v2(req), "missing_verified_price")


def test_overlong_auto_suggestion_does_not_silently_truncate():
    req = page()
    req["evidence"][0]["included_services"] = [
        f"第{i}项" + "说明" * 92 for i in range(60)
    ]
    result = scan_v2(req)
    assert_held(result, "revision_too_long", "review")
    assert len(result["revision_check"]["text"]) > 10000


@pytest.mark.parametrize(
    "claim", ["高空作业免费", "免费高空作业", "高空作业另收120元/台"]
)
def test_conflicting_service_claims_held_even_if_individually_attested(claim):
    req = page(conditions=["高空作业另收100元/台"])
    req["evidence"][0]["included_services"] = [claim]
    assert_held(scan_v2(req), "service_fee_conflict")


def test_required_and_waived_trade_in_cannot_both_be_true():
    req = page(conditions=["须交旧"])
    req["evidence"][0]["included_services"] = ["无需交旧"]
    req["qualifications"] = {"trade_in": True}
    assert_held(scan_v2(req), "conflict")


def test_generated_price_only_copy_uses_the_same_revision_decision():
    req = GenerationRequest.model_validate(
        {
            "scan": page("到手价2999元，仅限北京", ["仅限北京"]),
            "product": {
                "title": "空调",
                "description": "一级能效",
                "final_price": 2999,
                "benefits": "仅限北京",
                "ground_truth_ledger": {
                    "true_list_price": 3000,
                    "true_net_price": 2999,
                },
            },
            "existing_variants": [
                {"id": "A", "name": "一", "copy": "测试一"},
                {"id": "B", "name": "二", "copy": "测试二"},
            ],
            "base_url": "https://model.invalid",
            "chat_model": "test",
            "count": 2,
        }
    )

    def reply(request):
        content = json.dumps(
            {
                "variants": [
                    {"name": "漏条件", "copy": "到手价2999元"},
                    {"name": "披露", "copy": "到手价2999元，仅限北京"},
                ]
            }
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    async def sample():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await generate(req, client)

    bad, good = asyncio.run(sample())["fact_checks"]
    assert bad["status"] == "needs_review" and good["status"] == "passed"
    assert "hidden_mandatory_condition" in bad["revision_check"]["reasons"]
