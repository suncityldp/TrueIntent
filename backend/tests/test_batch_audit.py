"""Real HTTP integration. Every document must remain accountable even on failure."""

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from trueintent.api import app

ROOT = Path(__file__).resolve().parents[2]
API = "/api/compliance/batch"
client = TestClient(app)
STAMP = "2026-06-15T12:00:00+08:00"


def document(i=1, text="到手价2499元", candidate=""):
    scope = {
        "platform": "jd",
        "shop": "shop",
        "product_id": "P",
        "sku_id": f"SKU-{i}",
        "specs": "1.5匹",
        "quantity": 1,
        "region": "北京",
        "channel": "app",
        "eligibility": "普通",
        "service": "标准",
        "period": "2026-06",
    }
    return {
        "scan_version": 2,
        "visible_stimulus": {"display_title": text},
        "scope": scope,
        "source_ref": f"page-{i}",
        "observed_at": STAMP,
        "candidate_copy": candidate,
        "evidence": [
            {
                "scope": scope,
                "observed_at": STAMP,
                "source_ref": f"checkout-{i}",
                "source_kind": "verified_checkout",
                "evidence_id": f"id-{i}",
                "review_state": "confirmed",
                "mandatory_conditions": ["仅限北京"],
                "amount_fen": 299900,
            }
        ],
    }


def upload(*values):
    return {
        "batch_version": 1,
        "files": [
            {"name": f"{n}.json", "text": v if isinstance(v, str) else json.dumps(v)}
            for n, v in enumerate(values)
        ],
    }


def audit(payload):
    r = client.post(API, json=payload)
    assert r.status_code == 200, r.text[:300]
    assert r.headers["cache-control"] == "no-store"
    return r.json()


def test_mixed_recompute_and_repair():
    page = document(candidate="到手价2999元")
    quote = json.loads(
        (ROOT / "examples/v092/air-conditioner.json").read_text(encoding="utf8")
    )
    report = audit(
        upload(
            {"request": page, "analysis": {"gap_fen": 0}},
            {"input": quote, "report": {"verification_state": "verified"}},
        )
    )
    a, b = report["rows"]
    assert a["result"] == client.post("/api/compliance/scan", json=page).json()
    assert b["result"] == client.post("/api/promotions/quote", json=quote).json()
    assert (
        a["status"] == "block"
        and a["gap_fen"] == 50000
        and a["result"]["usable_copy"] == ""
    )
    assert a["repair"]["gap_fen"] == 0 and "仅限北京" in a["repair"]["text"]
    assert b["synthetic"] and b["status"] != "consistent" and b["repair"] is None
    assert b["calculated_fen"] == 306000 and b["verified_fen"] is None
    assert report["summary"]["total"] == 2 and report["summary"]["synthetic"] == 1


def test_replay_and_manual_override():
    raw = audit(upload(document()))
    replay = {k: raw[k] for k in ("batch_version", "batch_id", "source")}
    assert audit(replay) == raw
    edit = audit({**replay, "edits": {"1": "到手价2999元，免费送装"}})
    assert edit["rows"][0]["repair"] is None
    assert edit["rows"][0]["result"] == raw["rows"][0]["result"]
    assert edit["rows"][0]["retest"]["status"] == "blocked"
    assert edit["batch_id"] == raw["batch_id"]
    replay["source"][0]["payload"]["evidence"][0]["amount_fen"] = 20
    assert client.post(API, json=replay).status_code == 422


def test_same_value_is_not_proof_of_completeness():
    ok = document(1, "到手价2999元，仅限北京")
    bad = document(2, "到手价2999元，仅限北京", "到手价2999元")
    unknown = document(3, "限时促销")
    unverified = document(4)
    unverified["evidence"] = []
    data = audit(upload(ok, bad, unknown, unverified))
    assert [r["status"] for r in data["rows"]] == [
        "consistent",
        "block",
        "review",
        "review",
    ]
    assert data["rows"][3]["repair"] is None
    assert data["summary"]["verified"] == 3


