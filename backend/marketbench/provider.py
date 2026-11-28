import json

import httpx

from pydantic import ValidationError

from .models import Provider, SimulationResponse


class ModelResponseError(ValueError):
    def __init__(self, message: str, raw: dict):
        super().__init__(message)
        self.raw = raw


class ModelClient:
    def __init__(self, config: Provider):
        self.config = config
        url = config.base_url.rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise ValueError("模型接口地址须以 http:// 或 https:// 开头")
        self.base_url = url
        self.embedding_url = config.embedding_base_url.rstrip("/") or url
        if not self.embedding_url.startswith(("http://", "https://")):
            raise ValueError("Embedding 接口地址须以 http:// 或 https:// 开头")
        self.client = httpx.AsyncClient(timeout=config.request_timeout_seconds)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.client.aclose()

    async def chat(self, system: str, user: str) -> tuple[SimulationResponse, dict]:
        payload = {
            "model": self.config.chat_model,
            "temperature": self.config.temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        headers = {"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {}
        response = await self.client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
        raw = response.json()
        if not isinstance(raw, dict):
            raise ValueError("聊天模型未返回 JSON 对象")
        try:
            content = raw["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("聊天模型未返回文本内容")
            # JSON is requested in the prompt; accepting fenced JSON covers common local servers.
            content = content.strip()
            if content.startswith("```json"):
                content = content[7:].removesuffix("```").strip()
            elif content.startswith("```"):
                content = content[3:].removesuffix("```").strip()
            return SimulationResponse.model_validate(json.loads(content)), raw
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise ModelResponseError(str(exc), raw) from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        key = self.config.embedding_api_key or (self.config.api_key if self.embedding_url == self.base_url else "")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        response = await self.client.post(f"{self.embedding_url}/embeddings", json={"model": self.config.embedding_model, "input": [self.config.embedding_prefix + text for text in texts]}, headers=headers)
        response.raise_for_status()
        rows = response.json()["data"]
        if len(rows) != len(texts):
            raise ValueError("Embedding 返回数量与输入不一致")
        if sorted(row["index"] for row in rows) != list(range(len(texts))):
            raise ValueError("Embedding 返回索引不完整或重复")
        vectors = [row["embedding"] for row in sorted(rows, key=lambda row: row["index"])]
        if any(not vector for vector in vectors):
            raise ValueError("Embedding 返回空向量")
        return vectors
