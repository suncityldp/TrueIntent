"""Generate reviewable marketing copy drafts from supplied product facts."""

import json
import httpx
from pydantic import BaseModel, Field, model_validator

from .models import Product, Variant


PROMPT_VERSION = "zh-marketing-drafts-v1"
SYSTEM = (
    "你是电商营销文案编辑。仅依据输入的商品事实、实际到手价、权益及已有方案，生成不同表达角度的中文营销文案草稿。"
    "不得增加输入中没有的功能、价格、优惠资格、承诺、赠品或服务；不确定的资格条件保留原有限定。"
    "只返回 JSON 对象，格式为 {\"variants\":[{\"name\":\"简短名称\",\"copy\":\"消费者看到的文案\"}]}。"
)


class Draft(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    marketing_copy: str = Field(alias="copy", min_length=1, max_length=2000)


class DraftBatch(BaseModel):
    variants: list[Draft]


class GenerationRequest(BaseModel):
    product: Product
    existing_variants: list[Variant] = Field(min_length=2, max_length=7)
    count: int = Field(ge=1, le=6)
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
    payload = {
        "model": request.chat_model,
        "temperature": request.temperature,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps({
                "商品事实": request.product.model_dump(),
                "已有方案": [{"name": item.name, "copy": item.marketing_copy} for item in request.existing_variants],
                "生成数量": request.count,
            }, ensure_ascii=False)},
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
        if not isinstance(content, str):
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
        return {
            "variants": [item.model_dump(by_alias=True) for item in drafts],
            "status": "model_generated_unverified",
            "model_id": request.chat_model,
            "prompt_version": PROMPT_VERSION,
            "usage": raw.get("usage"),
        }
    finally:
        if owned:
            await client.aclose()
