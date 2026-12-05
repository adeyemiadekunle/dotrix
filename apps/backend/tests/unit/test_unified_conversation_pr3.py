from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import dotrix_backend.db.models  # noqa: F401
from dotrix_backend.core.errors import NotFound
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.models import (
    CodingAgent,
    CodingLocation,
    CodingOrigin,
    CodingRun,
    CodingRunStatus,
    PrState,
)
from dotrix_backend.modules.execution.coding.service import CodingService
from dotrix_backend.modules.execution.coordinator import RunCoordinator, route_for_run
from dotrix_backend.modules.execution.lifecycle import (
    agent_escalation,
    agent_state,
    coding_state,
    map_agent_stream_event,
    map_coding_event,
    summarize_agent_run,
    summarize_coding_run,
)
from dotrix_backend.modules.execution.models import RunDispatch
from dotrix_backend.modules.execution.service import accept_operation
from dotrix_backend.modules.intelligence.agents.models import AgentRun, RunKind, RunStatus, WorkMode
from dotrix_backend.modules.intelligence.agents.router import list_thread_runs
from dotrix_backend.modules.workspace.workspaces.models import Role
from dotrix_backend.worker import dispatch_runs, reconcile_coding_runs


def _now() -> datetime:
    return datetime.now(UTC)


def _agent_run(
    *,
    workspace_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    thread_id: uuid.UUID | None = None,
    parent_run_id: uuid.UUID | None = None,
    requested_by_id: uuid.UUID | None = None,
    agent: str | None = None,
    status: RunStatus = RunStatus.QUEUED,
    error_kind: str | None = None,
    created_at: datetime | None = None,
) -> AgentRun:
    ts = created_at or _now()
    return AgentRun(
        id=uuid.uuid4(),
        workspace_id=workspace_id or uuid.uuid4(),
        project_id=project_id or uuid.uuid4(),
        thread_id=thread_id or uuid.uuid4(),
        parent_run_id=parent_run_id,
        kind=RunKind.CHAT,
        status=status,
        dispatch_generation=1,
        lease_token=1,
        message="Check status",
        agent=agent,
        work_mode=WorkMode.BUILD,
        approval_mode="manual",
        requested_by_id=requested_by_id or uuid.uuid4(),
        error_kind=error_kind,
        created_at=ts,
        updated_at=ts,
    )


def _coding_run(
    *,
    workspace_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    thread_id: uuid.UUID | None = None,
    origin_run_id: uuid.UUID | None = None,
    requested_by_id: uuid.UUID | None = None,
    location: CodingLocation = CodingLocation.CLOUD,
    agent: CodingAgent = CodingAgent.CLAUDE_CODE,
    status: CodingRunStatus = CodingRunStatus.QUEUED,
    created_at: datetime | None = None,
) -> CodingRun:
    ts = created_at or _now()
    run_id = uuid.uuid4()
    return CodingRun(
        id=run_id,
        session_id=run_id,
        workspace_id=workspace_id or uuid.uuid4(),
        project_id=project_id or uuid.uuid4(),
        issue_key="UNI-42",
        task_title="Fix flaky checkout test",
        thread_id=thread_id,
        origin_run_id=origin_run_id,
        origin=CodingOrigin.START,
        agent=agent,
        status=status,
        approval_mode="manual",
        dispatch_generation=1,
        lease_token=1,
        brief="Fix checkout",
        repo_full_name="acme/app",
        base_branch="main",
        location=location,
        work_mode="build",
        requested_by_id=requested_by_id or uuid.uuid4(),
        files_changed=[{"path": "src/checkout.ts", "added": 4, "removed": 1}],
        screenshots=[],
        events=[],
        created_at=ts,
    )


def test_route_for_run_keeps_conversation_sandbox_free_and_routes_coding() -> None:
    agent_route = route_for_run(_agent_run())
    assert agent_route.executor_kind == "conversation"
    assert agent_route.dispatch_kind == "agent"
    assert agent_route.requires_sandbox is False

    cloud_route = route_for_run(_coding_run(location=CodingLocation.CLOUD))
    assert cloud_route.executor_kind == "coding"
    assert cloud_route.dispatch_kind == "coding"
    assert cloud_route.requires_sandbox is True

    local_route = route_for_run(_coding_run(location=CodingLocation.LOCAL))
    assert local_route.executor_kind == "coding"
    assert local_route.dispatch_kind == "coding"
    assert local_route.requires_sandbox is False


