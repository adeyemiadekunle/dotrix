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
    origin_run_id = uuid.uuid4()

    session.scalar = AsyncMock(return_value=origin_run_id)
    assert await service._verify_thread_access(access, thread_id) == origin_run_id

    session.scalar = AsyncMock(return_value=None)
    with pytest.raises(NotFound):
        await service._verify_thread_access(access, thread_id)


async def test_thread_linked_coding_runs_bind_origin_run_id(monkeypatch: pytest.MonkeyPatch) -> None:
    from dotrix_backend.modules.workspace.projects.service import ProjectRepository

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
    origin_run_id = uuid.uuid4()

    created_runs: list[SimpleNamespace] = []

    async def fake_create(*_args, **_kwargs):
        run = SimpleNamespace(id=uuid.uuid4(), thread_id=None, plan_id=None, origin_run_id=None, work_mode=None)
        created_runs.append(run)
        return run

    monkeypatch.setattr(service, "_verify_thread_access", AsyncMock(return_value=origin_run_id))
    monkeypatch.setattr(service, "_codable", AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4())))
    monkeypatch.setattr(service, "_starting_workspace", AsyncMock(return_value=("a" * 40, False)))
    monkeypatch.setattr(service, "_require_location", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "_create", fake_create)
    monkeypatch.setattr(service, "_ask_helper", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_attach_plan", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "_settle", AsyncMock(side_effect=lambda _access, run: run))
    monkeypatch.setattr(ProjectRepository, "get", AsyncMock(return_value=project))

    session.scalar = AsyncMock(side_effect=[None, None])

    await service.start(access, "UNI-1", CodingRunCreate(thread_id=thread_id, note="Fix test"))
    await service.start_standalone(access, StandaloneCodingCreate(thread_id=thread_id, note="Fix standalone"))

    assert len(created_runs) == 2
    for run in created_runs:
        assert run.thread_id == thread_id
        assert run.origin_run_id == origin_run_id


async def test_workspace_threads_accepts_project_id_filter() -> None:
    from dotrix_backend.modules.intelligence.agents.service import AgentService
    from dotrix_backend.modules.workspace.workspaces.models import Role

    statements: list[object] = []

    class FakeResult:
        def all(self):
            return []

    async def fake_execute(stmt):
        statements.append(stmt)
        return FakeResult()

    session = AsyncMock()
    session.execute = fake_execute
    service = AgentService(session, runner=SimpleNamespace())  # type: ignore[arg-type]
    ws_id, pid = uuid.uuid4(), uuid.uuid4()
    member = SimpleNamespace(workspace_id=ws_id, user_id=uuid.uuid4(), role=Role.OWNER)

    rows = await service.workspace_threads(member, limit=50, project_id=pid)  # type: ignore[arg-type]

    assert rows == []
    assert len(statements) == 1
    assert "agent_runs.project_id" in str(statements[0])
