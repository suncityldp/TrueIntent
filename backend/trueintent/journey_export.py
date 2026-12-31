"""Frozen binding -> canonical business inputs and feature batch. No outcome fields."""

import csv
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from . import journey_v3
from .business_data import (
    BusinessPredictionInput,
    prediction_inputs_csv,
    prediction_row_id,
)
from .business_features import JOURNEY_COLUMNS, parse_prospective_feature_batch
from .journey_business import check_binding
from .journey_funnel import digest


class Supplement(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    binding_id: str = Field(pattern="^[a-f0-9]{64}$")
    evidence_at: AwareDatetime | None = None
    source_ref: str = Field("", max_length=200, pattern=r"^[^?#\r\n]*$")
    product_title: str = ""
    product_description: str = ""
    final_price_fen: int | None = Field(None, strict=True, ge=0, le=10**12)
    channel: str = ""
    traffic_source: str = ""
    attribution_window: str = ""
    promotion_rules: str = ""
    service_benefits: str = ""
    measurement_unit: str = ""
    assignment_unit: str | None = None
    brand: str = ""
    category: str = ""
    competitor_context: str = ""


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    targets: list[Supplement] = Field(min_length=1, max_length=10000)
    timezone: str
    feature_family: Literal["journey_v2", "journey_v3"] = "journey_v3"
    legacy_bindings: list[dict] = Field(default_factory=list, max_length=10000)
    preflight_only: bool = Field(False, strict=True)


def convert(binding, report=None):
    """A v2 snapshot itself is admissible, a newly run imitation of it is not."""
    if binding["feature_family"] == "journey_v3":
        return binding["features"], binding["missing_reasons"], "frozen_v3"
    if report:
        if (
            report["id"] != binding["run_id"]
            or report["snapshot_id"] != binding["snapshot_id"]
            or digest(report["snapshot"]) != binding["snapshot_id"]
        ):
            raise ValueError("legacy_snapshot_mismatch")
        from .journey_report import replay

        frozen = replay(report)
        journey_v3.augment(frozen)
        values, reasons = journey_v3.feature_values(frozen)
        # v2 allowed a rule estimate as reference. Do not relabel it as independent.
        if report.get("demo"):
            for s in frozen["steps"]:
                totals = {q.get("estimated_total_fen") for q in s["quotes"].values()}
                if len(totals) == 1 and None not in totals:
                    s["synthetic_reference_fen"] = totals.pop()
            journey_v3.augment(frozen)
            values, reasons = journey_v3.feature_values(frozen)
        return values, reasons, "frozen_v2_events"
    old = binding["features"]
    values = dict.fromkeys(journey_v3.COLUMNS)
    # Coverage and rounded magnitude are observations, ESS was never frozen.
    for name in ("first_condition_step", "price_unknown_rate", "paired_coverage"):
        values[name] = old[name]
    for field in ("first_signed_gap", "max_adjacent_delta"):
        if old[field] is not None:
            from decimal import Decimal

            values[field + "_fen"] = float(Decimal(str(old[field])) * 100)
    return (
        values,
        {k: "legacy_unavailable" for k, v in values.items() if v is None},
        "legacy_exploratory",
    )


def export(request, bindings, reports=None):
    try:
        zone = ZoneInfo(request.timezone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("invalid_timezone 请填写有效 IANA 时区") from exc
    index = {b["binding_id"]: b for b in bindings}
    if (
        len(index) != len(bindings)
        or len(index) != len(request.targets)
        or set(index) != {t.binding_id for t in request.targets}
    ):
        raise ValueError("binding_mismatch 目标与冻结绑定必须一一匹配")
    v3 = request.feature_family == "journey_v3"
    columns = journey_v3.COLUMNS if v3 else JOURNEY_COLUMNS
    rows, features, mapping, issues = [], [], [], []
    for i, target in enumerate(request.targets, 1):
        b = check_binding(index[target.binding_id])
        plan = b["plan"]

        def problem(field, code, advice, number=i):
            issues.append(
                {"row": number, "path": field, "code": code, "advice": advice}
            )

        def local(ts):
            result = datetime.fromisoformat(ts)
            if result.tzinfo is None:
                raise ValueError("naive_datetime 需要时间偏移")
            return result.astimezone(zone)

        available = local(b["feature_available_at"])
        lock = local(b["frozen_at"])
        start, end = local(plan["measurement_start"]), local(plan["measurement_end"])
        if not (
            available.timestamp()
            <= lock.timestamp()
            < start.timestamp()
            < end.timestamp()
        ):
            problem("frozen_at", "invalid_order", "检查报告、冻结、统计窗口顺序")
        if target.evidence_at is None or not target.source_ref:
            problem("evidence_at", "missing_evidence", "请补原始事前材料引用与时间")
        elif target.evidence_at > lock:
            problem("evidence_at", "post_lock", "只可引用冻结时已有的材料")
        if lock.date() >= start.date():
            problem("measurement_start", "same_day", "日期通道要求冻结早于统计开始日")
        payload = {
            k: v for k, v in plan.items() if k in BusinessPredictionInput.model_fields
        }
        payload = {
            k: v.strip() if isinstance(v, str) else v for k, v in payload.items()
        }
        payload.update(
            target.model_dump(
                exclude={"binding_id", "evidence_at", "source_ref", "final_price_fen"}
            )
        )
        payload.update(
            final_price=target.final_price_fen / 100
            if target.final_price_fen is not None
            else None,
            available_at=lock.date(),
            measurement_start=start.date(),
            measurement_end=(end - timedelta(microseconds=1)).date(),
        )
        if not v3 and b["feature_family"] != "journey_v2":
            problem("feature_family", "incompatible_family", "新版绑定须走 journey_v3")
        for key, val in payload.items():
            if isinstance(val, str) and val.lstrip().startswith(("=", "+", "-", "@")):
                problem(key, "unsafe_csv_text", "移除公式前缀并重新冻结")
        try:
            row = BusinessPredictionInput.model_validate(payload).model_dump(
                mode="json"
            )
        except ValidationError as exc:
            for issue in exc.errors():
                problem(str(issue["loc"][0]), "missing_or_invalid", "请补齐事前资料")
            continue
        if issues and issues[-1]["row"] == i:
            continue
        row_id = prediction_row_id(row)
        rows.append(row)
        ref = (reports or {}).get(b["run_id"])
        values, reasons, method = (
            convert(b, ref) if v3 else (b["features"], {}, "legacy")
        )
        record = dict(
            id=row_id,
            source_sha256="",
            feature_family=request.feature_family,
            feature_version=journey_v3.VERSION if v3 else b["feature_version"],
            model_id=b["model_id"],
            feature_available_at=lock.isoformat(),
            simulation_run_id=b["snapshot_id"],
            **values,
        )
        if b["model_id"].lstrip().startswith(("=", "+", "-", "@")):
            problem("model_id", "unsafe_csv_text", "请核实模型名")
        if v3:
            for k in columns:
                record[k + "__missing"] = int(values[k] is None)
                record[k + "__reason"] = reasons.get(k, "")
        features.append(record)
        mapping.append(
            {
                "id": b["id"],
                "binding_id": target.binding_id,
                "run_id": b["run_id"],
                "snapshot_id": b["snapshot_id"],
                "material_version": plan["material_version"],
                "prediction_row_id": row_id,
                "original_source_sha256": b["source_sha256"],
                "frozen_at": b["frozen_at"],
                "available_at": b["feature_available_at"],
                "start": plan["measurement_start"],
                "end": plan["measurement_end"],
                "source_ref": target.source_ref,
                "evidence_at": target.evidence_at.isoformat(),
                "method": method,
                "synthetic": bool(b.get("synthetic") or ref and ref.get("demo")),
                "missing_reasons": reasons,
            }
        )
    if issues:
        return {"ready": False, "issues": issues}
    inputs = prediction_inputs_csv([dict(r, unique_visitors=1) for r in rows])
    source = sha256(inputs).hexdigest()
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(features[0]))
    writer.writeheader()
    for feature in features:
        feature["source_sha256"] = source
        writer.writerow(feature)
    raw = stream.getvalue().encode()
    from .business_predict import parse_inputs

    parse_prospective_feature_batch(raw, source, parse_inputs(inputs))
    manifest = {
        "mapping": mapping,
        "timezone": request.timezone,
        "conversion_version": "journey-export-1",
        "source_sha256": source,
        "feature_sha256": sha256(raw).hexdigest(),
        "feature_family": request.feature_family,
        "feature_version": features[0]["feature_version"],
        "status": "exploratory",
        "missing_rate": {
            k: sum(r[k] is None for r in features) / len(features) for k in columns
        },
    }
    return dict(
        ready=True,
        manifest=manifest,
        issues=[],
        **(
            {}
            if request.preflight_only
            else {"inputs_csv": inputs.decode(), "features_csv": raw.decode()}
        ),
    )
