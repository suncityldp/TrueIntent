import json

from test_quote_v092 import ROOT, first, grant, line, order, run

NOW = "2026-03-01T00:00:00+08:00"
END = "2026-04-01T00:00:00+08:00"
SCOPE = {
    "platform": "jd",
    "shop": "test",
    "product_id": "air",
    "sku_id": "AC1",
    "specs": "1.5",
    "quantity": 1,
    "region": "北京",
    "channel": "app",
    "eligibility": "member",
    "service": "basic",
    "period": "spring",
}


def test_D03():
    for delta in (6000, 1, 0):
        e = {
            "source_kind": "verified_receipt",
            "scope": SCOPE,
            "source_ref": "receipt",
            "evidence_id": "e1",
            "observed_at": NOW,
            "review_state": "confirmed",
            "amount_fen": 300000 + delta,
        }
        q = order(
            300000, [], scope=SCOPE, source_ref="ad", observed_at=NOW, evidence=[e]
        )
        r = run(q)
        assert r["verification_state"] == ("conflict" if delta else "verified")
        assert r["scenarios"][0]["settlement_deltas_fen"] == [delta]
        assert r["scenarios"][0]["checkout_pay_now_fen"] == 300000
        if delta:
            assert (
                r["findings"][0]["code"] == "settlement_conflict"
                and r["verified_price_fen"] is None
            )
        for patch in [
            {"original_source_ref": "ad"},
            {"source_kind": "synthetic"},
            {"scope": dict(SCOPE, region="上海")},
        ]:
            assert (
                run(dict(q, evidence=[dict(e, **patch)]))["verified_price_fen"] is None
            )


def test_D12():
    g = grant(
        policy="cn-appliance-2026",
        quota_available=True,
        regions=["北京"],
        starts_at=NOW,
        ends_at=END,
    )
    q = order(
        lines=[dict(line(400000), category="空调", efficiency=1)],
        rules=[g],
        scope=SCOPE,
        observed_at=NOW,
    )
    assert first(q)["checkout_pay_now_fen"] == 340000
    for change in [
        {"observed_at": END},
        {"observed_at": NOW.replace("2026", "2027"), "rules": [dict(g, ends_at=None)]},
        {"scope": dict(SCOPE, region="天津")},
        {"rules": [dict(g, quota_available=False)]},
    ]:
        assert first(dict(q, **change))["checkout_pay_now_fen"] == 400000
    for change in [
        {"lines": [dict(q["lines"][0], quantity=2)]},
        {"rules": [dict(g, needs_basket=True)]},
    ]:
        assert run(dict(q, **change))["status"] == "requires_evidence"


def flow(kind, n, status="confirmed", **kw):
    return dict(
        {
            "kind": kind,
            "event_id": kind,
            "order_line_id": "L1",
            "payer": "payer",
            "payee": "payee",
            "status": status,
            "amount_fen": n,
            "source_ref": kind,
        },
        **kw,
    )


def test_E01_E02():
    q = json.loads((ROOT / "air-conditioner.json").read_text())
    a = first(q)
    assert [
        a[k]
        for k in (
            "checkout_pay_now_fen",
            "advertised_gap_fen",
            "budget_shortfall_fen",
            "total_cost_to_use_fen",
            "effective_post_rebate_fen",
        )
    ] == [306000, 10000, 6000, 318000, 318000]
    assert a["findings"][0]["code"] == "cash_outlay_shock"
    q["rules"][1]["eligibility"] = False
    b = first(q)
    assert (
        b["checkout_pay_now_fen"] == 360000
        and b["checkout_pay_now_fen"] - a["checkout_pay_now_fen"] == 54000
    )
    assert (b["budget_shortfall_fen"], b["advertised_gap_fen"]) == (60000, 64000)


def test_E03_E04_E05():
    s = first(
        order(
            200000,
            [],
            flows=[
                flow("rebate", 100000, "conditional", event_id="a"),
                flow("rebate", 5000, "received"),
                flow("points", 2000),
            ],
        )
    )
    assert (
        s["effective_post_rebate_fen"] == 195000 and s["checkout_pay_now_fen"] == 200000
    )
    for f, n in [
        (flow("asset_credit", 20000), 286000),
        (flow("asset_income", 20000), 306000),
        (flow("asset_credit", 20000, source_ref=None), 306000),
    ]:
        s = first(order(flows=[f]))
        assert (
            s["checkout_pay_now_fen"] == n
            and s["rule_trace"][-1]["basis_fen"] == 360000
        )
        if f["kind"] == "asset_income":
            assert s["asset_income_fen"] == 20000
    q = order()
    q["rules"].append(dict(q["rules"][0], rule_id="trade", amount_fen=20000))
    assert (
        first(q)["checkout_pay_now_fen"] == 289000
        and first(q)["rule_trace"][-1]["discount_fen"] == 51000
    )


def test_E06_E07():
    q = order(
        299900,
        [],
        flows=[
            flow("deposit", 10000, "paid"),
            flow("service_later", 12000, "conditional"),
            flow("service_now", 3000, included_in="checkout"),
        ],
    )
    s = first(q)
    assert (
        s["checkout_pay_now_fen"],
        s["total_cost_to_use_fen"],
        s["conditional_costs"][0]["total_fen"],
    ) == (289900, 299900, 311900)
    q["flows"][1]["quantity_unknown"] = True
    assert first(q)["conditional_costs"][0]["total_fen"] is None
    for status, n in [("pending", 0), ("received", 10000)]:
        f = flow("merchant_receivable", 10000, status)
        s = first(order(flows=[f, f]))
        assert (
            s["checkout_pay_now_fen"] == 306000
            and s["merchant_received_fen"] == n
            and s["merchant_outstanding_fen"] == 10000 - n
        )
        run(order(flows=[f, dict(f, amount_fen=10001)]), 422)