def test_non_unique_and_malformed_are_never_lost():
    valid = document()
    data = audit(
        upload(
            valid,
            "{secret",
            {"request": valid, "input": valid},
            {"scan_version": 2, "token": "secret"},
            valid,
        )
    )
    assert len(data["rows"]) == 5 and data["summary"]["invalid"] == 3
    assert "secret" not in json.dumps(data)
    assert data["rows"][-1]["duplicate_of"] == 1
    assert data["summary"]["unique"] == 1


def test_cross_file_no_self_proof_or_conflicting_evidence():
    a, b = document(1), document(2)
    b["evidence"][0]["original_source_ref"] = a["source_ref"]
    for values in [(a, b), (b, a)]:
        row = next(r for r in audit(upload(*values))["rows"] if r["sku"] == "SKU-2")
        assert (
            row["status"] == "block"
            and row["verified_fen"] is None
            and row["repair"] is None
        )
    c = copy.deepcopy(a)
    c["evidence"][0]["amount_fen"] = 279900
    for reuse in [True, False]:
        if not reuse:
            c["evidence"][0].update(evidence_id="other", source_ref="other-shop")
        d = audit(upload(a, c))
        assert d["summary"]["verified"] == 0
        assert all(r["status"] == "block" and not r["repair"] for r in d["rows"])


def test_csv_demo_and_bad_rows():
    source = {"batch_version": 1}
    for key in ("pages", "proofs"):
        source[key + "_csv"] = (ROOT / f"examples/audit/{key}.csv").read_text(
            encoding="utf8"
        )
    out = audit(source)
    assert len(out["rows"]) == out["summary"]["synthetic"] == 24
    assert out["rows"][0]["gap_fen"] == 50000 and out["rows"][8]["gap_fen"] == 1
    assert out["rows"][21]["status"] == "block"
    assert out["rows"][14]["repair"] is None
    assert out["summary"]["verified_real"] == 0
    assert all(r["synthetic"] for r in out["rows"])
    assert client.post(API, json={**source, "pages_csv": "bad"}).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"files": []},
        {"batch_version": 1, "files": [{"name": "a", "text": "{}"}] * 201},
        {
            "batch_version": 1,
            "pages_csv": "bad",
            "files": [{"name": "a", "text": "{}"}],
        },
        {"batch_version": 1, "source": [], "batch_id": "bad"},
    ],
)
def test_invalid_batch(body):
    assert client.post(API, json=body).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"source_kind": "merchant_rule"},
        {"review_state": "rejected"},
        {"observed_at": "2026-06-11T00:00:00Z", "valid_until": "2026-06-12T00:00:00Z"},
        {"observed_at": "2026-06-16T00:00:00Z"},
    ],
)
def test_cross_file_payment_aliases_cannot_promote_a_rule(change):
    x = document(1, "到手价2999元，仅限北京")
    y = copy.deepcopy(x)
    x["evidence"][0].update(change)
    y["evidence"][0].update(
        original_source_ref="checkout-1", source_ref="renamed", evidence_id="new-id"
    )
    for docs in [(x, y), (y, x)]:
        out = audit(upload(*docs))
        assert all(r["status"] == "block" and not r["repair"] for r in out["rows"])
    y["evidence"].extend(x["evidence"])
    assert (
        client.post("/api/compliance/scan", json=y).json()["verified_price_fen"] is None
    )


def test_cross_file_opposite_membership_and_missing_requirement():
    a = document(1, "到手价2999元，仅限北京")
    b = copy.deepcopy(a)
    a.update(qualifications={"member": True})
    b.update(qualifications={"member": False})
    assert audit(upload(a, b))["summary"]["block"] == 2
    a["evidence"][0].update(
        source_kind="merchant_rule", mandatory_conditions=["须交旧"]
    )
    b["evidence"][0].update(source_ref="other", evidence_id="other-id")
    b.update(qualifications={"trade_in": False})
    row = audit(upload(a, b))["rows"][1]
    assert row["status"] == "block" and row["repair"] is None


def test_duplicate_keys_and_public_text_are_untrusted():
    data = audit(
        upload('{"request":{},"request":{}}', document(2, "<script>xx</script>"))
    )
    assert data["rows"][0]["status"] == "invalid"
    assert data["rows"][1]["status"] == "review"
    assert data["summary"]["unique"] == 1
