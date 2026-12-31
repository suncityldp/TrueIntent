"""CNY quote graph. All book entries are integer fen. No implicit v1 conversion."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import timedelta, timezone
from itertools import islice, product
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)

from .scan_v2 import Evidence, Scope, independent_evidence

Fen = Annotated[int, Field(strict=True, ge=0, le=10**12)]
Positive = Annotated[int, Field(strict=True, gt=0, le=10**12)]
Key = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^?#\r\n]+$")]
POLICY_URL = "https://www.mofcom.gov.cn/zwgk/zcfb/art/2025/art_fca1a108eea64d0a858c6d6136455d45.html"
VERSION = "promotion-2.0-half-up"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Line(Strict):
    line_id: Key
    sku_id: Key
    quantity: Annotated[int, Field(strict=True, gt=0, le=10000)]
    unit_promo_fen: Fen
    unit_list_fen: Fen | None = None
    eligible_group: str | None = None
    policy_ref: str | None = None
    category: str | None = None
    efficiency: Positive | None = None


class Rule(Strict):
    rule_id: Key
    stage: Literal["discount", "policy"] = "discount"
    kind: Literal["fixed", "rate", "step"]
    source_ref: Key
    eligibility: StrictBool | None
    applies_to: list[Key] = Field(min_length=1)
    threshold_basis: Literal["promo_base", "balance"] = "promo_base"
    rate_basis: Literal["promo_base", "balance"] = "balance"
    threshold_fen: Fen = 0
    amount_fen: Fen | None = None
    rate_bps: Annotated[int, Field(strict=True, ge=0, le=10000)] | None = None
    cap_fen: Fen | None = None
    max_times: Positive | None = None
    step_every_fen: Positive | None = None
    first_discount_fen: Fen | None = None
    minimum_quantity: Positive = 1
    exclusive_group: Key | None = None
    after: list[Key] = []
    requires: list[Key] = []
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    regions: list[Key] = []
    needs_basket: StrictBool = False
    policy: Literal["cn-appliance-2026"] | None = None
    quota_available: StrictBool | None = None

    @model_validator(mode="after")
    def formula(self):
        if self.kind == "rate":
            if self.rate_bps is None or self.amount_fen is not None:
                raise ValueError("rate_requires_bps")
        elif self.amount_fen is None or self.rate_bps is not None:
            raise ValueError("missing_fixed_amount")
        if (self.kind == "step") != (self.step_every_fen is not None):
            raise ValueError("invalid_step_every_fen")
        if self.first_discount_fen is not None and (
            self.kind != "step" or not self.threshold_fen
        ):
            raise ValueError("first_threshold_required")
        if self.starts_at and self.ends_at and self.starts_at >= self.ends_at:
            raise ValueError("invalid_window")
        if self.policy and (
            self.stage != "policy"
            or self.rate_bps != 1500
            or self.cap_fen != 150000
            or self.rate_basis != "balance"
            or not self.regions
        ):
            raise ValueError("invalid_policy_template")
        return self


class Flow(Strict):
    event_id: Key
    order_line_id: Key
    payer: Key
    payee: Key
    kind: Literal[
        "deposit",
        "service_now",
        "service_later",
        "asset_credit",
        "asset_income",
        "rebate",
        "card",
        "coupon",
        "points",
        "merchant_receivable",
    ]
    amount_fen: Fen
    due_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    condition: str = ""
    status: Literal["paid", "confirmed", "pending", "conditional", "received"]
    included_in: Literal["checkout", "prior", "none"] = "none"
    source_ref: Key | None = None
    quantity_unknown: StrictBool = False


class QuoteV2(Strict):
    quote_version: Literal[2]
    currency: Literal["CNY"]
    lines: list[Line] = Field(min_length=1, max_length=200)
    rules: list[Rule] = Field(default_factory=list, max_length=64)
    flows: list[Flow] = Field(default_factory=list, max_length=500)
    scope: Scope | None = None
    source_ref: Key | None = None
    evidence: list[Evidence] = Field(default_factory=list, max_length=64)
    observed_at: AwareDatetime | None = None
    basket_complete: StrictBool | None = None
    advertised_price_fen: Fen | None = None
    perceived_price_fen: Fen | None = None
    advertised_basis: Literal["checkout", "total", "installment", "unknown"] = (
        "checkout"
    )
    budget_now_fen: Fen | None = None
    invoice_fen: Fen | None = None
    selected: dict[str, Key] = {}
    allowed_combinations: list[list[Key]] | None = Field(default=None, max_length=512)
    synthetic: StrictBool = False

    @model_validator(mode="after")
    def check_graph(self):
        lines = {l.line_id for l in self.lines}
        ids = {r.rule_id for r in self.rules}
        if len(lines) != len(self.lines) or len(ids) != len(self.rules):
            raise ValueError("duplicate_line_or_rule")
        for r in self.rules:
            if (
                len(set(r.applies_to)) != len(r.applies_to)
                or not set(r.applies_to) <= lines
            ):
                raise ValueError("invalid_applies_to")
            if not set(r.after + r.requires) <= ids:
                raise ValueError("invalid_dependency")
        if any(not set(row) <= ids for row in self.allowed_combinations or []):
            raise ValueError("unknown_combination_rule")
        if any(
            not any(r.exclusive_group == group and r.rule_id == key for r in self.rules)
            for group, key in self.selected.items()
        ):
            raise ValueError("invalid_selection")
        if any(f.order_line_id not in lines for f in self.flows):
            raise ValueError("invalid_flow_line")
        independent_evidence(
            self.evidence, self.scope, self.source_ref, self.observed_at
        )
        unique_flows(self)
        ordered(self)
        return self


def unique_flows(q):
    entries = {}
    for f in q.flows:
        if entries.setdefault(f.event_id, f) != f:
            raise ValueError("conflicting_event_id")
    return list(entries.values())


def ordered(q):
    discounts = {r.rule_id for r in q.rules if r.stage == "discount"}
    deps = {
        r.rule_id: set(r.after + r.requires)
        | (discounts if r.stage == "policy" else set())
        for r in q.rules
    }
    result = []
    remaining = {r.rule_id: r for r in q.rules}
    while remaining:
        ready = sorted(k for k in remaining if not deps[k].intersection(remaining))
        if not ready:
            raise ValueError("cyclic_or_backwards_dependency")
        for key in ready:
            for predecessor in list(deps[key]):
                deps[key].update(deps[predecessor])
            result.append(remaining.pop(key))
    return result, deps


def restrictions(q, r, lines):
    if r.needs_basket and q.basket_complete is not True:
        return "missing_basket"
    if r.regions:
        if not q.scope or not q.scope.region:
            return "missing_region"
        if q.scope.region not in r.regions:
            return "region_mismatch"
    when = q.observed_at
    if (r.starts_at or r.ends_at or r.policy) and not when:
        return "missing_date"
    if (r.starts_at and when < r.starts_at) or (r.ends_at and when >= r.ends_at):
        return "outside_window"
    if r.policy:
        if when.astimezone(timezone(timedelta(hours=8))).year != 2026:
            return "outside_policy_year"
        if r.quota_available is None:
            return "missing_quota"
        if not r.quota_available:
            return "quota_exhausted"
        if len(r.applies_to) != 1:
            return "missing_single_eligible_unit"
        item = lines[r.applies_to[0]]
        if not item.category or not item.efficiency:
            return "missing_category_or_efficiency"
        if item.efficiency != 1 or item.category not in (
            "冰箱",
            "洗衣机",
            "电视",
            "空调",
            "热水器",
            "电脑",
        ):
            return "category_ineligible"
        if item.quantity != 1:
            return "missing_single_eligible_unit"
    return None


def allocate(amount, weights, balances, lines):
    # Cap first, then redistribute the residual only among unsaturated rows.
    left = amount
    result = dict.fromkeys(weights, 0)
    while left:
        keys = [k for k in weights if balances[k] > result[k] and weights[k]]
        total = sum(weights[k] for k in keys)
        if not total:
            raise ValueError("allocation_exceeds_balance")
        portions = {k: divmod(left * weights[k], total) for k in keys}
        for k, (n, _) in portions.items():
            delta = min(n, balances[k] - result[k])
            result[k] += delta
            left -= delta
        for k in sorted(keys, key=lambda k: (-portions[k][1], lines[k].sku_id, k)):
            if left and balances[k] > result[k]:
                result[k] += 1
                left -= 1
    assert sum(result.values()) == amount
    return result


def cash(q, subtotal):
    flows = unique_flows(q)

    def total(kind, *states):
        return sum(
            f.amount_fen
            for f in flows
            if f.kind == kind
            and f.status in states
            and f.included_in == "none"
            and f.source_ref
        )

    prior = total("deposit", "paid")
    now = (
        subtotal
        + total("service_now", "confirmed", "paid")
        - prior
        - total("asset_credit", "confirmed", "paid")
    )
    if now < 0:
        raise ValueError("credits_exceed_checkout")
    cumulative = prior + now + total("service_later", "confirmed", "paid")
    if total("rebate", "received") > cumulative:
        raise ValueError("rebates_exceed_cash")
    gap = (
        now - q.advertised_price_fen
        if q.advertised_price_fen is not None and q.advertised_basis == "checkout"
        else None
    )
    return {
        "checkout_pay_now_fen": now,
        "prior_cash_fen": prior,
        "total_cost_to_use_fen": cumulative,
        "effective_post_rebate_fen": cumulative - total("rebate", "received"),
        "expected_rebate_fen": total("rebate", "confirmed"),
        "advertised_price_fen": q.advertised_price_fen,
        "perceived_price_fen": q.perceived_price_fen,
        "advertised_gap_fen": gap,
        "budget_shortfall_fen": None
        if q.budget_now_fen is None
        else max(0, now - q.budget_now_fen),
        "asset_income_fen": total("asset_income", "confirmed", "received"),
        "merchant_received_fen": total("merchant_receivable", "received"),
        "merchant_outstanding_fen": total(
            "merchant_receivable", "pending", "confirmed"
        ),
        "conditional_costs": [
            {
                "event_id": f.event_id,
                "total_fen": None if f.quantity_unknown else cumulative + f.amount_fen,
            }
            for f in flows
            if f.kind == "service_later"
            and f.included_in == "none"
            and f.status in ("pending", "conditional")
        ],
        "pending_event_ids": [
            f.event_id
            for f in flows
            if not f.source_ref or f.status in ("conditional", "pending")
        ],
        "money_flows": [f.model_dump(mode="json") for f in flows],
    }


def calculate(q, rules, deps, enabled, lines, excluded):
    base = {k: l.unit_promo_fen * l.quantity for k, l in lines.items()}
    balances = base.copy()
    trace = []
    applied = set()
    allocations = {}
    categories = set()

    def interacts(r):
        return (
            r.threshold_basis == "balance"
            or r.kind == "rate"
            and r.rate_basis == "balance"
        )

    for i, r in enumerate(rules):
        key = r.rule_id
        before = sum(balances[k] for k in r.applies_to)
        original = sum(base[k] for k in r.applies_to)
        basis = before if r.threshold_basis == "balance" else original
        rate_base = before if r.rate_basis == "balance" else original
        reason = excluded.get(key)
        if not reason and key not in enabled:
            reason = "ineligible_or_not_selected"
        if not reason and not set(r.requires) <= applied:
            return "required_rule_not_applied"
        if not reason:
            for prev in rules[:i]:
                if (
                    prev.rule_id not in enabled
                    or prev.rule_id in deps[key]
                    or not set(r.applies_to).intersection(prev.applies_to)
                ):
                    continue
                if interacts(prev) or interacts(r):
                    return "ambiguous_order"
        if not reason and (
            basis < r.threshold_fen
            or sum(lines[k].quantity for k in r.applies_to) < r.minimum_quantity
        ):
            reason = "below_threshold"
        if r.kind == "rate":
            raw = (rate_base * r.rate_bps + 5000) // 10000
        elif r.kind == "step":
            count = (
                basis // r.step_every_fen
                if r.first_discount_fen is None
                else 1 + max(0, basis - r.threshold_fen) // r.step_every_fen
            )
            count = min(count, r.max_times) if r.max_times else count
            raw = (
                count * r.amount_fen
                if r.first_discount_fen is None
                else r.first_discount_fen + (count - 1) * r.amount_fen
            )
            if not count and not reason:
                reason = "below_step"
        else:
            raw = r.amount_fen
        if r.policy and not reason:
            category = lines[r.applies_to[0]].category
            if category in categories:
                return "duplicate_policy_category"
            categories.add(category)
        capped = min(raw, r.cap_fen) if r.cap_fen is not None else raw
        if (
            not reason
            and capped > before
            and any(
                p.rule_id in applied - deps[key]
                and set(p.applies_to).intersection(r.applies_to)
                for p in rules[:i]
            )
        ):
            return "ambiguous_order"
        discount = 0 if reason else min(before, capped)
        if not reason:
            applied.add(key)
        weights = (
            balances
            if (r.rate_basis if r.kind == "rate" else r.threshold_basis) == "balance"
            else base
        )
        allocation = allocate(
            discount, {k: weights[k] for k in r.applies_to}, balances, lines
        )
        for k, value in allocation.items():
            balances[k] -= value
        allocations[key] = allocation
        trace.append(
            {
                "rule_id": key,
                "stage": r.stage,
                "matched": not reason,
                "reason": reason,
                "before_fen": before,
                "basis_fen": rate_base if r.kind == "rate" else basis,
                "threshold_basis_fen": basis,
                "rate_bps": r.rate_bps,
                "uncapped_fen": raw,
                "cap_fen": r.cap_fen,
                "discount_fen": discount,
                "after_fen": before - discount,
                "rounding": "half_up",
                "source_ref": r.source_ref,
                "policy_url": POLICY_URL if r.policy else None,
            }
        )
    subtotal = sum(balances.values())
    return dict(
        assumptions={r.rule_id: r.rule_id in enabled for r in rules},
        rule_trace=trace,
        allocations=allocations,
        line_balances_fen=balances,
        discount_total_fen=sum(base.values()) - subtotal,
        invoice_fen=q.invoice_fen,
        **cash(q, subtotal),
    )


def findings(q, s, conflict):
    result = []
    for code, delta in [
        ("cash_outlay_shock", s["advertised_gap_fen"]),
        ("settlement_conflict", 1 if conflict else None),
    ]:
        if delta is None or delta <= 0:
            continue
        result.append(
            {
                "code": code,
                "tags": [code],
                "type": "amount",
                "strength": "independent" if conflict else "rule_based",
                "severity": "review",
                "applies_to": s["assumptions"],
                "object": "checkout_pay_now_fen",
                "source_ref": q.source_ref,
                "screen": None,
                "position": None,
                "original": q.advertised_price_fen,
                "basis": s["rule_trace"],
                "action": "核对收银台实付、返还时点与适用条件",
                "retest": "同规格同资格复算",
            }
        )
    return result


def evaluate_quote(q: QuoteV2) -> dict:
    rules, deps = ordered(q)
    lines = {l.line_id: l for l in q.lines}
    excluded = {
        r.rule_id: why
        for r in rules
        if r.eligibility is not False and (why := restrictions(q, r, lines))
    }
    scoped = (
        q.scope
        and q.scope.complete()
        and len(lines) == 1
        and all(
            l.sku_id == q.scope.sku_id and l.quantity == q.scope.quantity
            for l in q.lines
        )
    )
    verified = [
        e
        for e in independent_evidence(q.evidence, q.scope, q.source_ref, q.observed_at)
        if scoped
        and not q.synthetic
        and (
            e.price_basis == "pay_now"
            or (
                e.price_basis == "total"
                and not any(f.kind == "deposit" for f in q.flows)
            )
        )
        and e.amount_fen is not None
        and e.source_kind
        in ("verified_receipt", "verified_checkout", "settlement_event")
    ]
    values = sorted({e.amount_fen for e in verified})
    digest = hashlib.sha256(
        json.dumps(q.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    result = {
        "analysis_id": digest,
        "algorithm_version": VERSION,
        "currency": "CNY",
        "quote_version": 2,
        "synthetic": q.synthetic,
        "status": "quoted",
        "verification_state": "rule_based"
        if scoped or q.scope is None
        else "unknown_scope",
        "verified_price_fen": None,
        "evidence": [e.model_dump(mode="json") for e in verified],
        "scenarios": [],
        "excluded": excluded,
        "excluded_combinations": [],
        "findings": [],
    }
    if any(reason.startswith("missing_") for reason in excluded.values()):
        return dict(
            result, status="requires_evidence", verification_state="unknown_scope"
        )
    fixed = set()
    groups = defaultdict(list)
    for r in rules:
        if r.rule_id in excluded or r.eligibility is False:
            continue
        if r.exclusive_group:
            groups[r.exclusive_group].append(r)
        elif r.eligibility:
            fixed.add(r.rule_id)
    choices = [
        [None, r.rule_id]
        for r in rules
        if not r.exclusive_group and r.eligibility is None and r.rule_id not in excluded
    ]
    if set(q.selected) - set(groups):
        return dict(
            result, status="selection_unavailable", verification_state="unverified"
        )
    for group, items in groups.items():
        keys = [r.rule_id for r in items]
        if group in q.selected:
            if q.selected[group] not in keys:
                return dict(result, status="selection_unavailable")
            choices.append([q.selected[group]])
        else:
            choices.append(
                keys + ([None] if all(r.eligibility is None for r in items) else [])
            )
    if q.allowed_combinations is None:
        candidates = (fixed | {x for x in row if x} for row in product(*choices))
    else:
        candidates = (set(row) for row in q.allowed_combinations)
    seen = set()
    for n, enabled in enumerate(islice(candidates, 4097)):
        if n == 4096:
            result["status"] = "incomplete_scenarios"
            break
        if frozenset(enabled) in seen:
            continue
        seen.add(frozenset(enabled))
        remaining = enabled - fixed
        if (
            not fixed <= enabled
            or any(
                (
                    len(remaining.intersection(opts)) != 1
                    if None not in opts
                    else len(remaining.intersection(opts)) > 1
                )
                for opts in choices
            )
            or not remaining <= set().union(*choices)
        ):
            result["excluded_combinations"].append(
                {"enabled": sorted(enabled), "reason": "eligibility_constraint"}
            )
            continue
        s = calculate(q, rules, deps, enabled, lines, excluded)
        if isinstance(s, str):
            if s in ("ambiguous_order", "duplicate_policy_category"):
                return dict(
                    result,
                    status=s,
                    scenarios=[],
                    findings=[],
                    verification_state="unverified",
                )
            result["excluded_combinations"].append(
                {"enabled": sorted(enabled), "reason": s}
            )
            continue
        if len(result["scenarios"]) >= 64:
            result["status"] = "incomplete_scenarios"
            break
        conflict = bool(values and values != [s["checkout_pay_now_fen"]])
        state = (
            "conflict"
            if conflict
            else "verified"
            if values
            else result["verification_state"]
        )
        s.update(
            scenario_id=f"s{len(result['scenarios']) + 1}",
            verification_state=state,
            findings=findings(q, s, conflict),
            verified_amounts_fen=values,
            settlement_deltas_fen=[v - s["checkout_pay_now_fen"] for v in values],
        )
        result["findings"].extend(s["findings"])
        result["scenarios"].append(s)
    if not result["scenarios"]:
        return dict(
            result, status="no_feasible_scenario", verification_state="unverified"
        )
    if any(s["verification_state"] == "conflict" for s in result["scenarios"]):
        result["verification_state"] = "conflict"
    elif (
        values
        and len(result["scenarios"]) == 1
        and result["status"] == "quoted"
        and all(len(opts) == 1 for opts in choices)
    ):
        result.update(verification_state="verified", verified_price_fen=values[0])
    return result
