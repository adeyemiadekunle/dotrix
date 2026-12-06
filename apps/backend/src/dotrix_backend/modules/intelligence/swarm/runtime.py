"""Host-managed Swarm coordinator/worker runtime with sleep-wake `fx acp` execution."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from uuid_utils.compat import uuid7

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Conflict, Forbidden
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agents.acp_subagents import (
    _normalize_write_paths,
    _paths_overlap,
    _scope_write_tool,
)
from dotrix_backend.modules.intelligence.agents.repo_executor import cancel_run_workspace_commands
from dotrix_backend.modules.intelligence.agents.runtime_sessions import admit_runtime_run
from dotrix_backend.modules.intelligence.agents.runtime_tools import readable_failures
from dotrix_backend.modules.intelligence.agents.storage_backend import SessionFactory
from dotrix_backend.modules.intelligence.agents.usage import TokenBudgetExceeded, TokenUsage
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

from .board import (
    MAX_SWARM_MEMBERS,
    detect_stall,
    parse_mentions,
    resolve_wakeup_targets,
    validate_member_name,
)
from .models import SwarmMember, SwarmMessage, SwarmSession
from .workspaces import SwarmSliceWorkspaceAdapter

_AUTHOR_ONLY_TOOLS = frozenset({"repo_patch", "scratch_patch"})
_VERIFIER_TOOLS = frozenset({"repo_diff", "repo_exec", "repo_review", "scratch_list", "scratch_read", "scratch_diff"})
_SWARM_RESERVED_TOOLS = frozenset(
    {
        "run_subagent",
        "subagent_status",
        "cancel_subagent",
        "swarm_add",
        "swarm_post",
        "swarm_status",
        "swarm_wait",
        "swarm_kill",
        "swarm_merge",
        "swarm_finish",
    }
)

_WORKER_BASE_GUIDE = """You are a Dotrix Swarm worker participating on a shared team board.
All communication is public on the board: mention specific teammates (`@verifier`, `@parser`, `@coordinator`, or `@all`) when handing off work or reporting problems.
Complete only what you own under your brief; never claim tests or checks passed unless you verified them with `repo_exec`."""


class SwarmRefused(RuntimeError):
    """Raised when Dotrix admission refuses a Swarm operation (name, overlap, cap, role, or stopped)."""


_ACTIVE_SWARMS: dict[uuid.UUID, SwarmRuntimeCoordinator] = {}


async def cancel_active_swarm(swarm_id: uuid.UUID, *, reason: str = "Stopped by user") -> None:
    """Stop any in-process coordinator/workers for an active Swarm session."""
    coord = _ACTIVE_SWARMS.get(swarm_id)
    if coord is not None:
        await coord.cancel_all(reason=reason)


async def kill_active_member(swarm_id: uuid.UUID, name: str) -> None:
    """Terminate an in-process running worker task/runtime for a killed Swarm member."""
    coord = _ACTIVE_SWARMS.get(swarm_id)
    if coord is not None:
        await coord.cancel_member(name)


def _now() -> datetime:
    return datetime.now(UTC)


class SwarmRuntimeCoordinator:
    """Host-owned coordinator for Swarm roster, public board messages, and sleep/wake workers."""

    def __init__(
        self,
        sessions: SessionFactory,
        *,
        secrets: Secrets,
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
        repo_tools: tuple[RuntimeTool, ...] = (),
        scratch_tools: tuple[RuntimeTool, ...] = (),
        usage: TokenUsage | None = None,
        cancel_event: asyncio.Event | None = None,
        run_worker_fn: Callable[
            [SwarmMember, tuple[RuntimeTool, ...], str, bytes | None],
            Awaitable[TurnResult | tuple[TurnResult, bytes | None]],
        ]
        | None = None,
        worker_tools_factory: Callable[[SwarmMember], tuple[RuntimeTool, ...]] | None = None,
        slice_workspaces: SwarmSliceWorkspaceAdapter | None = None,
    ) -> None:
        self.sessions = sessions
        self.secrets = secrets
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
        self.read_tools = tuple(t for t in read_tools if t.name not in _SWARM_RESERVED_TOOLS)
        self.repo_tools = tuple(t for t in repo_tools if t.name not in _SWARM_RESERVED_TOOLS)
        self.scratch_tools = tuple(t for t in scratch_tools if t.name not in _SWARM_RESERVED_TOOLS)
        self.usage = usage
        self.cancel_event = cancel_event or asyncio.Event()
        self.run_worker_fn = run_worker_fn
        self.worker_tools_factory = worker_tools_factory
        self.slice_workspaces = slice_workspaces

        self.swarm_id: uuid.UUID | None = None
        self.max_active_workers = int(getattr(settings, "swarm_max_active_workers", 5) or 5)
        self.max_wakeups = int(getattr(settings, "swarm_max_wakeups", 30) or 30)
        self._semaphore = asyncio.Semaphore(max(1, min(5, self.max_active_workers)))
        self._member_locks: dict[str, asyncio.Lock] = {}
        self._active_runtimes: dict[str, FxAcpRuntime] = {}
        self._member_tasks: dict[str, set[asyncio.Task[Any]]] = {}
        self._wake_tasks: set[asyncio.Task[Any]] = set()
        self._board_event = asyncio.Event()
        self._stopped = False

    def unregister(self) -> None:
        """Remove this coordinator from the live registry once its run ends."""
        if self.swarm_id is not None and _ACTIVE_SWARMS.get(self.swarm_id) is self:
            _ACTIVE_SWARMS.pop(self.swarm_id, None)

    def _member_lock(self, name: str) -> asyncio.Lock:
        lock = self._member_locks.get(name)
        if lock is None:
            lock = asyncio.Lock()
            self._member_locks[name] = lock
        return lock

    def _check_budget(self) -> None:
        if self.usage is not None and self.usage.budget is not None and self.usage.used >= self.usage.budget:
            raise SwarmRefused("Swarm refused: run token budget exceeded")

    def _encode_bundle(self, bundle_bytes: bytes | None) -> str | None:
        if not bundle_bytes:
            return None
        return self.secrets.encrypt(json.dumps({"bundle_b64": base64.b64encode(bundle_bytes).decode("ascii")}))

    def _decode_bundle(self, encrypted: str | None) -> bytes | None:
        if not encrypted:
            return None
        try:
            data = json.loads(self.secrets.decrypt(encrypted))
            raw = data.get("bundle_b64")
            return base64.b64decode(raw) if isinstance(raw, str) and raw else None
        except Exception:
            return None

    async def ensure_session(self, goal: str) -> SwarmSession:
        """Load the active SwarmSession for this thread+owner, or create one with `@coordinator`."""
        async with self.sessions() as session:
            existing = await session.scalar(
                select(SwarmSession)
                .where(
                    SwarmSession.workspace_id == self.workspace_id,
                    SwarmSession.project_id == self.project_id,
                    SwarmSession.thread_id == self.thread_id,
                    SwarmSession.owner_user_id == self.owner_user_id,
                    SwarmSession.status == "active",
                )
                .order_by(SwarmSession.created_at.desc())
                .limit(1)
                .with_for_update()
            )
            now = _now()
            if existing is not None:
                existing.coordinator_run_id = self.run_id
                existing.updated_at = now
                existing.last_activity_at = now
                coord = await session.scalar(
                    select(SwarmMember).where(
                        SwarmMember.swarm_id == existing.id, SwarmMember.name == "coordinator"
                    )
                )
                if coord is not None and coord.state != "killed":
                    coord.state = "working"
                    coord.updated_at = now
                    coord.last_active_at = now
                await session.commit()
                self.swarm_id = existing.id
                self.max_active_workers = existing.max_active_workers
                self.max_wakeups = existing.max_wakeups
                _ACTIVE_SWARMS[existing.id] = self
                return existing

            clean_goal = (goal or "Coordinate task").strip() or "Coordinate task"
            title = clean_goal.splitlines()[0][:180]
            swarm = SwarmSession(
                id=uuid7(),
                workspace_id=self.workspace_id,
                project_id=self.project_id,
                thread_id=self.thread_id,
                owner_user_id=self.owner_user_id,
                coordinator_run_id=self.run_id,
                title=title,
                goal=clean_goal,
                status="active",
                max_active_workers=self.max_active_workers,
                max_wakeups=self.max_wakeups,
                wakeup_count=0,
                last_activity_at=now,
                created_at=now,
                updated_at=now,
            )
            coord = SwarmMember(
                id=uuid7(),
                workspace_id=self.workspace_id,
                swarm_id=swarm.id,
                name="coordinator",
                role_kind="coordinator",
                model=self.selected_model,
                brief="Split work cleanly, monitor progress, judge convergence, and report back to the user.",
                owned_paths=None,
                workspace_status="shared",
                state="working",
                wakeup_count=0,
                last_seen_seq=0,
                created_at=now,
                updated_at=now,
                last_active_at=now,
            )
            intro = SwarmMessage(
                id=uuid7(),
                workspace_id=self.workspace_id,
                swarm_id=swarm.id,
                seq=1,
                sender="user",
                mentions=["coordinator"],
                kind="status",
                body=f"/swarm {clean_goal}",
                created_at=now,
            )
            session.add(swarm)
            session.add(coord)
            session.add(intro)
            await session.commit()
            self.swarm_id = swarm.id
            _ACTIVE_SWARMS[swarm.id] = self
            return swarm

    async def set_coordinator_idle(self) -> None:
        if self.swarm_id is None:
            return
        async with self.sessions() as session:
            coord = await session.scalar(
                select(SwarmMember)
                .where(SwarmMember.swarm_id == self.swarm_id, SwarmMember.name == "coordinator")
                .with_for_update()
            )
            if coord is not None and coord.state == "working":
                now = _now()
                coord.state = "waiting"
                coord.updated_at = now
                coord.last_active_at = now
                await session.commit()

    async def _post_message_and_wake(
        self,
        *,
        sender: str,
        body: str,
        kind: str = "message",
        explicit_mentions: list[str] | None = None,
    ) -> tuple[SwarmMessage, list[str]]:
        if self.swarm_id is None:
            raise SwarmRefused("Swarm session has not started")
        clean_body = (body or "").strip()
        if not clean_body:
            raise SwarmRefused("Board message body must be non-empty")
        mentions = list(explicit_mentions) if explicit_mentions is not None else parse_mentions(clean_body)

        async with self.sessions() as session:
            swarm = await session.get(SwarmSession, self.swarm_id, with_for_update=True)
            if swarm is None or swarm.status != "active":
                raise SwarmRefused("Swarm session is no longer active")
            now = _now()
            max_seq = int(
                (
                    await session.scalar(
                        select(func.max(SwarmMessage.seq)).where(SwarmMessage.swarm_id == swarm.id)
                    )
                )
                or 0
            )
            msg = SwarmMessage(
                id=uuid7(),
                workspace_id=self.workspace_id,
                swarm_id=swarm.id,
                seq=max_seq + 1,
                sender=sender,
                mentions=mentions,
                kind=kind,
                body=clean_body,
                created_at=now,
            )
            session.add(msg)
            swarm.last_activity_at = now
            swarm.updated_at = now
            members = list(
                await session.scalars(
                    select(SwarmMember).where(SwarmMember.swarm_id == swarm.id)
                )
            )
            targets = resolve_wakeup_targets(sender, mentions, members)
            await session.commit()

        self._board_event.set()
        woken: list[str] = []
        for target in targets:
            self._schedule_wakeup(target.name)
            woken.append(target.name)
        return msg, woken

    def _schedule_wakeup(self, member_name: str) -> None:
        if self._stopped or self.cancel_event.is_set():
            return
        task = asyncio.create_task(self._wake_member(member_name))
        self._wake_tasks.add(task)
        member_set = self._member_tasks.setdefault(member_name, set())
        member_set.add(task)

        def _cleanup(done_task: asyncio.Task[Any]) -> None:
            self._wake_tasks.discard(done_task)
            bucket = self._member_tasks.get(member_name)
            if bucket is not None:
                bucket.discard(done_task)
                if not bucket:
                    self._member_tasks.pop(member_name, None)

        task.add_done_callback(_cleanup)

    async def cancel_member(self, member_name: str) -> None:
        """Stop an active worker runtime and cancel its in-flight wakeup tasks."""
        clean = member_name.strip().lstrip("@").lower()
        rt = self._active_runtimes.pop(clean, None)
        if rt is not None:
            with contextlib.suppress(Exception):
                await rt.cancel()
                await rt.close()
        tasks = [t for t in self._member_tasks.get(clean, ()) if not t.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self.slice_workspaces is not None:
            with contextlib.suppress(Exception):
                await self.slice_workspaces.cleanup_member(clean)

    def _guard_worker_tool(self, tool: RuntimeTool, member_name: str) -> RuntimeTool:
        """Ensure a tool call refuses immediately if the Swarm was stopped or this worker was killed/stopped."""
        orig_exec = tool.execute
        orig_scoped = tool.execute_scoped

        async def _ensure_active() -> None:
            if self._stopped or self.cancel_event.is_set():
                raise RuntimeToolError(f"Swarm worker @{member_name} is no longer active")
            if self.swarm_id is None:
                return
            async with self.sessions() as session:
                swarm_row = await session.get(SwarmSession, self.swarm_id)
                member_row = await session.scalar(
                    select(SwarmMember).where(
                        SwarmMember.swarm_id == self.swarm_id,
                        SwarmMember.name == member_name,
                    )
                )
                if (
                    swarm_row is None
                    or swarm_row.status != "active"
                    or member_row is None
                    or member_row.state != "working"
                ):
                    raise RuntimeToolError(f"Swarm worker @{member_name} is no longer active")

        async def guarded_exec(arguments: dict[str, Any]) -> Any:
            await _ensure_active()
            assert orig_exec is not None
            return await orig_exec(arguments)

        async def guarded_scoped(arguments: dict[str, Any], ctx: RuntimeToolContext) -> Any:
            await _ensure_active()
            assert orig_scoped is not None
            return await orig_scoped(arguments, ctx)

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

    def _build_worker_tools(
        self,
        member: SwarmMember,
        *,
        posted_flag: dict[str, bool],
        isolated_slice_dir: Path | None = None,
    ) -> tuple[RuntimeTool, ...]:
        tools: list[RuntimeTool] = []
        base_reads = (
            tuple(self.worker_tools_factory(member))
            if self.worker_tools_factory is not None
            else self.read_tools
        )
        seen_names: set[str] = set()
        for t in base_reads:
            if t.name not in _SWARM_RESERVED_TOOLS and t.name not in seen_names:
                seen_names.add(t.name)
                tools.append(t)

        if member.role_kind == "verifier":
            # Verifier is strictly read+verify only: repo_diff, repo_exec, repo_review, read-only scratch.
            for t in (*self.repo_tools, *self.scratch_tools):
                if t.name in _VERIFIER_TOOLS and t.name not in _AUTHOR_ONLY_TOOLS:
                    tools.append(t)
        elif isolated_slice_dir is not None and self.slice_workspaces is not None:
            # Author works inside an isolated SliceWorkspaceSpec git worktree + scoped scratch tools.
            tools.extend(self.slice_workspaces.build_member_repo_tools(member, isolated_slice_dir, cancel=self.cancel_event))
            allowed_paths = set(member.owned_paths) if member.owned_paths else None
            for t in self.scratch_tools:
                if t.writes and t.name in _AUTHOR_ONLY_TOOLS:
                    tools.append(_scope_write_tool(t, allowed_paths))
                else:
                    tools.append(t)
        else:
            # Author gets disjoint write_paths scoped onto file-mutating tools; repo_exec stays unwrapped.
            allowed_paths = set(member.owned_paths) if member.owned_paths else None
            for t in (*self.repo_tools, *self.scratch_tools):
                if t.name == "repo_review":
                    continue
                if t.writes and t.name in _AUTHOR_ONLY_TOOLS:
                    tools.append(_scope_write_tool(t, allowed_paths))
                else:
                    tools.append(t)

        async def board_post(args: dict[str, Any]) -> str:
            body = str(args.get("body") or "").strip()
            kind = str(args.get("kind") or "message").strip() or "message"
            if kind not in ("message", "handoff", "verification", "status"):
                kind = "message"
            msg, woken = await self._post_message_and_wake(sender=member.name, body=body, kind=kind)
            posted_flag["done"] = True
            return json.dumps({"seq": msg.seq, "mentions": msg.mentions, "woken": woken})

        async def board_read(args: dict[str, Any]) -> str:
            after_seq = int(args.get("after_seq") or 0)
            async with self.sessions() as session:
                assert self.swarm_id is not None
                rows = list(
                    await session.scalars(
                        select(SwarmMessage)
                        .where(SwarmMessage.swarm_id == self.swarm_id, SwarmMessage.seq > after_seq)
                        .order_by(SwarmMessage.seq)
                    )
                )
            return json.dumps({"messages": [r.to_summary_dict() for r in rows]})

        tools.extend(
            [
                RuntimeTool(
                    name="board_post",
                    description=(
                        "Post a public message on the Swarm board. Mention `@verifier`, teammates (`@parser`), "
                        "`@coordinator`, or `@all` to hand off work or request verification."
                    ),
                    input_schema={
                        "type": "object",
                        "properties": {
                            "body": {"type": "string"},
                            "kind": {"type": "string", "enum": ["message", "handoff", "verification", "status"]},
                        },
                        "required": ["body"],
                    },
                    execute=board_post,
                    idempotent=False,
                    writes=False,
                ),
                RuntimeTool(
                    name="board_read",
                    description="Read messages from the public Swarm board (optionally after `after_seq`).",
                    input_schema={
                        "type": "object",
                        "properties": {"after_seq": {"type": "integer", "minimum": 0}},
                    },
                    execute=board_read,
                    idempotent=True,
                    writes=False,
                ),
            ]
        )
        return tuple(self._guard_worker_tool(t, member.name) for t in tools)

    async def _default_run_worker(
        self,
        member: SwarmMember,
        tools: tuple[RuntimeTool, ...],
        prompt_text: str,
        session_bundle: bytes | None,
    ) -> tuple[TurnResult, bytes | None]:
        fx_bin = getattr(self.settings, "one_agent_fx_bin", "fx") or "fx"
        is_anthropic = self.selected_model.startswith("anthropic:")
        role_note = (
            "Role: Verifier. Inspect diffs (`repo_diff`) and run checks (`repo_exec` / `repo_review`). "
            "You have NO file edit tools. Route concrete problems back to `@<author>` on the board."
            if member.role_kind == "verifier"
            else f"Role: Author (@{member.name}). Owned paths: {', '.join(member.owned_paths or [])}."
        )
        instructions = "\n\n".join(
            part for part in (_WORKER_BASE_GUIDE, role_note, member.brief, self.base_instructions) if part
        )
        config = AgentRuntimeConfig(
            name=f"swarm-{member.name}",
            instructions=instructions,
            tools=tuple(readable_failures(t) for t in tools),
        )
        runtime = await FxAcpRuntime.create(
            config,
            model=self.connection.model,
            base_url=self.connection.base_url,
            api_key=self.connection.api_key,
            fx_bin=fx_bin,
            protocol="anthropic-messages" if is_anthropic else "openai-chat-completions",
            key_header="x-api-key" if is_anthropic else None,
            max_subagents=0,
            session_bundle=session_bundle,
            bound_session_id=f"swarm-{member.id}",
        )
        self._active_runtimes[member.name] = runtime
        try:
            output = await runtime.prompt(
                prompt_text,
                correlation_id=f"dotrix-swarm:{self.swarm_id}:{member.name}:{member.wakeup_count}",
            )
            return output.turn, runtime.export_session_bundle()
        finally:
            self._active_runtimes.pop(member.name, None)
            await runtime.close()

    async def _verify_live(self, session: Any) -> None:
        if self._stopped or self.cancel_event.is_set():
            raise SwarmRefused("Swarm stopped")
        try:
            await admit_runtime_run(session, self.workspace_id, self.run_id, self.token)
        except (Conflict, Forbidden) as exc:
            raise SwarmRefused(str(exc)) from exc
        member = await MembershipRepository(session).get(self.workspace_id, self.owner_user_id)
        project = await ProjectRepository(session).get(self.workspace_id, self.project_id)
        if (
            member is None
            or project is None
            or not can(member, Permission.CHAT)
            or not await ProjectRepository(session).can_see(project, self.owner_user_id)
        ):
            raise SwarmRefused("Swarm stopped: requester no longer has project access")

    async def _wake_member(self, member_name: str) -> None:
        if self.swarm_id is None:
            return
        lock = self._member_lock(member_name)
        async with lock:
            async with self.sessions() as session:
                swarm = await session.get(SwarmSession, self.swarm_id, with_for_update=True)
                if swarm is None or swarm.status != "active":
                    return
                member = await session.scalar(
                    select(SwarmMember)
                    .where(SwarmMember.swarm_id == swarm.id, SwarmMember.name == member_name)
                    .with_for_update()
                )
                if member is None or member.state == "killed" or member.role_kind == "coordinator":
                    return
                unread = list(
                    await session.scalars(
                        select(SwarmMessage)
                        .where(SwarmMessage.swarm_id == swarm.id, SwarmMessage.seq > member.last_seen_seq)
                        .order_by(SwarmMessage.seq)
                    )
                )
                if not unread:
                    return
                if swarm.wakeup_count >= swarm.max_wakeups:
                    swarm.status = "stopped"
                    swarm.finished_at = _now()
                    swarm.updated_at = swarm.finished_at
                    member.state = "stopped"
                    member.last_error = f"Wakeup cap reached ({swarm.max_wakeups})"
                    max_seq = unread[-1].seq
                    session.add(
                        SwarmMessage(
                            id=uuid7(),
                            workspace_id=self.workspace_id,
                            swarm_id=swarm.id,
                            seq=max_seq + 1,
                            sender="host",
                            mentions=[],
                            kind="status",
                            body=f"Swarm stopped: reached wakeup limit ({swarm.max_wakeups}).",
                            created_at=swarm.finished_at,
                        )
                    )
                    await session.commit()
                    self._board_event.set()
                    return

                try:
                    await self._verify_live(session)
                    self._check_budget()
                except SwarmRefused as exc:
                    now = _now()
                    member.state = "stopped"
                    member.last_error = str(exc)[:500]
                    member.updated_at = now
                    await session.commit()
                    self._board_event.set()
                    return

                now = _now()
                swarm.wakeup_count += 1
                swarm.last_activity_at = now
                swarm.updated_at = now
                member.wakeup_count += 1
                member.state = "working"
                member.last_active_at = now
                member.updated_at = now
                member.last_seen_seq = unread[-1].seq
                session_bundle = self._decode_bundle(member.encrypted_session)
                member_snapshot = member
                await session.commit()

            isolated_slice_dir: Path | None = None
            if self.slice_workspaces is not None and member_snapshot.role_kind == "author" and self.swarm_id is not None:
                spec, isolated_slice_dir = await self.slice_workspaces.allocate_member(self.swarm_id, member_snapshot)
                async with self.sessions() as session:
                    row = await session.scalar(
                        select(SwarmMember)
                        .where(SwarmMember.swarm_id == self.swarm_id, SwarmMember.name == member_name)
                        .with_for_update()
                    )
                    if row is not None and row.state != "killed":
                        row.slice_branch = spec.slice_branch
                        if (row.workspace_status or "shared") in ("shared", "cleaned"):
                            row.workspace_status = "isolated"
                        row.updated_at = _now()
                        member_snapshot = row
                        await session.commit()

            self._board_event.set()
            posted_flag = {"done": False}
            worker_tools = self._build_worker_tools(
                member_snapshot,
                posted_flag=posted_flag,
                isolated_slice_dir=isolated_slice_dir,
            )
            board_lines = "\n".join(
                f"[{m.seq}] @{m.sender} ({m.kind}): {m.body}" for m in unread
            )
            prompt_text = (
                f"You were mentioned on the Swarm board.\n\n"
                f"Your assignment (`@{member_snapshot.name}`, role `{member_snapshot.role_kind}`):\n"
                f"{member_snapshot.brief}\n"
                + (
                    f"Owned paths: {', '.join(member_snapshot.owned_paths)}\n"
                    if member_snapshot.owned_paths
                    else ""
                )
                + f"\nUnread board messages:\n{board_lines}\n\n"
                "Act on your assignment and report back with `board_post` (mention `@verifier`, `@<teammate>`, or `@coordinator`)."
            )

            try:
                async with self._semaphore:
                    if self.run_worker_fn is not None:
                        res = await self.run_worker_fn(member_snapshot, worker_tools, prompt_text, session_bundle)
                    else:
                        res = await self._default_run_worker(member_snapshot, worker_tools, prompt_text, session_bundle)
                if isinstance(res, tuple):
                    turn, updated_bundle = res
                else:
                    turn, updated_bundle = res, None

                in_tok = int((turn.usage or {}).get("inputTokens") or (turn.usage or {}).get("input_tokens") or 0)
                out_tok = int((turn.usage or {}).get("outputTokens") or (turn.usage or {}).get("output_tokens") or 0)
                if self.usage is not None:
                    self.usage.input_tokens += in_tok
                    self.usage.output_tokens += out_tok
                    self.usage.model_calls += 1

                async with self.sessions() as session:
                    swarm_row = await session.get(SwarmSession, self.swarm_id)
                    row = await session.scalar(
                        select(SwarmMember)
                        .where(SwarmMember.swarm_id == self.swarm_id, SwarmMember.name == member_name)
                        .with_for_update()
                    )
                    if row is not None and row.state not in ("killed", "stopped"):
                        now = _now()
                        if updated_bundle is not None:
                            row.encrypted_session = self._encode_bundle(updated_bundle)
                        row.last_summary = (turn.text or "").strip()[:2000] or row.last_summary
                        row.last_error = None
                        row.last_active_at = now
                        row.updated_at = now
                        row.state = (
                            "stopped"
                            if (
                                self._stopped
                                or self.cancel_event.is_set()
                                or swarm_row is None
                                or swarm_row.status != "active"
                            )
                            else "waiting"
                        )
                        await session.commit()

                if not posted_flag["done"] and (turn.text or "").strip() and not (self._stopped or self.cancel_event.is_set()):
                    with contextlib.suppress(SwarmRefused):
                        await self._post_message_and_wake(sender=member_name, body=turn.text.strip(), kind="message")
                else:
                    self._board_event.set()

                if self.usage is not None and self.usage.budget is not None and self.usage.used > self.usage.budget:
                    raise TokenBudgetExceeded(self.usage.used, self.usage.budget)
            except asyncio.CancelledError:
                await self._mark_member_state(member_name, state="stopped", error="Stopped by user")
                self._board_event.set()
                raise
            except Exception as exc:
                await self._mark_member_state(member_name, state="waiting", error=str(exc)[:500])
                with contextlib.suppress(SwarmRefused):
                    await self._post_message_and_wake(
                        sender=member_name,
                        body=f"@coordinator Worker @{member_name} failed: {str(exc)[:300]}",
                        kind="status",
                        explicit_mentions=[],
                    )
                self._board_event.set()

    async def _mark_member_state(self, member_name: str, *, state: str, error: str | None = None) -> None:
        if self.swarm_id is None:
            return
        async with self.sessions() as session:
            row = await session.scalar(
                select(SwarmMember)
                .where(SwarmMember.swarm_id == self.swarm_id, SwarmMember.name == member_name)
                .with_for_update()
            )
            if row is not None and row.state not in ("killed", "stopped"):
                now = _now()
                row.state = state
                if error is not None:
                    row.last_error = error
                row.updated_at = now
                await session.commit()

    async def reconcile_controls(self) -> None:
        """Apply Stop and Kill persisted by an API or worker process with a separate registry."""
        if self.swarm_id is None or self._stopped:
            return
        async with self.sessions() as session:
            swarm = await session.get(SwarmSession, self.swarm_id)
            stopped = swarm is None or swarm.status == "stopped"
            killed = []
            if not stopped and self._member_tasks:
                members = await session.scalars(
                    select(SwarmMember).where(SwarmMember.swarm_id == self.swarm_id)
                )
                killed = [member.name for member in members if member.state == "killed"]
        if stopped:
            await self.cancel_all()
        else:
            for name in killed:
                await self.cancel_member(name)

    async def await_workers(self) -> None:
        while True:
            pending = [t for t in self._wake_tasks if not t.done()]
            if not pending:
                return
            await asyncio.wait(pending, timeout=1)
            await self.reconcile_controls()

    async def cancel_all(self, *, reason: str = "Stopped by user") -> None:
        self._stopped = True
        self.cancel_event.set()
        self._board_event.set()
        for rt in list(self._active_runtimes.values()):
            with contextlib.suppress(Exception):
                await rt.cancel()
                await rt.close()
        for task in list(self._wake_tasks):
            if not task.done():
                task.cancel()
        if self._wake_tasks:
            await asyncio.gather(*list(self._wake_tasks), return_exceptions=True)

        if self.swarm_id is not None:
            async with self.sessions() as session:
                swarm = await session.get(SwarmSession, self.swarm_id, with_for_update=True)
                if swarm is not None and swarm.status == "active":
                    now = _now()
                    swarm.status = "stopped"
                    swarm.finished_at = now
                    swarm.updated_at = now
                    members = list(
                        await session.scalars(
                            select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).with_for_update()
                        )
                    )
                    for m in members:
                        if m.state != "killed":
                            m.state = "stopped"
                            m.updated_at = now
                    max_seq = int(
                        (
                            await session.scalar(
                                select(func.max(SwarmMessage.seq)).where(SwarmMessage.swarm_id == swarm.id)
                            )
                        )
                        or 0
                    )
                    session.add(
                        SwarmMessage(
                            id=uuid7(),
                            workspace_id=self.workspace_id,
                            swarm_id=swarm.id,
                            seq=max_seq + 1,
                            sender="host",
                            mentions=[],
                            kind="status",
                            body=f"Swarm stopped: {reason[:200]}",
                            created_at=now,
                        )
                    )
                    await cancel_run_workspace_commands(session, self.workspace_id, self.run_id)
                    await session.commit()
        if self.slice_workspaces is not None:
            with contextlib.suppress(Exception):
                await self.slice_workspaces.cleanup_all()

    async def snapshot_text(self) -> str:
        """Render concise swarm board + roster snapshot for coordinator context injection."""
        if self.swarm_id is None:
            return ""
        async with self.sessions() as session:
            swarm = await session.get(SwarmSession, self.swarm_id)
            if swarm is None:
                return ""
            members = list(
                await session.scalars(
                    select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).order_by(SwarmMember.created_at)
                )
            )
            messages = list(
                await session.scalars(
                    select(SwarmMessage).where(SwarmMessage.swarm_id == swarm.id).order_by(SwarmMessage.seq)
                )
            )
        roster = ", ".join(
            f"@{m.name} ({m.role_kind}: {m.state})" for m in members
        )
        tail = "\n".join(f"[{msg.seq}] @{msg.sender}: {msg.body}" for msg in messages[-15:])
        return f"Swarm goal: {swarm.goal}\nStatus: {swarm.status} ({swarm.wakeup_count}/{swarm.max_wakeups} wakes)\nRoster: {roster}\nRecent board:\n{tail}"

    def coordinator_tools(self) -> tuple[RuntimeTool, ...]:
        """Host-enforced coordination tools exposed only to `@coordinator`."""

        async def swarm_add(args: dict[str, Any]) -> str:
            assert self.swarm_id is not None
            try:
                name = validate_member_name(str(args.get("name") or ""))
            except ValueError as exc:
                return json.dumps({"error": str(exc)})
            role_kind = str(args.get("role_kind") or "author").strip().lower()
            if role_kind not in ("author", "verifier"):
                return json.dumps({"error": "role_kind must be 'author' or 'verifier'"})
            brief = str(args.get("brief") or "").strip()
            if not brief:
                return json.dumps({"error": "brief is required"})
            try:
                owned_paths = _normalize_write_paths(args.get("owned_paths"))
            except Exception as exc:
                return json.dumps({"error": str(exc)})
            if role_kind == "author" and not owned_paths:
                return json.dumps({"error": "Author workers require disjoint non-empty owned_paths"})
            if role_kind == "verifier":
                owned_paths = None

            async with self.sessions() as session:
                swarm = await session.get(SwarmSession, self.swarm_id, with_for_update=True)
                if swarm is None or swarm.status != "active":
                    return json.dumps({"error": "Swarm session is not active"})
                members = list(
                    await session.scalars(
                        select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).with_for_update()
                    )
                )
                live_members = [m for m in members if m.state != "killed"]
                if any(m.name == name for m in live_members):
                    return json.dumps({"error": f"Worker @{name} already exists"})
                if len(live_members) >= MAX_SWARM_MEMBERS:
                    return json.dumps({"error": f"Swarm reached max roster size ({MAX_SWARM_MEMBERS})"})
                if role_kind == "author" and owned_paths is not None:
                    req_set = set(owned_paths)
                    for other in live_members:
                        if other.role_kind == "author" and other.owned_paths:
                            if _paths_overlap(req_set, set(other.owned_paths)):
                                return json.dumps(
                                    {
                                        "error": (
                                            f"owned_paths {owned_paths} overlap existing worker @{other.name} "
                                            f"({other.owned_paths})"
                                        )
                                    }
                                )

                now = _now()
                existing_killed = next((m for m in members if m.name == name and m.state == "killed"), None)
                if existing_killed is not None:
                    existing_killed.role_kind = role_kind
                    existing_killed.model = str(args.get("model") or self.selected_model)
                    existing_killed.brief = brief
                    existing_killed.owned_paths = owned_paths
                    existing_killed.state = "waiting"
                    existing_killed.encrypted_session = None
                    existing_killed.last_error = None
                    existing_killed.updated_at = now
                else:
                    session.add(
                        SwarmMember(
                            id=uuid7(),
                            workspace_id=self.workspace_id,
                            swarm_id=swarm.id,
                            name=name,
                            role_kind=role_kind,
                            model=str(args.get("model") or self.selected_model),
                            brief=brief,
                            owned_paths=owned_paths,
                            workspace_status="shared",
                            state="waiting",
                            wakeup_count=0,
                            last_seen_seq=0,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                await session.commit()

            wake = bool(args.get("wake", True))
            ownership_line = f"Owns: {', '.join(owned_paths)}" if owned_paths else "Role: read-only verifier"
            msg, woken = await self._post_message_and_wake(
                sender="coordinator",
                body=f"@{name} {brief}\n({ownership_line})",
                kind="brief",
                explicit_mentions=[name] if wake else [],
            )
            return json.dumps(
                {
                    "added": name,
                    "role_kind": role_kind,
                    "owned_paths": owned_paths,
                    "brief_seq": msg.seq,
                    "woken": woken,
                }
            )

        async def swarm_post(args: dict[str, Any]) -> str:
            body = str(args.get("body") or "")
            kind = str(args.get("kind") or "message").strip() or "message"
            try:
                msg, woken = await self._post_message_and_wake(sender="coordinator", body=body, kind=kind)
            except SwarmRefused as exc:
                return json.dumps({"error": str(exc)})
            return json.dumps({"seq": msg.seq, "mentions": msg.mentions, "woken": woken})

        async def swarm_status(_args: dict[str, Any]) -> str:
            assert self.swarm_id is not None
            async with self.sessions() as session:
                swarm = await session.get(SwarmSession, self.swarm_id)
                if swarm is None:
                    return json.dumps({"error": "Swarm session not found"})
                members = list(
                    await session.scalars(
                        select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).order_by(SwarmMember.created_at)
                    )
                )
                messages = list(
                    await session.scalars(
                        select(SwarmMessage).where(SwarmMessage.swarm_id == swarm.id).order_by(SwarmMessage.seq)
                    )
                )
            stall = detect_stall(swarm, members, now=_now())
            return json.dumps(
                {
                    "status": swarm.status,
                    "wakeup_count": swarm.wakeup_count,
                    "max_wakeups": swarm.max_wakeups,
                    "stall_notice": stall,
                    "members": [
                        {
                            "name": m.name,
                            "role_kind": m.role_kind,
                            "state": m.state,
                            "owned_paths": m.owned_paths,
                            "wakeup_count": m.wakeup_count,
                            "last_summary": m.last_summary,
                            "last_error": m.last_error,
                        }
                        for m in members
                    ],
                    "messages": [msg.to_summary_dict() for msg in messages[-30:]],
                }
            )

        async def swarm_wait(args: dict[str, Any]) -> str:
            timeout = max(0.05, min(30.0, float(args.get("timeout_seconds") or 15.0)))
            after_seq = int(args.get("after_seq") or 0)
            self._board_event.clear()
            assert self.swarm_id is not None
            async with self.sessions() as session:
                has_new = await session.scalar(
                    select(SwarmMessage.id)
                    .where(SwarmMessage.swarm_id == self.swarm_id, SwarmMessage.seq > after_seq)
                    .limit(1)
                )
            if has_new is None and not self.cancel_event.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._board_event.wait(), timeout=timeout)
            return await swarm_status({})

        async def swarm_kill(args: dict[str, Any]) -> str:
            assert self.swarm_id is not None
            target = str(args.get("name") or "").strip().lstrip("@").lower()
            if not target or target == "coordinator":
                return json.dumps({"error": "Cannot kill @coordinator"})
            rt = self._active_runtimes.get(target)
            if rt is not None:
                with contextlib.suppress(Exception):
                    await rt.cancel()
            async with self.sessions() as session:
                member = await session.scalar(
                    select(SwarmMember)
                    .where(SwarmMember.swarm_id == self.swarm_id, SwarmMember.name == target)
                    .with_for_update()
                )
                if member is None:
                    return json.dumps({"error": f"Unknown worker @{target}"})
                member.state = "killed"
                if member.slice_branch:
                    member.workspace_status = "cleaned"
                member.updated_at = _now()
                await session.commit()
            await self.cancel_member(target)
            with contextlib.suppress(SwarmRefused):
                await self._post_message_and_wake(
                    sender="coordinator",
                    body=f"Worker @{target} was terminated.",
                    kind="status",
                    explicit_mentions=[],
                )
            return json.dumps({"killed": target})

        async def swarm_merge(args: dict[str, Any]) -> str:
            assert self.swarm_id is not None
            if self.slice_workspaces is None:
                return json.dumps({"ok": True, "status": "shared", "merged": [], "files": []})
            raw_names = args.get("members")
            filter_names: set[str] | None = None
            if isinstance(raw_names, list) and raw_names:
                filter_names = {str(n).strip().lstrip("@").lower() for n in raw_names if str(n).strip()}

            async with self.sessions() as session:
                swarm = await session.get(SwarmSession, self.swarm_id)
                if swarm is None or swarm.status != "active":
                    return json.dumps({"error": "Swarm session is not active"})
                members = list(
                    await session.scalars(
                        select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).order_by(SwarmMember.created_at)
                    )
                )
            candidates = [
                m
                for m in members
                if m.role_kind == "author"
                and m.state != "killed"
                and (filter_names is None or m.name in filter_names)
            ]
            result, captured = await self.slice_workspaces.merge_members(self.swarm_id, candidates)
            conflict_map = {c.slice_id: c for c in result.conflicts}
            async with self.sessions() as session:
                rows = list(
                    await session.scalars(
                        select(SwarmMember).where(SwarmMember.swarm_id == self.swarm_id).with_for_update()
                    )
                )
                now = _now()
                for row in rows:
                    if result.ok and row.name in captured:
                        row.workspace_status = "merged"
                        row.slice_diff_sha = captured[row.name].diff_sha256
                        row.updated_at = now
                    elif not result.ok and row.name in conflict_map:
                        row.workspace_status = "conflict"
                        row.last_error = conflict_map[row.name].reason[:500]
                        row.updated_at = now
                await session.commit()

            if result.ok:
                merged_list = list(result.merged_slices)
                body = (
                    f"Merged {len(merged_list)} slice(s) ({', '.join(f'@{n}' for n in merged_list)}) "
                    f"into workspace ({len(result.files)} file(s))."
                )
                with contextlib.suppress(SwarmRefused):
                    await self._post_message_and_wake(
                        sender="coordinator",
                        body=body,
                        kind="status",
                        explicit_mentions=[],
                    )
                return json.dumps(
                    {
                        "ok": True,
                        "merged": merged_list,
                        "files": [f.to_dict() for f in result.files],
                    }
                )

            conflict_text = (
                "; ".join(f"@{c.slice_id}: {c.reason}" for c in result.conflicts)
                or (result.error or "Merge conflict")
            )
            with contextlib.suppress(SwarmRefused):
                await self._post_message_and_wake(
                    sender="coordinator",
                    body=f"Merge conflict during slice integration: {conflict_text}",
                    kind="status",
                    explicit_mentions=[],
                )
            return json.dumps(
                {
                    "ok": False,
                    "error": result.error or "Merge conflict",
                    "conflicts": [
                        {"member": c.slice_id, "reason": c.reason, "paths": list(c.paths)}
                        for c in result.conflicts
                    ],
                }
            )

        async def swarm_finish(args: dict[str, Any]) -> str:
            assert self.swarm_id is None or True
            summary = str(args.get("summary") or "").strip() or "Swarm completed."
            async with self.sessions() as session:
                swarm = await session.get(SwarmSession, self.swarm_id, with_for_update=True)
                if swarm is not None and swarm.status == "active":
                    now = _now()
                    swarm.status = "completed"
                    swarm.finished_at = now
                    swarm.updated_at = now
                    swarm.last_activity_at = now
                    members = list(
                        await session.scalars(
                            select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).with_for_update()
                        )
                    )
                    for m in members:
                        if m.state not in ("killed", "stopped"):
                            m.state = "waiting"
                            m.updated_at = now
                        if self.slice_workspaces is not None and m.slice_branch:
                            m.workspace_status = "cleaned"
                            m.updated_at = now
                    max_seq = int(
                        (
                            await session.scalar(
                                select(func.max(SwarmMessage.seq)).where(SwarmMessage.swarm_id == swarm.id)
                            )
                        )
                        or 0
                    )
                    session.add(
                        SwarmMessage(
                            id=uuid7(),
                            workspace_id=self.workspace_id,
                            swarm_id=swarm.id,
                            seq=max_seq + 1,
                            sender="coordinator",
                            mentions=[],
                            kind="status",
                            body=summary,
                            created_at=now,
                        )
                    )
                    await session.commit()
            if self.slice_workspaces is not None:
                with contextlib.suppress(Exception):
                    await self.slice_workspaces.cleanup_all()
            self._board_event.set()
            return json.dumps({"status": "completed", "summary": summary})

        return (
            RuntimeTool(
                name="swarm_add",
                description=(
                    "Spawn a named Swarm worker (`author` with disjoint non-empty `owned_paths`, or read-only "
                    "`verifier`) and post its public brief to the Swarm board."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Lowercase worker handle without '@' (e.g. 'parser')"},
                        "role_kind": {"type": "string", "enum": ["author", "verifier"], "default": "author"},
                        "brief": {"type": "string", "description": "Owns, excludes, and done-when criteria"},
                        "owned_paths": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Disjoint repository paths owned by an author worker",
                        },
                        "model": {"type": "string"},
                        "wake": {
                            "type": "boolean",
                            "default": True,
                            "description": "Set false to stage a standby worker (e.g. verifier) in waiting state until mentioned",
                        },
                    },
                    "required": ["name", "brief"],
                },
                execute=swarm_add,
                idempotent=False,
                writes=False,
            ),
            RuntimeTool(
                name="swarm_post",
                description="Post a coordinator message on the public board; `@mentions` wake target workers.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "body": {"type": "string"},
                        "kind": {"type": "string", "enum": ["message", "handoff", "verification", "status"]},
                    },
                    "required": ["body"],
                },
                execute=swarm_post,
                idempotent=False,
                writes=False,
            ),
            RuntimeTool(
                name="swarm_status",
                description="Inspect the Swarm roster, worker sleep/active states, wakeup counts, stall notice, and board.",
                input_schema={"type": "object", "properties": {}},
                execute=swarm_status,
                idempotent=True,
                writes=False,
            ),
            RuntimeTool(
                name="swarm_wait",
                description="Wait briefly (0 tokens) for new board messages or worker state updates and return snapshot.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "after_seq": {"type": "integer", "minimum": 0},
                        "timeout_seconds": {"type": "number", "minimum": 0.05, "maximum": 30},
                    },
                },
                execute=swarm_wait,
                idempotent=True,
                writes=False,
            ),
            RuntimeTool(
                name="swarm_kill",
                description="Permanently terminate a worker (`killed`) and free its owned paths.",
                input_schema={
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
                execute=swarm_kill,
                idempotent=False,
                writes=False,
            ),
            RuntimeTool(
                name="swarm_merge",
                description="Merge isolated author slice worktrees into the thread workspace before waking `@verifier`.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "members": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional list of worker handles to merge; omits to merge all active isolated authors.",
                        }
                    },
                },
                execute=swarm_merge,
                idempotent=False,
                writes=False,
            ),
            RuntimeTool(
                name="swarm_finish",
                description="Mark the Swarm completed once `@verifier` passes and summarize the final outcome for the user.",
                input_schema={
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                    "required": ["summary"],
                },
                execute=swarm_finish,
                idempotent=False,
                writes=False,
            ),
        )
