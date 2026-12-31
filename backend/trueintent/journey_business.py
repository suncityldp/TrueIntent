"""Prospective binding and offline reconciliation of de-identified business rows."""

from datetime import datetime, timezone
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .business_data import LEGACY_PREDICTION_FIELDS, prediction_row_id
from .business_features import JOURNEY_COLUMNS
from . import journey_v3
from .business_reconcile import observed_funnel_metrics
from .campaign_outcomes import RefundBreakdown, retention_metrics
from .journey_funnel import digest


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_min_length=1)
    campaign_id: str
    experiment_id: str
    variant_id: str
    sku_id: str
    audience_id: str
    segment_id: str | None = None
    measurement_start: AwareDatetime
    measurement_end: AwareDatetime
    use_frozen_weights: bool = False


class Outcome(RefundBreakdown):
    model_config = ConfigDict(extra="forbid")
    id: str
    snapshot_id: str
    binding_id: str
    variant_id: str
    observed_at: AwareDatetime
    assigned_users: int | None = Field(None, gt=0)
    unique_visitors: int | None = Field(None, gt=0)
    paid_users: int = Field(ge=0)
    refund_or_cancel_users: int | None = Field(None, ge=0)
    refund_order_count: int | None = Field(None, ge=0)
    gmv: Decimal | None = Field(None, ge=0)
    refund_amount: Decimal | None = Field(None, ge=0)
    total_cost: Decimal | None = Field(None, ge=0)

    @model_validator(mode="after")
    def totals(self):
        self.validate_breakdown()
        if (
            not (self.refund_or_cancel_users or 0)
            <= self.paid_users
            <= (self.assigned_users or self.unique_visitors or -1)
        ):
            raise ValueError("须有分母，且退款人数 ≤ 支付人数 ≤ 分母")
        return self


def features(report):
    if (
        report.get("report_schema_version") not in (2, 3)
        or "snapshot" not in report
        or digest(report["snapshot"]) != report["snapshot_id"]
    ):
        raise ValueError("需要已冻结的 v2 或 v3 单链路")
    if report["report_schema_version"] == 3:
        if (
            report["metric_version"] != journey_v3.VERSION
            or report["snapshot"]["metric_version"] != journey_v3.VERSION
        ):
            raise ValueError("不支持的指标版本")
        if report["execution_status"] != "finished":
            raise ValueError("不能冻结未完成任务")
        values, reasons = journey_v3.feature_values(report)
        if report["snapshot"].get("feature_digest") != digest([values, reasons]):
            raise ValueError("特征与事件冻结摘要不匹配")
        return values
    first = report["steps"][0]
    shock = report["max_adjacent_shock_step"]
    pair = shock["vs_previous"] if shock else {}
    values = [
        first["mean_signed_gap"],
        first["verifiable"]["share"],
        pair.get("delta"),
        pair.get("weighted_coverage"),
        min(report["first_disclosure"].values(), default=None),
        first["price_unknown_share"],
    ]
    return dict(zip(JOURNEY_COLUMNS, values))


