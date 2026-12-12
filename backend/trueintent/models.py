from datetime import date
from math import isfinite
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class MediaSlot(BaseModel):
    slot_index: int = Field(ge=1, le=10)
    modality: Literal["hero_image", "viewport_screenshot", "video_keyframe", "spec_card", "long_detail_slice"]
    material_id: str = Field(min_length=1)
    caption_or_ocr_hint: str = ""
    is_above_fold: bool = False


class VisibleStimulus(BaseModel):
    display_title: str = Field(min_length=1)
    display_price_banner: str = ""
    display_bullets: list[str] = Field(default_factory=list)
    marketing_copy: str = ""
    media_slots: list[MediaSlot] = Field(default_factory=list, max_length=10)


class GroundTruthLedger(BaseModel):
    true_list_price: float = Field(ge=0, allow_inf_nan=False)
    true_net_price: float = Field(ge=0, allow_inf_nan=False)
    subsidy_cap_amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    mandatory_conditions: list[str] = Field(default_factory=list)
    included_services: list[str] = Field(default_factory=list)
    unit_cogs_and_fulfillment_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class Product(BaseModel):
    title: str = Field(min_length=1)
    brand: str = ""
    description: str = Field(min_length=1)
    final_price: float = Field(ge=0, allow_inf_nan=False)
    benefits: str = ""
    image_material_id: str | None = None
    media_slots: list[MediaSlot] = Field(default_factory=list, max_length=10)
    visible_stimulus: VisibleStimulus | None = None
    ground_truth_ledger: GroundTruthLedger | None = None


class OfferFacts(BaseModel):
    final_price: float = Field(ge=0, allow_inf_nan=False)
    benefits: str


class BusinessContext(BaseModel):
    campaign_id: str = ""
    experiment_id: str = ""
    sku_id: str = ""
    material_version: str = ""
    audience_id: str = ""


