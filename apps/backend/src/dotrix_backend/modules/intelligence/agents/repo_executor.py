"""Cloud and Local repository workspace executors for One-Agent ACP Slice 3."""
from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import Conflict
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding import guard
from dotrix_backend.modules.execution.coding.local import ONLINE
from dotrix_backend.modules.execution.coding.models import CodingRunner
from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo
from dotrix_backend.modules.knowledge.code.checkouts import (
    CheckoutError,
    CodeCheckouts,
    RepoRef,
    remove_tree,
    run_git,
)
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository
from dotrix_execution import (
    CommandOnlyTool,
    RepoPathError,
    RepoWorkspaceCommand,
    RepoWorkspaceResult,
    apply_diff_in_sandbox,
    contains_secret_leak,
    execute_repo_command_in_sandbox,
    validate_repo_path,
)
from dotrix_execution.providers.base import CodingSandbox, SandboxSession

from .models import ThreadRepoWorkspace, WorkspaceCommand
from .runtime_sessions import admit_runtime_run
from .storage_backend import SessionFactory

logger = logging.getLogger(__name__)

MAX_TERMINAL_ENTRIES = 50
LOCAL_COMMAND_POLL_SECONDS = 0.25


class RepoExecutorError(RuntimeError):
    """Safe user-facing error raised when a repository workspace cannot be opened or updated."""


@dataclass(frozen=True, slots=True)
class ResolvedRepoTarget:
    repo_full_name: str
    base_branch: str
    base_sha: str | None
    location: Literal["cloud", "local"]
    runner_id: uuid.UUID | None = None
    runner_name: str | None = None


def _now() -> datetime:
    return datetime.now(UTC)


