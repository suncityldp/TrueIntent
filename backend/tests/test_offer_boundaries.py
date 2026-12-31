import pytest
from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.offer_check import assess, fixture_request
from trueintent.offer_terms import PROFILES, parse_offers


@pytest.mark.parametrize(
    "clause",
    [
        "仅限会员：未领券899元，已领券799元",
        "会员专享，领券799元，交旧699元",
        "有旧机价200元",
        "已购券用户200元",
        "网传售价799元，实际到手价999元",
        "赠品单独售价99元",
        "今天到手价999元，需延保99元",
        "上周到手价888元，今日如交旧机再返100元",
        "本次需付559元",
        "领券100元，售价999元，券后价899元",
        "会员0元领券，到手价899元",
        "领取100元券，券后价899元",
        "1元入会，会员价899元",
        "已领券899元，未领券999元，均仅限会员",
        "已交旧：会员799元，非会员899元；未交旧999元",
    ],
)
def test_unsupported_prices_are_not_proof(clause):
    assert parse_offers(clause)["unresolved"]


@pytest.mark.parametrize(
    "clause",
    [
        "上周活动到手价799元，今天到手价999元",
        "网传到手价799元有误，实际到手价999元",
        "商品到手价999元。可选延保服务售价99元。",
        "全场统一价999元，赠品单独售价99元。",
    ],
)
def test_explicit_secondary_amount_is_accounted_for(clause):
    result = parse_offers(clause)
    assert result["promised_by_profile"] == dict.fromkeys(PROFILES, 99900)
    assert len(result["ignored"]) == 1


def test_price_only_preview_does_not_pretend_to_have_verified_payments():
    client = TestClient(app)
    url = "/api/compliance/offer-check/preview"
    result = client.post(url, json={"copy_text": "本店到手价1099元，会员价999元。"})
    assert result.headers["cache-control"] == "no-store"
    data = result.json()
    assert data["promised_by_profile"]["000"] == 109900
    assert data["promised_by_profile"]["100"] == 99900
    assert "decision" not in data and "repair" not in data
    invalid = client.post(url, json={"copy_text": " ", "token": "secret"})
    assert invalid.status_code == 422 and "secret" not in invalid.text


def test_restriction_with_only_one_remaining_price_is_local():
    result = parse_offers("售价1099元。仅限未领券且已交旧用户，到手价899元。")
    assert result["promised_by_profile"] == {
        p: (89900 if p[1:] == "01" else 109900) for p in PROFILES
    }


def test_reused_source_for_distinct_people_invalidates_both():
    req = fixture_request(
        "全员价20元", [{"profile": p, "amount_fen": 2500} for p in PROFILES]
    )
    a, b, *_ = req["observations"]
    a["proof"]["original_source_ref"] = b["proof"]["source_ref"]
    result = assess(req)
    assert result["missing"] == ["000", "001"]
    assert len(result["affected"]) == 6 and not result["repair"]


def test_additional_requirements_do_not_disappear_from_copy():
    req = fixture_request(
        "非会员未领券未交旧20元", [{"profile": "000", "amount_fen": 2500}]
    )
    req["observations"][0]["proof"]["mandatory_conditions"] = ["需开通信用服务"]
    result = assess(req)
    assert result["missing"] == ["000"] and not result["repair"]