def test_prepare_dispatch_sets_single_execution_owner_and_accept_fences_mismatch() -> None:
    session = MagicMock()
    session.add = MagicMock()

    agent_run = _agent_run()
    agent_run.dispatch_generation = 0
    agent_dispatch = RunCoordinator.prepare_dispatch(session, agent_run, {"kind": "start"}, queue_name="q:default")
    assert isinstance(agent_dispatch, RunDispatch)
    assert agent_dispatch.agent_run_id == agent_run.id
    assert agent_dispatch.coding_run_id is None
    assert agent_run.dispatch_generation == 1

    coding_run = _coding_run()
    coding_run.dispatch_generation = 0
    coding_dispatch = RunCoordinator.prepare_dispatch(session, coding_run, {}, queue_name="q:default")
    assert coding_dispatch.coding_run_id == coding_run.id
    assert coding_dispatch.agent_run_id is None
    assert coding_run.dispatch_generation == 1


async def test_accept_operation_rejects_cross_executor_kind() -> None:
    session = AsyncMock()
    coding_run = _coding_run()
    mismatched_op = SimpleNamespace(
        id=uuid.uuid4(),
        workspace_id=coding_run.workspace_id,
        run_id=coding_run.id,
        generation=coding_run.dispatch_generation,
        kind="agent",
        payload={},
    )
    assert await accept_operation(session, coding_run, mismatched_op) is False
    session.scalar.assert_not_awaited()


def test_unified_state_and_escalation_normalization_hide_engine_and_respect_viewer() -> None:
    assert {agent_state(s) for s in RunStatus} <= {
        "queued",
        "running",
        "waiting_for_approval",
        "waiting_children",
        "succeeded",
        "failed",
        "cancelled",
    }
    assert {coding_state(s) for s in CodingRunStatus} <= {
        "queued",
        "running",
        "waiting_for_approval",
        "succeeded",
        "failed",
        "cancelled",
        "recovery_required",
    }
    assert agent_escalation(_agent_run(status=RunStatus.AWAITING_APPROVAL)) == "approval.required"
    assert agent_escalation(_agent_run(status=RunStatus.FAILED, error_kind="interrupted")) == "recovery_required"
    assert agent_escalation(_agent_run(status=RunStatus.BLOCKED)) == "check.failed"

    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    origin_id = uuid.uuid4()

    for engine in CodingAgent:
        run = _coding_run(
            thread_id=thread_id,
            origin_run_id=origin_id,
            requested_by_id=owner_id,
            agent=engine,
            status=CodingRunStatus.CHANGES_READY,
        )
        run.pr_number = 77
        run.pr_url = "https://github.com/acme/app/pull/77"
        run.pr_state = PrState.OPEN

        owner_view = summarize_coding_run(run, viewer_id=owner_id)
        assert owner_view.agent == "kai"
        assert owner_view.executor_kind == "coding"
        assert owner_view.status == "waiting_for_approval"
        assert owner_view.escalation == "ready_for_review"
        assert owner_view.conversation_id == thread_id
        assert owner_view.parent_run_id == origin_id

        other_view = summarize_coding_run(run, viewer_id=other_id)
        assert other_view.agent == "kai"
        assert other_view.conversation_id is None
        assert other_view.parent_run_id is None


