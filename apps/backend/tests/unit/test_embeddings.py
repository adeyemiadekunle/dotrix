"""Unit tests for the direct HTTP search embedders (OpenAI and Gemini without LangChain)."""
from __future__ import annotations

import json

import httpx
import pytest

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.knowledge.search.embeddings import (
    GeminiHttpEmbedder,
    OpenAIHttpEmbedder,
    build_embedder,
)
from dotrix_backend.modules.knowledge.search.models import EMBEDDING_DIMENSIONS


async def test_openai_http_embedder_orders_results_and_handles_empty_input():
    requests: list[tuple[str, dict[str, str], dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((str(request.url), dict(request.headers), json.loads(request.content)))
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.2, 0.3]},
                    {"index": 0, "embedding": [0.0, 0.1]},
                ]
            },
        )

    embedder = OpenAIHttpEmbedder(
        "openai:text-embedding-3-small",
        "text-embedding-3-small",
        "sk-test-openai",
        0.35,
        base_url="https://api.openai.com/v1",
        transport=httpx.MockTransport(handler),
    )
    assert await embedder.embed_documents([]) == []
    assert requests == []

    docs = await embedder.embed_documents(["first", "second"])
    assert docs == [[0.0, 0.1], [0.2, 0.3]]
    url, headers, body = requests[0]
    assert url == "https://api.openai.com/v1/embeddings"
    assert headers["authorization"] == "Bearer sk-test-openai"
    assert body == {
        "model": "text-embedding-3-small",
        "input": ["first", "second"],
        "dimensions": EMBEDDING_DIMENSIONS,
    }


async def test_gemini_http_embedder_uses_header_auth_task_types_and_chunks_batches():
    calls: list[tuple[str, dict[str, str], dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append((str(request.url), dict(request.headers), body))
        if request.url.path.endswith(":batchEmbedContents"):
            return httpx.Response(
                200,
                json={"embeddings": [{"values": [float(i)]} for i, _ in enumerate(body["requests"])]},
            )
        return httpx.Response(200, json={"embedding": {"values": [9.0]}})

    embedder = GeminiHttpEmbedder(
        "google_genai:gemini-embedding-001",
        "models/gemini-embedding-001",
        "gemini-secret-key",
        0.35,
        transport=httpx.MockTransport(handler),
    )
    assert await embedder.embed_documents([]) == []

    texts = [f"doc-{i}" for i in range(105)]
    docs = await embedder.embed_documents(texts)
    assert len(docs) == 105
    assert len(calls) == 2
    assert calls[0][0] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:batchEmbedContents"
    assert "gemini-secret-key" not in calls[0][0]
    assert calls[0][1]["x-goog-api-key"] == "gemini-secret-key"
    assert len(calls[0][2]["requests"]) == 100
    assert len(calls[1][2]["requests"]) == 5
    first_req = calls[0][2]["requests"][0]
    assert first_req == {
        "model": "models/gemini-embedding-001",
        "content": {"parts": [{"text": "doc-0"}]},
        "taskType": "RETRIEVAL_DOCUMENT",
        "outputDimensionality": EMBEDDING_DIMENSIONS,
    }

    query_vec = await embedder.embed_query("search term")
    assert query_vec == [9.0]
    assert calls[2][0] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent"
    assert calls[2][1]["x-goog-api-key"] == "gemini-secret-key"
    assert calls[2][2]["taskType"] == "RETRIEVAL_QUERY"
    assert calls[2][2]["outputDimensionality"] == EMBEDDING_DIMENSIONS


@pytest.mark.parametrize(
    "embedding_model,keys,expected_type",
    [
        ("", {"openai": "k"}, type(None)),
        ("openai:text-embedding-3-small", {}, type(None)),
        ("google_genai:gemini-embedding-001", {}, type(None)),
        ("unknown:model", {"unknown": "k"}, type(None)),
        ("openai:text-embedding-3-small", {"openai": "k"}, OpenAIHttpEmbedder),
        ("google_genai:gemini-embedding-001", {"google_genai": "k"}, GeminiHttpEmbedder),
    ],
)
def test_build_embedder_selects_http_client_or_none(embedding_model, keys, expected_type):
    cfg = Settings(
        database_url="postgresql+asyncpg://dotrix@localhost:5432/dotrix_test",
        embedding_model=embedding_model,
        encryption_key="test-key-must-be-set-outside-prod-00000000000=",
        jwt_secret="test-jwt-secret-must-be-set-outside-prod-0000",
    )
    embedder = build_embedder(cfg, keys)
    assert isinstance(embedder, expected_type)