class Variant(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    marketing_copy: str = Field(alias="copy", min_length=1)
    provenance: Literal["用户输入", "AI 草稿（已选用）"] = "用户输入"
    offer: OfferFacts | None = None
    image_material_id: str | None = None
    media_slots: list[MediaSlot] = Field(default_factory=list, max_length=10)
    visible_stimulus: VisibleStimulus | None = None
    ground_truth_ledger: GroundTruthLedger | None = None


class Persona(BaseModel):
    id: str = Field(min_length=1)
    segment: str = Field(min_length=1)
    need: str = Field(min_length=1)
    budget: float = Field(ge=0, allow_inf_nan=False)
    concern: str = ""
    weight: float = Field(gt=0, allow_inf_nan=False)
    provenance: str = "用户设定（探索性）"
    attributes: dict[str, str] = Field(default_factory=dict)


class AudienceCalibration(BaseModel):
    source: str = Field(min_length=1)
    population_scope: str = Field(min_length=1)
    margins: dict[str, dict[str, float]]
    algorithm_version: Literal["ipf-v1"]
    iterations: int = Field(ge=1)
    max_abs_margin_error: float = Field(ge=0)
    effective_sample_size: float = Field(gt=0)
    verification_status: Literal["user_provided_unverified"] = "user_provided_unverified"


class AudienceSampling(BaseModel):
    algorithm_version: Literal["weighted-bootstrap-v1"]
    seed: int
    source_personas: list[Persona] = Field(min_length=1, max_length=100)
    source_calibration: AudienceCalibration | None = None
    source_panel_sha256: str
    selected_indices: list[int] = Field(min_length=1, max_length=100)


class CommitteeEndpoint(BaseModel):
    base_url: str = Field(min_length=1)
    chat_model: str = Field(min_length=1)
    api_key: str = ""
    temperature: float | None = Field(default=None, ge=0, le=2)
    label: str = ""


class Provider(BaseModel):
    base_url: str = Field(min_length=1)
    chat_model: str = Field(min_length=1)
    embedding_model: str = ""
    api_key: str = ""
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_prefix: str = ""
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_concurrency: int = Field(default=1, ge=1, le=8)
    request_timeout_seconds: float = Field(default=120.0, ge=1, le=600)
    call_budget: int | None = Field(default=None, ge=1)
    use_cache: bool = False
    scoring_mode: Literal["auto", "ssr", "direct_likert", "hybrid_gated"] = "auto"
    enable_vision: bool = False
    committee_chat_models: list[str] = Field(default_factory=list, max_length=4)
    committee_endpoints: list[CommitteeEndpoint] = Field(default_factory=list, max_length=4)


    def committee_members(self):
        """Yield additional judges in a stable order for budgeting and replay."""
        base = self.base_url.strip().rstrip("/")
        seen = {(base, self.chat_model.strip())}
        for name in self.committee_chat_models:
            key = (base, name.strip())
            if key[1] and key not in seen:
                seen.add(key)
                yield self.model_copy(update={
                    "chat_model": key[1], "committee_chat_models": [], "committee_endpoints": [],
                }), None
        for ep in self.committee_endpoints:
            url, model = ep.base_url.strip().rstrip("/"), ep.chat_model.strip()
            if url and model and (url, model) not in seen:
                seen.add((url, model))
                # All judges use the primary embedding space.
                yield self.model_copy(update={
                    "base_url": url, "chat_model": model, "api_key": ep.api_key,
                    "temperature": ep.temperature if ep.temperature is not None else self.temperature,
                    "embedding_base_url": self.embedding_base_url or self.base_url,
                    "embedding_api_key": self.embedding_api_key or self.api_key,
                    "committee_chat_models": [], "committee_endpoints": [],
                }), ep.label.strip() or None


AnchorVersion = Literal[
    "zh-v0.1",
    "zh-v0.2",
    "ecommerce_zh_v2",
    "appliance_3d_zh_v1",
    "content_click_zh_v1",
    "saas_trial_zh_v1",
    "event_signup_zh_v1",
    "resume_interview_zh_v1",
]


class ExperimentInput(BaseModel):
    product: Product
    variants: list[Variant] = Field(min_length=2, max_length=8)
    personas: list[Persona] = Field(min_length=1, max_length=100)
    provider: Provider
    seed: int = 42
    anchor_version: AnchorVersion = "zh-v0.1"
    ssr_temperature: float = Field(default=1.0, gt=0, le=10.0)
    audience_calibration: AudienceCalibration | None = None
    audience_sampling: AudienceSampling | None = None
    business_context: BusinessContext | None = None
    # v0.6.1: None = auto. Isolation turns on whenever a VisibleStimulus or GroundTruthLedger is
    # supplied; otherwise legacy prompts (backend facts visible to the consumer) are used and every
    # run is flagged `ground_truth_exposed_legacy`. True forces isolation, False forces legacy.
    isolate_ground_truth: bool | None = None
    evaluation_protocol: Literal["monadic", "counterbalanced_pairwise"] = "monadic"
    early_stopping: bool = False
    early_stopping_alpha: float = Field(default=0.05, gt=0, lt=0.5)
    early_stopping_min_delta: float = Field(default=0.15, ge=0, le=4.0)
    early_stopping_batch_size: int = Field(default=8, ge=2, le=50)
    progressive_reveal: bool = False
    cautious_prior: bool = False

    @property
    def calls_per_persona(self) -> int:
        if self.evaluation_protocol == "counterbalanced_pairwise" and len(self.personas) > 12:
            return 1
        return len(self.variants)

    @property
    def planned_calls(self) -> int:
        return len(self.personas) * self.calls_per_persona * (1 + sum(1 for _ in self.provider.committee_members()))

    @model_validator(mode="after")
    def unique_ids(self):
        if len({v.id for v in self.variants}) != len(self.variants):
            raise ValueError("方案 ID 必须唯一")
        if len({p.id for p in self.personas}) != len(self.personas):
            raise ValueError("消费者 ID 必须唯一")
        if self.provider.scoring_mode == "ssr" and not self.provider.embedding_model.strip():
            raise ValueError("已显式指定 SSR 模式，请填写语义向量模型，或切换为 auto / direct_likert 模式")
        if self.evaluation_protocol == "counterbalanced_pairwise" and len(self.variants) != 2:
            raise ValueError("双盲顺序对冲成对比较（counterbalanced_pairwise）当前仅支持 2 个方案")
        planned_calls = self.planned_calls
        if self.provider.call_budget is not None and planned_calls > self.provider.call_budget:
            raise ValueError(f"预计 {planned_calls} 次聊天调用超过预算 {self.provider.call_budget} 次")
        if self.audience_calibration is not None:
            total_weight = sum(persona.weight for persona in self.personas)
            if not isfinite(total_weight):
                raise ValueError("消费者总权重必须是有限数")
            for field, margins in self.audience_calibration.margins.items():
                observed = {persona.segment if field == "segment" else persona.attributes.get(field) for persona in self.personas}
                if not margins or observed != set(margins):
                    raise ValueError(f"{field} 的面板类别与所附边际校准记录不一致")
                for category, target in margins.items():
                    if not isfinite(target):
                        raise ValueError("目标边际比例必须是有限数")
                    actual = sum(persona.weight for persona in self.personas if (persona.segment if field == "segment" else persona.attributes.get(field)) == category) / total_weight
                    if abs(actual - target) > 1e-6:
                        raise ValueError(f"{field} 的当前面板权重与所附边际校准记录不一致")
        if self.audience_sampling is not None:
            from .sampling import draw_panel, panel_sha256

            sampling = self.audience_sampling
            if self.audience_calibration is not None:
                raise ValueError("抽样面板不能同时声明原面板的精确边际校准")
            if sampling.source_panel_sha256 != panel_sha256(sampling.source_personas):
                raise ValueError("抽样来源面板与保存的哈希不一致")
            selected, indices = draw_panel(sampling.source_personas, len(sampling.selected_indices), sampling.seed)
            if indices != sampling.selected_indices or selected != self.personas:
                raise ValueError("当前消费者面板与保存的抽样来源、种子或抽样结果不一致")
        return self


class SimulationResponse(BaseModel):
    natural_response: str = Field(min_length=1)
    selected_action: Literal["继续了解", "点击", "比价", "等待", "加购", "结算", "退出"]
    recognized_benefits: list[str]
    misunderstood_benefits: list[str]
    purchase_motives: list[str]
    purchase_barriers: list[str]
    additional_information_needed: list[str]
    direct_intent_score: int | None = Field(default=None, ge=1, le=5)
    intent_score_0_100: int | None = Field(default=None, ge=0, le=100)
    perceived_final_price: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    perceived_conditions: list[str] = Field(default_factory=list)
    hard_veto_reason: Literal[
        "none",
        "over_budget",
        "no_demand",
        "subsidy_ineligible",
        "fit_or_install_blocker",
    ] = "none"
    fold_action: Literal["继续下滑细看", "直接划走退出", "立即加购/购买"] | None = None
    decisive_slot_index: int | None = Field(default=None, ge=1, le=10)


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
    refund_or_cancel_users: int | None = Field(default=None, ge=0)
    net_paid_users: int | None = Field(default=None, ge=0)
    median_pay_delay_minutes: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    subsidy_and_promo_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    install_and_reverse_logistics_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    net_contribution_profit: float | None = Field(default=None, allow_inf_nan=False)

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
        if self.refund_or_cancel_users is not None:
            if self.refund_or_cancel_users > self.paid_users:
                raise ValueError("退款或取消用户数不能超过支付用户数")
            derived_net = self.paid_users - self.refund_or_cancel_users
            if self.net_paid_users is None:
                self.net_paid_users = derived_net
            elif self.net_paid_users != derived_net:
                raise ValueError("净支付用户数须等于支付用户数减去退款或取消用户数")
        elif self.net_paid_users is not None and self.net_paid_users > self.paid_users:
            raise ValueError("净支付用户数不能超过支付用户数")
        return self
