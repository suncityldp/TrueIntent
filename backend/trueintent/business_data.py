"""Validate and normalize paired marketing material and outcome rows."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile

import pyarrow as pa
import pyarrow.parquet as pq
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from pydantic import BaseModel, Field, ValidationError, model_validator

from .campaign_outcomes import DETAIL_FIELDS, RefundBreakdown


class BusinessPredictionInput(BaseModel):
    campaign_id: str = Field(min_length=1)
    experiment_id: str = ""
    variant_id: str = Field(min_length=1)
    sku_id: str = Field(min_length=1)
    brand: str = ""
    category: str = ""
    product_title: str = Field(min_length=1)
    product_description: str = Field(min_length=1)
    marketing_copy: str = Field(min_length=1)
    list_price: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    final_price: float = Field(ge=0, allow_inf_nan=False)
    promotion_rules: str
    service_benefits: str
    competitor_context: str = ""
    channel: str = Field(min_length=1)
    traffic_source: str = Field(min_length=1)
    material_version: str = Field(min_length=1)
    available_at: date
    measurement_start: date
    measurement_end: date
    attribution_window: str = Field(min_length=1)
    measurement_unit: str = ""
    assignment_unit: str | None = None
    audience_id: str = ""
    segment_id: str = ""

    @model_validator(mode="after")
    def check_timing(self):
        if self.available_at > self.measurement_start:
            raise ValueError("素材/特征可用日期晚于统计开始日期")
        if self.measurement_end < self.measurement_start:
            raise ValueError("统计结束日期早于开始日期")
        return self


class BusinessRow(BusinessPredictionInput, RefundBreakdown):
    exposure_count: int = Field(ge=0)
    unique_exposed_users: int | None = Field(default=None, ge=0)
    click_count: int = Field(ge=0)
    unique_visitors: int = Field(ge=0)
    add_to_cart_users: int | None = Field(default=None, ge=0)
    paid_users: int = Field(ge=0)
    refund_or_cancel_users: int | None = Field(default=None, ge=0)
    net_paid_users: int | None = Field(default=None, ge=0)
    median_pay_delay_minutes: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    paid_order_count: int | None = Field(default=None, ge=0)
    gmv: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    refund_amount: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    total_cost: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    subsidy_and_promo_cost: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    install_and_reverse_logistics_cost: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    currency_code: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    data_source: str = Field(min_length=1)
    assigned_users: int | None = Field(default=None, ge=0)
    treatment_assignment: Literal["control", "treatment"] | None = None

    @model_validator(mode="after")
    def check_pairing(self):
        self.validate_breakdown()
        if self.retained_users is not None:
            if self.net_paid_users is not None and self.net_paid_users != self.retained_users:
                raise ValueError("履约留存与净支付人数不一致")
            self.net_paid_users = self.retained_users
        if self.paid_users > self.unique_visitors:
            raise ValueError("支付用户数超过独立访客数")
        if self.refund_or_cancel_users is not None:
            if self.refund_or_cancel_users > self.paid_users:
                raise ValueError("退款或取消用户数超过支付用户数")
            derived_net = self.paid_users - self.refund_or_cancel_users
            if self.net_paid_users is None:
                self.net_paid_users = derived_net
            elif self.net_paid_users != derived_net:
                raise ValueError("净支付用户数须等于支付用户数减去退款或取消用户数")
        elif self.net_paid_users is not None and self.net_paid_users > self.paid_users:
            raise ValueError("净支付用户数超过支付用户数")
        if self.unique_exposed_users is not None and self.unique_exposed_users > self.exposure_count:
            raise ValueError("曝光用户数超过曝光次数")
        if self.add_to_cart_users is not None and self.add_to_cart_users > self.unique_visitors:
            raise ValueError("加购用户数超过独立访客数")
        if self.paid_order_count is not None and self.paid_order_count < self.paid_users:
            raise ValueError("支付订单数少于支付用户数")
        money_fields = (
            self.gmv,
            self.refund_amount,
            self.total_cost,
            self.subsidy_and_promo_cost,
            self.install_and_reverse_logistics_cost,
        )
        if any(v is not None for v in money_fields) and self.currency_code is None:
            raise ValueError("GMV、退款额或总成本须填写大写三字母币种代码")
        if (self.assigned_users is None) != (self.assignment_unit is None):
            raise ValueError("随机分配人数与分配单位须同时填写")
        if self.assigned_users is not None and self.paid_users > self.assigned_users:
            raise ValueError("支付用户数超过随机分配人数")
        return self


OPTIONAL_OUTCOME_FIELDS = (
    "unique_exposed_users",
    "add_to_cart_users",
    "paid_order_count",
    "gmv",
    "refund_amount",
    "total_cost",
)
NET_OUTCOME_FIELDS = (
    *DETAIL_FIELDS,
    "refund_or_cancel_users",
    "net_paid_users",
    "median_pay_delay_minutes",
    "subsidy_and_promo_cost",
    "install_and_reverse_logistics_cost",
)
MONEY_OUTCOME_FIELDS = ("gmv", "refund_amount", "total_cost", "subsidy_and_promo_cost", "install_and_reverse_logistics_cost")
OPTIONAL_PRELAUNCH_FIELDS = ("brand", "category", "list_price", "competitor_context")
REQUIRED_COLUMNS = set(BusinessRow.model_fields) - {"assigned_users", "assignment_unit", "treatment_assignment", "audience_id", "segment_id", "experiment_id", "measurement_unit", "currency_code", *OPTIONAL_OUTCOME_FIELDS, *NET_OUTCOME_FIELDS, *OPTIONAL_PRELAUNCH_FIELDS}
LEGACY_PREDICTION_FIELDS = (
    "campaign_id", "experiment_id", "variant_id", "sku_id", "product_title", "product_description",
    "marketing_copy", "final_price", "promotion_rules", "service_benefits", "channel", "traffic_source",
    "material_version", "available_at", "measurement_start", "measurement_end", "attribution_window",
    "measurement_unit", "assignment_unit", "audience_id",
)
PREDICTION_FIELDS = LEGACY_PREDICTION_FIELDS + ("segment_id",)
EXTENDED_PREDICTION_FIELDS = PREDICTION_FIELDS + OPTIONAL_PRELAUNCH_FIELDS


def _has_extended_prelaunch(row: dict) -> bool:
    return any(row.get(field) not in (None, "") for field in OPTIONAL_PRELAUNCH_FIELDS)


def prediction_row_id(row: dict) -> str:
    if _has_extended_prelaunch(row):
        basis = {"version": "business-stimulus-v3", **{field: row.get(field, "" if field != "list_price" else None) for field in EXTENDED_PREDICTION_FIELDS}}
    else:
        segment_id = row.get("segment_id", "")
        fields = PREDICTION_FIELDS if segment_id else LEGACY_PREDICTION_FIELDS
        basis = {"version": "business-stimulus-v2" if segment_id else "business-stimulus-v1",
                 **{field: row[field] for field in fields}}
    canonical = json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def prediction_inputs_csv(rows: list[dict]) -> bytes:
    use_extended = any(_has_extended_prelaunch(row) for row in rows if row["unique_visitors"] > 0)
    export_fields = EXTENDED_PREDICTION_FIELDS if use_extended else PREDICTION_FIELDS
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=("id",) + export_fields)
    writer.writeheader()
    for row in rows:
        if row["unique_visitors"] == 0:
            continue
        writer.writerow({"id": prediction_row_id(row), **{field: row.get(field, "") if row.get(field) is not None else "" for field in export_fields}})
    return output.getvalue().encode("utf-8")


def aggregate_labels_csv(rows: list[dict], *, target: str = "paid_rate") -> tuple[bytes, int]:
    if target not in {"paid_rate", "net_paid_rate"}:
        raise ValueError("目标指标须为 paid_rate 或 net_paid_rate")
    output = StringIO(newline="")
    fields = ("campaign_id", "experiment_id", "sku_id", "measurement_start", "paid_users", "unique_visitors")
    writer = csv.DictWriter(output, fieldnames=("id",) + fields)
    writer.writeheader()
    skipped = 0
    for row in rows:
        if row["unique_visitors"] == 0:
            skipped += 1
            continue
        payload = {field: row[field] for field in fields} | {"id": prediction_row_id(row)}
        if target == "net_paid_rate":
            net_val = row.get("net_paid_users")
            if net_val is None and row.get("refund_or_cancel_users") is not None:
                net_val = int(row["paid_users"]) - int(row["refund_or_cancel_users"])
            if net_val is None:
                raise ValueError("net_paid_rate 目标需要提供 net_paid_users 或 refund_or_cancel_users 列")
            payload["paid_users"] = int(net_val)
        writer.writerow(payload)
    return output.getvalue().encode("utf-8"), skipped


def quality_report(rows: list[dict]) -> dict:
    groups = defaultdict(set)
    currency_codes = sorted({row["currency_code"] for row in rows
                             if any(row.get(field) is not None for field in MONEY_OUTCOME_FIELDS)})
    for row in rows:
        key = (
            row["campaign_id"], row["experiment_id"], row["sku_id"], row["audience_id"], row.get("segment_id", ""), row["channel"],
            row["traffic_source"], row["measurement_start"], row["measurement_end"],
            row["attribution_window"], row["measurement_unit"], row["assignment_unit"],
        )
        groups[key].add(row["variant_id"])
    return {
        "valid_rows": len(rows),
        "campaign_count": len({row["campaign_id"] for row in rows}),
        "experiment_count": len({row["experiment_id"] for row in rows if row["experiment_id"]}),
        "sku_count": len({row["sku_id"] for row in rows}),
        "material_version_count": len({row["material_version"] for row in rows}),
        "segment_count": len({row.get("segment_id", "") for row in rows if row.get("segment_id", "")}),
        "data_sources": dict(Counter(row["data_source"] for row in rows)),
        "measurement_start_range": [min(row["measurement_start"] for row in rows), max(row["measurement_start"] for row in rows)] if rows else None,
        "measurement_end_range": [min(row["measurement_end"] for row in rows), max(row["measurement_end"] for row in rows)] if rows else None,
        "assigned_rows": sum(row["assigned_users"] is not None for row in rows),
        "treatment_assignment_counts": dict(Counter(row["treatment_assignment"] for row in rows if row["treatment_assignment"] is not None)),
        "assignment_units": sorted({row["assignment_unit"] for row in rows if row["assignment_unit"] is not None}),
        "measurement_units": sorted({row["measurement_unit"] for row in rows if row["measurement_unit"]}),
        "groups_with_multiple_variants": sum(len(variants) >= 2 for variants in groups.values()),
        "groups_with_one_variant": sum(len(variants) == 1 for variants in groups.values()),
        "row_count_totals": {column: sum(row[column] for row in rows) for column in ("exposure_count", "click_count", "unique_visitors", "paid_users")},
        "optional_outcome_coverage": {field: sum(row.get(field) is not None for row in rows) for field in OPTIONAL_OUTCOME_FIELDS},
        "net_outcome_coverage": {field: sum(row.get(field) is not None for row in rows) for field in NET_OUTCOME_FIELDS},
        "currency_codes": currency_codes,
        "complete_optional_outcome_totals": {
            field: (str(sum(Decimal(row[field]) for row in rows)) if field in MONEY_OUTCOME_FIELDS
                    else (float(sum(row[field] for row in rows)) / len(rows) if field == "median_pay_delay_minutes"
                          else sum(row[field] for row in rows)))
            if rows and all(row.get(field) is not None for row in rows)
            and (field not in MONEY_OUTCOME_FIELDS or len(currency_codes) == 1) else None
            for field in OPTIONAL_OUTCOME_FIELDS
        },
        "verification_status": "user_provided",
        "aggregation_note": "计数为逐行求和；统计窗口可能重叠，不作为去重后的总体 CTR 或 CVR。多方案组仅表示关键字段可配对，尚未核验随机分配。",
    }


def read_rows(data: bytes, filename: str) -> tuple[list[str], list[tuple[int, dict]]]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        reader = csv.DictReader(StringIO(data.decode("utf-8-sig"), newline=""))
        if reader.fieldnames is None:
            raise ValueError("CSV 为空或缺少表头")
        return reader.fieldnames, list(enumerate(reader, start=2))
    if suffix == ".json":
        document = json.loads(data.decode("utf-8-sig"))
        records = document.get("rows") if isinstance(document, dict) else document
        if not isinstance(records, list) or not records or not all(isinstance(row, dict) for row in records):
            raise ValueError("JSON 须为非空行对象数组，或包含 rows 数组")
        return list(records[0]), list(enumerate(records, start=1))
    if suffix == ".xlsx":
        try:
            workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
            sheet = workbook.active
            records = list(sheet.values)
            workbook.close()
        except (BadZipFile, InvalidFileException, OSError) as exc:
            raise ValueError(f"Excel 文件无法读取：{exc}") from exc
        if not records or not records[0]:
            raise ValueError("Excel 首个工作表为空或缺少表头")
        headers = list(records[0])
        if any(not isinstance(header, str) or not header for header in headers) or len(set(headers)) != len(headers):
            raise ValueError("Excel 表头须为非空且不重复的字段名")
        return headers, [(number, dict(zip(headers, values))) for number, values in enumerate(records[1:], start=2) if any(value is not None for value in values)]
    if suffix == ".parquet":
        try:
            table = pq.read_table(BytesIO(data))
        except (pa.ArrowException, OSError) as exc:
            raise ValueError(f"Parquet 文件无法读取：{exc}") from exc
        if len(set(table.column_names)) != len(table.column_names):
            raise ValueError("Parquet 字段名不能重复")
        return table.column_names, list(enumerate(table.to_pylist(), start=1))
    raise ValueError("业务数据仅支持 CSV、XLSX、JSON 和 Parquet")


def parse(data: bytes, filename: str = "business.csv") -> dict:
    checksum = hashlib.sha256(data).hexdigest()
    headers, source_rows = read_rows(data, filename)
    missing = REQUIRED_COLUMNS - set(headers)
    if missing:
        raise ValueError(f"业务数据缺少字段：{', '.join(sorted(missing))}")
    rows = []
    problems = []
    seen = set()
    for line, raw in source_rows:
        if None in raw:
            problems.append({"line": line, "error": "列数超过表头"})
            continue
        values = {key: (value.strip() if isinstance(value, str) else value if value is not None else "") for key, value in raw.items()}
        for optional in ("assigned_users", "assignment_unit", "treatment_assignment", "currency_code", "list_price", *OPTIONAL_OUTCOME_FIELDS, *NET_OUTCOME_FIELDS):
            if values.get(optional, "") == "":
                values[optional] = None
        try:
            row = BusinessRow.model_validate(values)
        except ValidationError as exc:
            problems.append({"line": line, "error": "; ".join(error["msg"] for error in exc.errors())})
            continue
        key = (row.campaign_id, row.experiment_id, row.variant_id, row.sku_id, row.audience_id, row.segment_id, row.channel, row.traffic_source, row.material_version, row.measurement_start, row.measurement_end, row.attribution_window, row.measurement_unit, row.assignment_unit)
        if key in seen:
            problems.append({"line": line, "error": "案例、实验、方案、商品、人群、渠道、素材版本、统计窗口及口径重复"})
            continue
        seen.add(key)
        absent = {k for k in DETAIL_FIELDS if getattr(row, k) is None}
        rows.append(row.model_dump(mode="json", exclude=absent) | {"verification_status": "user_provided"})
    if not rows and not problems:
        raise ValueError("文件没有数据行")
    return {"sha256": checksum, "source_rows": len(rows) + len(problems), "valid_rows": len(rows), "problems": problems, "quality": quality_report(rows), "rows": rows}
