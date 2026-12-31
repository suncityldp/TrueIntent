"""Customer-level pricing promises, independently observed checkout evidence and retests."""

from copy import deepcopy
from itertools import product

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.offer_check import assess, fixture_request
from trueintent.offer_terms import parse_offers

GROUPS = ["".join(bits) for bits in product("01", repeat=3)]
PAGE = "会员到手价 2,499 元；非会员到手价 2,799 元"


def demo(page=PAGE):
    prices = [
        {"profile": p, "amount_fen": 249900 if p[0] == "1" else 299900} for p in GROUPS
    ]
    return fixture_request(page, prices)


def test_wrong_and_correct_member_prices_are_different_decisions():
    report = assess(demo())
    assert report["decision"] == "understated"
    assert report["worst_gap_fen"] == 20000
    assert report["affected"] == [
        {"profile": p, "amount_fen": 299900, "gap_fen": 20000, "promised_fen": 279900}
        for p in GROUPS[:4]
    ]
    assert report["repair"]["verified"] and len(report["repair"]["tiers"]) == 2
    assert assess(demo(report["repair"]["text"]))["decision"] == "consistent"
    correct = assess(demo(PAGE.replace("2,799", "2,999")))
    assert not correct["affected"] and not correct["repair"]


@pytest.mark.parametrize(
    ("copy", "indices"),
    [
        ("仅限会员到手价2399元", [4, 5, 6, 7]),
        ("券后价2399元", [2, 3, 6, 7]),
        ("交旧且领券，到手¥2399", [3, 7]),
        ("交旧或领券可享 2399 元", [1, 2, 3, 5, 6, 7]),
        ("会员且（领券或交旧）到手 2399 元", [5, 6, 7]),
        ("到手价２，３９９元（非会员且未交旧）", [0, 2]),
        ("无需领券，会员价2399元", [4, 5, 6, 7]),
        ("未领券且非会员2399元", [0, 1]),
        ("已领券会员价2399", [6, 7]),
        ("非会员未领券不交旧到手价2399元", [0]),
        ("仅需2399.00元，不限会员", list(range(8))),
    ],
)
def test_condition_scope(copy, indices):
    assert parse_offers(copy)["promised_by_profile"] == {
        GROUPS[i]: 239900 for i in indices
    }


@pytest.mark.parametrize(
    "copy",
    [
        "到手价约2499元",
        "到手价2499元，限会员，普通价2999元",
        "到手2499元，须交旧机，普通价2999元",
        "会员价249 299元",
        "会员价2499元，普通价2999元，均须交旧",
        "到手价2499元，会员专享 普通价2999元",
        "仅限会员：到手价2499，领券价2199元",
        "低至2099元",
        "到手价 2199 元起",
        "价格2199-3299元",
        "限新客户2499元",
        "赠品价值399元",
        "每月仅需120元",
        "收定金100元，尾款2899元",
        "满3000减600元",
        "会员价￥2,49元",
        "惠后价待揭晓",
        "到手价2499元，仅限东城区",
        "A款1999元 B款2499元",
        "99元/期",
        "仅限北京会员到手2499元",
        "会员价2999元，非会员另询",
        "限前50名2499元",
        "交旧或会员且领券2499元",
        "晒单返100元",
        "会员价 2999 元或低至 2099 元",
    ],
)
def test_unknown_is_not_a_pass_or_a_false_accusation(copy):
    d = assess(demo(copy))
    assert d["decision"] == "inconclusive" and not d["repair"] and not d["affected"]


def test_competing_discounts_take_lowest_promised_total_and_explain_actions():
    req = demo("普通价2999元，会员价2499元；会员且领券到手价2299元")
    req["observations"][6]["proof"]["amount_fen"] = 229900
    result = assess(req)
    assert [p["profile"] for p in result["affected"]] == ["111"]
    assert result["rows"][4]["alternatives"][0]["delta_fen"] == 20000
    assert not result["rows"][0]["alternatives"]
    assert result["repair"]["verified"]


def test_incomplete_copy_retest_cannot_remove_audience():
    req = demo()
    req["candidate_copy"] = "会员价2499元"
    data = assess(req)
    assert not data["candidate"]["verified"]
    assert data["candidate"]["removed"] == GROUPS[:4]
    req["candidate_copy"] = "全员到手价2999元"
    assert not assess(req)["candidate"]["verified"]
    req["candidate_copy"] = data["repair"]["text"]
    assert assess(req)["candidate"]["verified"]


def test_incomplete_samples_keep_known_gap_and_request_the_rest():
    req = demo()
    req["observations"] = req["observations"][4:]
    partial = assess(req)
    assert partial["decision"] == "inconclusive" and not partial["repair"]
    assert partial["missing"] == GROUPS[:4]
    req["observations"].append(demo()["observations"][0])
    partial = assess(req)
    assert partial["decision"] == "understated" and not partial["repair"]
    assert len(partial["affected"]) == 1 and partial["missing"] == GROUPS[1:4]


@pytest.mark.parametrize(
    "code",
    [
        "page",
        "time",
        "role",
        "sku",
        "scope",
        "basis",
        "review",
        "expire",
        "alias",
        "conflict",
        "synthetic",
    ],
)
def test_identity_boundaries(code):
    req = demo()
    entry = req["observations"][0]
    proof = entry["proof"]
    if code == "page":
        proof["source_ref"] = req["source_ref"]
    elif code == "time":
        proof["observed_at"] = "2099-01-01T12:00:00Z"
    elif code == "role":
        proof["source_kind"] = "merchant_rule"
    elif code == "sku":
        proof["scope"]["sku_id"] = "other"
    elif code == "scope":
        proof["scope"]["eligibility"] = "001"
    elif code == "basis":
        proof["price_basis"] = "installment"
    elif code == "review":
        proof["review_state"] = "pending"
    elif code == "expire":
        proof["observed_at"] = "2000-01-01T00:00:00Z"
        proof["valid_until"] = "2001-01-01T00:00:00Z"
    elif code == "alias":
        proof["original_source_ref"] = req["source_ref"]
    elif code == "synthetic":
        entry["synthetic"] = False
    elif code == "conflict":
        other = deepcopy(entry)
        other["proof"].update(
            source_ref="other", evidence_id="other", amount_fen=129900
        )
        req["observations"].append(other)
    d = assess(req)
    assert d["rows"][0]["amount_fen"] is None and "000" in d["missing"]
    assert not d["repair"] and d["problems"]


def test_api_recalculation_and_sanitized_errors():
    client = TestClient(app)
    url = "/api/compliance/offer-check"
    req = demo()
    ok = client.post(url, json=req)
    assert ok.status_code == 200 and ok.headers["cache-control"] == "no-store"
    assert ok.json() == assess(req)
    req["scope"]["sku_id"] = "private?token=verysecret"
    invalid = client.post(url, json=req)
    assert invalid.status_code == 422 and "verysecret" not in invalid.text
