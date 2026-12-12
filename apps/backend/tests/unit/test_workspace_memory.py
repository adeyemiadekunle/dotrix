"""Unit tests for workspace memory context injection across runtimes and work modes."""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dotrix_backend.modules.intelligence.agents.context import _memory_sections
from dotrix_backend.modules.intelligence.agents.models import ChatRuntime, RunKind, WorkMode
from dotrix_backend.modules.knowledge.repo_knowledge.package_managers import RepoMemoryFact


async def test_memory_sections_respect_runtime_work_mode_and_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    session = AsyncMock()
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4())
    user_id = uuid.uuid4()
    note_fn = AsyncMock(return_value="Prefer concise answers.")
    fact = RepoMemoryFact(package_manager="pnpm", lockfiles=["pnpm-lock.yaml"], commit_sha="a" * 40)
    fact_fn = AsyncMock(return_value=fact)

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.context.ProjectMemory.note", note_fn)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.context.repository_fact", fact_fn)

    # Non-interactive / delegated / briefing / automation / coding_outcome runs receive neither notes nor repo hints.
    for blocked in (
        SimpleNamespace(
            kind=RunKind.BRIEFING, source="user", parent_run_id=None, automation_id=None, mode=None,
            requested_by_id=user_id, work_mode=WorkMode.DISCUSS, chat_runtime=ChatRuntime.FX_ACP,
        ),
        SimpleNamespace(
            kind=RunKind.CHAT, source="coding_outcome", parent_run_id=None, automation_id=None, mode=None,
            requested_by_id=user_id, work_mode=WorkMode.BUILD, chat_runtime=ChatRuntime.FX_ACP,
        ),
        SimpleNamespace(
            kind=RunKind.CHAT, source="user", parent_run_id=uuid.uuid4(), automation_id=None, mode=None,
            requested_by_id=user_id, work_mode=WorkMode.BUILD, chat_runtime=ChatRuntime.FX,
        ),
        SimpleNamespace(
            kind=RunKind.CHAT, source="user", parent_run_id=None, automation_id=uuid.uuid4(), mode=None,
            requested_by_id=user_id, work_mode=WorkMode.DISCUSS, chat_runtime=ChatRuntime.FX,
        ),
    ):
        assert await _memory_sections(session, project, blocked) == []

    # Legacy embedded FX in Discuss mode gets the private note, without repo evidence.
    legacy_discuss = SimpleNamespace(
        kind=RunKind.CHAT, source="user", parent_run_id=None, automation_id=None, mode=None,
        requested_by_id=user_id, work_mode=WorkMode.DISCUSS, chat_runtime=ChatRuntime.FX,
    )
    sections_legacy_discuss = await _memory_sections(session, project, legacy_discuss)
    assert len(sections_legacy_discuss) == 1
    assert "Prefer concise answers." in sections_legacy_discuss[0]

    # Legacy embedded FX in Build mode gets both note and repo evidence.
    legacy_build = SimpleNamespace(
        kind=RunKind.CHAT, source="user", parent_run_id=None, automation_id=None, mode=None,
        requested_by_id=user_id, work_mode=WorkMode.BUILD, chat_runtime=ChatRuntime.FX,
    )
    sections_legacy_build = await _memory_sections(session, project, legacy_build)
    assert len(sections_legacy_build) == 2
    assert "Prefer concise answers." in sections_legacy_build[0]
    assert "pnpm-lock.yaml" in sections_legacy_build[1]

    # Unified one-agent fx acp receives repo evidence even on default Discuss turns.
    acp_discuss = SimpleNamespace(
        kind=RunKind.CHAT, source="user", parent_run_id=None, automation_id=None, mode=None,
        requested_by_id=user_id, work_mode=WorkMode.DISCUSS, chat_runtime=ChatRuntime.FX_ACP,
    )
    sections_acp = await _memory_sections(session, project, acp_discuss)
    assert len(sections_acp) == 2
    assert "Prefer concise answers." in sections_acp[0]
    assert "pnpm-lock.yaml" in sections_acp[1]