def test_event_envelopes_map_agent_and_coding_streams_safely() -> None:
    agent_run = _agent_run(status=RunStatus.RUNNING)
    assert map_agent_stream_event(agent_run, "ping", None) is None
    delta = map_agent_stream_event(agent_run, "delta", "Analyzing failure")
    assert delta is not None and delta.type == "message.delta"
    assert delta.payload == {"text": "Analyzing failure", "snapshot": False}
    activity = map_agent_stream_event(agent_run, "activity", "Reading checkout tests")
    assert activity is not None and activity.type == "run.state"
    assert activity.payload["activity"] == "Reading checkout tests"
    agent_run.status = RunStatus.COMPLETED
    done = map_agent_stream_event(agent_run, "end", "")
    assert done is not None and done.type == "run.completed" and done.payload["status"] == "succeeded"

    requester_id = uuid.uuid4()
    coding_run = _coding_run(
        thread_id=uuid.uuid4(),
        requested_by_id=requester_id,
        status=CodingRunStatus.PR_OPENED,
    )
    coding_run.pr_number = 88
    coding_run.pr_url = "https://github.com/acme/app/pull/88"
    assert map_coding_event(coding_run, "ping", None, viewer_id=requester_id) is None

    state_ev = map_coding_event(
        coding_run,
        "status",
        {"engine": "codex", "api_key": "secret", "terminal": "raw"},
        viewer_id=requester_id,
    )
    assert state_ev is not None and state_ev.type == "run.completed"
    assert state_ev.conversation_id == coding_run.thread_id
    assert "engine" not in str(state_ev.model_dump())

    art_ev = map_coding_event(coding_run, "pr", None, viewer_id=requester_id)
    assert art_ev is not None and art_ev.type == "artifact.ready"
    assert art_ev.payload["files_changed_count"] == 1


async def test_worker_ticks_route_through_run_coordinator_and_record_metrics() -> None:
    session_factory = MagicMock()
    queue = SimpleNamespace(queue_name="arq:queue")
    operations = SimpleNamespace(heartbeat=AsyncMock(), count=AsyncMock())

    @asynccontextmanager
    async def empty_factory():
        yield AsyncMock()

    _ = empty_factory
    fake_runner = SimpleNamespace(session_factory=session_factory)
    ctx = {
        "runner": fake_runner,
        "redis": object(),
        "operations": operations,
        "deployment_revision": "rev-1",
        "jobs": SimpleNamespace(coding=None),
    }

    with (
        patch("dotrix_backend.modules.intelligence.agents.coding_outcomes.sweep_team", new=AsyncMock()),
        patch("dotrix_backend.worker.deliver_for_job", new=AsyncMock()),
        patch("dotrix_backend.worker.RunQueue", return_value=queue),
        patch("dotrix_backend.modules.execution.coordinator.expire_agent_leases", new=AsyncMock(return_value=2)) as exp_agent,
        patch("dotrix_backend.modules.execution.coordinator.RunDispatcher") as dispatcher_cls,
        patch("dotrix_backend.modules.execution.coordinator.expire_coding_leases", new=AsyncMock(return_value=1)) as exp_coding,
    ):
        dispatcher_instance = dispatcher_cls.return_value
        dispatcher_instance.sweep = AsyncMock(return_value=3)
        dispatcher_instance.reconcile_coding = AsyncMock(return_value=1)

        await dispatch_runs(ctx)
        await reconcile_coding_runs(ctx)

        exp_agent.assert_awaited_once_with(session_factory, queue_name="arq:queue")
        dispatcher_instance.sweep.assert_awaited_once()
        dispatcher_instance.reconcile_coding.assert_awaited_once()
        exp_coding.assert_awaited_once_with(session_factory)

    recorded = [call.args[0] for call in operations.count.await_args_list]
    assert recorded == [
        "run_conversation_lease_expired",
        "run_dispatch_published",
        "run_coding_reconciled",
        "run_coding_lease_expired",
    ]


async def test_coding_stop_discards_pending_dispatches() -> None:
    session = AsyncMock()
    session.execute = AsyncMock(return_value=SimpleNamespace(rowcount=1))
    session.add = MagicMock()
    coding_run = _coding_run(status=CodingRunStatus.QUEUED)
    coding_run.requested_by_id = uuid.uuid4()
    access = SimpleNamespace(
        project=SimpleNamespace(id=coding_run.project_id, workspace_id=coding_run.workspace_id, key="UNI"),
        member=SimpleNamespace(user_id=coding_run.requested_by_id, role=Role.OWNER),
    )

    service = CodingService(
        session,
        Settings(
            database_url="postgresql+asyncpg://localhost/unused",
            jwt_secret="test-only-jwt-secret-not-used-anywhere-else",  # type: ignore[arg-type]
        ),
        jobs=AsyncMock(),
    )
    service._get = AsyncMock(return_value=coding_run)  # type: ignore[method-assign]
    service._read = MagicMock(return_value=SimpleNamespace(id=coding_run.id, status=CodingRunStatus.STOPPED))  # type: ignore[method-assign]

    await service.stop(access, coding_run.id)

    assert coding_run.stop_requested is True
    assert coding_run.status is CodingRunStatus.STOPPED
    session.execute.assert_awaited()
    session.commit.assert_awaited_once()


