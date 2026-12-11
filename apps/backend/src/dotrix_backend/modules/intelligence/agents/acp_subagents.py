"""Server-enforced bounded on-demand subagent coordinator for unified `fx acp` sessions (Slice 4)."""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from uuid_utils.compat import uuid7

from dotrix_backend.core.errors import Conflict, Forbidden
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository
from dotrix_engine.runtimes import (
    AgentRuntimeConfig,
    FxAcpRuntime,
    RuntimeTool,
    RuntimeToolContext,
    RuntimeToolError,
    TurnResult,
)
from dotrix_execution import RepoPathError, validate_repo_path

from .models import (
    AcpSubagent,
    AgentApproval,
    AgentRun,
    ApprovalStatus,
    RunStatus,
    WorkMode,
)
from .repo_executor import cancel_run_workspace_commands
from .runtime_sessions import admit_runtime_run
from .runtime_tools import readable_failures
from .storage_backend import SessionFactory
from .usage import TokenBudgetExceeded, TokenUsage

MAX_ACP_SUBAGENTS = 5
ACTIVE_SUBAGENT_STATUSES = ("running", "awaiting_approval")
PENDING_SUBAGENT_STATUSES = ("queued", "running", "awaiting_approval")
TERMINAL_SUBAGENT_STATUSES = ("completed", "failed", "cancelled", "rejected")

ToolStateEmitter = Callable[..., Awaitable[None]]

_CHILD_GUIDE = """You are a focused helper subagent assisting the primary Dotrix assistant.
Complete ONLY the assigned brief using your server-provided tools.
You cannot launch nested subagents, access host shells, or write outside your admitted scope.
Return a concise, factual summary grounded in tool outputs."""


