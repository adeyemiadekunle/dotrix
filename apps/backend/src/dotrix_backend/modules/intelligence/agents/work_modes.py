"""Work modes in a project's conversation (dotrix_engine.work_modes): the platform's side.

The mode describes how the person is working; what may happen still comes from what they ask and
its approval, as in every conversation (each change to documents or the board waits for a person,
or an owner's standing rule). What the platform enforces by mode is execution intent: only Build
engages Kai (`start_coding`, and assigning an issue to Kai through the board tools), so asking
how something would be done never starts coding. Plan saves versions of the conversation's plan
(`save_plan`); Build, Review and Discuss can read current coding runs (`coding_evidence`). These tools are
the leading agent's alone. No mode (the CLI, older clients): as before, every tool.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from uuid_utils.compat import uuid7

from dotrix_backend.core.errors import DomainError
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.models import CodingLocation
from dotrix_backend.modules.governance.audit.models import AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.integrations.connectors.github_app import GitHubApp
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository
from dotrix_engine.planning import ExecutionSpec
from dotrix_engine.tools import InjectedToolCallId, ToolDef, tool

from .models import AgentRun, ConversationPlan, RunStatus, WorkMode

if TYPE_CHECKING:
    from dotrix_backend.modules.execution.coding.service import CodingService

logger = logging.getLogger(__name__)

EVIDENCE_RUNS = 20  # the latest coding runs `coding_evidence` shows


def codes(mode: WorkMode | None) -> bool:
    """Whether Kai may be engaged in `mode`: in Build, or without a mode (as before work modes)."""
    return mode is None or mode is WorkMode.BUILD


@dataclass(frozen=True)
class ModeContext:
    session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]]
    settings: Settings | None  # None: coding isn't offered
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    thread_id: uuid.UUID
    run_id: uuid.UUID
    instructed_by_id: uuid.UUID | None
    approval: ApprovalMode | None = None  # the parent run's approval mode; cloud delegation has its own approval
    jobs: Any = None  # where a coding run that starts at once goes (None: it waits for an approval)
    github: GitHubApp | None = None
    allow_session_follow_up: bool = False
    lease_token: int | None = None  # the worker attempt holding the Nova turn


class PlanTask(BaseModel):
    title: str = Field(max_length=200)
    detail: str = Field(default="", max_length=4000, description="What to do, where, and how to tell it's done")
    depends_on: list[int] = Field(default_factory=list, description="The tasks (numbers, from 1) this one needs first")


class SavePlan(BaseModel):
    title: str = Field(max_length=200)
    summary: str = Field(max_length=4000, description="What we'll build and why, in a few sentences")
    acceptance_criteria: list[str] = Field(max_length=30, description="Each one checkable when it's done")
    tasks: list[PlanTask] = Field(min_length=1, max_length=40, description="In order")
    open_questions: list[str] = Field(default_factory=list, max_length=20)
    execution: ExecutionSpec | None = None


class StartCoding(BaseModel):
    location: CodingLocation | None = Field(default=None, description="Use local or cloud only when the person asks for it")
    issue_key: str = Field(max_length=24, description="The issue Kai works on, e.g. KUN-12")
    note: str | None = Field(default=None, max_length=2000,
                             description="What to tell Kai beyond the issue: the plan task, constraints")


def lead_tools(mode: WorkMode | None, ctx: ModeContext) -> list[Any]:
    """The tools the agent talking to the person gets in `mode` (none outside work modes)."""
    from dotrix_backend.modules.execution.coding.admission import handoff_paused

    if mode is WorkMode.PLAN:
        return [ToolDef.from_function(
            coroutine=lambda **kw: _save_plan(ctx, SavePlan(**kw)), name="save_plan", args_schema=SavePlan,
            description="Save the plan as the conversation's next version (the person builds from it).",
        )]
    async def coding_evidence() -> dict[str, Any]:
        """Get current status, including pending approval, of your coding runs in this conversation."""
        return await _coding_evidence(ctx)

    evidence_tool = [ToolDef.from_function(coroutine=coding_evidence, name="coding_evidence")]
    if mode is WorkMode.BUILD and ctx.settings is not None and not handoff_paused(ctx.settings):
        from .spawn import SpawnCoding, SpawnOrContinueCoding
        from .spawn import spawn_coding as run_spawn_coding

        input_schema = SpawnOrContinueCoding if ctx.allow_session_follow_up else SpawnCoding

        @tool("spawn_coding", args_schema=input_schema)
        async def spawn_coding_tool(
            agent: str = "kai",
            objective: str = "",
            issue_key: str | None = None,
            base_branch: str | None = None,
            location: CodingLocation | None = None,
            session_id: uuid.UUID | None = None,
            context_refs: list[Any] | None = None,
            idempotency_key: str | None = None,
            tool_call_id: Annotated[str | None, InjectedToolCallId] = None,
        ) -> dict[str, Any]:
            """Spawn Kai to carry out an approved coding objective (standalone or on an issue).

            Prefer this when briefing Kai with validated context references (`issue` or `/dotrix/` `document`)
            or starting repo-first work without pre-creating an issue. Cloud always waits for approval.
            """
            ask = input_schema(
                agent=agent,  # type: ignore[arg-type]
                objective=objective,
                issue_key=issue_key,
                base_branch=base_branch,
                location=location,
                session_id=session_id,
                context_refs=context_refs or [],
                idempotency_key=idempotency_key,
            )
            return await run_spawn_coding(ctx, ask, call_id=tool_call_id)

        return [
            ToolDef.from_function(
                coroutine=lambda **kw: _start_coding(ctx, StartCoding(**kw)), name="start_coding", args_schema=StartCoding,
                description="Ask Kai, the coding agent, to code an issue: a coding run that waits for a person's approval, "
                            "or starts locally at once in Auto. Cloud always waits for approval.",
            ),
            spawn_coding_tool,
            *evidence_tool,
        ]
    if mode in (WorkMode.BUILD, WorkMode.REVIEW, WorkMode.DISCUSS):
        return evidence_tool
    return []


async def _save_plan(ctx: ModeContext, plan: SavePlan) -> dict[str, Any]:
    if plan.execution is not None:
        try:
            plan.execution.validate_plan(plan.tasks, plan.open_questions)
        except ValueError as exc:
            return {"error": str(exc)}
    count = len(plan.tasks)
    for number, task in enumerate(plan.tasks, 1):
        if any(d < 1 or d > count or d == number for d in task.depends_on):
            return {"error": f"Task {number} depends on a task that isn't in the plan (tasks are 1 to {count})"}
    pending = set(range(1, count + 1))
    while pending:
        ready = {number for number in pending if not pending.intersection(plan.tasks[number - 1].depends_on)}
        if not ready:
            return {"error": "Task dependencies contain a cycle"}
        pending -= ready
    async with ctx.session_factory() as session:
        # Serialize version allocation with other saves for this project.
        from dotrix_backend.modules.workspace.projects.models import Project

        await session.scalar(select(Project).where(
            Project.workspace_id == ctx.workspace_id, Project.id == ctx.project_id,
        ).with_for_update())
        if not await _sees(session, ctx):
            return {"error": "The project or the person who asked is gone"}
        latest = await session.scalar(select(func.max(ConversationPlan.version)).where(
            ConversationPlan.workspace_id == ctx.workspace_id, ConversationPlan.thread_id == ctx.thread_id,
        ))
        row = ConversationPlan(
            id=uuid7(), workspace_id=ctx.workspace_id, project_id=ctx.project_id, thread_id=ctx.thread_id,
            version=(latest or 0) + 1, run_id=ctx.run_id, title=plan.title, summary=plan.summary,
            acceptance_criteria=plan.acceptance_criteria, tasks=[t.model_dump() for t in plan.tasks],
            open_questions=plan.open_questions, created_at=datetime.now(UTC),
            execution=plan.execution.model_dump(mode="json") if plan.execution else None,
        )
        session.add(row)
        await session.commit()
    return {"saved": f"Plan version {row.version}", "version": row.version}


async def locked_handoff_origin(session: AsyncSession, ctx: ModeContext) -> AgentRun | None:
    # Callers lock the project first, as the delegation scheduler does. Cancellation
    # takes the same parent row lock before selecting children.
    return await session.scalar(select(AgentRun).where(
        AgentRun.workspace_id == ctx.workspace_id, AgentRun.project_id == ctx.project_id,
        AgentRun.thread_id == ctx.thread_id, AgentRun.id == ctx.run_id,
    ).with_for_update())


def owns_handoff(origin: AgentRun, ctx: ModeContext) -> bool:
    return bool(
        ctx.lease_token is not None and ctx.lease_token > 0
        and origin.requested_by_id == ctx.instructed_by_id
        and origin.status is RunStatus.RUNNING and origin.lease_token == ctx.lease_token
        and origin.lease_expires_at is not None and origin.lease_expires_at > datetime.now(UTC)
    )


def requested_coding_location(origin: AgentRun, suggested: CodingLocation | None) -> CodingLocation | None:
    """The saved user choice wins. Only legacy clients delegate an explicit choice to Nova."""
    if origin.coding_location is None:
        return suggested
    if origin.coding_location == "auto":
        return None
    return CodingLocation(origin.coding_location)


async def handoff_location(
    service: CodingService, access: ProjectAccess, requested: CodingLocation | None,
) -> CodingLocation:
    if requested is not None:
        return requested
    runner, reason = await service.local_availability(access.project, access.member.user_id)
    # If the local runner isn't ready, only prepare a cloud *proposal*. Its required
    # approval below is separate from the user's general conversational Auto mode.
    return CodingLocation.LOCAL if runner is not None and reason is None else CodingLocation.CLOUD


def handoff_approval(ctx: ModeContext, location: CodingLocation) -> ApprovalMode:
    if location is CodingLocation.LOCAL and ctx.jobs is not None and ctx.approval is ApprovalMode.AUTO:
        return ApprovalMode.AUTO
    return ApprovalMode.MANUAL


async def _start_coding(ctx: ModeContext, ask: StartCoding) -> dict[str, Any]:
    from dotrix_backend.modules.execution.coding.admission import NOVA_KAI_PAUSED, handoff_paused
    from dotrix_backend.modules.execution.coding.brief import with_task
    from dotrix_backend.modules.execution.coding.models import (
        CodingRun,
        CodingSession,
        CodingSessionState,
    )
    from dotrix_backend.modules.execution.coding.schemas import CodingFollowUp, CodingRunCreate
    from dotrix_backend.modules.execution.coding.service import CodingService

    assert ctx.settings is not None
    if handoff_paused(ctx.settings):
        return {"error": NOVA_KAI_PAUSED}
    async with ctx.session_factory() as session:
        project = await ProjectRepository(session).get(ctx.workspace_id, ctx.project_id, for_update=True)
        member = await MembershipRepository(session).get(ctx.workspace_id, ctx.instructed_by_id) \
            if ctx.instructed_by_id else None
        # Checked now, not when the message was sent: they may have lost the project meanwhile.
        if project is None or member is None or not await ProjectRepository(session).can_see(project, member.user_id):
            return {"error": "The project or the person who asked is gone"}
        if not can(member, Permission.INSTRUCT_CODING_AGENT):
            return {"error": "The person you're working for can't instruct Kai; say so, and suggest who can"}
        origin = await locked_handoff_origin(session, ctx)
        if origin is None or not owns_handoff(origin, ctx) or origin.parent_run_id is not None or not codes(origin.work_mode):
            return {"error": "The Nova turn no longer owns this coding handoff"}
        plan_id = origin.selected_plan_id
        requested_location = requested_coding_location(origin, ask.location)
        access = ProjectAccess(project, member)
        try:
            service = CodingService(session, ctx.settings, ctx.jobs or _NO_JOBS, github=ctx.github)
            previous = await session.scalar(select(CodingRun).outerjoin(CodingSession, CodingSession.id == CodingRun.session_id).where(
                CodingRun.workspace_id == ctx.workspace_id, CodingRun.project_id == ctx.project_id,
                CodingRun.thread_id == ctx.thread_id, CodingRun.issue_key == ask.issue_key,
                or_(CodingSession.id.is_(None), CodingSession.state != CodingSessionState.CLOSED),
                CodingSession.archived_at.is_(None),
            ).order_by(CodingRun.created_at.desc()).limit(1).with_for_update(of=CodingRun))
            if previous and previous.status.value in {"awaiting_approval", "queued", "running", "changes_ready", "recovery_required"}:
                if requested_location is not None and previous.location != requested_location:
                    return {"error": "Kai already has an active turn in another environment; stop it before switching"}
                if previous.plan_id != plan_id:
                    return {"error": "Kai already has a turn for a different plan; finish or stop it before changing plans"}
                note = (ask.note or "").strip()
                request = f'<data source="request">\n{note}\n</data>'
                if note and note != (previous.note or "").strip() and request not in previous.brief:
                    if previous.requested_by_id != member.user_id:
                        return {"error": "Only the person who requested this handoff may add instructions"}
                    if previous.status.value != "awaiting_approval":
                        return {"error": "These additional instructions were not delivered: Kai's turn has already been approved. "
                                         "Stop the turn before changing its instructions, or request a follow-up after it finishes."}
                    # Keep the admitted context and any earlier constraints; add this request exactly once.
                    # The row lock serializes this amendment with approval, which freezes the final brief.
                    previous.note = "\n\n".join(part for part in (previous.note, note) if part)
                    previous.brief = with_task(previous.brief, f"## Additional handoff instructions\n{request}")
                    AuditLog(session).record(
                        workspace_id=ctx.workspace_id, project_id=ctx.project_id,
                        action="coding.handoff_updated", target=previous.issue_key,
                        actor_type=AuthorType.AGENT, instructed_by_id=member.user_id,
                        details={"coding_run_id": str(previous.id), "run_id": str(ctx.run_id)},
                    )
                    await session.commit()
                return {"coding_run_id": str(previous.id), "issue_key": previous.issue_key,
                        "status": previous.status.value, "said": "Kai already has this handoff; approve it in Inbox if it is waiting"}
            if previous:
                location = requested_location or previous.location
                approval = (ctx.approval or ApprovalMode.MANUAL) if (
                    location is CodingLocation.LOCAL and ctx.jobs is not None
                ) else ApprovalMode.MANUAL
                run = await service.follow_up(access, previous.session_id,
                    CodingFollowUp(message=ask.note or "Continue the instructed work on this issue",
                                   location=location, approval_mode=approval),
                    origin_run_id=ctx.run_id, plan_id=plan_id)
            else:
                location = await handoff_location(service, access, requested_location)
                run = await service.start(
                    access, ask.issue_key,
                    CodingRunCreate(note=ask.note, location=location, approval_mode=handoff_approval(ctx, location)),
                    thread_id=ctx.thread_id, plan_id=plan_id, origin_run_id=ctx.run_id,
                )
        except DomainError as exc:  # not available here, busy, no such issue, ...
            return {"error": exc.detail}
        AuditLog(session).record(
            workspace_id=ctx.workspace_id, project_id=ctx.project_id, action="coding.requested_in_conversation",
            target=run.issue_key, actor_type=AuthorType.AGENT, instructed_by_id=member.user_id,
            details={"coding_run_id": str(run.id), "thread_id": str(ctx.thread_id), "run_id": str(ctx.run_id),
                     **({"plan_id": str(plan_id)} if plan_id else {})},
        )
        await session.commit()
    waiting = run.status.value == "awaiting_approval"
    return {"coding_run_id": str(run.id), "issue_key": run.issue_key, "status": run.status.value, "location": location.value,
            "said": f"Approve and start Kai ({location.value}) from the approval notification in Inbox" if waiting
            else "Kai has started (your approval mode lets it start at once); the PR is where it's reviewed"}


async def _coding_evidence(ctx: ModeContext) -> dict[str, Any]:
    from dotrix_backend.modules.execution.coding.models import CodingRun

    async with ctx.session_factory() as session:
        if not await _sees(session, ctx):
            return {"error": "The project or the person who asked is gone"}
        # Every turn of the sessions this conversation started: follow-ups (from the Code tab, say)
        # build on the same branch and PR.
        sessions = select(CodingRun.session_id).where(
            CodingRun.workspace_id == ctx.workspace_id, CodingRun.project_id == ctx.project_id,
            CodingRun.thread_id == ctx.thread_id, CodingRun.requested_by_id == ctx.instructed_by_id,
        )
        runs = list(await session.scalars(select(CodingRun).where(
            CodingRun.workspace_id == ctx.workspace_id, CodingRun.project_id == ctx.project_id,
            CodingRun.session_id.in_(sessions), CodingRun.requested_by_id == ctx.instructed_by_id,
        ).order_by(CodingRun.created_at.desc()).limit(EVIDENCE_RUNS)))
    if not runs:
        return {"runs": [], "said": "No coding has been started from this conversation"}
    return {"runs": [{
        "coding_run_id": str(r.id), "session_id": str(r.session_id),
        "issue_key": r.issue_key, "task_title": r.task_title, "turn": r.turn, "status": r.status.value, "branch": r.branch,
        "commit": r.commit_sha, "pr": r.pr_url, "pr_state": r.pr_state.value if r.pr_state else None,
        "files_changed": [f"{f['path']} (+{f.get('added', 0)} -{f.get('removed', 0)})" for f in r.files_changed[:60]],
        "kai_reported": (r.summary or "")[:3000] or None, "error": r.error,
    } for r in runs]}


async def _sees(session: AsyncSession, ctx: ModeContext) -> bool:
    """Whether the person the run works for still sees the project (they may have lost it since)."""
    project = await ProjectRepository(session).get(ctx.workspace_id, ctx.project_id)
    return bool(project and ctx.instructed_by_id and await ProjectRepository(session).can_see(project, ctx.instructed_by_id))


class _NoJobs:
    """Asking for a coding run queues nothing (it waits for an approval)."""

    async def enqueue(self, name: str, **kwargs: Any) -> None:
        raise RuntimeError(f"Asking for a coding run never enqueues ({name})")


_NO_JOBS = _NoJobs()
