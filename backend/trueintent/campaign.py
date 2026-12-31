"""Day-three assignment-level decisions and a separate day-14 settlement."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .installation_audit import Roster
from .models import GroundTruthLedger, VisibleStimulus
from .preregistration import digest
from .promo_compliance import scan_promo_rules

Amount = Annotated[int, Field(strict=True, ge=0)]
State = Literal["unpaid", "open", "refunded"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class History(Record):
    experiment_id: str = Field(min_length=1)
    through: date
    state: State
    assigned: Amount
    retained: Amount
    refunded: Amount


class Costs(Record):
    subsidy: Amount
    installation: Amount
    reverse: Amount
    goods_and_other: Amount


class Offer(Record):
    material: VisibleStimulus
    ledger: GroundTruthLedger
    unit_fen: Costs


class Early(Record):
    material_version: str
    state: State


class Campaign(Record):
    roster: Roster
    offers: dict[str, Offer]
    history: list[History]
    development_ids: list[str]
    as_of: date
    states: dict[str, Early]


class Receipt(Costs):
    paid_day: Amount | None
    refunded_day: Amount | None
    gmv: Amount
    refund: Amount
    complaint: StrictBool
    extra_charge: StrictBool
    cancelled: StrictBool


class Settlement(Record):
    experiment_id: str
    through: date
    accounts: dict[str, Receipt]


def transitions(history, start, target):
    totals = defaultdict(Counter)
    seen = set()
    for row in history:
        key = row.experiment_id, row.state
        if row.through >= start or row.experiment_id == target or key in seen:
            raise ValueError("历史活动重叠、重复或尚未成熟")
        seen.add(key)
        paid = row.retained + row.refunded
        if (
            not row.assigned
            or paid > row.assigned
            or (row.state == "open" and paid != row.assigned)
            or (row.state == "refunded" and row.refunded != row.assigned)
        ):
            raise ValueError("历史支付、留存和退款人数不一致")
        totals[row.state].update(
            n=row.assigned, retained=row.retained, refunded=row.refunded
        )
    return {
        s: (Fraction(c["retained"], c["n"]), Fraction(c["refunded"], c["n"]))
        for s, c in totals.items()
    }


def expected_counts(counts, rates):
    kept, returned = 0, counts["refunded"]
    for state in ("unpaid", "open"):
        if counts[state]:
            if state not in rates:
                raise ValueError(f"缺少第 3 天状态 {state} 的成熟历史")
            keep, refund = rates[state]
            kept += counts[state] * keep
            returned += counts[state] * refund
    return kept, returned


def explain(offer):
    ledger = offer.ledger
    findings = scan_promo_rules(offer.material, ledger)["findings"]
    tests = {
        "service_fee_conflict": "安装加价率、误解客诉率",
        "price_understatement_risk": "支付率、取消率",
        "missing_visible_price": "支付率",
        "hidden_mandatory_condition": "支付率、取消率",
        "undisclosed_subsidy_cap": "支付率、误解客诉率",
        "absolute_or_trap_wording": "误解客诉率、取消率",
    }
    for f in findings:
        f["metric"] = tests[f["code"]]
        if f["code"] in ("price_understatement_risk", "missing_visible_price"):
            f["suggested_fix"] = (
                f"首屏写明「符合条件到手价 ¥{ledger.true_net_price:.2f}」，紧邻展示适用条件。"
            )
        elif f["code"] == "service_fee_conflict":
            f["suggested_fix"] = (
                "在安装承诺旁写明「" + "；".join(ledger.mandatory_conditions) + "」。"
            )
    return findings


def validate_snapshot(data: Campaign):
    plan = data.roster.plan
    if plan.experiment_id in data.development_ids:
        raise ValueError("该活动已参与开发")
    assignments = data.roster.allocate()
    start = data.as_of - timedelta(days=2)
    if any(a.assigned_on != start for a in assignments):
        raise ValueError("仅接受同日分流的第 3 天日终快照")
    if set(data.states) != {a.unit_id for a in assignments}:
        raise ValueError("快照与分流名单不一致")
    versions = [plan.control, plan.treatment]
    if set(data.offers) != set(versions):
        raise ValueError("素材版本与分流计划不一致")
    rates = transitions(data.history, start, plan.experiment_id)
    counts = defaultdict(Counter)
    for a in assignments:
        early = data.states[a.unit_id]
        if early.material_version != a.material_version:
            raise ValueError("实投素材与分流计划不一致")
        counts[a.material_version][early.state] += 1
    return versions, rates, counts


def project(counts, rates, offer):
    kept, returned = expected_counts(counts, rates)
    price = Fraction(str(offer.ledger.true_net_price)) * 100
    if price.denominator != 1:
        raise ValueError("到手价最多两位小数")
    cost = offer.unit_fen
    parts = {
        "gmv": (kept + returned) * price,
        "refund": -returned * price,
        "goods_and_other": -kept * cost.goods_and_other,
        "subsidy": -kept * cost.subsidy,
        "installation": -(kept + returned) * cost.installation,
        "reverse": -returned * cost.reverse,
    }
    return kept, returned, parts


def freeze(data: Campaign):
    if getattr(data, "campaign_version", None) == 2:
        from .campaign_v2 import decide

        return decide(data)
    plan = data.roster.plan
    versions, rates, counts = validate_snapshot(data)
    predicted, baseline, report = {}, {}, {}
    for version in versions:
        c = counts[version]
        n = c.total()
        if not n:
            raise ValueError("存在空组")
        offer = data.offers[version]
        _, _, parts = project(c, rates, offer)
        predicted[version] = sum(parts.values()) * 10 / n
        baseline[version] = Fraction(c["open"], n)
        report[version] = {
            "assigned": n,
            "open_rate": float(baseline[version]),
            "components": {k: float(v * 10 / n) for k, v in parts.items()},
            "yuan_per_1000": float(predicted[version]),
            "findings": explain(offer),
        }
    # Both rules choose control on an exact tie.
    body = {
        "protocol": "assigned-cny-3d-14d-v1",
        "experiment_id": plan.experiment_id,
        "input_sha256": digest(data.model_dump(mode="json")),
        "versions": report,
        "pick": max(versions, key=predicted.get),
        "baseline": max(versions, key=baseline.get),
    }
    return {**body, "sha256": digest(body)}


def settle(data: Campaign, saved: dict, actual: Settlement):
    if getattr(data, "campaign_version", 1) != getattr(actual, "campaign_version", 1):
        raise ValueError("活动与结算协议不一致")
    lock = freeze(data)
    if saved != lock:
        raise ValueError("与预先保存的预测摘要不一致")
    if getattr(data, "campaign_version", None) == 2:
        from .campaign_events import reconcile_events

        return reconcile_events(data, lock, actual)
    if (
        actual.experiment_id != lock["experiment_id"]
        or actual.through != data.as_of + timedelta(days=11)
        or set(actual.accounts) != set(data.states)
    ):
        raise ValueError("结算活动、14 天窗口或完整分流名单不一致")
    totals = defaultdict(Counter)
    for a in data.roster.allocate():
        r = actual.accounts[a.unit_id]
        p, f = r.paid_day, r.refunded_day
        if (
            (p is not None and not 1 <= p <= 14)
            or (p is None and r.gmv)
            or (f is not None and (p is None or not p <= f <= 14))
            or (r.refund != (r.gmv if f is not None else 0))
        ):
            raise ValueError("仅支持一次支付、全额退款，日期或金额不一致")
        early = "refunded" if f and f <= 3 else "open" if p and p <= 3 else "unpaid"
        if data.states[a.unit_id].state != early:
            raise ValueError("支付退款时间与锁定快照不一致")
        net = (
            r.gmv
            - r.refund
            - r.goods_and_other
            - r.subsidy
            - r.installation
            - r.reverse
        )
        totals[a.material_version].update(
            n=1,
            net=net,
            paid=int(p is not None),
            refunded=int(f is not None),
            complaint=r.complaint,
            extra_charge=r.extra_charge,
            cancelled=r.cancelled,
        )
    value = {v: Fraction(t["net"] * 10, t["n"]) for v, t in totals.items()}
    best = max(value.values())
    loss = best - value[lock["pick"]]
    reference = best - value[lock["baseline"]]
    return {
        "experiment_id": lock["experiment_id"],
        "sha256": lock["sha256"],
        "pick": lock["pick"],
        "baseline": lock["baseline"],
        "observed": {
            v: {
                "yuan_per_1000": float(value[v]),
                "assigned": t["n"],
                "rates": {
                    k: t[k] / t["n"]
                    for k in (
                        "paid",
                        "refunded",
                        "complaint",
                        "extra_charge",
                        "cancelled",
                    )
                },
            }
            for v, t in totals.items()
        },
        "regret": float(loss),
        "baseline_regret": float(reference),
        "gain": float(reference - loss),
    }


def main():
    from .campaign_v2 import load_campaign, load_settlement

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--settlement", type=Path)
    args = parser.parse_args()
    campaign = load_campaign(args.campaign.read_text(encoding="utf-8-sig"))
    if args.settlement:
        saved = json.loads(args.report.read_text(encoding="utf-8-sig"))
        actual = load_settlement(args.settlement.read_text(encoding="utf-8-sig"))
        print(json.dumps(settle(campaign, saved, actual), ensure_ascii=False, indent=2))
    else:
        report = freeze(campaign)
        with args.report.open("x", encoding="utf-8") as out:
            json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)
        print(report["sha256"])


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        from .campaign_v2 import issue

        raise SystemExit(json.dumps(issue(exc), ensure_ascii=False)) from None
