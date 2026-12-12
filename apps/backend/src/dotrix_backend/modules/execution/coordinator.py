"""Shared run lifecycle coordinator bridging conversation (`AgentRun`) and coding (`CodingRun`) executors.

Keeps one explicit execution owner per run, prevents sandbox allocation for plain
Nova conversations, unifies worker lease/dispatch reconciliation and cancellation,
and builds a single typed timeline/escalation feed for a project conversation.
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import NotFound
from dotrix_backend.core.operations import Operations
from dotrix_backend.modules.execution.coding.models import (
    CodingLocation,
    CodingRun,
)
from dotrix_backend.modules.intelligence.agents.models import AgentRun
from dotrix_backend.modules.intelligence.agents.privacy import runs_visible_to
from dotrix_backend.modules.intelligence.agents.queue import RunQueue
from dotrix_backend.modules.intelligence.agents.specialist_sessions import specialist_result_visible
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess

from .lifecycle import (
    ExecutorKind,
    UnifiedConversationRunsRead,
    UnifiedRunSummary,
    summarize_agent_run,
    summarize_coding_run,
)
from .models import RunDispatch
from .service import (
    DispatchKind,
    Run,
    RunDispatcher,
    SessionFactory,
    expire_agent_leases,
    expire_coding_leases,
    record_dispatch,
)


@dataclass(frozen=True)
class ExecutorRoute:
    executor_kind: ExecutorKind
    dispatch_kind: DispatchKind
    requires_sandbox: bool


@dataclass(frozen=True)
class AgentReconciliationReport:
    leases_expired: int
    dispatches_published: int


@dataclass(frozen=True)
class CodingReconciliationReport:
    runs_reconciled: int
    leases_expired: int


def route_for_run(run: Run) -> ExecutorRoute:
    """Resolve the single execution owner and sandbox requirement for a run."""
    if isinstance(run, AgentRun):
        return ExecutorRoute(executor_kind="conversation", dispatch_kind="agent", requires_sandbox=False)
    return ExecutorRoute(
        executor_kind="coding",
        dispatch_kind="coding",
        requires_sandbox=run.location is CodingLocation.CLOUD,
    )


class RunCoordinator:
    """Shared lifecycle facade over existing `AgentRun` and `CodingRun` execution engines."""

    @staticmethod
    def prepare_dispatch(
        session: AsyncSession,
        run: Run,
        payload: dict[str, Any],
        *,
        queue_name: str,
    ) -> RunDispatch:
        """Record transactional dispatch intent for the run's sole owning executor."""
        _ = route_for_run(run)
        return record_dispatch(session, run, payload, queue_name=queue_name)

    @staticmethod
    async def adopt_queued_job(
        session_factory: SessionFactory,
        queue: RunQueue,
        run_id: uuid.UUID,
        kind: DispatchKind,
        payload: dict[str, Any],
    ) -> None:
        """Move a pre-outbox Redis job onto the durable dispatch path."""
        from .coding.runner import needs_worker

        model = AgentRun if kind == "agent" else CodingRun
        async with session_factory() as session:
            # Old internal messages carry only the globally unique run ID. Resolve its
            # workspace before locking the row and recording a scoped dispatch.
            workspace_id = await session.scalar(select(model.workspace_id).where(model.id == run_id))
            if workspace_id is None:
                return
            run = await session.scalar(
                select(model).where(model.id == run_id, model.workspace_id == workspace_id).with_for_update()
            )
            if run is None or run.dispatch_generation or run.status.value != "queued":
                return
            if isinstance(run, CodingRun) and (run.stop_requested or not needs_worker(run)):
                return
            dispatch = RunCoordinator.prepare_dispatch(session, run, payload, queue_name=queue.queue_name)
            dispatch_id = dispatch.id
            await session.commit()
        await RunCoordinator.kick_dispatch(session_factory, queue, workspace_id, dispatch_id)

    @staticmethod
    async def kick_dispatch(
        session_factory: SessionFactory,
        queue: RunQueue,
        workspace_id: uuid.UUID,
        dispatch_id: uuid.UUID,
    ) -> None:
        """Best-effort immediate queue publication for a committed RunDispatch."""
        await RunDispatcher(session_factory, queue).kick(workspace_id, dispatch_id)

    @staticmethod
    async def kick_many(
        session_factory: SessionFactory,
        queue: RunQueue,
        dispatches: list[tuple[uuid.UUID, uuid.UUID]],
    ) -> None:
        """Best-effort concurrent publication for a batch of committed RunDispatch rows."""
        if not dispatches:
            return
        dispatcher = RunDispatcher(session_factory, queue)
        await asyncio.gather(*(dispatcher.kick(ws_id, dispatch_id) for ws_id, dispatch_id in dispatches))

    @staticmethod
    async def discard_pending_dispatches(
        session: AsyncSession,
        run: Run,
        *,
        reason: str,
    ) -> int:
        """Discard any unaccepted dispatch rows when a run is stopped or cancelled."""
        target = RunDispatch.agent_run_id if isinstance(run, AgentRun) else RunDispatch.coding_run_id
        now = datetime.now(UTC)
        result = await session.execute(
            update(RunDispatch)
            .where(
                RunDispatch.workspace_id == run.workspace_id,
                target == run.id,
                RunDispatch.accepted_at.is_(None),
                RunDispatch.discarded_at.is_(None),
            )
            .values(discarded_at=now, last_error=reason[:100])
        )
        return int(result.rowcount or 0)

    @staticmethod
    async def record_metric(
        operations: Operations | None,
        *,
        executor_kind: ExecutorKind,
        event: str,
        duration_ms: int | None = None,
    ) -> None:
        if operations is None:
            return
        await operations.count(f"run_{executor_kind}_{event}", duration_ms=duration_ms)

    @staticmethod
    async def reconcile_agent_tick(
        session_factory: SessionFactory,
        queue: RunQueue,
        *,
        operations: Operations | None = None,
    ) -> AgentReconciliationReport:
        expired = await expire_agent_leases(session_factory, queue_name=queue.queue_name)
        published = await RunDispatcher(session_factory, queue).sweep()
        if operations is not None and expired:
            await operations.count("run_conversation_lease_expired")
        if operations is not None and published:
            await operations.count("run_dispatch_published")
        return AgentReconciliationReport(leases_expired=expired, dispatches_published=published)

    @staticmethod
    async def reconcile_coding_tick(
        session_factory: SessionFactory,
        queue: RunQueue,
        *,
        operations: Operations | None = None,
    ) -> CodingReconciliationReport:
        reconciled = await RunDispatcher(session_factory, queue).reconcile_coding()
        expired = await expire_coding_leases(session_factory)
        if operations is not None and reconciled:
            await operations.count("run_coding_reconciled")
        if operations is not None and expired:
            await operations.count("run_coding_lease_expired")
        return CodingReconciliationReport(runs_reconciled=reconciled, leases_expired=expired)

    @staticmethod
    async def list_conversation_runs(
        session: AsyncSession,
        access: ProjectAccess,
        thread_id: uuid.UUID,
    ) -> UnifiedConversationRunsRead:
        """Return all visible conversation, specialist, and coding runs for one thread."""
        workspace_id = access.project.workspace_id
        project_id = access.project.id
        viewer = access.member

        root_runs = list(
            await session.scalars(
                select(AgentRun).where(
                    AgentRun.workspace_id == workspace_id,
                    AgentRun.project_id == project_id,
                    AgentRun.thread_id == thread_id,
                    AgentRun.parent_run_id.is_(None),
                    runs_visible_to(viewer),
                )
            )
        )

        child_summaries: list[UnifiedRunSummary] = []
        if root_runs:
            root_ids = [r.id for r in root_runs]
            children = list(
                await session.scalars(
                    select(AgentRun).where(
                        AgentRun.workspace_id == workspace_id,
                        AgentRun.project_id == project_id,
                        AgentRun.parent_run_id.in_(root_ids),
                    )
                )
            )
            for child in children:
                visible = await specialist_result_visible(session, child)
                child_summaries.append(summarize_agent_run(child, redacted=not visible))

        coding_runs = list(
            await session.scalars(
                select(CodingRun).where(
                    CodingRun.workspace_id == workspace_id,
                    CodingRun.project_id == project_id,
                    CodingRun.thread_id == thread_id,
                    CodingRun.requested_by_id == viewer.user_id,
                )
            )
        )

        if not root_runs and not coding_runs:
            raise NotFound("Conversation not found")

        summaries: list[UnifiedRunSummary] = [
            *(summarize_agent_run(r) for r in root_runs),
            *child_summaries,
            *(summarize_coding_run(cr, viewer_id=viewer.user_id) for cr in coding_runs),
        ]
        summaries.sort(key=lambda item: (item.created_at, str(item.run_id)))

        escalation_ids: set[uuid.UUID] = set()
        for item in summaries:
            if item.escalation is not None and item.status in ("waiting_for_approval", "recovery_required"):
                escalation_ids.add(item.run_id)

        # Include latest turn per coding session if it has an unresolved escalation (e.g. check.failed, question.asked, ready_for_review).
        latest_per_session: dict[uuid.UUID, UnifiedRunSummary] = {}
        for item in summaries:
            if item.executor_kind == "coding" and item.session_id is not None:
                latest_per_session[item.session_id] = item
        for latest in latest_per_session.values():
            if latest.escalation is not None:
                escalation_ids.add(latest.run_id)

        # Include the latest root conversation run (and any escalated specialist children under it).
        root_summaries = [s for s in summaries if s.executor_kind == "conversation" and s.parent_run_id is None]
        if root_summaries:
            latest_root = root_summaries[-1]
            if latest_root.escalation is not None:
                escalation_ids.add(latest_root.run_id)
            for item in summaries:
                if item.parent_run_id == latest_root.run_id and item.escalation is not None:
                    escalation_ids.add(item.run_id)

        active_escalations = [item for item in summaries if item.run_id in escalation_ids]

        return UnifiedConversationRunsRead(
            thread_id=thread_id,
            runs=summaries,
            active_escalations=active_escalations,
        )
