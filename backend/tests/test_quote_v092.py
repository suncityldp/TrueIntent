import json
import random
from pathlib import Path

from fastapi.testclient import TestClient
from trueintent.api import app
from trueintent.pricing import QuoteInput, quote

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2] / "examples/v092"


def line(n, key="L1"):
    return {"line_id": key, "sku_id": "AC1", "quantity": 1, "unit_promo_fen": n}


def rule(key="shop", n=40000, **options):
    return dict(
        {
            "rule_id": key,
            "stage": "discount",
            "kind": "fixed",
            "amount_fen": n,
            "eligibility": True,
            "applies_to": ["L1"],
            "source_ref": "fixture-" + key,
        },
        **options,
    )


def grant(**options):
    return rule(
        "grant",
        None,
        stage="policy",
        kind="rate",
        rate_bps=1500,
        cap_fen=150000,
        **options,
    )


def order(n=400000, rules=None, **options):
    return dict(
        {
            "quote_version": 2,
            "currency": "CNY",
            "lines": [line(n)],
            "rules": [rule(), grant()] if rules is None else rules,
        },
        **options,
    )


def run(q, code=200):
    response = client.post("/api/promotions/quote", json=q)
    assert response.status_code == code, response.text
    return response.json()


def first(q):
    return run(q)["scenarios"][0]


def test_D01_D02():
    for rules in [[rule(), grant()], [grant(), rule()]]:
        s = first(order(rules=rules))
        assert s["checkout_pay_now_fen"] == 306000
        assert [(x["basis_fen"], x["discount_fen"]) for x in s["rule_trace"]] == [
            (400000, 40000),
            (360000, 54000),
        ]
    legacy = quote(
        QuoteInput(
            quantity=1,
            unit_price=4000,
            rules=[
                {
                    "id": "a",
                    "kind": "subsidy",
                    "source_text": "15%",
                    "rate": ".15",
                    "eligibility": "eligible",
                },
                {
                    "id": "b",
                    "kind": "coupon",
                    "source_text": "400",
                    "amount": 400,
                    "eligibility": "eligible",
                },
            ],
        )
    )
    assert legacy["final_price"] == 3000


def test_D04_D05():
    a, b = rule(eligibility=None), grant(eligibility=None)

    def amounts(**kw):
        return sorted(
            x["checkout_pay_now_fen"]
            for x in run(order(rules=[a, b], **kw))["scenarios"]
        )

    assert amounts() == [306000, 340000, 360000, 400000]
    assert amounts(allowed_combinations=[["shop"], []]) == [360000, 400000]
    b["requires"] = ["shop"]
    assert amounts() == [306000, 360000, 400000]
    b["requires"] = []
    a["exclusive_group"] = b["exclusive_group"] = "either"
    assert amounts() == [340000, 360000, 400000]
    huge = run(order(rules=[rule(str(i), 10, eligibility=None) for i in range(7)]))
    assert (
        huge["status"] == "incomplete_scenarios"
        and len(huge["scenarios"]) == 64
        and huge["verified_price_fen"] is None
    )


def test_D06_D07():
    data = json.loads((ROOT / "quote-parallel.json").read_text())
    q = data["input"]
    for _ in range(2):
        q["rules"].reverse()
        s = first(q)
        assert s["checkout_pay_now_fen"] == 90000 and s["discount_total_fen"] == 30000
        assert [t["basis_fen"] for t in s["rule_trace"]] == [120000, 120000]
    q["rules"][1].update(threshold_basis="balance", after=["shop"])
    assert first(q)["checkout_pay_now_fen"] == 100000
    q["rules"][1]["after"] = []
    assert run(q)["status"] == "ambiguous_order"


def test_D08_D09():
    r = rule(n=5000, kind="step", step_every_fen=30000)
    assert [
        first(order(n, [r]))["checkout_pay_now_fen"]
        for n in (29999, 30000, 89999, 90000)
    ] == [29999, 25000, 79999, 75000]
    assert first(order(90000, [dict(r, max_times=2)]))["checkout_pay_now_fen"] == 80000
    assert (
        first(order(90000, [rule(n=5000, threshold_fen=30000)]))["checkout_pay_now_fen"]
        == 85000
    )
    s = first(order(1200000, [grant()]))
    assert (
        s["checkout_pay_now_fen"] == 1050000
        and s["rule_trace"][0]["uncapped_fen"] == 180000
    )


def test_D10_D11():
    for a, b, discount, x, y in [
        (70000, 50000, 10000, 64167, 45833),
        (50, 50, 1, 49, 50),
    ]:
        lines = [line(a), line(b, "L2"), line(100, "Z")]
        for _ in range(2):
            lines.reverse()
            assert first(
                order(lines=lines, rules=[rule(n=discount, applies_to=["L1", "L2"])])
            )["line_balances_fen"] == {"L1": x, "L2": y, "Z": 100}
    assert first(order(10010, [grant()]))["checkout_pay_now_fen"] == 8508
    assert first(order(100, [rule()]))["checkout_pay_now_fen"] == 0
    for rules in [
        [rule(), rule()],
        [rule(after=["b"]), rule("b", after=["shop"])],
        [rule(kind="step", step_every_fen=0)],
        [rule(n=True)],
        [rule(n=-1)],
        [rule(n=5.5)],
    ]:
        run(order(rules=rules), 422)


def test_D_permutation_conservation():
    from trueintent.quote_v2 import QuoteV2, evaluate_quote

    rng = random.Random(920)
    for _ in range(500):
        a, b = rng.randint(10000, 50000), rng.randint(10000, 50000)
        x, y = rng.randrange(4000), rng.randrange(4000)
        rules = [rule(n=x, applies_to=["L1", "b"]), rule("extra", y)]
        lines = [line(a), line(b, "b"), line(999, "z")]
        for _ in range(2):
            rules.reverse()
            lines.reverse()
            result = evaluate_quote(QuoteV2(**order(lines=lines, rules=rules)))[
                "scenarios"
            ][0]
            balances = result["line_balances_fen"]
            assert (
                result["checkout_pay_now_fen"]
                == sum(balances.values())
                == a + b + 999 - x - y
            )
            assert min(balances.values()) >= 0 and balances["z"] == 999
            if not _:
                original = balances
            else:
                assert balances == original