class SubagentRefused(RuntimeError):
    """Raised when Dotrix admission refuses a subagent request (cap, scope, nesting, budget, or stopped parent)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _normalize_write_paths(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise SubagentRefused("write_paths must be a list of relative repository paths")
    cleaned: list[str] = []
    for item in raw:
        try:
            cleaned.append(validate_repo_path(str(item)))
        except RepoPathError as exc:
            raise SubagentRefused(str(exc)) from exc
    return sorted(set(cleaned)) if cleaned else None


def _paths_overlap(a: set[str] | None, b: set[str] | None) -> bool:
    if a is None or b is None:
        return True
    for pa in a:
        for pb in b:
            if pa == pb or pa.startswith(pb + "/") or pb.startswith(pa + "/"):
                return True
    return False


def _scope_write_tool(tool: RuntimeTool, allowed_paths: set[str] | None) -> RuntimeTool:
    if allowed_paths is None or not tool.writes:
        return tool
    orig_scoped = tool.execute_scoped
    orig_exec = tool.execute

    def _check_path(arguments: dict[str, Any]) -> None:
        raw_path = arguments.get("path") or arguments.get("file_path") or arguments.get("target")
        if not raw_path:
            raise RuntimeToolError("Scoped write subagent must specify a target path")
        try:
            norm = validate_repo_path(str(raw_path))
        except RepoPathError as exc:
            raise RuntimeToolError(str(exc)) from exc
        if not _paths_overlap({norm}, allowed_paths):
            raise RuntimeToolError(
                f"Subagent write to `{norm}` refused: outside admitted write_paths {sorted(allowed_paths)}"
            )

    async def guarded_scoped(arguments: dict[str, Any], ctx: RuntimeToolContext) -> Any:
        _check_path(arguments)
        assert orig_scoped is not None
        return await orig_scoped(arguments, ctx)

    async def guarded_exec(arguments: dict[str, Any]) -> Any:
        _check_path(arguments)
        assert orig_exec is not None
        return await orig_exec(arguments)

    return RuntimeTool(
        name=tool.name,
        description=tool.description,
        input_schema=tool.input_schema,
        execute=guarded_exec if orig_exec is not None else None,
        execute_scoped=guarded_scoped if orig_scoped is not None else None,
        writes=tool.writes,
        idempotent=tool.idempotent,
        hands_off=tool.hands_off,
    )


def bind_child_tool(
    tool: RuntimeTool,
    *,
    expected_session_id: str,
    subagent_id: uuid.UUID,
    authorize_child: Callable[[], Awaitable[None]],
) -> RuntimeTool:
    """Bind a RuntimeTool to one active child ACP session and namespace execution IDs."""
    prefix = f"sub:{subagent_id}:"
    orig_scoped = tool.execute_scoped
    orig_exec = tool.execute

    async def guarded_scoped(arguments: dict[str, Any], ctx: RuntimeToolContext) -> Any:
        if ctx.session_id != expected_session_id:
            raise Forbidden("This runtime session is not bound to the subagent")
        await authorize_child()
        child_ctx = (
            replace(ctx, execution_id=f"{prefix}{ctx.execution_id}")
            if ctx.execution_id and not ctx.execution_id.startswith(prefix)
            else ctx
        )
        assert orig_scoped is not None
        return await orig_scoped(arguments, child_ctx)

    async def guarded_exec(arguments: dict[str, Any]) -> Any:
        await authorize_child()
        assert orig_exec is not None
        return await orig_exec(arguments)

    if orig_scoped is not None:
        return replace(tool, execute=None, execute_scoped=guarded_scoped)
    return replace(tool, execute=guarded_exec)


async def reconcile_subagent_approvals(
    session: Any,
    workspace_id: uuid.UUID,
    *,
    thread_id: uuid.UUID | None = None,
    owner_user_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    approval_outcomes: dict[uuid.UUID, tuple[str, str | None]] | None = None,
) -> int:
    """Release awaiting_approval subagent slots once linked AgentApprovals are decided."""
    filters = [
        AcpSubagent.workspace_id == workspace_id,
        AcpSubagent.status == "awaiting_approval",
    ]
    if thread_id is not None:
        filters.append(AcpSubagent.thread_id == thread_id)
    if owner_user_id is not None:
        filters.append(AcpSubagent.owner_user_id == owner_user_id)
    if run_id is not None:
        filters.append(AcpSubagent.parent_run_id == run_id)
    rows = list(await session.scalars(select(AcpSubagent).where(*filters).with_for_update()))
    now = _now()
    released = 0
    for row in rows:
        if row.approval_id is None:
            continue
        if approval_outcomes is not None and row.approval_id in approval_outcomes:
            outcome, detail = approval_outcomes[row.approval_id]
            if outcome in TERMINAL_SUBAGENT_STATUSES:
                row.status = outcome
                if outcome == "completed":
                    if detail:
                        row.result_summary = detail
                else:
                    default_err = "Rejected by user" if outcome == "rejected" else "Execution failed"
                    row.error = (detail or default_err)[:500]
                row.finished_at = now
                released += 1
            continue
        approval = await session.get(AgentApproval, row.approval_id)
        if approval is None or approval.status is ApprovalStatus.REJECTED:
            row.status = "rejected"
            row.error = ((approval.reason if approval is not None else None) or "Rejected by user")[:500]
            row.finished_at = now
            released += 1
        elif approval.status is ApprovalStatus.APPROVED:
            row.status = "completed"
            row.finished_at = now
            released += 1
    return released


async def cancel_run_subagents(
    session: Any,
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    reason: str = "Stopped by user",
    finalize_awaiting: bool = True,
    finalize_running: bool = False,
) -> dict[str, int]:
    """Cancel queued subagents, signal running ones, and reject linked approvals under DB state."""
    now = _now()
    rows = list(
        await session.scalars(
            select(AcpSubagent)
            .where(
                AcpSubagent.workspace_id == workspace_id,
                AcpSubagent.parent_run_id == run_id,
                AcpSubagent.status.in_(PENDING_SUBAGENT_STATUSES),
            )
            .with_for_update()
        )
    )
    counts = {
        "cancelled_queued": 0,
        "cancelled_running": 0,
        "cancelled_awaiting": 0,
        "rejected_approvals": 0,
        "signalled_running": 0,
    }
    safe_reason = (reason or "Stopped by user")[:500]
    for row in rows:
        row.stop_requested = True
        if row.approval_id is not None:
            approval = await session.get(AgentApproval, row.approval_id)
            if approval is not None and approval.status is ApprovalStatus.PENDING:
                approval.status = ApprovalStatus.REJECTED
                approval.reason = safe_reason[:200]
                approval.decided_at = now
                counts["rejected_approvals"] += 1
        if row.status == "queued":
            row.status = "cancelled"
            row.error = safe_reason
            row.finished_at = now
            counts["cancelled_queued"] += 1
        elif row.status == "awaiting_approval" and finalize_awaiting:
            row.status = "cancelled"
            row.error = safe_reason
            row.finished_at = now
            counts["cancelled_awaiting"] += 1
        elif row.status == "running":
            if finalize_running:
                row.status = "cancelled"
                row.error = safe_reason
                row.finished_at = now
                counts["cancelled_running"] += 1
            else:
                counts["signalled_running"] += 1
    return counts


@dataclass(slots=True)
class _ChildRunHandle:
    subagent_id: uuid.UUID
    task: asyncio.Task[Any]
    runtime: FxAcpRuntime | None = None


class AcpSubagentCoordinator:
    """Server-side admission, cap (max 5 active), queueing, write isolation, and stop verification."""

    def __init__(
        self,
        sessions: SessionFactory,
        *,
        settings: Settings,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
        run_id: uuid.UUID,
        token: int,
        selected_model: str,
        connection: Any,
        base_instructions: str = "",
        read_tools: tuple[RuntimeTool, ...] = (),
        write_tools: tuple[RuntimeTool, ...] = (),
        work_mode: WorkMode = WorkMode.DISCUSS,
        max_subagents: int = MAX_ACP_SUBAGENTS,
        usage: TokenUsage | None = None,
        tool_activity: ToolStateEmitter | None = None,
        cancel_event: asyncio.Event | None = None,
        poll_interval: float = 0.05,
        run_child_fn: Callable[..., Awaitable[TurnResult]] | None = None,
        child_tools_factory: (
            Callable[[AcpSubagent], tuple[tuple[RuntimeTool, ...], tuple[RuntimeTool, ...]]] | None
        ) = None,
        fx_bin: str | None = None,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.workspace_id = workspace_id
        self.project_id = project_id
        self.thread_id = thread_id
        self.owner_user_id = owner_user_id
        self.run_id = run_id
        self.token = token
        self.selected_model = selected_model
        self.connection = connection
        self.base_instructions = base_instructions
        self.read_tools = tuple(t for t in read_tools if t.name not in ("run_subagent", "subagent_status", "cancel_subagent"))
        self.write_tools = tuple(t for t in write_tools if t.name not in ("run_subagent", "subagent_status", "cancel_subagent"))
        self.work_mode = work_mode
        self.max_subagents = max(0, min(MAX_ACP_SUBAGENTS, int(max_subagents)))
        self.usage = usage
        self.tool_activity = tool_activity
        self.cancel_event = cancel_event or asyncio.Event()
        self.poll_interval = poll_interval
        self.run_child_fn = run_child_fn
        self.child_tools_factory = child_tools_factory
        self.fx_bin = fx_bin or getattr(settings, "one_agent_fx_bin", "fx") or "fx"

        self._stopped = False
        self._gate = asyncio.Lock()
        self._slot_cond = asyncio.Condition()
        self._write_cond = asyncio.Condition()
        self._write_reservations: dict[uuid.UUID, set[str] | None] = {}
        self._handles: dict[uuid.UUID, _ChildRunHandle] = {}
        self._queued_ids: set[uuid.UUID] = set()

    def _check_budget(self) -> None:
        if self.usage is not None and self.usage.budget is not None and self.usage.used >= self.usage.budget:
            raise SubagentRefused(
                f"Subagent refused: token budget exhausted ({self.usage.used}/{self.usage.budget} tokens used)"
            )

    async def _verify_parent_live(self, session: Any) -> AgentRun:
        if self._stopped or self.cancel_event.is_set():
            raise SubagentRefused("Subagent refused: parent chat run is stopping or cancelled")
        try:
            parent = await admit_runtime_run(session, self.workspace_id, self.run_id, self.token)
        except (Conflict, Forbidden) as exc:
            raise SubagentRefused(f"Subagent refused: {exc}") from exc
        if parent.status is not RunStatus.RUNNING:
            raise SubagentRefused(f"Subagent refused: parent run is {parent.status.value}")
        return parent

    async def admit(
        self,
        *,
        label: str,
        brief: str,
        mode: str = "read_only",
        write_paths: list[str] | None = None,
        depth: int = 0,
        caller_subagent_id: uuid.UUID | None = None,
    ) -> AcpSubagent:
        """Admit a subagent immediately (running) or enqueue it (queued) while enforcing cap=5."""
        if depth > 0 or caller_subagent_id is not None:
            raise SubagentRefused("Nested subagent delegation is not allowed")
        if self.max_subagents <= 0:
            raise SubagentRefused("On-demand subagents are disabled by rollout configuration")
        cleaned_label = " ".join((label or "").split())[:200]
        cleaned_brief = (brief or "").strip()
        if not cleaned_label or not cleaned_brief:
            raise SubagentRefused("Subagent requires a non-empty label and brief")
        if mode not in ("read_only", "write"):
            raise SubagentRefused("Subagent mode must be 'read_only' or 'write'")
        norm_paths = _normalize_write_paths(write_paths) if mode == "write" else None

        async with self._gate:
            self._check_budget()
            async with self.sessions() as session:
                parent = await self._verify_parent_live(session)
                member = await MembershipRepository(session).get(self.workspace_id, self.owner_user_id)
                project = await ProjectRepository(session).get(self.workspace_id, self.project_id)
                if (
                    member is None
                    or project is None
                    or not can(member, Permission.CHAT)
                    or not await ProjectRepository(session).can_see(project, self.owner_user_id)
                ):
                    raise SubagentRefused("Subagent refused: requester no longer has project access")
                if mode == "write":
                    if self.work_mode is not WorkMode.BUILD:
                        raise SubagentRefused("Write subagents require Build mode; start read-only instead")
                    if not (
                        can(member, Permission.INSTRUCT_CODING_AGENT)
                        or can(member, Permission.EDIT_KNOWLEDGE)
                        or can(member, Permission.APPROVE_ACTIONS)
                    ):
                        raise SubagentRefused("Your role does not permit write subagents in this workspace")

                if await reconcile_subagent_approvals(
                    session,
                    self.workspace_id,
                    thread_id=self.thread_id,
                    owner_user_id=self.owner_user_id,
                ):
                    await session.flush()

                active_count = int(
                    (
                        await session.scalar(
                            select(func.count(AcpSubagent.id)).where(
                                AcpSubagent.workspace_id == self.workspace_id,
                                AcpSubagent.thread_id == self.thread_id,
                                AcpSubagent.owner_user_id == self.owner_user_id,
                                AcpSubagent.status.in_(ACTIVE_SUBAGENT_STATUSES),
                            )
                        )
                    )
                    or 0
                )
                now = _now()
                # Check budget again under lock before queueing/admitting.
                self._check_budget()
                status_val = "running" if active_count < self.max_subagents else "queued"
                row = AcpSubagent(
                    id=uuid7(),
                    workspace_id=self.workspace_id,
                    project_id=self.project_id,
                    thread_id=self.thread_id,
                    parent_run_id=parent.id,
                    owner_user_id=self.owner_user_id,
                    label=cleaned_label,
                    brief=cleaned_brief,
                    mode=mode,
                    write_paths=norm_paths,
                    status=status_val,
                    stop_requested=False,
                    input_tokens=0,
                    output_tokens=0,
                    created_at=now,
                    started_at=now if status_val == "running" else None,
                )
                session.add(row)
                await session.commit()
                await session.refresh(row)
                if status_val == "queued":
                    self._queued_ids.add(row.id)
                return row

    async def _wait_for_slot(self, subagent_id: uuid.UUID) -> AcpSubagent:
        """Hold a queued 6th+ helper until an active slot opens, parent stops, or budget exhausts."""
        while True:
            async with self._gate:
                async with self.sessions() as session:
                    row = await session.get(AcpSubagent, subagent_id)
                    if row is None or row.stop_requested or row.status in TERMINAL_SUBAGENT_STATUSES:
                        if row is not None and row.status == "queued":
                            row.status = "cancelled"
                            row.error = "Stopped before starting"
                            row.finished_at = _now()
                            await session.commit()
                        self._queued_ids.discard(subagent_id)
                        raise SubagentRefused("Queued subagent was cancelled before execution")

                    try:
                        await self._verify_parent_live(session)
                        self._check_budget()
                    except SubagentRefused as exc:
                        row.status = "cancelled" if (self._stopped or self.cancel_event.is_set()) else "rejected"
                        row.error = str(exc)[:500]
                        row.finished_at = _now()
                        await session.commit()
                        self._queued_ids.discard(subagent_id)
                        raise

                    if row.status == "running":
                        self._queued_ids.discard(subagent_id)
                        return row

                    if await reconcile_subagent_approvals(
                        session,
                        self.workspace_id,
                        thread_id=self.thread_id,
                        owner_user_id=self.owner_user_id,
                    ):
                        await session.commit()

                    active_count = int(
                        (
                            await session.scalar(
                                select(func.count(AcpSubagent.id)).where(
                                    AcpSubagent.workspace_id == self.workspace_id,
                                    AcpSubagent.thread_id == self.thread_id,
                                    AcpSubagent.owner_user_id == self.owner_user_id,
                                    AcpSubagent.status.in_(ACTIVE_SUBAGENT_STATUSES),
                                )
                            )
                        )
                        or 0
                    )
                    if active_count < self.max_subagents:
                        row.status = "running"
                        row.started_at = _now()
                        await session.commit()
                        await session.refresh(row)
                        self._queued_ids.discard(subagent_id)
                        return row

            async with self._slot_cond:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._slot_cond.wait(), timeout=self.poll_interval)

    @contextlib.asynccontextmanager
    async def _reserve_write_paths(self, subagent_id: uuid.UUID, write_paths: list[str] | None):
        requested: set[str] | None = set(write_paths) if write_paths else None
        while True:
            if self._stopped or self.cancel_event.is_set():
                raise SubagentRefused("Subagent cancelled while waiting for write lock")
            async with self._write_cond:
                conflict = any(
                    other_id != subagent_id and _paths_overlap(requested, other_paths)
                    for other_id, other_paths in self._write_reservations.items()
                )
                if not conflict:
                    self._write_reservations[subagent_id] = requested
                    break
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._write_cond.wait(), timeout=self.poll_interval)
        try:
            yield
        finally:
            async with self._write_cond:
                self._write_reservations.pop(subagent_id, None)
                self._write_cond.notify_all()

    async def _default_run_child(
        self,
        subagent: AcpSubagent,
        tools: tuple[RuntimeTool, ...],
        handle: _ChildRunHandle,
    ) -> TurnResult:
        is_anthropic = self.selected_model.startswith("anthropic:")
        instructions = "\n\n".join(part for part in (_CHILD_GUIDE, self.base_instructions) if part)
        config = AgentRuntimeConfig(
            name=f"helper-{subagent.id}",
            instructions=instructions,
            tools=tuple(readable_failures(t) for t in tools),
        )
        runtime = await FxAcpRuntime.create(
            config,
            model=self.connection.model,
            base_url=self.connection.base_url,
            api_key=self.connection.api_key,
            fx_bin=self.fx_bin,
            protocol="anthropic-messages" if is_anthropic else "openai-chat-completions",
            key_header="x-api-key" if is_anthropic else None,
            bound_session_id=f"acp-sub-{subagent.id}",
        )
        handle.runtime = runtime
        try:
            output = await runtime.prompt(
                subagent.brief,
                correlation_id=f"dotrix-subagent:{subagent.id}",
            )
            return output.turn
        finally:
            handle.runtime = None
            await runtime.close()

    async def run_helper(
        self,
        *,
        label: str,
        brief: str,
        mode: str = "read_only",
        write_paths: list[str] | None = None,
        depth: int = 0,
        caller_subagent_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """Admit (and queue if needed), execute cleanly under bounded scope & budget, and record outcome."""
        admitted = await self.admit(
            label=label,
            brief=brief,
            mode=mode,
            write_paths=write_paths,
            depth=depth,
            caller_subagent_id=caller_subagent_id,
        )
        sub_id = admitted.id
        activity_id = f"subagent-{sub_id}"
        if self.tool_activity is not None:
            await self.tool_activity(activity_id, f"Helper: {admitted.label}", "running")

        current_task = asyncio.current_task()
        assert current_task is not None
        handle = _ChildRunHandle(subagent_id=sub_id, task=current_task)
        self._handles[sub_id] = handle

        try:
            if admitted.status == "queued":
                admitted = await self._wait_for_slot(sub_id)

            async with self.sessions() as session:
                await self._verify_parent_live(session)
            self._check_budget()

            if self.child_tools_factory is not None:
                raw_reads, raw_writes = self.child_tools_factory(admitted)
                child_reads = tuple(
                    t for t in raw_reads if t.name not in ("run_subagent", "subagent_status", "cancel_subagent")
                )
                child_writes = tuple(
                    t for t in raw_writes if t.name not in ("run_subagent", "subagent_status", "cancel_subagent")
                )
            else:
                child_reads = self.read_tools
                child_writes = self.write_tools

            if admitted.mode == "read_only":
                child_tools = child_reads
            else:
                allowed = set(admitted.write_paths) if admitted.write_paths else None
                scoped_writes = tuple(_scope_write_tool(t, allowed) for t in child_writes)
                child_tools = (*child_reads, *scoped_writes)

            runner_fn = self.run_child_fn or self._default_run_child

            async def _invoke() -> TurnResult:
                if self.run_child_fn is not None:
                    return await runner_fn(admitted, child_tools, handle)
                return await self._default_run_child(admitted, child_tools, handle)

            if admitted.mode == "write":
                async with self._reserve_write_paths(sub_id, admitted.write_paths):
                    turn = await _invoke()
            else:
                turn = await _invoke()

            in_tok = int((turn.usage or {}).get("inputTokens") or (turn.usage or {}).get("input_tokens") or 0)
            out_tok = int((turn.usage or {}).get("outputTokens") or (turn.usage or {}).get("output_tokens") or 0)
            if self.usage is not None:
                self.usage.input_tokens += in_tok
                self.usage.output_tokens += out_tok
                self.usage.model_calls += 1

            now = _now()
            async with self.sessions() as session:
                row = await session.get(AcpSubagent, sub_id, with_for_update=True)
                assert row is not None
                row.input_tokens = (row.input_tokens or 0) + in_tok
                row.output_tokens = (row.output_tokens or 0) + out_tok
                if row.stop_requested or self._stopped or self.cancel_event.is_set():
                    row.status = "cancelled"
                    row.error = "Stopped by user"
                    row.finished_at = now
                elif turn.handoff or turn.stop_reason == "handoff":
                    # Waiting for approval still occupies an active subagent slot until finished/cancelled.
                    pending_apps = list(
                        await session.scalars(
                            select(AgentApproval)
                            .where(
                                AgentApproval.workspace_id == self.workspace_id,
                                AgentApproval.run_id == self.run_id,
                                AgentApproval.status == ApprovalStatus.PENDING,
                            )
                            .order_by(AgentApproval.created_at.desc())
                        )
                    )
                    linked_ids = {
                        aid
                        for aid in await session.scalars(
                            select(AcpSubagent.approval_id).where(
                                AcpSubagent.workspace_id == self.workspace_id,
                                AcpSubagent.parent_run_id == self.run_id,
                                AcpSubagent.approval_id.is_not(None),
                                AcpSubagent.id != sub_id,
                            )
                        )
                        if aid is not None
                    }
                    unlinked = [a for a in pending_apps if a.id not in linked_ids]
                    matched: AgentApproval | None = None
                    if admitted.write_paths and unlinked:
                        allowed_set = set(admitted.write_paths)
                        for cand in unlinked:
                            cand_target = (cand.target or "").removeprefix("/dotrix/").lstrip("/")
                            if cand_target and _paths_overlap({cand_target}, allowed_set):
                                matched = cand
                                break
                    if matched is None:
                        matched = unlinked[0] if unlinked else (pending_apps[0] if pending_apps else None)
                    row.status = "awaiting_approval"
                    row.approval_id = matched.id if matched is not None else row.approval_id
                    row.result_summary = turn.text or "Waiting for approval"
                else:
                    row.status = "completed"
                    row.result_summary = turn.text
                    row.finished_at = now
                await session.commit()
                final_status = row.status
                approval_id_str = str(row.approval_id) if row.approval_id else None

            if self.tool_activity is not None:
                await self.tool_activity(
                    activity_id,
                    f"Helper: {admitted.label}",
                    "awaiting_approval" if final_status == "awaiting_approval" else final_status,
                    approval_id=approval_id_str,
                )

            if self.usage is not None and self.usage.budget is not None and self.usage.used > self.usage.budget:
                raise TokenBudgetExceeded(self.usage.used, self.usage.budget)

            return {
                "subagent_id": str(sub_id),
                "label": admitted.label,
                "mode": admitted.mode,
                "status": final_status,
                "summary": turn.text,
                "approval_id": approval_id_str,
            }
        except asyncio.CancelledError:
            await self._mark_terminal(sub_id, status="cancelled", error="Stopped by user")
            if self.tool_activity is not None:
                with contextlib.suppress(Exception):
                    await self.tool_activity(activity_id, f"Helper: {admitted.label}", "cancelled")
            raise
        except SubagentRefused as exc:
            await self._mark_terminal(sub_id, status="cancelled", error=str(exc)[:500])
            if self.tool_activity is not None:
                with contextlib.suppress(Exception):
                    await self.tool_activity(activity_id, f"Helper: {admitted.label}", "failed")
            raise
        except Exception as exc:
            await self._mark_terminal(sub_id, status="failed", error=str(exc)[:500])
            if self.tool_activity is not None:
                with contextlib.suppress(Exception):
                    await self.tool_activity(activity_id, f"Helper: {admitted.label}", "failed")
            raise
        finally:
            self._handles.pop(sub_id, None)
            async with self._slot_cond:
                self._slot_cond.notify_all()

    async def _mark_terminal(self, subagent_id: uuid.UUID, *, status: str, error: str | None) -> None:
        async with self.sessions() as session:
            row = await session.get(AcpSubagent, subagent_id, with_for_update=True)
            if row is not None and row.status not in TERMINAL_SUBAGENT_STATUSES:
                row.status = status
                row.stop_requested = True
                row.error = error
                row.finished_at = _now()
                await session.commit()

    async def status_snapshot(self) -> list[dict[str, Any]]:
        async with self.sessions() as session:
            if await reconcile_subagent_approvals(
                session,
                self.workspace_id,
                thread_id=self.thread_id,
                owner_user_id=self.owner_user_id,
            ):
                await session.commit()
            rows = list(
                await session.scalars(
                    select(AcpSubagent)
                    .where(
                        AcpSubagent.workspace_id == self.workspace_id,
                        AcpSubagent.thread_id == self.thread_id,
                        AcpSubagent.owner_user_id == self.owner_user_id,
                    )
                    .order_by(AcpSubagent.created_at)
                )
            )
        return [
            {
                "id": str(r.id),
                "label": r.label,
                "mode": r.mode,
                "status": r.status,
                "approval_id": str(r.approval_id) if r.approval_id else None,
                "summary": r.result_summary,
                "error": r.error,
            }
            for r in rows
        ]

    async def cancel_one(self, subagent_id: uuid.UUID, *, reason: str = "Stopped by user") -> bool:
        handle = self._handles.get(subagent_id)
        async with self.sessions() as session:
            row = await session.get(AcpSubagent, subagent_id, with_for_update=True)
            if row is None or row.parent_run_id != self.run_id:
                return False
            row.stop_requested = True
            if row.approval_id is not None:
                approval = await session.get(AgentApproval, row.approval_id)
                if approval is not None and approval.status is ApprovalStatus.PENDING:
                    approval.status = ApprovalStatus.REJECTED
                    approval.reason = reason[:200]
                    approval.decided_at = _now()
            if row.status in ("queued", "awaiting_approval") or handle is None:
                row.status = "cancelled"
                row.error = reason[:500]
                row.finished_at = _now()
            await session.commit()

        if handle is not None:
            if handle.runtime is not None:
                with contextlib.suppress(Exception):
                    await handle.runtime.cancel()
            if not handle.task.done():
                handle.task.cancel()
                await asyncio.gather(handle.task, return_exceptions=True)
        async with self._slot_cond:
            self._slot_cond.notify_all()
        return True

    async def cancel_all(self, *, reason: str = "Stopped by user") -> dict[str, int]:
        """Stop all running, awaiting-approval, and queued helpers and confirm DB convergence."""
        self._stopped = True
        self.cancel_event.set()
        async with self._slot_cond:
            self._slot_cond.notify_all()
        async with self._write_cond:
            self._write_cond.notify_all()

        # First mark queued & awaiting_approval rows in DB and set stop_requested on running ones.
        async with self.sessions() as session:
            db_counts = await cancel_run_subagents(
                session,
                self.workspace_id,
                self.run_id,
                reason=reason,
                finalize_awaiting=True,
                finalize_running=False,
            )
            await cancel_run_workspace_commands(session, self.workspace_id, self.run_id)
            await session.commit()

        # Close child FX runtimes and await every child task to confirm execution has stopped.
        handles = list(self._handles.values())
        for h in handles:
            if h.runtime is not None:
                with contextlib.suppress(Exception):
                    await h.runtime.cancel()
                    await h.runtime.close()
            if not h.task.done():
                h.task.cancel()
        if handles:
            await asyncio.gather(*(h.task for h in handles), return_exceptions=True)

        # Final sweep: confirm any remaining running rows are closed and zero active/queued remain.
        async with self.sessions() as session:
            final_counts = await cancel_run_subagents(
                session,
                self.workspace_id,
                self.run_id,
                reason=reason,
                finalize_awaiting=True,
                finalize_running=True,
            )
            await session.commit()
            remaining = int(
                (
                    await session.scalar(
                        select(func.count(AcpSubagent.id)).where(
                            AcpSubagent.workspace_id == self.workspace_id,
                            AcpSubagent.parent_run_id == self.run_id,
                            AcpSubagent.status.in_(PENDING_SUBAGENT_STATUSES),
                        )
                    )
                )
                or 0
            )
        async with self._slot_cond:
            self._slot_cond.notify_all()
        return {
            "cancelled_queued": db_counts["cancelled_queued"] + final_counts["cancelled_queued"],
            "cancelled_awaiting": db_counts["cancelled_awaiting"] + final_counts["cancelled_awaiting"],
            "cancelled_running": final_counts["cancelled_running"],
            "rejected_approvals": db_counts["rejected_approvals"] + final_counts["rejected_approvals"],
            "remaining_pending": remaining,
        }

    async def gate_native_subagent(self, _tool_call: dict[str, Any]) -> bool:
        """Fail-closed gate: native FX delegation is disabled so every helper runs under Dotrix admission."""
        return False
