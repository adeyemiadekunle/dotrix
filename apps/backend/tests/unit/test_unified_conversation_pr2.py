from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import dotrix_backend.db.models  # noqa: F401
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.models import (
    CodingAgent,
    CodingLocation,
    CodingOrigin,
    CodingRunStatus,
)
from dotrix_backend.modules.execution.coding.planning import escalation_for
from dotrix_backend.modules.execution.coding.service import CodingService
from dotrix_backend.modules.intelligence.agents.delegation import DelegationService
from dotrix_backend.modules.intelligence.agents.fx_tools import _MODE_TOOLS
from dotrix_backend.modules.intelligence.agents.models import RunStatus, WorkMode
from dotrix_backend.modules.intelligence.agents.spawn import (
    SpawnCoding,
    SpawnContextRef,
    spawn_coding,
)
from dotrix_backend.modules.intelligence.agents.work_modes import ModeContext, lead_tools
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode
from dotrix_backend.modules.workspace.workspaces.models import Role


def _settings() -> Settings:
    return Settings(
        database_url="postgresql+asyncpg://localhost/unused",
        jwt_secret="test-only-jwt-secret-not-used-anywhere-else",  # type: ignore[arg-type]
        log_json=False,
    )


def _session_factory(session: AsyncMock):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


def _make_ctx(
    session: AsyncMock,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    thread_id: uuid.UUID,
    run_id: uuid.UUID,
    user_id: uuid.UUID,
    approval: ApprovalMode | None = ApprovalMode.MANUAL,
    jobs: object | None = object(),
) -> ModeContext:
    return ModeContext(
        session_factory=_session_factory(session),
        settings=_settings(),
        workspace_id=workspace_id,
        project_id=project_id,
        thread_id=thread_id,
        run_id=run_id,
        instructed_by_id=user_id,
        approval=approval,
        jobs=jobs,
        lease_token=3,
    )


def test_build_mode_and_fx_tools_expose_spawn_coding() -> None:
    session = AsyncMock()
    ctx = _make_ctx(
        session,
        workspace_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        thread_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )
    names = {tool.name for tool in lead_tools(WorkMode.BUILD, ctx)}
    assert {"start_coding", "spawn_coding"} <= names
    assert "spawn_coding" in _MODE_TOOLS
    assert lead_tools(WorkMode.PLAN, ctx)[0].name == "save_plan"


def test_escalation_for_covers_typed_blockers() -> None:
    assert escalation_for(SimpleNamespace(status=CodingRunStatus.AWAITING_APPROVAL, ci_state=None, summary=None, work_mode="build")) == "approval.required"
    assert escalation_for(SimpleNamespace(status=CodingRunStatus.CHANGES_READY, ci_state=None, summary=None, work_mode="build")) == "ready_for_review"
    assert escalation_for(SimpleNamespace(status=CodingRunStatus.RECOVERY_REQUIRED, ci_state=None, summary=None, work_mode="build")) == "recovery_required"
    assert escalation_for(SimpleNamespace(status=CodingRunStatus.FAILED, ci_state=None, summary=None, work_mode="build")) == "check.failed"
    assert escalation_for(SimpleNamespace(status=CodingRunStatus.PR_OPENED, ci_state="failed", summary=None, work_mode="build")) == "check.failed"
    assert (
        escalation_for(
            SimpleNamespace(
                status=CodingRunStatus.NO_CHANGES,
                ci_state=None,
                summary="```questions\n- Which endpoint version should we target?\n```",
                work_mode="build",
            )
        )
        == "question.asked"
    )
    assert escalation_for(SimpleNamespace(status=CodingRunStatus.PR_OPENED, ci_state="passed", summary="Done.", work_mode="build")) is None


@pytest.mark.parametrize(
    ("parent_run_id", "source"),
    [
        (uuid.uuid4(), "user"),
        (None, "specialist"),
        (None, "coding_outcome"),
    ],
)
async def test_spawn_coding_blocks_child_to_child_spawning(parent_run_id: uuid.UUID | None, source: str) -> None:
    ws_id, proj_id, thread_id, run_id, user_id = (uuid.uuid4() for _ in range(5))
    session = AsyncMock()
    session.scalar = AsyncMock(
        return_value=SimpleNamespace(
            id=run_id,
            parent_run_id=parent_run_id,
            source=source,
            work_mode=WorkMode.BUILD,
            requested_by_id=user_id,
            selected_plan_id=None,
            coding_location=None,
            status=RunStatus.RUNNING,
            lease_token=3,
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )
    )
    res = await spawn_coding(
        _make_ctx(session, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, run_id=run_id, user_id=user_id),
        SpawnCoding(objective="Fix flaky checkout test"),
        call_id="call-1",
    )
    assert "child runs cannot spawn" in res["error"]


