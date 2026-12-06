"""Slice 5 tests: admin legacy-drain inventory, personal retired-role preference lock, and automation cutover guard."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from dotrix_backend.core.errors import Conflict, Unprocessable
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.automation.automations.models import Automation
from dotrix_backend.modules.automation.automations.schemas import AutomationCreate, AutomationUpdate
from dotrix_backend.modules.automation.automations.service import AutomationService
from dotrix_backend.modules.intelligence.agent_definitions.router import (
    list_my_agent_preferences,
    remove_my_agent_preference,
    save_my_agent_preference,
)
from dotrix_backend.modules.intelligence.agent_definitions.schemas import AgentPreferenceSave
from dotrix_backend.modules.intelligence.agents.models import ChatRuntime
from dotrix_backend.modules.operations.admin.platform import PlatformObserve
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role
from dotrix_engine.contracts import PM_HANDLE


async def test_admin_legacy_drain_inventory_tracks_undrained_and_drained_states() -> None:
    class _Result:
        def __init__(self, *, rows: list[tuple] | None = None, val: int | None = None) -> None:
            self._rows = rows or []
            self._val = val

        def all(self) -> list[tuple]:
            return list(self._rows)

        def scalar(self) -> int | None:
            return self._val

    class _FakeSession:
        def __init__(
            self,
            *,
            drained: bool,
            active_non_chat: int | None = None,
            automation_rows: list[tuple[str | None, int]] | None = None,
        ) -> None:
            self.drained = drained
            self.active_non_chat = active_non_chat
            self.automation_rows = automation_rows

        async def execute(self, stmt: object) -> _Result:
            sql = str(stmt)
            if "GROUP BY agent_runs.chat_runtime" in sql:
                if "agent_runs.status IN" in sql:
                    return _Result(
                        rows=[(ChatRuntime.FX_ACP, 3)]
                        if self.drained
                        else [(ChatRuntime.FX_ACP, 2), (ChatRuntime.FX, 1)]
                    )
                return _Result(
                    rows=[(ChatRuntime.FX_ACP, 12)]
                    if self.drained
                    else [(ChatRuntime.FX_ACP, 7), (ChatRuntime.FX, 5), (ChatRuntime.DEEPAGENTS, 1)]
                )
            if "FROM agent_runs" in sql and "agent_runs.kind !=" in sql:
                if self.active_non_chat is not None:
                    return _Result(val=self.active_non_chat)
                return _Result(val=0 if self.drained else 1)
            if "FROM agent_runs" in sql and "parent_run_id IS NOT NULL" in sql:
                return _Result(val=0 if self.drained else 2)
            if "FROM acp_subagents" in sql:
                if "IN" in sql:
                    return _Result(val=2)
                return _Result(val=1)
            if "FROM automations" in sql:
                if self.automation_rows is not None:
                    return _Result(rows=self.automation_rows)
                return _Result(rows=[] if self.drained else [("research", 2), ("reviewer", 1), (None, 1)])
            if "FROM agent_definitions" in sql:
                return _Result(val=4)
            if "FROM agent_preferences" in sql:
                return _Result(val=6)
            raise AssertionError(f"Unexpected query: {sql}")

    settings = Settings(env="development", jwt_secret="x" * 32, one_agent_subagents_enabled=True, one_agent_max_subagents=5)

    inv_busy = await PlatformObserve(_FakeSession(drained=False), settings).legacy_drain(days=7)  # type: ignore[arg-type]
    assert inv_busy.one_agent_acp_enabled is True
    assert inv_busy.one_agent_subagents_enabled is True
    assert inv_busy.effective_one_agent_max_subagents == 5
    assert inv_busy.active_chat_runs_by_runtime == {"fx_acp": 2, "fx": 1, "deepagents": 0}
    assert inv_busy.recent_chat_runs_by_runtime == {"fx_acp": 7, "fx": 5, "deepagents": 1}
    assert inv_busy.active_legacy_non_chat_runs == 1
    assert inv_busy.active_specialist_runs == 2
    assert inv_busy.active_acp_subagents == 2
    assert inv_busy.queued_acp_subagents == 1
    assert inv_busy.active_automations_on_retired_roles == {"research": 2, "reviewer": 1}
    assert inv_busy.active_legacy_automations == 4
    assert inv_busy.custom_agent_definitions == 4
    assert inv_busy.retired_role_preferences == 6
    assert inv_busy.ready_to_retire_legacy_chat is False

    # Active legacy briefings alone block retirement readiness even when chat/specialist/automation counts are zero.
    inv_briefing = await PlatformObserve(
        _FakeSession(drained=True, active_non_chat=1, automation_rows=[]), settings
    ).legacy_drain(days=7)  # type: ignore[arg-type]
    assert inv_briefing.active_legacy_non_chat_runs == 1
    assert inv_briefing.ready_to_retire_legacy_chat is False

    # Enabled Auto (agent=None) automations also depend on embedded FX and block retirement readiness.
    inv_auto = await PlatformObserve(
        _FakeSession(drained=True, active_non_chat=0, automation_rows=[(None, 1)]), settings
    ).legacy_drain(days=7)  # type: ignore[arg-type]
    assert inv_auto.active_automations_on_retired_roles == {}
    assert inv_auto.active_legacy_automations == 1
    assert inv_auto.ready_to_retire_legacy_chat is False

    inv_ready = await PlatformObserve(_FakeSession(drained=True), settings).legacy_drain(days=7)  # type: ignore[arg-type]
    assert inv_ready.active_chat_runs_by_runtime == {"fx_acp": 3, "fx": 0, "deepagents": 0}
    assert inv_ready.active_legacy_non_chat_runs == 0
    assert inv_ready.active_specialist_runs == 0
    assert inv_ready.active_automations_on_retired_roles == {}
    assert inv_ready.active_legacy_automations == 0
    assert inv_ready.ready_to_retire_legacy_chat is True


async def test_my_agents_preferences_locked_for_retired_roles_and_unlocked_on_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    member = Membership(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        role=Role.MEMBER,
        created_at=now,
    )
    sess = AsyncMock()
    settings_on = Settings(env="development", jwt_secret="x" * 32)
    settings_off = Settings(env="development", jwt_secret="x" * 32, one_agent_acp=False)
    connected: set[str] = set()
    pref_payload = AgentPreferenceSave(instructions="Prefer bullet points", model=None)

    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agent_definitions.router.AgentPreferences.list",
        AsyncMock(return_value=[MagicMock()]),
    )
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agent_definitions.router.AgentPreferences.save",
        AsyncMock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agent_definitions.router.AgentPreferences.remove",
        AsyncMock(return_value=None),
    )

    assert len(await list_my_agent_preferences(member, sess)) == 1

    # Retired roles fail with 409 Conflict when one_agent_acp is active.
    for handle in ("research", "coding-agent", "reviewer"):
        with pytest.raises(Conflict, match="paused"):
            await save_my_agent_preference(handle, pref_payload, member, sess, settings_on, connected)
        with pytest.raises(Conflict, match="paused"):
            await remove_my_agent_preference(handle, member, sess, settings_on)

    # project-manager stays writable while retired roles are locked, and rollback unlocks retired roles.
    assert await save_my_agent_preference(PM_HANDLE, pref_payload, member, sess, settings_on, connected) is not None
    await remove_my_agent_preference(PM_HANDLE, member, sess, settings_on)
    assert await save_my_agent_preference("research", pref_payload, member, sess, settings_off, connected) is not None
    await remove_my_agent_preference("research", member, sess, settings_off)


async def test_automations_reject_new_retired_roles_while_keeping_existing_ones_operable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    user_id = uuid.uuid4()
    project = Project(
        id=proj_id,
        workspace_id=ws_id,
        key="AUT",
        name="Auto",
        description="",
        model="openai:gpt-5.5",
        unified_conversation=True,
        created_at=now,
        updated_at=now,
    )
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    access = ProjectAccess(project=project, member=member)

    existing_auto = Automation(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        project_id=proj_id,
        name="Legacy digest",
        agent="research",
        instructions="Summarize issues",
        events=[],
        schedule_hour=9,
        schedule_weekday=None,
        enabled=True,
        unattended=False,
        created_by_id=user_id,
        created_at=now,
        updated_at=now,
    )

    class _FakeSession:
        def add(self, obj: object) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            if getattr(obj, "created_at", None) is None and hasattr(obj, "created_at"):
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None and hasattr(obj, "updated_at"):
                obj.updated_at = now

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "FROM automations" in sql:
                return existing_auto
            return 0

        async def commit(self) -> None:
            return None

        async def refresh(self, _obj: object) -> None:
            return None

    settings_on = Settings(env="development", jwt_secret="x" * 32)
    settings_off = Settings(env="development", jwt_secret="x" * 32, one_agent_acp=False)
    runner_on = SimpleNamespace(settings=settings_on)
    runner_off = SimpleNamespace(settings=settings_off)

    monkeypatch.setattr(
        "dotrix_backend.modules.automation.automations.service.AgentDefinitionRepository.resolve",
        AsyncMock(return_value=[SimpleNamespace(spec=SimpleNamespace(handle="research")), SimpleNamespace(spec=SimpleNamespace(handle=PM_HANDLE))]),
    )
    monkeypatch.setattr("dotrix_backend.modules.automation.automations.service.AuditLog", lambda _s: SimpleNamespace(record=lambda **_kw: None))

    svc_on = AutomationService(_FakeSession(), runner_on)  # type: ignore[arg-type]

    # Creating a new automation on a retired role refuses cleanly; Auto succeeds.
    with pytest.raises(Unprocessable, match="Retired specialist roles"):
        await svc_on.create(
            access,
            AutomationCreate(name="Bad", agent="research", instructions="Look up news", schedule_hour=10),
        )
    created_auto = await svc_on.create(
        access,
        AutomationCreate(name="Good", agent="auto", instructions="Check board", schedule_hour=10),
    )
    assert created_auto.agent == "auto"

    # Existing retired-role automation remains editable in place (instructions, enable/disable) and migratable to auto.
    updated_keep = await svc_on.update(access, existing_auto.id, AutomationUpdate(instructions="Updated instructions", enabled=False))
    assert updated_keep.agent == "research"
    assert updated_keep.enabled is False

    # Switching another automation onto a retired role refuses, while migrating back to auto works.
    existing_auto.agent = None
    with pytest.raises(Unprocessable, match="Retired specialist roles"):
        await svc_on.update(access, existing_auto.id, AutomationUpdate(agent="research"))
    migrated = await svc_on.update(access, existing_auto.id, AutomationUpdate(agent="auto"))
    assert migrated.agent == "auto"

    # Rollback unlocks creating retired-role automations again.
    svc_off = AutomationService(_FakeSession(), runner_off)  # type: ignore[arg-type]
    rb_auto = await svc_off.create(
        access,
        AutomationCreate(name="Legacy ok", agent="research", instructions="Research", schedule_hour=10),
    )
    assert rb_auto.agent == "research"
