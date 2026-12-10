import hashlib
import json

import httpx

from pydantic import ValidationError

from . import storage
from .models import Provider, SimulationResponse


class ModelResponseError(ValueError):
    def __init__(self, message: str, raw: dict):
        super().__init__(message)
        self.raw = raw


def _strip_json_fences(content: str) -> str:
    cleaned = content.strip()
    if cleaned.startswith("```json"):
        return cleaned[7:].removesuffix("```").strip()
    if cleaned.startswith("```"):
        return cleaned[3:].removesuffix("```").strip()
    return cleaned


def _hash_payload(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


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
        self.chat_cache_hits = 0
        self.chat_cache_misses = 0
        self.embedding_cache_hits = 0
        self.embedding_cache_misses = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.client.aclose()

    def _chat_cache_key(self, system: str, user: str, namespace: str = "", image_hashes: list[str] | None = None) -> str:
        payload = {
            "kind": "chat-v1",
            "namespace": namespace,
            "base_url": self.base_url,
            "model": self.config.chat_model,
            "temperature": self.config.temperature,
            "system": system,
            "user": user,
        }
        if image_hashes:
            payload["image_hashes"] = image_hashes
        return _hash_payload(payload)

    def _embed_cache_key(self, text: str) -> str:
        return _hash_payload({
            "kind": "embed-v1",
            "embedding_url": self.embedding_url,
            "model": self.config.embedding_model,
            "prefix": self.config.embedding_prefix,
            "text": text,
        })

    async def chat_json_raw(
        self,
        system: str,
        user: str,
        *,
        use_cache: bool | None = None,
        cache_namespace: str = "json",
        image_data_urls: list[str] | None = None,
    ) -> tuple[dict | list, dict, bool]:
        cache_enabled = self.config.use_cache if use_cache is None else use_cache
        image_hashes = [hashlib.sha256(u.encode("utf-8")).hexdigest() for u in (image_data_urls or [])]
        cache_key = self._chat_cache_key(system, user, namespace=cache_namespace, image_hashes=image_hashes or None)
        if cache_enabled:
            cached = storage.get_model_cache(cache_key)
            if cached and "parsed" in cached and "raw" in cached:
                self.chat_cache_hits += 1
                return cached["parsed"], cached["raw"], True
        self.chat_cache_misses += 1
        user_content: str | list[dict] = (
            [{"type": "text", "text": user}] + [{"type": "image_url", "image_url": {"url": url}} for url in image_data_urls]
            if image_data_urls
            else user
        )
        payload = {
            "model": self.config.chat_model,
            "temperature": self.config.temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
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
            parsed = json.loads(_strip_json_fences(content))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelResponseError(str(exc), raw) from exc
        if cache_enabled:
            storage.set_model_cache(cache_key, "chat", {"parsed": parsed, "raw": raw})
        return parsed, raw, False

    async def chat_with_meta(
        self,
        system: str,
        user: str,
        *,
        use_cache: bool | None = None,
        image_data_urls: list[str] | None = None,
    ) -> tuple[SimulationResponse, dict, bool]:
        cache_enabled = self.config.use_cache if use_cache is None else use_cache
        image_hashes = [hashlib.sha256(u.encode("utf-8")).hexdigest() for u in (image_data_urls or [])]
        cache_key = self._chat_cache_key(system, user, namespace="simulation", image_hashes=image_hashes or None)
        if cache_enabled:
            cached = storage.get_model_cache(cache_key)
            if cached and "response" in cached and "raw" in cached:
                try:
                    parsed = SimulationResponse.model_validate(cached["response"])
                    self.chat_cache_hits += 1
                    return parsed, cached["raw"], True
                except ValidationError:
                    pass
        self.chat_cache_misses += 1
        user_content: str | list[dict] = (
            [{"type": "text", "text": user}] + [{"type": "image_url", "image_url": {"url": url}} for url in image_data_urls]
            if image_data_urls
            else user
        )
        payload = {
            "model": self.config.chat_model,
            "temperature": self.config.temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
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
            parsed = SimulationResponse.model_validate(json.loads(_strip_json_fences(content)))
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise ModelResponseError(str(exc), raw) from exc
        if cache_enabled:
            storage.set_model_cache(cache_key, "chat", {"response": parsed.model_dump(), "raw": raw})
        return parsed, raw, False

    async def chat(self, system: str, user: str) -> tuple[SimulationResponse, dict]:
        parsed, raw, _ = await self.chat_with_meta(system, user)
        return parsed, raw

    async def embed(self, texts: list[str], *, use_cache: bool | None = None) -> list[list[float]]:
        if not texts:
            return []
        cache_enabled = self.config.use_cache if use_cache is None else use_cache
        vectors: list[list[float] | None] = [None] * len(texts)
        missing_indices: list[int] = []
        missing_texts: list[str] = []
        keys_by_index: dict[int, str] = {}

        if cache_enabled:
            for idx, text in enumerate(texts):
                key = self._embed_cache_key(text)
                keys_by_index[idx] = key
                cached = storage.get_model_cache(key)
                if cached and isinstance(cached.get("vector"), list) and cached["vector"]:
                    vectors[idx] = cached["vector"]
                    self.embedding_cache_hits += 1
                else:
                    missing_indices.append(idx)
                    missing_texts.append(text)
        else:
            missing_indices = list(range(len(texts)))
            missing_texts = list(texts)

        if missing_texts:
            self.embedding_cache_misses += len(missing_texts)
            key = self.config.embedding_api_key or (self.config.api_key if self.embedding_url == self.base_url else "")
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            response = await self.client.post(
                f"{self.embedding_url}/embeddings",
                json={"model": self.config.embedding_model, "input": [self.config.embedding_prefix + text for text in missing_texts]},
                headers=headers,
            )
            response.raise_for_status()
            rows = response.json()["data"]
            if len(rows) != len(missing_texts):
                raise ValueError("Embedding 返回数量与输入不一致")
            if sorted(row["index"] for row in rows) != list(range(len(missing_texts))):
                raise ValueError("Embedding 返回索引不完整或重复")
            fetched = [row["embedding"] for row in sorted(rows, key=lambda row: row["index"])]
            if any(not vector for vector in fetched):
                raise ValueError("Embedding 返回空向量")
            for idx, vector in zip(missing_indices, fetched):
                vectors[idx] = vector
                if cache_enabled and idx in keys_by_index:
                    storage.set_model_cache(keys_by_index[idx], "embedding", {"vector": vector})

        return [vector for vector in vectors if vector is not None]
