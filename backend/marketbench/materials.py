"""Extract traceable product claims from an uploaded image."""

import base64
import json
from io import BytesIO
from typing import Literal

import httpx
from PIL import Image
from pydantic import BaseModel, Field, model_validator


PROMPT_VERSION = "product-image-facts-v1"
SYSTEM = (
    "你要从商品图片提取可见信息，供人核对。只返回一个 JSON 对象，格式为 "
    "{\"items\":[{\"field_name\":\"...\",\"value\":\"...\",\"evidence_text\":\"...\","
    "\"region\":\"...\",\"source_kind\":\"visible_text\"}]}。"
    "field_name 只能是 product_title、brand、model、specification、price、promotion、shipping、installation、after_sales、trust、obstacle、visual_hierarchy、other。"
    "每项仅记录图片中能看到的信息；缺失字段和空值项目不要输出。可见文字的 evidence_text 请逐字摘取图中文字，region 说明大致位置。"
    "纯视觉观察可以用 source_kind=visual_inference，evidence_text 留空；不要把视觉推断写成已确认的商品事实。"
    "实际优惠资格和最终到手价只按图片明示内容记录，不自行计算或假设。"
)


class ExtractedItem(BaseModel):
    field_name: Literal[
        "product_title", "brand", "model", "specification", "price", "promotion",
        "shipping", "installation", "after_sales", "trust", "obstacle", "visual_hierarchy", "other",
    ]
    value: str = Field(min_length=1)
    evidence_text: str
    region: str = Field(min_length=1)
    source_kind: Literal["visible_text", "visual_inference"]

    @model_validator(mode="after")
    def visible_text_has_quote(self):
        if self.source_kind == "visible_text" and not self.evidence_text:
            raise ValueError("可见文字项目必须引用图片文字")
        return self


class ImageExtraction(BaseModel):
    items: list[ExtractedItem]


def parse_extraction(content: str) -> tuple[ImageExtraction, int]:
    content = content.strip()
    if content.startswith("```json"):
        content = content[7:].removesuffix("```").strip()
    elif content.startswith("```"):
        content = content[3:].removesuffix("```").strip()
    parsed = json.loads(content)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        raise ValueError("视觉模型未返回 items 数组")
    items = parsed["items"]
    nonempty = [item for item in items if not (isinstance(item, dict) and isinstance(item.get("value"), str) and not item["value"].strip())]
    parsed["items"] = nonempty
    return ImageExtraction.model_validate(parsed), len(items) - len(nonempty)


def inspect_image(data: bytes) -> tuple[str, int, int]:
    if len(data) > 10 * 1024 * 1024:
        raise ValueError("图片超过 10 MiB")
    with Image.open(BytesIO(data)) as image:
        image.verify()
        image_format = image.format
        width, height = image.size
    mime = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(image_format)
    if mime is None:
        raise ValueError("仅支持 PNG、JPEG、WebP 图片")
    return mime, width, height


async def call_model(data: bytes, mime: str, base_url: str, model: str, api_key: str) -> tuple[ImageExtraction, dict, int]:
    url = base_url.rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise ValueError("模型接口地址须以 http:// 或 https:// 开头")
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": "请提取这张商品图片中可见的商品与营销信息。"},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}},
            ]},
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    async with httpx.AsyncClient(timeout=180) as client:
        response = await client.post(f"{url}/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
    raw = response.json()
    content = raw["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise ValueError("视觉模型未返回文本内容")
    extracted, omitted = parse_extraction(content)
    return extracted, raw, omitted
