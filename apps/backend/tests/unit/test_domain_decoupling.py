from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import dotrix_backend.db.models  # noqa: F401
from dotrix_backend.api import wiring  # noqa: F401
from dotrix_backend.core import events, types
from dotrix_backend.modules.integrations.connectors import webhook
from dotrix_backend.modules.knowledge.search.service import KnowledgeIndex
from dotrix_backend.modules.planning.activity.schemas import ActivityKind
from dotrix_backend.modules.planning.activity.service import ActivityService
from dotrix_backend.modules.workspace.workspaces import models as ws_models


def test_shared_workspace_enums_keep_identity() -> None:
    assert ws_models.Role is types.Role
    assert ws_models.WorkspaceKind is types.WorkspaceKind


def test_wiring_registers_ci_and_agent_activity_hooks() -> None:
    assert events._ci_completed_handler is not None
    assert events._agent_activity_loader is not None


async def test_webhook_dispatches_check_suite_through_core_events(monkeypatch: pytest.MonkeyPatch) -> None:
    original = events._ci_completed_handler
    received: dict[str, object] = {}

    async def fake_handler(session, settings, payload):
        received["session"] = session
        received["settings"] = settings
        received["payload"] = payload
        return "triaged", [("triage_ci", {"coding_run_id": "123"})]

    monkeypatch.setattr(events, "_ci_completed_handler", fake_handler)
    session = AsyncMock()
    settings = SimpleNamespace(github_ci_monitor=True)
    payload = {"action": "completed"}

    summary, jobs = await webhook.handle(session, "check_suite", payload, settings=settings)

    assert original is not None
    assert summary == "triaged"
    assert jobs == [("triage_ci", {"coding_run_id": "123"})]
    assert received == {"session": session, "settings": settings, "payload": payload}


async def test_activity_feed_loads_agent_entries_via_core_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    project_id = uuid.uuid4()
    run_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    async def fake_loader(session, member, project_ids, *, before, limit):
        assert project_ids == [project_id]
        assert limit == 10
        return [
            {
                "kind": "run.started",
                "at": now,
                "project_id": project_id,
                "actor_user_id": user_id,
                "actor_agent": None,
                "body": "Review architecture",
                "run_id": run_id,
                "run_kind": "chat",
                "run_status": "completed",
            }
        ]

    monkeypatch.setattr(events, "_agent_activity_loader", fake_loader)

    session = AsyncMock()
    empty_exec = MagicMock()
    empty_exec.__iter__ = lambda self: iter([])
    session.execute = AsyncMock(return_value=empty_exec)

    member = SimpleNamespace(workspace_id=uuid.uuid4(), role=types.Role.OWNER)
    project = SimpleNamespace(id=project_id, key="APP", name="App")

    items = await ActivityService(session)._feed(member, [project], before=None, limit=10, agents=False)

    assert len(items) == 1
    assert items[0].kind is ActivityKind.RUN_STARTED
    assert items[0].run_id == run_id
    assert items[0].project_key == "APP"


def test_knowledge_index_issue_text_accepts_str_or_enum_values() -> None:
    class FakeEnum:
        def __init__(self, value: str) -> None:
            self.value = value

    enum_issue = SimpleNamespace(
        type=FakeEnum("sub_task"),
        status=FakeEnum("in_progress"),
        priority=FakeEnum("high"),
        labels=["backend"],
        description="Fix wiring.",
    )
    str_issue = SimpleNamespace(
        type="sub_task",
        status="in_progress",
        priority="high",
        labels=["backend"],
        description="Fix wiring.",
    )

    expected = KnowledgeIndex._issue_text(enum_issue, ["Looks good"])
    assert KnowledgeIndex._issue_text(str_issue, ["Looks good"]) == expected
    assert expected.startswith("Sub task, in progress, high priority\nLabels: backend")
