"""Embedding models for the search index: text -> a vector of EMBEDDING_DIMENSIONS numbers.

Set with DOTRIX_EMBEDDING_MODEL ("provider:model", using that provider's API key). Without a
model or its key, search still works on keywords alone.
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

from dotrix_backend.core.model_providers import OWN_ENDPOINTS
from dotrix_backend.core.settings import Settings

from .models import EMBEDDING_DIMENSIONS

logger = logging.getLogger(__name__)

# Roughly four characters per token: for usage logs (the providers don't report it here).
CHARS_PER_TOKEN = 4
_GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta"
_GEMINI_BATCH_LIMIT = 100
_EMBEDDING_TIMEOUT = httpx.Timeout(30.0)


class Embedder(Protocol):
    model: str
    min_similarity: float  # meaning matches below this cosine similarity don't count

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class OpenAIHttpEmbedder:
    """OpenAI embeddings over HTTP without LangChain dependencies."""

    def __init__(
        self,
        model: str,
        model_name: str,
        api_key: str,
        min_similarity: float,
        *,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.min_similarity = min_similarity
        self._model_name = model_name
        self._api_key = api_key
        self._base_url = (base_url or OWN_ENDPOINTS["openai"]).rstrip("/")
        self._transport = transport

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        async with httpx.AsyncClient(timeout=_EMBEDDING_TIMEOUT, transport=self._transport) as client:
            response = await client.post(
                f"{self._base_url}/embeddings",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"model": self._model_name, "input": texts, "dimensions": EMBEDDING_DIMENSIONS},
            )
            response.raise_for_status()
        items = sorted(response.json()["data"], key=lambda item: item["index"])
        return [list(item["embedding"]) for item in items]

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text]))[0]


class GeminiHttpEmbedder:
    """Google Gemini embeddings over the v1beta REST API (`x-goog-api-key` header only)."""

    def __init__(
        self,
        model: str,
        model_name: str,
        api_key: str,
        min_similarity: float,
        *,
        base_url: str = _GEMINI_ENDPOINT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.min_similarity = min_similarity
        self._model_id = model_name.removeprefix("models/")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        headers = {"x-goog-api-key": self._api_key}
        async with httpx.AsyncClient(timeout=_EMBEDDING_TIMEOUT, transport=self._transport) as client:
            for start in range(0, len(texts), _GEMINI_BATCH_LIMIT):
                batch = texts[start : start + _GEMINI_BATCH_LIMIT]
                response = await client.post(
                    f"{self._base_url}/models/{self._model_id}:batchEmbedContents",
                    headers=headers,
                    json={
                        "requests": [
                            {
                                "model": f"models/{self._model_id}",
                                "content": {"parts": [{"text": text}]},
                                "taskType": "RETRIEVAL_DOCUMENT",
                                "outputDimensionality": EMBEDDING_DIMENSIONS,
                            }
                            for text in batch
                        ]
                    },
                )
                response.raise_for_status()
                vectors.extend(list(item["values"]) for item in response.json()["embeddings"])
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        async with httpx.AsyncClient(timeout=_EMBEDDING_TIMEOUT, transport=self._transport) as client:
            response = await client.post(
                f"{self._base_url}/models/{self._model_id}:embedContent",
                headers={"x-goog-api-key": self._api_key},
                json={
                    "model": f"models/{self._model_id}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": "RETRIEVAL_QUERY",
                    "outputDimensionality": EMBEDDING_DIMENSIONS,
                },
            )
            response.raise_for_status()
        return list(response.json()["embedding"]["values"])


def build_embedder(settings: Settings, keys: dict[str, str] | None = None) -> Embedder | None:
    """Only explicitly supplied personal credentials; shared background search uses keywords."""
    spec = (settings.embedding_model or "").strip()
    if not spec:
        return None
    provider, _, name = spec.partition(":")
    if provider == "google_genai":
        key = (keys or {}).get("google_genai")
        if not key:
            logger.debug("search: no personal key for %s; searching by keywords only", spec)
            return None
        return GeminiHttpEmbedder(spec, name, key, settings.embedding_min_similarity)
    if provider == "openai":
        key = (keys or {}).get("openai")
        if not key:
            logger.debug("search: no personal key for %s; searching by keywords only", spec)
            return None
        return OpenAIHttpEmbedder(spec, name, key, settings.embedding_min_similarity)
    logger.warning("search: embedding model %r isn't supported (google_genai or openai); keywords only", spec)
    return None
