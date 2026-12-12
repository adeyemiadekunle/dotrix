"""Unit tests for mid-session conversation compaction and model switching."""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dotrix_backend.core.errors import Conflict
from dotrix_backend.modules.intelligence.agents.schemas import ThreadCompactRequest
from dotrix_backend.modules.intelligence.agents.service import AgentService, compact_thread_summary
from dotrix_backend.modules.workspace.workspaces.models import Role


def test_compact_thread_summary_bounds_and_includes_focus_and_model() -> None:
    runs = [
        SimpleNamespace(message=f"User prompt {i} " + ("x" * 200), response=f"Nova answer {i}")
        for i in range(12)
    ]
    text = compact_thread_summary(runs, instructions="Focus on auth", switched_model="openai:gpt-5.4")  # type: ignore[arg-type]
    assert len(text) <= 6_000
    assert "Model switched to `openai:gpt-5.4`" in text
    assert "Focus: Focus on auth" in text
    assert "User prompt 0" in text
    assert "User prompt 11" in text


async def test_compact_thread_starts_fresh_thread_with_new_model() -> None:
    tid = uuid.uuid4()
    prior = [
        SimpleNamespace(
            title="API auth design",
            message="How should we design OAuth?",
            response="Use httpOnly cookies.",
            conversation_model="anthropic:claude-sonnet-4-6",
            work_mode="plan",
            approval_mode="manual",
        ),
    ]

    class FakeSession:
        async def scalars(self, _stmt):
            return prior

    captured: dict = {}
    service = AgentService.__new__(AgentService)
    service.session = FakeSession()  # type: ignore[assignment]

    async def fake_check(_pid, _tid, _member):
        return None

    async def fake_start(_access, data, *, title=None, **_kwargs):
        captured["data"] = data
        captured["title"] = title
        return SimpleNamespace(thread_id=uuid.uuid4(), conversation_model=data.model)

    service._check_thread = fake_check  # type: ignore[method-assign]
    service.start_run = fake_start  # type: ignore[method-assign]
    access = SimpleNamespace(
        project=SimpleNamespace(id=uuid.uuid4(), model="anthropic:claude-sonnet-4-6", unified_conversation=False),
        member=SimpleNamespace(user_id=uuid.uuid4(), role=Role.OWNER),
    )
    out = await service.compact_thread(
        access, tid, ThreadCompactRequest(model="openai:gpt-5.4", instructions="Continue with tests"),  # type: ignore[arg-type]
    )
    assert out.conversation_model == "openai:gpt-5.4"
    assert captured["data"].model == "openai:gpt-5.4"
    assert captured["title"] == "API auth design (compacted)"
    assert "How should we design OAuth?" in captured["data"].message


async def test_compact_thread_rejects_unified_project_chat() -> None:
    service = AgentService.__new__(AgentService)
    service._check_thread = AsyncMock()  # type: ignore[method-assign]
    start_run = AsyncMock()
    service.start_run = start_run  # type: ignore[method-assign]
    access = SimpleNamespace(
        project=SimpleNamespace(id=uuid.uuid4(), unified_conversation=True),
        member=SimpleNamespace(user_id=uuid.uuid4(), role=Role.OWNER),
    )
    with pytest.raises(Conflict, match="Compaction is disabled for Project Chat"):
        await service.compact_thread(access, uuid.uuid4(), ThreadCompactRequest())  # type: ignore[arg-type]
    start_run.assert_not_awaited()