async def test_spawn_coding_deduplicates_idempotent_calls() -> None:
    ws_id, proj_id, thread_id, run_id, user_id = (uuid.uuid4() for _ in range(5))
    existing = SimpleNamespace(
        id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        issue_key="",
        location=CodingLocation.CLOUD,
        status=CodingRunStatus.AWAITING_APPROVAL,
        ci_state=None,
        summary=None,
        work_mode="build",
    )
    session = AsyncMock()
    session.scalar = AsyncMock(
        side_effect=[
            SimpleNamespace(
                id=run_id,
                parent_run_id=None,
                source="user",
                work_mode=WorkMode.BUILD,
                requested_by_id=user_id,
                selected_plan_id=None,
                coding_location=None,
                status=RunStatus.RUNNING,
                lease_token=3,
                lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
            ),
            existing,
        ]
    )

    from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
    from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

    mp = pytest.MonkeyPatch()
    mp.setattr(ProjectRepository, "get", AsyncMock(return_value=SimpleNamespace(id=proj_id, workspace_id=ws_id)))
    mp.setattr(ProjectRepository, "can_see", AsyncMock(return_value=True))
    mp.setattr(MembershipRepository, "get", AsyncMock(return_value=SimpleNamespace(user_id=user_id, workspace_id=ws_id, role=Role.OWNER)))
    try:
        res = await spawn_coding(
            _make_ctx(session, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, run_id=run_id, user_id=user_id),
            SpawnCoding(objective="Fix flaky checkout test", idempotency_key="retry-1"),
        )
    finally:
        mp.undo()

    assert res["deduplicated"] is True
    assert res["coding_run_id"] == str(existing.id)
    assert res["escalation"] == "approval.required"


