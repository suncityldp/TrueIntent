import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from marketbench import api
from marketbench.variant_generation import GenerationRequest, generate


def request_payload():
    return {
        "product": {"title": "空调", "description": "1.5 匹一级能效", "final_price": 2999, "benefits": "免费送装，补贴资格待核实"},
        "existing_variants": [
            {"id": "A", "name": "价格", "copy": "到手价 2999 元"},
            {"id": "B", "name": "服务", "copy": "免费送装"},
        ],
        "count": 2,
        "base_url": "http://model.local/v1",
        "chat_model": "test-model",
        "api_key": "private-key",
    }


def test_generation_uses_product_facts_and_returns_reviewable_drafts():
    def handle(request):
        payload = json.loads(request.content)
        user = json.loads(payload["messages"][1]["content"])
        assert payload["model"] == "test-model"
        assert "max_tokens" not in payload and "max_completion_tokens" not in payload
        assert user["商品事实"]["final_price"] == 2999
        assert user["商品事实"]["benefits"] == "免费送装，补贴资格待核实"
        assert len(user["已有方案"]) == 2
        assert user["生成数量"] == 2
        assert request.headers["authorization"] == "Bearer private-key"
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"variants": [{"name": "能效", "copy": "1.5 匹一级能效空调"}, {"name": "送装", "copy": "购买这款空调享免费送装"}]}, ensure_ascii=False)}}], "usage": {"completion_tokens": 38}})

    async def call():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await generate(GenerationRequest.model_validate(request_payload()), client)

    result = asyncio.run(call())
    assert result["status"] == "model_generated_unverified"
    assert result["variants"] == [{"name": "能效", "copy": "1.5 匹一级能效空调"}, {"name": "送装", "copy": "购买这款空调享免费送装"}]
    assert result["usage"] == {"completion_tokens": 38}
    assert "private-key" not in json.dumps(result, ensure_ascii=False)


def test_generation_rejects_incomplete_or_duplicate_model_output():
    async def check(variants):
        def handle(_):
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"variants": variants}, ensure_ascii=False)}}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            await generate(GenerationRequest.model_validate(request_payload()), client)

    with pytest.raises(ValueError, match="返回 1 个草稿"):
        asyncio.run(check([{"name": "能效", "copy": "省电空调"}]))
    with pytest.raises(ValueError, match="重复"):
        asyncio.run(check([{"name": "价格", "copy": "到手价 2999 元"}, {"name": "送装", "copy": "免费送装"}]))


def test_generation_api_checks_capacity_and_model_failure(monkeypatch):
    client = TestClient(api.app)
    payload = request_payload()
    payload["count"] = 7
    assert client.post("/api/variants/generate", json=payload).status_code == 422

    async def fail(_):
        raise ValueError("模型返回格式不符")

    monkeypatch.setattr(api, "generate", fail)
    payload["count"] = 1
    response = client.post("/api/variants/generate", json=payload)
    assert response.status_code == 502
    assert "模型返回格式不符" in response.json()["detail"]
