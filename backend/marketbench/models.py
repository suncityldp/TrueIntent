from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Product(BaseModel):
    title: str = Field(min_length=1)
    brand: str = ""
    description: str = Field(min_length=1)
    final_price: float = Field(ge=0)
    benefits: str = ""


class Variant(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    marketing_copy: str = Field(alias="copy", min_length=1)


class Persona(BaseModel):
    id: str = Field(min_length=1)
    segment: str = Field(min_length=1)
    need: str = Field(min_length=1)
    budget: float = Field(ge=0)
    concern: str = ""
    weight: float = Field(gt=0)
    provenance: str = "用户设定（探索性）"


class Provider(BaseModel):
    base_url: str = Field(min_length=1)
    chat_model: str = Field(min_length=1)
    embedding_model: str = Field(min_length=1)
    api_key: str = ""
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_prefix: str = ""
    temperature: float = Field(default=0.7, ge=0, le=2)


class ExperimentInput(BaseModel):
    product: Product
    variants: list[Variant] = Field(min_length=2, max_length=8)
    personas: list[Persona] = Field(min_length=1, max_length=40)
    provider: Provider
    seed: int = 42
    anchor_version: Literal["zh-v0.1"] = "zh-v0.1"

    @model_validator(mode="after")
    def unique_ids(self):
        if len({v.id for v in self.variants}) != len(self.variants):
            raise ValueError("方案 ID 必须唯一")
        if len({p.id for p in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        return self


class SimulationResponse(BaseModel):
    natural_response: str = Field(min_length=1)
    selected_action: Literal["继续了解", "点击", "比价", "等待", "加购", "结算", "退出"]
    recognized_benefits: list[str]
    misunderstood_benefits: list[str]
    purchase_motives: list[str]
    purchase_barriers: list[str]
    additional_information_needed: list[str]


class Outcome(BaseModel):
    variant_id: str = Field(min_length=1)
    data_source: str = Field(min_length=1)
    measurement_start: date
    measurement_end: date
    attribution_window: str = Field(min_length=1)
    exposure_count: int = Field(ge=0)
    click_count: int = Field(ge=0)
    unique_visitors: int = Field(ge=0)
    paid_users: int = Field(ge=0)
    assigned_users: int | None = Field(default=None, ge=0)
    assignment_unit: str | None = None

    @model_validator(mode="after")
    def check_counts(self):
        if self.measurement_end < self.measurement_start:
            raise ValueError("统计结束日期不能早于开始日期")
        if self.paid_users > self.unique_visitors:
            raise ValueError("支付用户数不能超过独立访客数")
        if self.assigned_users is not None and self.paid_users > self.assigned_users:
            raise ValueError("支付用户数不能超过随机分配用户数")
        if (self.assigned_users is None) != (self.assignment_unit is None):
            raise ValueError("随机分配用户数与分配单位须同时填写")
        return self
