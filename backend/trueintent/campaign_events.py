"""Single-payment event ledger. Validate the entire batch before reporting any totals."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .campaign import Amount, Record
from .preregistration import digest

Key = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^?#\r\n]+$")]
Retention = Literal["unpaid", "retained", "cancelled", "returned", "pending"]
Kind = Literal[
    "payment",
    "partial_refund",
    "full_refund",
    "price_protection",
    "compensation",
    "subsidy_received",
    "subsidy_reversal",
    "merchant_subsidy",
    "goods_cost",
    "installation",
    "reverse_logistics",
    "other_cost",
]
COSTS = ("merchant_subsidy", "goods_cost", "installation", "reverse_logistics")
REFUNDS = ("partial_refund", "full_refund", "price_protection")


class Account(Record):
    retention_state: Retention


class Event(Record):
    experiment_id: Key
    unit_id: Key
    order_id: Key
    line_id: Key
    event_id: Key
    kind: Kind
    amount_fen: Amount
    occurred_at: AwareDatetime
    recorded_at: AwareDatetime
    payer: Key
    payee: Key
    source_ref: Key
    reverses_event_id: Key | None = None
    retention_state: Retention | None = None
    allocations_fen: dict[Key, Amount] | None = None

    @model_validator(mode="after")
    def check_flow(self):
        if self.recorded_at < self.occurred_at:
            raise ValueError("入账时间早于发生时间")
        if self.kind == "payment":
            valid = (
                self.payer == "buyer"
                and self.payee == "merchant"
                and self.amount_fen > 0
            )
        elif self.kind == "subsidy_received":
            valid = self.payee == "merchant" and self.payer not in ("merchant", "buyer")
        elif self.kind in (*REFUNDS, "compensation"):
            valid = (
                self.payer == "merchant"
                and self.payee == "buyer"
                and self.amount_fen > 0
            )
        else:
            valid = self.payer == "merchant" and self.payee not in ("merchant", "buyer")
        if not valid:
            raise ValueError("收付双方或金额与事件类型不符")
        if self.kind == "subsidy_reversal" and not self.reverses_event_id:
            raise ValueError("核销回退须关联原入账")
        if self.allocations_fen is not None:
            if (
                not self.allocations_fen
                or sum(self.allocations_fen.values()) != self.amount_fen
            ):
                raise ValueError("订单行分摊之和须等于事件金额")
            if self.kind not in ("payment", *REFUNDS):
                raise ValueError("仅支付及退款支持跨行分摊")
        return self

    def amounts(self):
        return (
            self.allocations_fen
            if self.allocations_fen is not None
            else {self.line_id: self.amount_fen}
        )


class SettlementV2(Record):
    campaign_version: Literal[2]
    experiment_id: Key
    through: date
    accounts: dict[Key, Account]
    events: list[Event]


def event_index(actual, start, zone):
    seen, owners, rows = {}, {}, defaultdict(list)
    for event in actual.events:
        if (
            event.experiment_id != actual.experiment_id
            or event.unit_id not in actual.accounts
        ):
            raise ValueError("事件不属于本活动分流名单")
        if event.occurred_at.astimezone(zone).date() < start:
            raise ValueError("事件早于分配日")
        if owners.setdefault(event.order_id, event.unit_id) != event.unit_id:
            raise ValueError("订单重复归属")
        if event.event_id in seen:
            if seen[event.event_id] != event:
                raise ValueError("事件 ID 相同而载荷不同")
            continue
        seen[event.event_id] = event
        rows[event.unit_id].append(event)
    return rows


def _order(events, account, early, as_of, through, zone):
    # Late facts are validated but never enter the D3/D14 snapshots.
    payment = None
    balance, subsidy, recorded = {}, {}, {}
    d3, d14, amounts, adjustments = Counter(), Counter(), Counter(), []
    days = {}
    current_state = None
    priority = {"payment": 0, "subsidy_received": 1, "full_refund": 3}
    events.sort(
        key=lambda e: (
            e.occurred_at,
            priority.get(e.kind, 2),
            e.recorded_at,
            e.event_id,
        )
    )
    for e in events:
        k, amount = e.kind, e.amount_fen
        if k == "payment":
            if payment:
                raise ValueError("仅支持一次支付")
            payment = e
            balance = e.amounts().copy()
        if (
            not payment
            or e.order_id != payment.order_id
            or e.recorded_at < payment.recorded_at
        ):
            raise ValueError("缺付款、付款前事件或订单不匹配")
        if (
            e.reverses_event_id
            and k != "subsidy_reversal"
            and (k not in REFUNDS or e.reverses_event_id != payment.event_id)
        ):
            raise ValueError("退款关联的原交易不匹配")
        if k in REFUNDS:
            remaining = sum(balance.values())
            if (k == "full_refund" and amount != remaining) or (
                k == "partial_refund" and amount >= remaining
            ):
                raise ValueError("部分退须小于余额，全退须等于余额")
            for line, part in e.amounts().items():
                if line not in balance or part > balance[line]:
                    raise ValueError("订单行错配或累计退款与价保超过实付")
                balance[line] -= part
        elif k != "payment" and e.line_id not in balance:
            raise ValueError("费用关联的订单行不存在")
        if k == "subsidy_received":
            subsidy[e.event_id] = amount
        elif k == "subsidy_reversal":
            ref = e.reverses_event_id
            source = recorded.get(ref)
            if (
                not source
                or ref not in subsidy
                or amount > subsidy[ref]
                or e.payee != source.payer
                or e.line_id != source.line_id
                or e.recorded_at < source.recorded_at
            ):
                raise ValueError("回退无对应核销依据或超过已收")
            subsidy[ref] -= amount
        recorded[e.event_id] = e
        observed = e.recorded_at.astimezone(zone).date()
        if observed > through:
            adjustments.append(e.model_dump(mode="json"))
            continue
        if observed <= as_of:
            d3[k] += amount
        d14[k] += amount
        days[e.event_id] = e.occurred_at.astimezone(zone).date().isoformat()
        if e.retention_state is not None:
            current_state = e.retention_state
    if current_state and current_state != account.retention_state:
        raise ValueError("结算履约与事件状态不一致")
    prior_state = (
        "refunded" if d3["full_refund"] else "open" if d3["payment"] else "unpaid"
    )
    if (
        prior_state != early.state
        or d3["partial_refund"] != early.partial_refund_fen
        or d3["price_protection"] != early.price_protection_fen
    ):
        raise ValueError("截至第 3 天可见的支付、退款或价保与快照不符")
    paid = bool(d14["payment"])
    state = account.retention_state
    if paid == (state == "unpaid") or (d14["full_refund"] and state == "retained"):
        raise ValueError("支付、全退和履约状态不一致")
    refund = d14["partial_refund"] + d14["full_refund"]
    cash = d14["payment"] - refund - d14["price_protection"]
    received = cash + d14["subsidy_received"] - d14["subsidy_reversal"]
    known = received - d14["compensation"] - sum(d14[k] for k in (*COSTS, "other_cost"))
    missing = [k for k in COSTS if paid and k not in d14]
    amounts.update({k + "_fen": v for k, v in d14.items()})
    amounts.update(
        payment_fen=0,
        refund_fen=refund,
        customer_net_fen=cash,
        merchant_received_fen=received,
        known_net_fen=known,
        paid_users=int(paid),
        any_refund_users=int(refund > 0),
        refund_order_count=int(refund > 0),
        retained_users=int(state == "retained"),
        fully_refunded_or_cancelled_users=int(
            bool(d14["full_refund"]) or state == "cancelled"
        ),
        pending_users=int(state == "pending"),
        returned_users=int(state == "returned"),
    )
    return dict(
        **amounts,
        contribution_fen=None if missing else known,
        missing_costs=missing,
        retention_state=state,
        adjustments=adjustments,
        postings=[e.model_dump(mode="json") for e in events if e.event_id in days],
        event_dates=days,
        order_date=days.get(payment.event_id) if payment else None,
        d3={
            "state": prior_state,
            "partial_refund_fen": d3["partial_refund"],
            "price_protection_fen": d3["price_protection"],
        },
    )


def reconcile_events(data, lock, actual: SettlementV2):
    if (
        actual.experiment_id != lock["experiment_id"]
        or actual.through != data.as_of + timedelta(days=11)
        or set(actual.accounts) != set(data.states)
    ):
        raise ValueError("结算活动、14 天窗口或完整分流名单不一致")
    rows = event_index(actual, data.as_of - timedelta(days=2), data.zone)
    accounts, totals, observed, values, adjustments = (
        {},
        defaultdict(Counter),
        {},
        {},
        [],
    )
    for a in data.roster.allocate():
        uid = a.unit_id
        row = _order(
            rows[uid],
            actual.accounts[uid],
            data.states[uid],
            data.as_of,
            actual.through,
            data.zone,
        )
        accounts[uid] = row
        adjustments.extend(row.pop("adjustments"))
        total = totals[a.material_version]
        total.update(assigned=1, incomplete_costs=int(bool(row["missing_costs"])))
        total.update(
            {k: v for k, v in row.items() if type(v) is int and k != "contribution_fen"}
        )
    for key, t in totals.items():
        n = t["assigned"]
        net = None if t["incomplete_costs"] else t["known_net_fen"]
        if net is not None:
            values[key] = Fraction(net * 10, n)
        observed[key] = dict(
            **t,
            contribution_fen=net,
            yuan_per_1000=float(values[key]) if net is not None else None,
            rates={
                "paid": t["paid_users"] / n,
                "refunded": t["any_refund_users"] / n,
                "retained": t["retained_users"] / n if not t["pending_users"] else None,
                "fully_refunded_or_cancelled": t["fully_refunded_or_cancelled_users"]
                / n,
            },
        )
    loss = reference = gain = None
    if len(values) == 2 and lock["pick"]:
        best = max(values.values())
        loss = float(best - values[lock["pick"]])
        reference = float(best - values[lock["baseline"]])
        gain = reference - loss
    return {
        "campaign_version": 2,
        "unit": "CNY_per_1000_assigned",
        "experiment_id": actual.experiment_id,
        "sha256": lock["sha256"],
        "through": actual.through.isoformat(),
        "pick": lock["pick"],
        "baseline": lock["baseline"],
        "release_pick": lock["release_pick"],
        "synthetic": lock["synthetic"],
        "observed": observed,
        "accounts": accounts,
        "adjustments": adjustments,
        "settlement_sha256": digest(
            {"accounts": accounts, "observed": observed, "lock": lock["sha256"]}
        ),
        "regret": loss,
        "baseline_regret": reference,
        "gain": gain,
    }