async def test_spawn_coding_validates_context_refs_and_rejects_traversal(monkeypatch: pytest.MonkeyPatch) -> None:
    from dotrix_backend.modules.knowledge.repository import KnowledgeRepository
    from dotrix_backend.modules.planning.issues.service import IssueService
    from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
    from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

    ws_id, proj_id, thread_id, run_id, user_id = (uuid.uuid4() for _ in range(5))
    session = AsyncMock()
    origin = SimpleNamespace(
        id=run_id,
        parent_run_id=None,
        source="user",
        work_mode=WorkMode.BUILD,
        requested_by_id=user_id,
        selected_plan_id=None,
        coding_location=None,
        status=RunStatus.RUNNING,
        lease_token=3,
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    monkeypatch.setattr(ProjectRepository, "get", AsyncMock(return_value=SimpleNamespace(id=proj_id, workspace_id=ws_id)))
    monkeypatch.setattr(ProjectRepository, "can_see", AsyncMock(return_value=True))
    monkeypatch.setattr(MembershipRepository, "get", AsyncMock(return_value=SimpleNamespace(user_id=user_id, workspace_id=ws_id, role=Role.OWNER)))

    session.scalar = AsyncMock(side_effect=[origin, None])
    bad = await spawn_coding(
        _make_ctx(session, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, run_id=run_id, user_id=user_id),
        SpawnCoding(objective="Check traversal", context_refs=[SpawnContextRef(kind="document", ref="../../etc/passwd")]),
    )
    assert "Invalid document reference" in bad["error"]

    plan_id = uuid.uuid4()
    origin.selected_plan_id = plan_id
    captured: dict[str, object] = {}

    async def fake_start_standalone(_self, _access, data, **kwargs):
        captured["data"] = data
        captured["kwargs"] = kwargs
        run_id_out = uuid.uuid4()
        return SimpleNamespace(
            id=run_id_out,
            session_id=run_id_out,
            issue_key="",
            status=CodingRunStatus.AWAITING_APPROVAL,
            escalation="approval.required",
        )

    monkeypatch.setattr(IssueService, "get", AsyncMock(return_value=SimpleNamespace(key="DOT-9", title="Flaky test", description="Timeout in CI")))
    monkeypatch.setattr(KnowledgeRepository, "get_file", AsyncMock(return_value=SimpleNamespace(deleted=False, version=3, content="Run pytest -q")))
    monkeypatch.setattr(CodingService, "local_availability", AsyncMock(return_value=(None, "No runner")))
    monkeypatch.setattr(CodingService, "start_standalone", fake_start_standalone)
    session.scalar = AsyncMock(side_effect=[origin, None])
    session.add = lambda *_args, **_kwargs: None
    session.commit = AsyncMock()

    ok = await spawn_coding(
        _make_ctx(
            session,
            workspace_id=ws_id,
            project_id=proj_id,
            thread_id=thread_id,
            run_id=run_id,
            user_id=user_id,
            approval=ApprovalMode.ACCEPT_EDITS,
        ),
        SpawnCoding(
            objective="Fix checkout timeout cleanly",
            context_refs=[
                SpawnContextRef(kind="issue", ref="dot-9"),
                SpawnContextRef(kind="document", ref="/dotrix/testing.md"),
            ],
        ),
        call_id="call-abc",
    )

    assert ok["deduplicated"] is False
    assert ok["awaiting_approval"] is True
    assert captured["data"].approval_mode == ApprovalMode.MANUAL
    assert captured["data"].thread_id == thread_id
    assert captured["kwargs"]["origin_run_id"] == run_id
    assert captured["kwargs"]["plan_id"] == plan_id
    assert captured["kwargs"]["idempotency_key"] == f"spawn:{run_id}:call-abc"
    assert len(captured["kwargs"]["spawn_context_refs"]) == 2
    assert "DOT-9: Flaky test" in captured["data"].note
    assert "Run pytest -q" in captured["data"].note


def test_coding_service_read_hides_origin_run_id_from_other_members() -> None:
    session = AsyncMock()
    service = CodingService(session, _settings(), jobs=None)
    ws_id, proj_id, owner_id, other_id, origin_run_id = (uuid.uuid4() for _ in range(5))
    run_id = uuid.uuid4()
    now = datetime.now(UTC)
    run = SimpleNamespace(
        id=run_id,
        session_id=run_id,
        workspace_id=ws_id,
        project_id=proj_id,
        issue_key="DOT-1",
        agent=CodingAgent.CODEX,
        model="openai:gpt-5.4",
        effort=None,
        turn=1,
        origin=CodingOrigin.START,
        pr_state=None,
        status=CodingRunStatus.AWAITING_APPROVAL,
        brief="Brief",
        note="Fix",
        draft_workspace=False,
        repo_full_name="acme/repo",
        base_branch="main",
        base_sha=None,
        branch=None,
        commit_sha=None,
        pr_number=None,
        pr_url=None,
        files_changed=[],
        screenshots=[],
        events=[],
        event_count=0,
        summary=None,
        error=None,
        input_tokens=0,
        output_tokens=0,
        cost_usd=None,
        requested_by_id=owner_id,
        decided_by_id=None,
        decision_reason=None,
        review_run_id=None,
        review_thread_id=None,
        review_posted_url=None,
        ci_state=None,
        ci_review_run_id=None,
        ci_review_posted_url=None,
        created_at=now,
        decided_at=None,
        started_at=None,
        finished_at=None,
        accepted_by_id=None,
        accepted_at=None,
        revert_of=None,
        location=CodingLocation.CLOUD,
        runner_name=None,
        runner_id=None,
        worktree=None,
        work_mode="build",
        plan_result=None,
        skill_snapshot=None,
        environment_image_id=None,
        task_records={},
        thread_id=uuid.uuid4(),
        plan_id=None,
        approval_mode="manual",
        origin_run_id=origin_run_id,
        spawn_context_refs=[{"kind": "document", "ref": "/dotrix/spec.md"}],
    )
    project = SimpleNamespace(id=proj_id, workspace_id=ws_id)
    owner_access = SimpleNamespace(project=project, member=SimpleNamespace(user_id=owner_id, workspace_id=ws_id, role=Role.OWNER))
    other_access = SimpleNamespace(project=project, member=SimpleNamespace(user_id=other_id, workspace_id=ws_id, role=Role.ADMIN))

    owner_read = service._read(run, owner_access)  # type: ignore[arg-type]
    other_read = service._read(run, other_access)  # type: ignore[arg-type]

    assert owner_read.origin_run_id == origin_run_id
    assert owner_read.escalation == "approval.required"
    assert other_read.origin_run_id is None


async def test_delegation_cancel_stops_spawned_coding_runs_and_discards_dispatches() -> None:
    ws_id, proj_id, parent_id, coding_id = (uuid.uuid4() for _ in range(4))
    parent = SimpleNamespace(
        id=parent_id,
        workspace_id=ws_id,
        project_id=proj_id,
        status=RunStatus.WAITING_CHILDREN,
        specialist_session_id=None,
        lease_token=1,
        lease_expires_at=None,
        error=None,
        finished_at=None,
        updated_at=None,
    )
    coding = SimpleNamespace(
        id=coding_id,
        session_id=coding_id,
        project_id=proj_id,
        issue_key="",
        requested_by_id=uuid.uuid4(),
        status=CodingRunStatus.QUEUED,
        stop_requested=False,
        error=None,
        finished_at=None,
    )
    dispatch = SimpleNamespace(id=uuid.uuid4(), coding_run_id=coding_id, discarded_at=None, last_error=None)

    session = AsyncMock()
    session.scalars = AsyncMock(side_effect=[[parent], [], [coding], [dispatch]])
    session.add = lambda *_args, **_kwargs: None
    session.commit = AsyncMock()

    runner = SimpleNamespace(session_factory=_session_factory(session), stop=AsyncMock())
    await DelegationService(runner).cancel(ws_id, parent_id, "Stopped by user")

    assert coding.stop_requested is True
    assert coding.status is CodingRunStatus.STOPPED
    assert coding.error == "Stopped by user"
    assert dispatch.discarded_at is not None
    assert dispatch.last_error == "cancelled_by_parent"


@pytest.mark.parametrize(
    ("issue_id", "active_session", "expect_closed", "expect_issue_event"),
    [
        (uuid.uuid4(), False, True, True),
        (None, False, True, False),
        (uuid.uuid4(), True, False, True),
    ],
)
async def test_pull_request_webhook_closes_idle_sessions_and_handles_standalone(
    issue_id: uuid.UUID | None,
    active_session: bool,
    expect_closed: bool,
    expect_issue_event: bool,
) -> None:
    from dotrix_backend.modules.integrations.connectors.webhook import _pull_request

    ws_id, session_id = uuid.uuid4(), uuid.uuid4()
    row = SimpleNamespace(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        issue_id=issue_id,
        session_id=session_id,
        turn=1,
        agent=CodingAgent.CODEX,
    )

    class _RunRows:
        def all(self):
            return [row]

    executed: list[object] = []

    async def fake_execute(stmt):
        executed.append(stmt)
        return _RunRows() if len(executed) == 1 else SimpleNamespace()

    session = AsyncMock()
    session.execute = fake_execute
    session.scalars = AsyncMock(return_value=[session_id] if active_session else [])
    session.commit = AsyncMock()

    payload = {
        "action": "closed",
        "pull_request": {"number": 19, "merged": True},
        "repository": {"id": 12345},
    }
    res = await _pull_request(session, payload)

    assert res == "pull_request closed: 1 coding runs"
    sql = [str(s) for s in executed]
    update_sql = [q for q in sql if "UPDATE coding_sessions" in q]
    assert bool(update_sql) is expect_closed
    if expect_closed:
        assert "sandbox_handle" in update_sql[0]
        assert "closed_at" not in update_sql[0]
    assert any("INSERT INTO issue_events" in q for q in sql) is expect_issue_event


async def test_spawn_coding_bounds_note_under_5000_chars_with_many_large_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    from dotrix_backend.modules.knowledge.repository import KnowledgeRepository
    from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
    from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

    ws_id, proj_id, thread_id, run_id, user_id = (uuid.uuid4() for _ in range(5))
    session = AsyncMock()
    origin = SimpleNamespace(
        id=run_id,
        parent_run_id=None,
        source="user",
        work_mode=WorkMode.BUILD,
        requested_by_id=user_id,
        selected_plan_id=None,
        coding_location=None,
        status=RunStatus.RUNNING,
        lease_token=3,
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    session.scalar = AsyncMock(side_effect=[origin, None])
    session.add = lambda *_args, **_kwargs: None
    session.commit = AsyncMock()

    monkeypatch.setattr(ProjectRepository, "get", AsyncMock(return_value=SimpleNamespace(id=proj_id, workspace_id=ws_id)))
    monkeypatch.setattr(ProjectRepository, "can_see", AsyncMock(return_value=True))
    monkeypatch.setattr(MembershipRepository, "get", AsyncMock(return_value=SimpleNamespace(user_id=user_id, workspace_id=ws_id, role=Role.OWNER)))
    monkeypatch.setattr(
        KnowledgeRepository,
        "get_file",
        AsyncMock(return_value=SimpleNamespace(deleted=False, version=1, content=("<script>&\"" * 500))),
    )

    captured: dict[str, object] = {}

    async def fake_start_standalone(_self, _access, data, **_kwargs):
        captured["note"] = data.note
        return SimpleNamespace(
            id=uuid.uuid4(),
            session_id=uuid.uuid4(),
            issue_key="",
            status=CodingRunStatus.AWAITING_APPROVAL,
            escalation="approval.required",
        )

    monkeypatch.setattr(CodingService, "local_availability", AsyncMock(return_value=(None, "No runner")))
    monkeypatch.setattr(CodingService, "start_standalone", fake_start_standalone)

    res = await spawn_coding(
        _make_ctx(session, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, run_id=run_id, user_id=user_id),
        SpawnCoding(
            objective="X" * 1800,
            context_refs=[
                SpawnContextRef(kind="document", ref="/dotrix/doc1.md"),
                SpawnContextRef(kind="document", ref="/dotrix/doc2.md"),
                SpawnContextRef(kind="document", ref="/dotrix/doc3.md"),
                SpawnContextRef(kind="document", ref="/dotrix/doc4.md"),
            ],
        ),
        call_id="call-big",
    )

    assert res["deduplicated"] is False
    assert isinstance(captured["note"], str)
    assert len(captured["note"]) <= 5000


@pytest.mark.parametrize("bad_branch", ["feature/foo..bar", "refs/heads/main.lock", "-leading-dash", "main."])
def test_spawn_coding_rejects_invalid_branch_at_tool_boundary(bad_branch: str) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="Use a valid Git branch name|String should match pattern"):
        SpawnCoding(objective="Fix checkout test", base_branch=bad_branch)


@pytest.mark.parametrize("lease_state", ["cancelled", "expired", "superseded"])
async def test_inactive_nova_handoff_does_not_admit_a_child(monkeypatch: pytest.MonkeyPatch, lease_state: str) -> None:
    from dotrix_backend.modules.workspace.projects.repository import ProjectRepository

    ws_id, proj_id, thread_id, run_id, user_id = (uuid.uuid4() for _ in range(5))
    origin = SimpleNamespace(
        id=run_id, source="user", parent_run_id=None, work_mode=WorkMode.BUILD, requested_by_id=user_id,
        status=RunStatus.CANCELLED if lease_state == "cancelled" else RunStatus.RUNNING,
        lease_token=4 if lease_state == "superseded" else 3,
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=-1 if lease_state == "expired" else 1),
    )
    session = AsyncMock()
    session.scalar.return_value = origin
    monkeypatch.setattr(ProjectRepository, "get", AsyncMock(return_value=SimpleNamespace(id=proj_id)))
    start = AsyncMock()
    monkeypatch.setattr(CodingService, "start_standalone", start)
    result = await spawn_coding(
        _make_ctx(session, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, run_id=run_id, user_id=user_id),
        SpawnCoding(objective="Add a project README"),
    )
    assert result == {"error": "The Nova turn no longer owns this coding handoff"}
    start.assert_not_awaited()
    assert "FOR UPDATE" in str(session.scalar.await_args.args[0])