async def test_list_conversation_runs_unifies_runs_and_enforces_privacy() -> None:
    ws_id, proj_id, thread_id, owner_id = (uuid.uuid4() for _ in range(4))
    t0 = _now()
    root = _agent_run(
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        requested_by_id=owner_id,
        status=RunStatus.WAITING_CHILDREN,
        created_at=t0,
    )
    child = _agent_run(
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=uuid.uuid4(),
        parent_run_id=root.id,
        requested_by_id=owner_id,
        agent="architect",
        status=RunStatus.COMPLETED,
        created_at=t0 + timedelta(seconds=1),
    )
    kai = _coding_run(
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        origin_run_id=root.id,
        requested_by_id=owner_id,
        agent=CodingAgent.CODEX,
        status=CodingRunStatus.AWAITING_APPROVAL,
        created_at=t0 + timedelta(seconds=2),
    )

    session = AsyncMock()
    session.scalars = AsyncMock(side_effect=[[root], [child], [kai]])
    access = SimpleNamespace(
        project=SimpleNamespace(id=proj_id, workspace_id=ws_id),
        member=SimpleNamespace(user_id=owner_id, role=Role.OWNER),
    )

    result = await list_thread_runs(thread_id, access, SimpleNamespace(session=session))

    assert result.thread_id == thread_id
    assert [r.agent for r in result.runs] == ["nova", "architect", "kai"]
    assert [r.executor_kind for r in result.runs] == ["conversation", "conversation", "coding"]
    assert [e.run_id for e in result.active_escalations] == [kai.id]
    assert result.active_escalations[0].escalation == "approval.required"
    assert summarize_agent_run(root).status == "waiting_children"

    private_session = AsyncMock()
    private_session.scalars = AsyncMock(side_effect=[[], []])
    with pytest.raises(NotFound):
        await list_thread_runs(thread_id, access, SimpleNamespace(session=private_session))


async def test_list_conversation_runs_preserves_redacted_specialist_status_and_escalation() -> None:
    ws_id, proj_id, thread_id, owner_id = (uuid.uuid4() for _ in range(4))
    t0 = _now()
    root = _agent_run(
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        requested_by_id=owner_id,
        status=RunStatus.WAITING_CHILDREN,
        created_at=t0,
    )
    hidden_done = _agent_run(
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=uuid.uuid4(),
        parent_run_id=root.id,
        requested_by_id=owner_id,
        agent="researcher",
        status=RunStatus.COMPLETED,
        created_at=t0 + timedelta(seconds=1),
    )
    hidden_done.title = "Secret specialist findings"
    hidden_approval = _agent_run(
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=uuid.uuid4(),
        parent_run_id=root.id,
        requested_by_id=owner_id,
        agent="architect",
        status=RunStatus.AWAITING_APPROVAL,
        created_at=t0 + timedelta(seconds=2),
    )

    session = AsyncMock()
    session.scalars = AsyncMock(side_effect=[[root], [hidden_done, hidden_approval], []])
    access = SimpleNamespace(
        project=SimpleNamespace(id=proj_id, workspace_id=ws_id),
        member=SimpleNamespace(user_id=owner_id, role=Role.OWNER),
    )

    with patch(
        "dotrix_backend.modules.execution.coordinator.specialist_result_visible",
        new=AsyncMock(return_value=False),
    ):
        result = await list_thread_runs(thread_id, access, SimpleNamespace(session=session))

    by_id = {r.run_id: r for r in result.runs}
    assert hidden_done.id in by_id
    assert by_id[hidden_done.id].redacted is True
    assert by_id[hidden_done.id].title is None
    assert by_id[hidden_done.id].status == "failed"
    assert by_id[hidden_done.id].raw_status == "blocked"
    assert by_id[hidden_done.id].escalation == "check.failed"

    assert hidden_approval.id in by_id
    assert by_id[hidden_approval.id].redacted is True
    assert by_id[hidden_approval.id].title is None
    assert by_id[hidden_approval.id].status == "waiting_for_approval"
    assert by_id[hidden_approval.id].escalation == "approval.required"
    assert {e.run_id for e in result.active_escalations} == {hidden_done.id, hidden_approval.id}
