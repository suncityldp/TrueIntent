"""Optional v2 counts and CNY postings for both business CSV and journey outcomes."""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

Count = Annotated[int, Field(strict=True, ge=0, le=9_007_199_254_740_991)]


class RefundBreakdown(BaseModel):
    any_refund_users: Count | None = None
    fully_refunded_or_cancelled_users: Count | None = None
    retained_users: Count | None = None
    payment_fen: Count | None = None
    refund_fen: Count | None = None
    price_protection_fen: Count | None = None
    subsidy_received_fen: Count | None = None
    subsidy_reversal_fen: Count | None = None
    compensation_fen: Count | None = None
    total_cost_fen: Count | None = None

    @field_validator(
        *[
            "any_refund_users",
            "fully_refunded_or_cancelled_users",
            "retained_users",
            "payment_fen",
            "refund_fen",
            "price_protection_fen",
            "subsidy_received_fen",
            "subsidy_reversal_fen",
            "compensation_fen",
            "total_cost_fen",
        ],
        mode="before",
    )
    @classmethod
    def csv_integer(cls, value):
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)
        return value

    def validate_breakdown(self):
        counts = (
            self.any_refund_users,
            self.fully_refunded_or_cancelled_users,
            self.retained_users,
        )
        if any(n is not None and n > self.paid_users for n in counts):
            raise ValueError("退款、全退取消或留存人数超过支付人数")
        if (self.retained_users or 0) + (
            self.fully_refunded_or_cancelled_users or 0
        ) > self.paid_users:
            raise ValueError("留存与全退取消不可重复计算")
        if (
            any(n is not None for n in counts)
            and self.refund_or_cancel_users is not None
        ):
            raise ValueError("请分别填写退款和留存人数，不要混用旧退款取消字段")
        if not any(getattr(self, k) is not None for k in AMOUNTS):
            return
        if any(
            getattr(self, k, None) is not None
            for k in (
                "gmv",
                "refund_amount",
                "total_cost",
                "subsidy_and_promo_cost",
                "install_and_reverse_logistics_cost",
            )
        ):
            raise ValueError("资金分桶与旧元金额不可同时填报")
        if getattr(self, "currency_code", "CNY") != "CNY":
            raise ValueError("分桶金额须填 CNY")
        if (
            self.payment_fen is not None
            and (self.refund_fen or 0) + (self.price_protection_fen or 0)
            > self.payment_fen
        ):
            raise ValueError("退款与价保不得超过实付")
        if (self.subsidy_reversal_fen or 0) > (self.subsidy_received_fen or 0):
            raise ValueError("补贴回退超过补贴入账")


AMOUNTS = tuple(k for k in RefundBreakdown.model_fields if k.endswith("_fen"))
DETAIL_FIELDS = tuple(RefundBreakdown.model_fields)


def normalize_postings(row: dict):
    """Adapt once at the reporting boundary. Missing postings never imply zero."""
    if not any(row.get(k) is not None for k in AMOUNTS):
        return row
    row = dict(row)
    if row.get("payment_fen") is not None:
        row["gmv"] = Decimal(row["payment_fen"]) / 100
    if (
        row.get("refund_fen") is not None
        and row.get("price_protection_fen") is not None
    ):
        row["refund_amount"] = (
            Decimal(row["refund_fen"] + row["price_protection_fen"]) / 100
        )
    if all(
        row.get(k) is not None
        for k in (
            "total_cost_fen",
            "compensation_fen",
            "subsidy_reversal_fen",
            "subsidy_received_fen",
        )
    ):
        row["total_cost"] = (
            Decimal(
                row["total_cost_fen"]
                + row["compensation_fen"]
                + row["subsidy_reversal_fen"]
                - row["subsidy_received_fen"]
            )
            / 100
        )
    return row


def retention_metrics(row, profit):
    retained = row.get("retained_users")
    out = {k: row.get(k) for k in DETAIL_FIELDS}
    out["retention_warning"] = (
        "未提供履约留存人数，旧净支付口径仅供探索" if retained is None else None
    )
    for denominator, key in (
        ("assigned", "assigned_users"),
        ("visitors", "unique_visitors"),
    ):
        n = row.get(key)
        out["retained_per_" + denominator] = (
            retained / n if retained is not None and n else None
        )
        out["contribution_per_100_" + denominator] = (
            float(Decimal(profit) * 100 / n) if profit is not None and n else None
        )
    return out
