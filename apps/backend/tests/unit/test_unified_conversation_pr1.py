from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import dotrix_backend.db.models  # noqa: F401
from dotrix_backend.core.errors import NotFound
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.schemas import CodingRunCreate, StandaloneCodingCreate
from dotrix_backend.modules.execution.coding.service import CodingService
from dotrix_backend.modules.workspace.projects.schemas import ProjectRead, ProjectUpdate
from dotrix_backend.modules.workspace.projects.service import ProjectService


def test_project_schemas_expose_unified_conversation_flag() -> None:
    update = ProjectUpdate(unified_conversation=True)
    assert update.unified_conversation is True

    now = datetime.now(UTC)
    read = ProjectRead(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        key="UNI",
        name="Unified",
        description="",
        source="docs_only",
        repo_url=None,
        access="workspace",
        model="openai:gpt-5.4",
        automatic_model_routing=False,
        specialist_model=None,
        health=None,
        target_date=None,
        status="active",
        icon=None,
        color=None,
        knowledge_revision=0,
        created_at=now,
        updated_at=now,
    )
    assert read.unified_conversation is False


async def test_project_service_audits_unified_conversation_toggle(monkeypatch: pytest.MonkeyPatch) -> None:
    session = AsyncMock()
    service = ProjectService(session)
    recorded: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(
        service,
        "_audit",
        lambda actor, project, action, **details: recorded.append((action, details)),
    )
    now = datetime.now(UTC)
    project = SimpleNamespace(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        key="UNI",
        name="Unified",
        description="",
        source="docs_only",
        repo_url=None,
        access="workspace",
        model="openai:gpt-5.4",
        automatic_model_routing=False,
        specialist_model=None,
        unified_conversation=False,
        health=None,
        target_date=None,
        status="active",
        icon=None,
        color=None,
        archived_at=None,
        knowledge_revision=0,
        created_at=now,
        updated_at=now,
    )
    actor = SimpleNamespace(id=uuid.uuid4(), workspace_id=project.workspace_id, user_id=uuid.uuid4())

    updated = await service.update(project, ProjectUpdate(unified_conversation=True), actor)

    assert project.unified_conversation is True
    assert updated.unified_conversation is True
    assert ("project.unified_conversation_changed", {"from": False, "to": True}) in recorded


def test_coding_run_create_schemas_accept_thread_id() -> None:
    thread_id = uuid.uuid4()
    issue_req = CodingRunCreate(thread_id=thread_id, note="Fix test")
    standalone_req = StandaloneCodingCreate(thread_id=thread_id, note="Fix test")
    assert issue_req.thread_id == thread_id
    assert standalone_req.thread_id == thread_id


async def test_coding_service_verify_thread_access_enforces_ownership() -> None:
    session = AsyncMock()
    service = CodingService(
        session,
        Settings(
            database_url="postgresql+asyncpg://localhost/unused",
            jwt_secret="test-only-jwt-secret-not-used-anywhere-else",  # type: ignore[arg-type]
            log_json=False,
        ),
        jobs=None,
    )
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4())
    member = SimpleNamespace(user_id=uuid.uuid4(), workspace_id=project.workspace_id)
    access = SimpleNamespace(project=project, member=member)
    thread_id = uuid.uuid4()

    session.scalar = AsyncMock(return_value=uuid.uuid4())
    await service._verify_thread_access(access, thread_id)

    session.scalar = AsyncMock(return_value=None)
    with pytest.raises(NotFound):
        await service._verify_thread_access(access, thread_id)