@pytest.mark.parametrize(("runner_ready", "requested", "expected_location", "expected_approval"), [
    (True, None, CodingLocation.LOCAL, ApprovalMode.AUTO),
    (False, None, CodingLocation.CLOUD, ApprovalMode.MANUAL),
    (False, CodingLocation.LOCAL, CodingLocation.LOCAL, ApprovalMode.AUTO),
    (True, CodingLocation.CLOUD, CodingLocation.CLOUD, ApprovalMode.MANUAL),
])
async def test_auto_handoff_never_starts_cloud_without_approval(
    runner_ready, requested, expected_location, expected_approval
) -> None:
    from dotrix_backend.modules.intelligence.agents.work_modes import (
        handoff_approval,
        handoff_location,
    )

    ws_id, proj_id, thread_id, run_id, user_id = (uuid.uuid4() for _ in range(5))
    service = SimpleNamespace(local_availability=AsyncMock(return_value=(
        object() if runner_ready else None, None if runner_ready else "No local runner",
    )))
    access = SimpleNamespace(project=object(), member=SimpleNamespace(user_id=user_id))
    ctx = _make_ctx(AsyncMock(), workspace_id=ws_id, project_id=proj_id,
                    thread_id=thread_id, run_id=run_id, user_id=user_id, approval=ApprovalMode.AUTO)
    location = await handoff_location(service, access, requested)
    assert location is expected_location
    assert handoff_approval(ctx, location) is expected_approval
    if requested is not None:
        service.local_availability.assert_not_awaited()
