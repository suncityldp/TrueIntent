"""Regenerate synthetic D3 and D14 examples; never read merchant data."""

import json
from pathlib import Path


def fixtures():
    public = Path(__file__).resolve().parents[1] / "frontend/public"
    snapshot = json.loads((public / "campaign-demo.json").read_text("utf8"))
    snapshot.update(
        campaign_version=2,
        timezone="Asia/Shanghai",
        evidence_revision=1,
        synthetic=True,
    )
    scope = {
        "platform": "demo",
        "shop": "store",
        "product_id": "ac",
        "sku_id": "1",
        "specs": "1.5匹",
        "region": "北京",
        "channel": "App",
        "eligibility": "会员",
        "service": "基础安装",
        "quantity": 1,
        "currency": "CNY",
        "period": "2026-05-01",
    }
    observed = "2026-05-01T12:00:00+08:00"
    for version, offer in snapshot["offers"].items():
        offer.update(
            scope=scope.copy(),
            source_ref=f"page-{version}",
            observed_at=observed,
            capture_complete=True,
            conditions_reviewed=True,
            eligibility_known=True,
            evidence=[
                {
                    "source_kind": "verified_checkout",
                    "source_ref": f"receipt-{version}",
                    "evidence_id": f"ref-{version}",
                    "scope": scope.copy(),
                    "observed_at": observed,
                    "amount_fen": 329900,
                    "mandatory_conditions": offer["ledger"][
                        "mandatory_conditions"
                    ].copy(),
                    "review_state": "confirmed",
                }
            ],
        )
    events = []

    def record(unit, day, kind, amount, payer, payee, **extra):
        t = f"2026-05-{day:02}T12:00:00+08:00"
        key = f"{unit}-{kind}"
        events.append(
            dict(
                experiment_id="demo-install",
                unit_id=unit,
                order_id=f"ord-{unit}",
                line_id="L1",
                event_id=key,
                kind=kind,
                amount_fen=amount,
                payer=payer,
                payee=payee,
                occurred_at=t,
                recorded_at=t,
                source_ref=f"ledger-{key}",
                **extra,
            )
        )

    for unit in ("1", "2", "3"):
        record(unit, 2, "payment", 329900, "buyer", "merchant")
        record(unit, 3, "goods_cost", 270000, "merchant", "supplier")
        record(unit, 4, "installation", 18000, "merchant", "installer")
        record(
            unit,
            4,
            "merchant_subsidy",
            5000 if unit == "3" else 30000,
            "merchant",
            "platform",
        )
        record(unit, 4, "reverse_logistics", 0, "merchant", "carrier")
    record("2", 6, "partial_refund", 10000, "merchant", "buyer")
    record("3", 7, "price_protection", 10000, "merchant", "buyer")
    record("3", 8, "subsidy_received", 10000, "platform", "merchant")
    record(
        "3",
        9,
        "subsidy_reversal",
        4000,
        "merchant",
        "platform",
        reverses_event_id="3-subsidy_received",
    )
    settlement = {
        "campaign_version": 2,
        "experiment_id": "demo-install",
        "through": "2026-05-14",
        "accounts": {
            user: {"retention_state": "retained" if user in "123" else "unpaid"}
            for user in snapshot["states"]
        },
        "events": events,
    }
    return snapshot, settlement


if __name__ == "__main__":
    for name, example in zip(("campaign", "settlement"), fixtures()):
        target = (
            Path(__file__).resolve().parents[1] / "frontend/public" / f"{name}-v2.json"
        )
        target.write_text(
            json.dumps(example, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
