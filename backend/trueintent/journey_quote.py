"""Post-exposure ledger. No fields here belong in a consumer prompt."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from .journey_metrics import amount, dec, fraction, mean
from .pricing import DiscountRule, QuoteInput, money, quote
from .promo_compliance import condition_check, price_facts


class Fee(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    amount: Decimal = Field(ge=0)
    required: bool = True
    included: bool = False
    condition: str = ""
    applies: Literal["eligible", "ineligible", "unknown"] = "eligible"
    disclosed_at: int | None = None


Eligibility = Literal["eligible", "ineligible", "unknown"]


class Scenario(BaseModel):
    sku_id: str = Field(min_length=1)
    unit_price: Decimal = Field(ge=0)
    currency: str = "CNY"
    version: str = "1"
    source: str = "人工录入"
    valid_at: str = ""
    active: bool = True
    rules: list[DiscountRule] = []
    fees: list[Fee] = []
    bindings: dict[str, str] = {}
    groups: dict[str, dict[str, Eligibility]] = {}
    alternatives: list[dict[str, Eligibility]] = []
    conditions: list[str] = []
    verified_total: Decimal | None = Field(None, ge=0)

    @model_validator(mode="after")
    def unique(self):
        ids = [x.id for x in self.fees + self.rules]
        if (
            len(set(ids)) != len(ids)
            or set(self.bindings.values()) - self.groups.keys()
        ):
            raise ValueError("费用或优惠 ID 重复，或资格组不存在")
        for group in [*self.groups.values(), *self.alternatives]:
            if group.keys() - set(ids):
                raise ValueError("未识别的优惠或费用 ID")
        return self


def calculate(step, pid, ledger, confirmed):
    s = step.scenario
    out = dict(status="missing_ledger", final_price=None, group="default")
    if not step.sku_id:
        return dict(out, status="unconfirmed_sku" if s or ledger else "missing_ledger")
    if not s:
        if ledger and confirmed == step.sku_id:
            out.update(
                status="confirmed_simple",
                final_price=amount(dec(ledger.true_net_price)),
            )
        elif ledger:
            out["status"] = "unconfirmed_scope"
        return out
    if not s.active or s.sku_id != step.sku_id or s.currency != step.currency:
        return dict(out, status="expired" if not s.active else "scope_mismatch")
    group = s.bindings.get(pid, "default")
    out.update(group=group, rule_version=s.version, source=s.source)
    eligible = s.groups.get(group, {})
    rules = [
        r.model_copy(update={"eligibility": eligible.get(r.id, r.eligibility)})
        for r in s.rules
    ]
    fees = [
        f.model_copy(update={"applies": eligible.get(f.id, f.applies)})
        for f in s.fees
        if not f.included and (f.required or f.id in step.optional_services)
    ]
    pending = [r.id for r in rules if r.eligibility == "unknown"] + [
        f.id for f in fees if f.applies == "unknown"
    ]

    def trial(state):
        chosen = [
            r.model_copy(update={"eligibility": state.get(r.id, r.eligibility)})
            for r in rules
        ]
        charged = [f for f in fees if state.get(f.id, f.applies) == "eligible"]
        try:
            q = QuoteInput(
                unit_price=s.unit_price,
                quantity=step.quantity,
                rules=chosen,
                other_service_fee=sum(f.amount for f in charged),
            )
        except ValidationError as exc:
            return dict(
                status="rule_conflict", final_price=None, issue=exc.errors()[0]["msg"]
            )
        calc = quote(q)
        return dict(
            **{
                k: float(v) if isinstance(v, Decimal) else v
                for k, v in calc.items()
                if k != "applied_rules"
            },
            applied_rules=[
                dict(
                    r,
                    discount=float(r["discount"]),
                    merchandise_after=float(r["merchandise_after"]),
                )
                for r in calc["applied_rules"]
            ],
            charged_fees=[f.model_dump(mode="json") for f in charged],
        )

    if pending:
        choices = (
            [{pending[0]: e} for e in ("eligible", "ineligible")]
            if len(pending) == 1
            else s.alternatives
        )
        options = [
            dict(state=c, **trial(c))
            for c in choices
            if set(c) == set(pending) and "unknown" not in c.values()
        ]
        return dict(
            out, status="requires_eligibility", pending=pending, alternatives=options
        )
    out.update(trial({}))
    if (
        s.verified_total is not None
        and out["final_price"] is not None
        and money(s.verified_total) != dec(out["final_price"])
    ):
        out.update(
            status="settlement_conflict",
            computed=out["final_price"],
            verified=float(s.verified_total),
            final_price=None,
        )
    return out


def audit(report, steps, personas, ledger, confirmed):
    w = {p.id: dec(p.weight) for p in personas}
    first = {}
    conditions = list(
        dict.fromkeys(
            (ledger.mandatory_conditions if ledger else [])
            + [c for s in steps if s.scenario for c in s.scenario.conditions]
        )
    )
    observed = [
        {
            ev["step_index"]: ev["response"]["perceived_price_now"]
            for ev in t["events"][: t["valid_events"]]
            if ev["status"] == "ok"
        }
        for t in report["persona_trajectories"]
    ]
    for i, (step, m) in enumerate(zip(steps, report["steps"])):
        txt = step.visible_summary + "\n" + step.visible_price_text
        facts = price_facts(txt)
        m["scan_scope"] = (
            "仅价格" if not step.visible_summary.strip() else step.coverage
        )
        checks = [condition_check(c, txt) for c in conditions]
        m["events"] = []
        for check in checks:
            if check["status"] == "disclosed" and check["text"] not in first:
                first[check["text"]] = step.step_index
                m["events"].append("首次披露 " + check["text"])
        if i:
            prev = steps[i - 1]
            for key, label in [
                ("sku_id", "换规格"),
                ("quantity", "件数改变"),
                ("optional_services", "可选服务改变"),
            ]:
                if getattr(prev, key) != getattr(step, key):
                    m["events"].append(label)
            if step.scenario:
                if not step.scenario.active:
                    m["events"].append("活动失效")
                for f in step.scenario.fees:
                    if f.disclosed_at == step.step_index:
                        m["events"].append("首次披露服务 " + f.name)
        rows = {}
        gaps = {}
        for p, prices in zip(personas, observed):
            r = calculate(step, p.id, ledger, confirmed)
            value = prices.get(step.step_index)
            r.update(perceived=value, gap=None)
            if value is not None and r["final_price"] is not None:
                gaps[p.id] = dec(r["final_price"]) - dec(value)
                r["gap"] = amount(gaps[p.id])
            if value is not None and len(r.get("pending", [])) == 1:
                totals = [
                    dec(x["final_price"])
                    for x in r["alternatives"]
                    if x["final_price"] is not None
                ]
                if len(totals) == 2:
                    r["possible_gap"] = [
                        amount(v - dec(value)) for v in (min(totals), max(totals))
                    ]
            if i:
                prior = report["steps"][i - 1]["quotes"][p.id]
                if prior["gap"] is not None and r["gap"] is not None:
                    dt = dec(r["final_price"]) - dec(prior["final_price"])
                    dp = dec(value) - dec(prior["perceived"])
                    dg = dt - dp
                    fee = dec(r.get("service_fees", 0)) - dec(
                        prior.get("service_fees", 0)
                    )
                    base = dec(r.get("base_merchandise", 0)) - dec(
                        prior.get("base_merchandise", 0)
                    )
                    discount = dec(prior.get("total_discount", 0)) - dec(
                        r.get("total_discount", 0)
                    )
                    label = (
                        "换规格"
                        if prev.sku_id != step.sku_id
                        else "购物篮改变"
                        if prev.quantity != step.quantity
                        or prev.optional_services != step.optional_services
                        else "客观变价"
                        if dt
                        else "原有低估在此屏纠正"
                        if prior["gap"] > 0 and r["gap"] == 0
                        else "感知变化"
                        if dp
                        else "持平"
                    )
                    r["decomposition"] = dict(
                        delta_p=amount(dp),
                        delta_t=amount(dt),
                        delta_g=amount(dg),
                        base=amount(base),
                        fee=amount(fee),
                        discount=amount(discount),
                        unexplained=amount(dt - base - fee - discount),
                        label=label,
                    )
            rows[p.id] = r
        statuses = {r["status"] for r in rows.values()}
        m.update(
            quotes=rows,
            quote_status=next(iter(statuses)) if len(statuses) == 1 else "mixed",
            price_facts=facts,
            conditions=checks,
            verifiable=fraction(gaps, w, w),
            unverifiable=fraction(w.keys() - gaps.keys(), w, w),
            mean_signed_gap=amount(mean(gaps, w)),
            mae=amount(mean({p: abs(g) for p, g in gaps.items()}, w)),
            underestimated=fraction([p for p, g in gaps.items() if g > 0], gaps, w),
            overestimated=fraction([p for p, g in gaps.items() if g < 0], gaps, w),
        )
    report["first_disclosure"] = first
    report["undisclosed_in_sample"] = [c for c in conditions if c not in first]
    report["first_promise"] = next(
        (m["step_index"] for m in report["steps"] if m["price_facts"]), None
    )
    report["first_clear_total"] = next(
        (
            m["step_index"]
            for m in report["steps"]
            if any(f["role"] == "total" for f in m["price_facts"])
            and all(c in first and first[c] <= m["step_index"] for c in conditions)
        ),
        None,
    )
