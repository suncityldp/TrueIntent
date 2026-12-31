"""Generate reviewable marketing copy drafts with programmatic fact consistency checks."""

import json
import re
from decimal import Decimal

import httpx
from pydantic import BaseModel, Field, model_validator

from .models import Product, Variant
from .scan_v2 import ScanV2, amounts, scan_v2

PROMPT_VERSION = "zh-marketing-drafts-v2"
SYSTEM = (
    "你是电商营销文案编辑。仅依据输入的商品事实、实际到手价、权益及已有方案，生成不同表达角度的中文营销文案草稿。"
    "不得增加输入中没有的功能、价格、优惠资格、承诺、赠品或服务；不确定的资格条件保留原有限定。"
    "若提供了重点回应的购买障碍，请围绕这些真实障碍优化表达，但严禁虚构不存在的权益。"
    "只返回 JSON 对象，格式为 {\"variants\":[{\"name\":\"简短名称\",\"copy\":\"消费者看到的文案\"}]}。"
)

_CLAIM_KEYWORDS = (
    ("国补", ("国补", "政府补贴", "国家补贴")),
    ("补贴", ("补贴",)),
    ("立减", ("立减", "直降", "减免")),
    ("免息", ("免息", "分期")),
    ("免费安装", ("免费安装", "免费送装", "送装一体", "包安装")),
    ("免费拆旧", ("免费拆旧", "旧机拆卸", "以旧换新", "拆旧")),
    ("无理由退换", ("无理由", "包退换")),
    ("质保", ("质保", "保修", "延保")),
    ("赠品", ("赠品", "赠送", "送")),
)


def audit_draft_facts(product: Product, marketing_copy: str) -> dict:
    """Programmatically check copy price and benefit claims against product facts."""
    warnings: list[str] = []
    fact_text = f"{product.title} {product.brand} {product.description} {product.benefits}"
    for fact in amounts(marketing_copy):
        if fact["role"] in {"total", "display"}:
            if fact["amount_fen"] != Decimal(str(product.final_price)) * 100:
                warnings.append(f"文案价格 {fact['text']} 与商品价格不符，请核对。")
        elif fact["text"] not in fact_text:
            warnings.append(f"商品事实未列明金额 {fact['text']}，请核对。")
    for claim in re.findall(r"免费(?:送装拆旧|送装|安装|拆旧)|\d+\s*天无理由(?:退换|退货)?",marketing_copy):
        if claim not in fact_text:
            warnings.append(f"商品事实未明确承诺「{claim}」，请补证。")
    for label, terms in _CLAIM_KEYWORDS:
        if any(term in marketing_copy for term in terms) and not any(term in fact_text for term in terms):
            warnings.append(f"文案提及「{label}」，但商品事实与权益中未见对应依据，请人工核实")
    return {"status": "needs_review" if warnings else "passed", "warnings": warnings}


class Draft(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    marketing_copy: str = Field(alias="copy", min_length=1, max_length=2000)


class DraftBatch(BaseModel):
    variants: list[Draft]


class GenerationRequest(BaseModel):
    product: Product
    scan: ScanV2 | None = None
    existing_variants: list[Variant] = Field(min_length=2, max_length=7)
    count: int = Field(ge=1, le=6)
    focus_barriers: list[str] = Field(default_factory=list, max_length=10)
    base_url: str = Field(min_length=1)
    chat_model: str = Field(min_length=1)
    api_key: str = ""
    temperature: float = Field(default=0.7, ge=0, le=2)

    @model_validator(mode="after")
    def check_capacity(self):
        if len(self.existing_variants) + self.count > 8:
            raise ValueError("生成草稿后方案总数不能超过 8")
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("模型接口地址须以 http:// 或 https:// 开头")
        return self


async def generate(request: GenerationRequest, client: httpx.AsyncClient | None = None) -> dict:
    user_payload = {
        "商品事实": request.product.model_dump(include={"title","brand","description","benefits","final_price"}),
        "已有方案": [{"name": item.name, "copy": item.marketing_copy} for item in request.existing_variants],
        "生成数量": request.count,
    }
    if request.focus_barriers:
        user_payload["重点回应的购买障碍"] = request.focus_barriers
    payload = {
        "model": request.chat_model,
        "temperature": request.temperature,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }
    headers = {"Authorization": f"Bearer {request.api_key}"} if request.api_key else {}
    owned = client is None
    if owned:
        client = httpx.AsyncClient(timeout=120)
    try:
        response = await client.post(f"{request.base_url.rstrip('/')}/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
        raw = response.json()
        content = raw["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("聊天模型未返回文本内容")
        content = content.strip()
        if content.startswith("```json"):
            content = content[7:].removesuffix("```").strip()
        elif content.startswith("```"):
            content = content[3:].removesuffix("```").strip()
        drafts = DraftBatch.model_validate(json.loads(content)).variants
        if len(drafts) != request.count:
            raise ValueError(f"模型返回 {len(drafts)} 个草稿，要求 {request.count} 个")
        copies = [item.marketing_copy.strip() for item in drafts]
        if len(set(copies)) != len(copies) or set(copies) & {item.marketing_copy.strip() for item in request.existing_variants}:
            raise ValueError("模型返回了重复的方案文案")
        checks = []
        for item in drafts:
            check = audit_draft_facts(request.product, item.marketing_copy)
            if request.scan:
                review = scan_v2(request.scan.model_copy(update={"candidate_copy":item.marketing_copy}))
                check["revision_check"] = review["revision_check"]
                if review["revision_check"]["status"] != "ready":
                    check["warnings"].append("当前核价依据未能逐条支持该稿，请重新核实。")
                    check["status"] = "needs_review"
                check["analysis_id"] = review["analysis_id"]
                check["source_facts"] = review["draft"]
            checks.append(check)
        return {
            "variants": [item.model_dump(by_alias=True) for item in drafts],
            "fact_checks": checks,
            "status": "model_generated_unverified",
            "model_id": request.chat_model,
            "prompt_version": PROMPT_VERSION,
            "usage": raw.get("usage"),
        }
    finally:
        if owned:
            await client.aclose()
