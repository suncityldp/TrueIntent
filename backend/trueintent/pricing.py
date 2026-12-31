"""Deterministic quote from explicitly supplied promotion rules."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel, Field, model_validator


VERSION = "structured-promotion-v1"
CENT = Decimal("0.01")


class DiscountRule(BaseModel):
    id: str = Field(min_length=1)
    kind: Literal["instant_reduction", "threshold_reduction", "percentage", "coupon", "subsidy", "bundle", "trade_in"]
    source_text: str = Field(min_length=1)
    eligibility: Literal["eligible", "ineligible", "unknown"]
    amount: Decimal | None = Field(default=None, ge=0)
    rate: Decimal | None = Field(default=None, ge=0, le=1)
    cap: Decimal | None = Field(default=None, ge=0)
    minimum_subtotal: Decimal | None = Field(default=None, ge=0)
    minimum_quantity: int | None = Field(default=None, ge=2)
    exclusive_group: str = ""

    @model_validator(mode="after")
    def valid_formula(self):
        if (self.amount is None) == (self.rate is None):
            raise ValueError("每条优惠须且仅须填写固定减额或折扣比例")
        if self.kind == "percentage" and self.rate is None:
            raise ValueError("比例折扣须填写折扣比例")
        if self.kind in ("instant_reduction", "threshold_reduction", "trade_in") and self.amount is None:
            raise ValueError("立减、满减和以旧换新须填写固定减额")
        if self.kind == "threshold_reduction" and self.minimum_subtotal is None:
            raise ValueError("满减须填写门槛金额")
        if self.kind == "bundle" and self.minimum_quantity is None:
            raise ValueError("套购须填写最少件数")
        return self


class QuoteInput(BaseModel):
    quote_version: Literal[1] = 1
    unit_price: Decimal = Field(ge=0)
    quantity: int = Field(ge=1)
    shipping_fee: Decimal = Field(default=Decimal(0), ge=0)
    installation_fee: Decimal = Field(default=Decimal(0), ge=0)
    other_service_fee: Decimal = Field(default=Decimal(0), ge=0)
    rules: list[DiscountRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_and_compatible_rules(self):
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("优惠规则 ID 必须唯一")
        groups = [rule.exclusive_group for rule in self.rules if rule.eligibility == "eligible" and rule.exclusive_group]
        if len(groups) != len(set(groups)):
            raise ValueError("互斥优惠组只能选择一条符合资格的规则")
        return self


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def quote(request: QuoteInput) -> dict:
    base = money(request.unit_price * request.quantity)
    pending = [rule.id for rule in request.rules if rule.eligibility == "unknown"]
    if pending:
        return {
            "algorithm_version": VERSION,
            "status": "requires_eligibility",
            "base_merchandise": base,
            "pending_rule_ids": pending,
            "final_price": None,
            "calculation_note": "有优惠资格未确认，不能计算确定的到手价。",
        }

    subtotal = base
    applied = []
    for rule in request.rules:
        if rule.eligibility == "ineligible":
            status, discount = "ineligible", Decimal(0)
        elif rule.minimum_quantity is not None and request.quantity < rule.minimum_quantity:
            status, discount = "below_quantity_threshold", Decimal(0)
        elif rule.minimum_subtotal is not None and subtotal < rule.minimum_subtotal:
            status, discount = "below_amount_threshold", Decimal(0)
        else:
            calculated = rule.amount if rule.amount is not None else subtotal * rule.rate
            discount = min(subtotal, money(min(calculated, rule.cap)) if rule.cap is not None else money(calculated))
            status = "applied"
            subtotal -= discount
        applied.append({"id": rule.id, "kind": rule.kind, "source_text": rule.source_text, "status": status, "discount": discount, "merchandise_after": subtotal})

    fees = money(request.shipping_fee + request.installation_fee + request.other_service_fee)
    return {
        "algorithm_version": VERSION,
        "status": "quoted",
        "base_merchandise": base,
        "applied_rules": applied,
        "total_discount": base - subtotal,
        "discounted_merchandise": subtotal,
        "service_fees": fees,
        "final_price": subtotal + fees,
        "calculation_note": "优惠按输入顺序作用于当前商品小计；门槛也按该顺序检查。服务费用在优惠后加入。",
    }