async def connected_repo_for_project(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> ConnectedRepo | None:
    return await session.scalar(
        select(ConnectedRepo).where(
            ConnectedRepo.workspace_id == workspace_id,
            ConnectedRepo.project_id == project_id,
        )
    )


def _runner_is_online(runner: CodingRunner | None, project_id: uuid.UUID) -> bool:
    if runner is None or runner.revoked_at is not None:
        return False
    if runner.last_seen_at <= _now() - ONLINE:
        return False
    return str(project_id) in (runner.project_ids or [])


async def resolve_repo_target(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    thread_id: uuid.UUID,
    owner_user_id: uuid.UUID,
    requested_location: str | None,
    settings: Settings,
    sandbox: CodingSandbox | None,
    checkout_sha: str | None = None,
) -> tuple[ThreadRepoWorkspace | None, ResolvedRepoTarget]:
    """Verify repository admission, membership permission, and Cloud/Local routing without silent Cloud fallback."""
    member = await MembershipRepository(session).get(workspace_id, owner_user_id)
    if member is None or not can(member, Permission.INSTRUCT_CODING_AGENT):
        raise RepoExecutorError("You don't have permission to edit or run checks on repositories in this workspace")

    repo = await connected_repo_for_project(session, workspace_id, project_id)
    if repo is None:
        raise RepoExecutorError("Connect a GitHub repository to this project first before running repository tools")

    existing = await session.scalar(
        select(ThreadRepoWorkspace).where(
            ThreadRepoWorkspace.workspace_id == workspace_id,
            ThreadRepoWorkspace.thread_id == thread_id,
            ThreadRepoWorkspace.owner_user_id == owner_user_id,
        )
    )

    cloud_ok = sandbox is not None or settings.coding_sandbox != "off"

    if existing is not None:
        if existing.repo_full_name != repo.full_name:
            raise RepoExecutorError(
                f"This conversation's workspace is bound to {existing.repo_full_name}, not {repo.full_name}"
            )
        if requested_location in ("local", "cloud") and existing.location != requested_location:
            raise RepoExecutorError(
                f"This conversation's workspace is already pinned to {existing.location}; start a new chat to switch to {requested_location}"
            )
        if existing.location == "local":
            runner = await session.get(CodingRunner, existing.runner_id) if existing.runner_id else None
            if (
                runner is None
                or runner.workspace_id != workspace_id
                or runner.user_id != owner_user_id
                or not _runner_is_online(runner, project_id)
            ):
                raise RepoExecutorError(
                    "The pinned local runner is offline or revoked. Start `dotrix runner` again (no silent Cloud fallback)."
                )
            return existing, ResolvedRepoTarget(
                repo_full_name=existing.repo_full_name,
                base_branch=existing.base_branch,
                base_sha=existing.base_sha or checkout_sha,
                location="local",
                runner_id=runner.id,
                runner_name=runner.name,
            )
        if not cloud_ok:
            raise RepoExecutorError("Cloud execution isn't enabled on this server (DOTRIX_CODING_SANDBOX)")
        return existing, ResolvedRepoTarget(
            repo_full_name=existing.repo_full_name,
            base_branch=existing.base_branch,
            base_sha=existing.base_sha or checkout_sha,
            location="cloud",
        )

    loc = requested_location or "auto"
    runners = list(
        await session.scalars(
            select(CodingRunner)
            .where(
                CodingRunner.workspace_id == workspace_id,
                CodingRunner.user_id == owner_user_id,
                CodingRunner.revoked_at.is_(None),
            )
            .order_by(CodingRunner.last_seen_at.desc())
        )
    )
    online_runner = next((r for r in runners if _runner_is_online(r, project_id)), None)

    if loc == "local":
        if online_runner is None:
            raise RepoExecutorError(
                "No online local runner serves this project. Start `dotrix runner` in your checkout (no silent Cloud fallback)."
            )
        return None, ResolvedRepoTarget(
            repo_full_name=repo.full_name,
            base_branch=repo.default_branch,
            base_sha=checkout_sha,
            location="local",
            runner_id=online_runner.id,
            runner_name=online_runner.name,
        )

    if loc == "cloud":
        if not cloud_ok:
            raise RepoExecutorError("Cloud execution isn't enabled on this server (DOTRIX_CODING_SANDBOX)")
        return None, ResolvedRepoTarget(
            repo_full_name=repo.full_name,
            base_branch=repo.default_branch,
            base_sha=checkout_sha,
            location="cloud",
        )

    if online_runner is not None:
        return None, ResolvedRepoTarget(
            repo_full_name=repo.full_name,
            base_branch=repo.default_branch,
            base_sha=checkout_sha,
            location="local",
            runner_id=online_runner.id,
            runner_name=online_runner.name,
        )
    if cloud_ok:
        return None, ResolvedRepoTarget(
            repo_full_name=repo.full_name,
            base_branch=repo.default_branch,
            base_sha=checkout_sha,
            location="cloud",
        )
    raise RepoExecutorError(
        "No online local runner or configured Cloud sandbox is available for this repository"
    )


def _merge_tree(
    existing_tree: list[dict[str, Any]] | None,
    listed_paths: list[str] | None,
    files: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    status_by_path = {str(f["path"]): str(f.get("status") or "modified") for f in files if f.get("path")}
    if listed_paths is not None:
        base_paths = set(listed_paths)
    else:
        base_paths = {str(item["path"]) for item in (existing_tree or []) if isinstance(item, dict) and item.get("path")}
    all_paths = sorted(base_paths | set(status_by_path.keys()))
    entries: list[dict[str, Any]] = []
    for path in all_paths:
        st = status_by_path.get(path)
        if st == "deleted":
            continue
        entries.append({"path": path, "status": st or "added", "size": 0})
    return entries


def _validate_and_check_result(
    result: RepoWorkspaceResult,
    *,
    secrets_to_check: list[str] | tuple[str, ...] = (),
) -> None:
    """Enforce guardrails and secret leak prevention equally across Cloud and Local executors."""
    for secret in secrets_to_check:
        if contains_secret_leak(secret, result.diff, result.stdout, result.stderr):
            raise RepoExecutorError("Refused workspace output containing a protected credential")
    paths = [f.path for f in result.files]
    reasons = guard.check(paths)
    if reasons:
        raise RepoExecutorError("Sandbox rule violation: " + "; ".join(reasons[:5]))
    for path in paths:
        try:
            validate_repo_path(path)
        except RepoPathError as exc:
            raise RepoExecutorError(f"Sandbox rule violation: {exc}") from exc


async def _ensure_thread_workspace_row(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    thread_id: uuid.UUID,
    owner_user_id: uuid.UUID,
    target: ResolvedRepoTarget,
) -> ThreadRepoWorkspace:
    row = await session.scalar(
        select(ThreadRepoWorkspace)
        .where(
            ThreadRepoWorkspace.workspace_id == workspace_id,
            ThreadRepoWorkspace.thread_id == thread_id,
            ThreadRepoWorkspace.owner_user_id == owner_user_id,
        )
        .with_for_update()
    )
    now = _now()
    if row is None:
        row = ThreadRepoWorkspace(
            workspace_id=workspace_id,
            project_id=project_id,
            thread_id=thread_id,
            owner_user_id=owner_user_id,
            repo_full_name=target.repo_full_name,
            base_branch=target.base_branch,
            base_sha=target.base_sha,
            location=target.location,
            runner_id=target.runner_id,
            runner_name=target.runner_name,
            status="ready",
            diff_text="",
            files_json=[],
            tree_json=[],
            terminal_json=[],
            review_json=None,
            revision=0,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await session.flush()
    return row


def _record_result_on_row(
    row: ThreadRepoWorkspace,
    *,
    op: str,
    result: RepoWorkspaceResult,
    listed_paths: list[str] | None,
    command_id: str | None = None,
    run_id: uuid.UUID | None = None,
    command_text: str | None = None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    sandbox_ref: str | None = None,
    base_sha: str | None = None,
    filtered: bool = False,
) -> None:
    now = finished_at or _now()
    if base_sha and not row.base_sha:
        row.base_sha = base_sha
    if sandbox_ref is not None:
        row.sandbox_ref = sandbox_ref

    prev_diff = row.diff_text or ""
    files_dicts = [f.to_dict() for f in result.files]
    snapshot_operation = op in ("patch", "exec") or (op == "diff" and not filtered)
    # Older runners omit the flag. A successful operation or a nonempty diff still supplies a snapshot.
    has_snapshot = snapshot_operation and (result.ok or result.snapshot_collected or bool(result.diff or result.files))
    if has_snapshot:
        row.diff_text = result.diff
        row.files_json = files_dicts
        row.tree_json = _merge_tree(row.tree_json, listed_paths, files_dicts)
    elif op == "list" and listed_paths is not None:
        row.tree_json = _merge_tree(row.tree_json, listed_paths, row.files_json or [])

    changed = has_snapshot and (op == "patch" or (op == "exec" and result.diff != prev_diff))
    if changed:
        row.revision += 1

    if op == "exec" and command_text is not None:
        entries = list(row.terminal_json or [])
        duration_ms = (
            max(0, int((now - started_at).total_seconds() * 1000))
            if started_at is not None
            else 0
        )
        entries.append(
            {
                "command_id": command_id or str(uuid.uuid4()),
                "run_id": str(run_id) if run_id else None,
                "command": command_text,
                "exit_code": result.exit_code,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "timed_out": result.timed_out,
                "cancelled": result.cancelled,
                "started_at": (started_at or now).isoformat(),
                "finished_at": now.isoformat(),
                "duration_ms": duration_ms,
                "workspace_revision": row.revision,
            }
        )
        row.terminal_json = entries[-MAX_TERMINAL_ENTRIES:]

    row.updated_at = now


class CloudRepoExecutor:
    """Lazy, command-only Cloud sandbox executor with reconnect diff replay and clean shutdown."""

    def __init__(self, *, sandbox: CodingSandbox | None, checkouts: CodeCheckouts | None) -> None:
        self._sandbox = sandbox
        self._checkouts = checkouts
        self._sessions: dict[uuid.UUID, tuple[SandboxSession, str]] = {}
        self._locks: dict[uuid.UUID, asyncio.Lock] = {}

    async def prepare_checkout(
        self,
        session: AsyncSession,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> tuple[Path, str | None]:
        """Locate or sync the connected repository checkout and return `(path, head_sha)`."""
        if self._checkouts is None:
            raise RepoExecutorError("Repository checkouts aren't configured on this runner")
        repo = await connected_repo_for_project(session, workspace_id, project_id)
        if repo is None:
            raise RepoExecutorError("Connect a GitHub repository to this project first")
        path = self._checkouts.path(workspace_id, project_id)
        sha = await self._checkouts.head(workspace_id, project_id)
        if sha is None:
            try:
                sha = await self._checkouts.sync(
                    RepoRef(
                        workspace_id=workspace_id,
                        project_id=project_id,
                        installation_id=repo.installation_id,
                        full_name=repo.full_name,
                        default_branch=repo.default_branch,
                    )
                )
            except CheckoutError as exc:
                raise RepoExecutorError(str(exc)) from exc
        return path, sha

    async def _open_sanitized_sandbox(
        self,
        *,
        run_id: uuid.UUID,
        checkout_path: Path,
        saved_diff: str,
        pinned_base_sha: str | None = None,
    ) -> SandboxSession:
        if self._sandbox is None:
            raise RepoExecutorError("Cloud sandbox provider is not configured")
        staged_parent = Path(tempfile.mkdtemp(prefix="dotrix-cloud-src-"))
        staged = staged_parent / "repo"
        try:
            await asyncio.to_thread(shutil.copytree, checkout_path, staged, symlinks=True)
            if pinned_base_sha:
                cur_head = (await run_git(staged, "rev-parse", "HEAD")).strip()
                if cur_head != pinned_base_sha:
                    try:
                        await run_git(staged, "checkout", "-q", "--detach", pinned_base_sha)
                    except CheckoutError as exc:
                        raise RepoExecutorError(
                            f"Pinned base commit {pinned_base_sha[:12]} is not available in the checkout"
                        ) from exc
            # Strip remotes/hooks/config so the sandbox never receives GitHub tokens or hooks.
            for rel in ("config", "hooks"):
                target = staged / ".git" / rel
                if target.is_dir():
                    await asyncio.to_thread(remove_tree, target)
                elif target.exists():
                    target.unlink(missing_ok=True)
            await run_git(staged, "init", "-q")
            box = await self._sandbox.open(run_id, staged, CommandOnlyTool(), "")
        finally:
            await asyncio.to_thread(remove_tree, staged_parent)

        if saved_diff.strip():
            reapplied = await apply_diff_in_sandbox(box, saved_diff)
            if not reapplied.ok:
                await box.close()
                raise RepoExecutorError(
                    f"Couldn't restore saved changes on Cloud reconnect: {reapplied.error or 'git apply failed'}"
                )
        return box

    async def execute(
        self,
        sessions: SessionFactory,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
        run_id: uuid.UUID,
        token: int,
        target: ResolvedRepoTarget,
        command: RepoWorkspaceCommand,
        timeout_seconds: int = 120,
        cancel: asyncio.Event | None = None,
        secrets_to_check: tuple[str, ...] = (),
    ) -> tuple[ThreadRepoWorkspace, RepoWorkspaceResult]:
        async with sessions() as session:
            await admit_runtime_run(session, workspace_id, run_id, token)
            checkout_path, head_sha = await self.prepare_checkout(
                session, workspace_id=workspace_id, project_id=project_id
            )
            ws_row = await _ensure_thread_workspace_row(
                session,
                workspace_id=workspace_id,
                project_id=project_id,
                thread_id=thread_id,
                owner_user_id=owner_user_id,
                target=ResolvedRepoTarget(
                    repo_full_name=target.repo_full_name,
                    base_branch=target.base_branch,
                    base_sha=target.base_sha or head_sha,
                    location="cloud",
                ),
            )
            ws_id = ws_row.id
            await session.commit()

        lock = self._locks.setdefault(ws_id, asyncio.Lock())
        started_at = _now()
        async with lock:
            async with sessions() as session:
                await admit_runtime_run(session, workspace_id, run_id, token)
                latest = await session.get(ThreadRepoWorkspace, ws_id)
                assert latest is not None
                pinned_base_sha = latest.base_sha
                saved_diff = latest.diff_text or ""
                needs_tree = not latest.tree_json and command.op != "list"
            entry = self._sessions.get(ws_id)
            if entry is not None:
                is_running = getattr(entry[0], "is_running", None)
                if is_running is not None and not await is_running():
                    await self.close_workspace(ws_id)
                    entry = None
            if entry is None:
                box = await self._open_sanitized_sandbox(
                    run_id=run_id,
                    checkout_path=checkout_path,
                    saved_diff=saved_diff,
                    pinned_base_sha=pinned_base_sha,
                )
                sandbox_ref = f"{getattr(self._sandbox, 'kind', 'cloud')}:{ws_id}"
                self._sessions[ws_id] = (box, sandbox_ref)
            else:
                box, sandbox_ref = entry

            result = await execute_repo_command_in_sandbox(
                box,
                command,
                timeout_seconds=timeout_seconds,
                cancel=cancel,
            )
            listed_paths: list[str] | None = None
            if command.op == "list" and result.ok:
                listed_paths = [str(p) for p in (result.data.get("files") or [])]
            elif needs_tree and not result.cancelled and not result.timed_out:
                list_res = await execute_repo_command_in_sandbox(
                    box,
                    RepoWorkspaceCommand(command_id=f"{command.command_id}:list", op="list", payload={}),
                    timeout_seconds=30,
                )
                if list_res.ok:
                    listed_paths = [str(p) for p in (list_res.data.get("files") or [])]

            _validate_and_check_result(result, secrets_to_check=secrets_to_check)

            async with sessions() as session:
                await admit_runtime_run(session, workspace_id, run_id, token)
                ws_row = await session.get(ThreadRepoWorkspace, ws_id, with_for_update=True)
                assert ws_row is not None
                _record_result_on_row(
                    ws_row,
                    op=command.op,
                    result=result,
                    listed_paths=listed_paths,
                    command_id=command.command_id,
                    run_id=run_id,
                    command_text=str(command.payload.get("command") or "") if command.op == "exec" else None,
                    started_at=started_at,
                    finished_at=_now(),
                    sandbox_ref=sandbox_ref,
                    base_sha=head_sha,
                    filtered=bool(command.payload.get("path")),
                )
                await session.commit()
                await session.refresh(ws_row)
                return ws_row, result

    async def close_workspace(self, thread_workspace_id: uuid.UUID) -> None:
        entry = self._sessions.pop(thread_workspace_id, None)
        if entry is not None:
            box, _ref = entry
            try:
                await box.close()
            except Exception:
                logger.debug("cloud repo executor: error closing sandbox %s", thread_workspace_id, exc_info=True)

    async def close_all(self) -> None:
        for ws_id in list(self._sessions.keys()):
            await self.close_workspace(ws_id)


class LocalRepoExecutor:
    """Command-only executor dispatching bounded operations to a pinned `dotrix runner` via Postgres."""

    def __init__(self, *, poll_interval: float = LOCAL_COMMAND_POLL_SECONDS) -> None:
        self._poll_interval = poll_interval

    async def execute(
        self,
        sessions: SessionFactory,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
        run_id: uuid.UUID,
        token: int,
        target: ResolvedRepoTarget,
        command: RepoWorkspaceCommand,
        timeout_seconds: int = 120,
        cancel: asyncio.Event | None = None,
        secrets_to_check: tuple[str, ...] = (),
    ) -> tuple[ThreadRepoWorkspace, RepoWorkspaceResult]:
        if target.runner_id is None:
            raise RepoExecutorError(
                "No online local runner serves this project (no silent Cloud fallback)."
            )

        started_at = _now()
        cmd_uuid = uuid.uuid4()
        async with sessions() as session:
            await admit_runtime_run(session, workspace_id, run_id, token)
            ws_row = await _ensure_thread_workspace_row(
                session,
                workspace_id=workspace_id,
                project_id=project_id,
                thread_id=thread_id,
                owner_user_id=owner_user_id,
                target=target,
            )
            ws_id = ws_row.id
            needs_tree = not ws_row.tree_json and command.op != "list"
            row_cmd = WorkspaceCommand(
                id=cmd_uuid,
                workspace_id=workspace_id,
                project_id=project_id,
                thread_workspace_id=ws_id,
                run_id=run_id,
                owner_user_id=owner_user_id,
                runner_id=target.runner_id,
                repo_full_name=target.repo_full_name,
                base_branch=target.base_branch,
                base_sha=target.base_sha,
                op=command.op,
                payload={**command.payload, "timeout_seconds": timeout_seconds},
                status="queued",
                lease_token=0,
                stop_requested=False,
                created_at=started_at,
            )
            session.add(row_cmd)
            await session.commit()

        try:
            deadline = asyncio.get_running_loop().time() + float(timeout_seconds + 60)
            result: RepoWorkspaceResult | None = None
            reported_sha: str | None = None
            while True:
                if cancel is not None and cancel.is_set():
                    async with sessions() as session:
                        await _mark_command_stop(session, cmd_uuid)
                        await session.commit()
                    raise RepoExecutorError("Command cancelled by user")

                if asyncio.get_running_loop().time() >= deadline:
                    async with sessions() as session:
                        await _mark_command_stop(session, cmd_uuid)
                        await session.commit()
                    raise RepoExecutorError(
                        "Local runner did not complete the command in time (no silent Cloud fallback)."
                    )

                async with sessions() as session:
                    try:
                        await admit_runtime_run(session, workspace_id, run_id, token)
                    except Conflict:
                        await _mark_command_stop(session, cmd_uuid)
                        await session.commit()
                        raise

                    cmd_row = await session.get(WorkspaceCommand, cmd_uuid)
                    assert cmd_row is not None
                    if cmd_row.status == "completed":
                        result = RepoWorkspaceResult.from_dict(cmd_row.result_json or {})
                        reported_sha = cmd_row.base_sha
                        break
                    if cmd_row.status == "cancelled":
                        raise RepoExecutorError(cmd_row.error or "Command cancelled")
                    if cmd_row.status == "failed":
                        if cmd_row.result_json:
                            result = RepoWorkspaceResult.from_dict(cmd_row.result_json)
                            reported_sha = cmd_row.base_sha
                            break
                        raise RepoExecutorError(cmd_row.error or "Local command failed")

                    runner = await session.get(CodingRunner, target.runner_id)
                    if runner is None or not _runner_is_online(runner, project_id):
                        await _mark_command_stop(session, cmd_uuid)
                        await session.commit()
                        raise RepoExecutorError(
                            "Pinned local runner went offline or was revoked (no silent Cloud fallback)."
                        )

                await asyncio.sleep(self._poll_interval)
        except asyncio.CancelledError:
            async with sessions() as session:
                await _mark_command_stop(session, cmd_uuid)
                await session.commit()
            raise

        assert result is not None
        _validate_and_check_result(result, secrets_to_check=secrets_to_check)

        listed_paths: list[str] | None = None
        if command.op == "list" and result.ok:
            listed_paths = [str(p) for p in (result.data.get("files") or [])]
        elif result.data.get("files") and command.op == "list":
            listed_paths = [str(p) for p in (result.data.get("files") or [])]
        elif needs_tree and not result.cancelled and not result.timed_out:
            # Capture initial file tree after the first local repo command when available on disk.
            if isinstance(result.data.get("tree"), list):
                listed_paths = [str(p) for p in result.data["tree"]]

        async with sessions() as session:
            await admit_runtime_run(session, workspace_id, run_id, token)
            ws_row = await session.get(ThreadRepoWorkspace, ws_id, with_for_update=True)
            assert ws_row is not None
            _record_result_on_row(
                ws_row,
                op=command.op,
                result=result,
                listed_paths=listed_paths,
                command_id=str(cmd_uuid),
                run_id=run_id,
                command_text=str(command.payload.get("command") or "") if command.op == "exec" else None,
                started_at=started_at,
                finished_at=_now(),
                base_sha=reported_sha,
                filtered=bool(command.payload.get("path")),
            )
            await session.commit()
            await session.refresh(ws_row)
            return ws_row, result


async def _mark_command_stop(session: AsyncSession, cmd_id: uuid.UUID) -> None:
    cmd = await session.get(WorkspaceCommand, cmd_id, with_for_update=True)
    if cmd is None or cmd.status in ("completed", "failed", "cancelled"):
        return
    cmd.stop_requested = True
    if cmd.status == "queued":
        cmd.status = "cancelled"
        cmd.finished_at = _now()
        cmd.error = "Stopped before runner claimed the command"


async def cancel_run_workspace_commands(
    session: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID
) -> int:
    """Stop any queued or running Local runner workspace commands owned by `run_id`."""
    now = _now()
    cmds = list(
        await session.scalars(
            select(WorkspaceCommand)
            .where(
                WorkspaceCommand.workspace_id == workspace_id,
                WorkspaceCommand.run_id == run_id,
                WorkspaceCommand.status.in_(("queued", "running")),
            )
            .with_for_update()
        )
    )
    count = 0
    for cmd in cmds:
        cmd.stop_requested = True
        if cmd.status == "queued":
            cmd.status = "cancelled"
            cmd.finished_at = now
            cmd.error = "Stopped by user"
        count += 1
    return count


async def expire_stale_commands_for_runner(session: AsyncSession, runner_id: uuid.UUID) -> None:
    now = _now()
    await session.execute(
        update(WorkspaceCommand)
        .where(
            WorkspaceCommand.runner_id == runner_id,
            WorkspaceCommand.status == "running",
            WorkspaceCommand.lease_expires_at.is_not(None),
            WorkspaceCommand.lease_expires_at < now,
        )
        .values(status="failed", error="Local runner lease expired", finished_at=now)
    )
