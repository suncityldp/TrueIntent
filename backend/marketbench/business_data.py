"""Validate and normalize paired marketing material and outcome CSV rows."""

import csv
import hashlib
from datetime import date
from io import StringIO

from pydantic import BaseModel, Field, ValidationError, model_validator


class BusinessRow(BaseModel):
    campaign_id: str = Field(min_length=1)
    variant_id: str = Field(min_length=1)
    sku_id: str = Field(min_length=1)
    product_title: str = Field(min_length=1)
    product_description: str = Field(min_length=1)
    marketing_copy: str = Field(min_length=1)
    final_price: float = Field(ge=0)
    promotion_rules: str
    service_benefits: str
    channel: str = Field(min_length=1)
    traffic_source: str = Field(min_length=1)
    material_version: str = Field(min_length=1)
    available_at: date
    measurement_start: date
    measurement_end: date
    attribution_window: str = Field(min_length=1)
    exposure_count: int = Field(ge=0)
    click_count: int = Field(ge=0)
    unique_visitors: int = Field(ge=0)
    paid_users: int = Field(ge=0)
    data_source: str = Field(min_length=1)
    assigned_users: int | None = Field(default=None, ge=0)
    assignment_unit: str | None = None
    audience_id: str = ""

    @model_validator(mode="after")
    def check_pairing(self):
        if self.available_at > self.measurement_start:
            raise ValueError("素材/特征可用日期晚于统计开始日期")
        if self.measurement_end < self.measurement_start:
            raise ValueError("统计结束日期早于开始日期")
        if self.paid_users > self.unique_visitors:
            raise ValueError("支付用户数超过独立访客数")
        if (self.assigned_users is None) != (self.assignment_unit is None):
            raise ValueError("随机分配人数与分配单位须同时填写")
        if self.assigned_users is not None and self.paid_users > self.assigned_users:
            raise ValueError("支付用户数超过随机分配人数")
        return self


REQUIRED_COLUMNS = set(BusinessRow.model_fields) - {"assigned_users", "assignment_unit", "audience_id"}


def parse(data: bytes) -> dict:
    checksum = hashlib.sha256(data).hexdigest()
    source = StringIO(data.decode("utf-8-sig"), newline="")
    reader = csv.DictReader(source)
    if reader.fieldnames is None:
        raise ValueError("CSV 为空或缺少表头")
    missing = REQUIRED_COLUMNS - set(reader.fieldnames)
    if missing:
        raise ValueError(f"业务数据缺少字段：{', '.join(sorted(missing))}")
    rows = []
    problems = []
    seen = set()
    for line, raw in enumerate(reader, start=2):
        if None in raw:
            problems.append({"line": line, "error": "列数超过表头"})
            continue
        values = {key: (value.strip() if value is not None else "") for key, value in raw.items()}
        for optional in ("assigned_users", "assignment_unit"):
            if values.get(optional, "") == "":
                values[optional] = None
        try:
            row = BusinessRow.model_validate(values)
        except ValidationError as exc:
            problems.append({"line": line, "error": "; ".join(error["msg"] for error in exc.errors())})
            continue
        key = (row.campaign_id, row.variant_id, row.sku_id, row.audience_id, row.channel, row.traffic_source, row.material_version, row.measurement_start, row.measurement_end)
        if key in seen:
            problems.append({"line": line, "error": "案例、方案、商品、人群、渠道、素材版本及统计窗口重复"})
            continue
        seen.add(key)
        rows.append(row.model_dump(mode="json") | {"verification_status": "user_provided"})
    if not rows and not problems:
        raise ValueError("CSV 没有数据行")
    return {"sha256": checksum, "source_rows": len(rows) + len(problems), "valid_rows": len(rows), "problems": problems, "rows": rows}