def bind(report, plan, now=None):
    now = now or datetime.now(timezone.utc)
    metrics = features(report)
    if (
        not datetime.fromisoformat(report["created_at"])
        <= now
        < plan.measurement_start
        < plan.measurement_end
    ):
        raise ValueError("必须先生成报告，再冻结并开始统计")
    first = report["steps"][0]
    if report["report_schema_version"] == 3:
        raw = report["snapshot"]["request"]["steps"][0]
        if any(
            first[key] != raw[key]
            for key in ("sku_id", "visible_summary", "visible_price_text")
        ):
            raise ValueError("首屏与冻结素材不匹配")
        if any(
            datetime.fromisoformat(q["observed_at"])
            > datetime.fromisoformat(report["created_at"])
            for step in report["snapshot"]["request"]["steps"]
            for q in (step.get("quote_inputs") or {}).values()
            if q.get("observed_at")
        ):
            raise ValueError("核价依据晚于报告生成时点")
    if plan.sku_id != first["sku_id"]:
        raise ValueError("SKU 错配")
    if (
        len({q["group"] for s in report["steps"] for q in s["quotes"].values()}) > 1
        and not plan.use_frozen_weights
    ):
        raise ValueError("多个情景须明确选择冻结面板权重")
    business = dict.fromkeys(LEGACY_PREDICTION_FIELDS, "")
    business.update(
        plan.model_dump(mode="json", exclude_none=True),
        material_version=report["snapshot_id"],
        marketing_copy=first["visible_price_text"] + " " + first["visible_summary"],
        available_at=report["created_at"],
    )
    binding = dict(
        id=prediction_row_id(business),
        plan=business,
        snapshot_id=report["snapshot_id"],
        run_id=report["id"],
        feature_family="journey_v3"
        if report["report_schema_version"] == 3
        else "journey_v2",
        feature_version=report["metric_version"],
        feature_available_at=report["created_at"],
        frozen_at=now.isoformat(),
        source_sha256=digest(business),
        model_id=report["chat_model"],
        features=metrics,
        missing=[k for k, v in metrics.items() if v is None],
    )
    if report["report_schema_version"] == 3:
        binding.update(
            missing_reasons=journey_v3.feature_values(report)[1],
            parent_id=report.get("parent_id"),
            synthetic=bool(report.get("demo")),
        )
    return dict(binding, binding_id=digest(binding))


def check_binding(frozen):
    b = dict(frozen)
    key = b.pop("binding_id", None)
    if digest(b) != key:
        raise ValueError("冻结摘要或特征白名单不匹配")
    versions = {
        "journey_v2": ("journey-2.0", JOURNEY_COLUMNS),
        "journey_v3": (journey_v3.VERSION, journey_v3.COLUMNS),
    }
    version, columns = versions.get(b.get("feature_family"), (None, ()))
    if (
        not version
        or b.get("feature_version") != version
        or set(b["features"]) != set(columns)
        or b["source_sha256"] != digest(b["plan"])
        or b["plan"]["material_version"] != b["snapshot_id"]
        or b["id"] != prediction_row_id(b["plan"])
    ):
        raise ValueError("冻结摘要或特征白名单不匹配")
    return b


def reconcile(bindings, outcomes):
    index = {}
    for frozen in bindings:
        b = check_binding(frozen)
        if b["id"] in index:
            raise ValueError("重复业务行 " + b["id"])
        index[b["id"]] = frozen
    rows = []
    for record in outcomes:
        o = Outcome.model_validate(record)
        b = index.pop(o.id, None)
        if not b or (o.variant_id, o.snapshot_id, o.binding_id) != (
            b["plan"]["variant_id"],
            b["snapshot_id"],
            b["binding_id"],
        ):
            raise ValueError("版本、快照或重复业务行 " + o.id)
        if (
            not datetime.fromisoformat(b["frozen_at"])
            < datetime.fromisoformat(b["plan"]["measurement_start"])
            <= datetime.fromisoformat(b["plan"]["measurement_end"])
            <= o.observed_at
        ):
            raise ValueError("结果日期早于冻结或统计截止 " + o.id)
        row = {
            **b["plan"],
            **o.model_dump(),
            "exposure_count": None,
            "data_source": "user_provided",
        }
        m = observed_funnel_metrics([row])["rows"][0]
        n = o.assigned_users or o.unique_visitors
        profit = m.get("observed_contribution_profit")
        net = o.retained_users
        if (
            net is None
            and b["feature_family"] == "journey_v2"
            and o.refund_or_cancel_users is not None
        ):
            net = o.paid_users - o.refund_or_cancel_users
        rows.append(
            dict(
                id=o.id,
                variant_id=o.variant_id,
                denominator="assigned" if o.assigned_users else "visitors",
                paid_rate=o.paid_users / n,
                net_rate=net / n if net is not None else None,
                **retention_metrics(row, profit),
                contribution_per_100=float(Decimal(profit) * 100 / n)
                if profit is not None
                else None,
                refund_users=o.any_refund_users
                if o.any_refund_users is not None
                else o.refund_or_cancel_users,
                refund_orders=o.refund_order_count,
            )
        )
    if index:
        raise ValueError("缺少结果 " + ",".join(index))
    return dict(rows=rows, status="exploratory")
