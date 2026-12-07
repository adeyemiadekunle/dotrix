"""Host-owned isolated `SliceWorkspaceSpec` git worktree adapter for Swarm workers."""
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from dotrix_backend.modules.intelligence.agents.acp_subagents import _paths_overlap
from dotrix_backend.modules.intelligence.agents.models import ThreadRepoWorkspace
from dotrix_backend.modules.intelligence.agents.repo_executor import _merge_tree
from dotrix_backend.modules.intelligence.agents.storage_backend import SessionFactory
from dotrix_engine.runtimes import RuntimeTool, RuntimeToolContext, RuntimeToolError
from dotrix_execution import (
    MergeBackResult,
    RepoPathError,
    RepoWorkspaceCommand,
    SliceDiffResult,
    SliceWorkspaceSpec,
    SliceWorktreeError,
    SliceWorktreeManager,
    WorkspaceCheckout,
    contains_secret_leak,
    execute_repo_command_in_dir,
    is_ci_sensitive_path,
    validate_repo_path,
)

from .models import SwarmMember


def _now() -> datetime:
    return datetime.now(UTC)


class SwarmSliceWorkspaceAdapter:
    """Manages isolated per-worker `SliceWorkspaceSpec` git worktrees and atomic merge-back."""

    def __init__(
        self,
        sessions: SessionFactory,
        *,
        base_repo: Path,
        repo_full_name: str,
        base_branch: str,
        base_commit: str,
        worktrees_root: Path,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
        secrets_to_check: tuple[str, ...] = (),
        on_merged_diff: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.sessions = sessions
        self.base_repo = base_repo
        self.repo_full_name = repo_full_name
        self.base_branch = base_branch
        self.base_commit = base_commit
        self.worktrees_root = worktrees_root
        self.workspace_id = workspace_id
        self.project_id = project_id
        self.thread_id = thread_id
        self.owner_user_id = owner_user_id
        self.secrets_to_check = secrets_to_check
        self.on_merged_diff = on_merged_diff
        self._slices: dict[str, tuple[SliceWorkspaceSpec, Path]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._swarm_id: uuid.UUID | None = None

    def _session_key(self, swarm_id: uuid.UUID) -> str:
        return f"swarm-{str(swarm_id)[:8]}"

    async def allocate_member(
        self,
        swarm_id: uuid.UUID,
        member: SwarmMember,
        *,
        initial_diff: str = "",
    ) -> tuple[SliceWorkspaceSpec, Path]:
        existing = self._slices.get(member.name)
        if existing is not None:
            return existing
        self._swarm_id = swarm_id
        session_key = self._session_key(swarm_id)
        branch_name = f"swarm/{str(swarm_id)[:8]}/{member.name}"
        checkout = WorkspaceCheckout(
            repo_full_name=self.repo_full_name,
            base_branch=self.base_branch,
            base_commit=self.base_commit,
            workdir=str(self.base_repo),
        )
        spec = SliceWorkspaceSpec(
            session_id=session_key,
            checkout=checkout,
            slice_id=member.name,
            slice_branch=branch_name,
        )
        slice_dir = await SliceWorktreeManager.allocate_slice(
            spec,
            base_repo=self.base_repo,
            worktrees_root=self.worktrees_root,
            initial_diff=initial_diff,
        )
        self._slices[member.name] = (spec, slice_dir)
        return spec, slice_dir

    def _check_secrets(self, *texts: str) -> None:
        for secret in self.secrets_to_check:
            if contains_secret_leak(secret, *texts):
                raise RuntimeToolError("Refused workspace output containing a protected credential")

    def build_member_repo_tools(
        self,
        member: SwarmMember,
        slice_dir: Path,
        *,
        cancel: asyncio.Event | None = None,
    ) -> tuple[RuntimeTool, ...]:
        """Build `repo_patch`, `repo_diff`, and `repo_exec` bound to `member`'s isolated worktree."""
        allowed_paths = set(member.owned_paths) if member.owned_paths else None
        lock = self._locks.setdefault(member.name, asyncio.Lock())

        async def slice_repo_patch(args: dict[str, Any], ctx: RuntimeToolContext) -> str:
            raw_path = str(args.get("path") or "")
            try:
                norm_path = validate_repo_path(raw_path)
            except RepoPathError as exc:
                raise RuntimeToolError(str(exc)) from exc
            if is_ci_sensitive_path(norm_path):
                raise RuntimeToolError(f"CI-sensitive path `{norm_path}` cannot be edited inside a Swarm worker slice")
            if allowed_paths is not None and not _paths_overlap({norm_path}, allowed_paths):
                raise RuntimeToolError(
                    f"Worker @{member.name} write to `{norm_path}` refused: outside owned_paths {sorted(allowed_paths)}"
                )

            async with lock:
                res = await execute_repo_command_in_dir(
                    slice_dir,
                    RepoWorkspaceCommand(
                        command_id=ctx.execution_id or f"swarm-{member.name}-patch-{uuid.uuid4().hex[:8]}",
                        op="patch",
                        payload=dict(args),
                    ),
                )
            self._check_secrets(res.diff, res.stdout, res.stderr)
            if not res.ok:
                raise RuntimeToolError(res.error or f"Patch failed in slice @{member.name}")
            return json.dumps(
                {
                    "allocated": True,
                    "isolated": True,
                    "slice": member.name,
                    "files": [f.to_dict() for f in res.files],
                    "diff": res.diff,
                }
            )

        async def slice_repo_diff(args: dict[str, Any], ctx: RuntimeToolContext) -> str:
            path_arg = args.get("path")
            payload: dict[str, Any] = {}
            if path_arg:
                try:
                    payload["path"] = validate_repo_path(str(path_arg))
                except RepoPathError as exc:
                    raise RuntimeToolError(str(exc)) from exc
            async with lock:
                res = await execute_repo_command_in_dir(
                    slice_dir,
                    RepoWorkspaceCommand(
                        command_id=ctx.execution_id or f"swarm-{member.name}-diff-{uuid.uuid4().hex[:8]}",
                        op="diff",
                        payload=payload,
                    ),
                )
            self._check_secrets(res.diff)
            if not res.ok:
                raise RuntimeToolError(res.error or f"Diff failed in slice @{member.name}")
            return json.dumps(
                {
                    "allocated": True,
                    "isolated": True,
                    "slice": member.name,
                    "files": [f.to_dict() for f in res.files],
                    "diff": res.diff,
                }
            )

        async def slice_repo_exec(args: dict[str, Any], ctx: RuntimeToolContext) -> str:
            cmd_str = str(args.get("command") or "").strip()
            if not cmd_str:
                raise RuntimeToolError("command must be nonempty")
            timeout_seconds = max(1, min(300, int(args.get("timeout_seconds") or 120)))
            async with lock:
                res = await execute_repo_command_in_dir(
                    slice_dir,
                    RepoWorkspaceCommand(
                        command_id=ctx.execution_id or f"swarm-{member.name}-exec-{uuid.uuid4().hex[:8]}",
                        op="exec",
                        payload={"command": cmd_str, "timeout_seconds": timeout_seconds},
                    ),
                    timeout_seconds=timeout_seconds,
                    cancel=cancel,
                )
            self._check_secrets(res.diff, res.stdout, res.stderr)
            bad_ci = [f.path for f in res.files if is_ci_sensitive_path(f.path)]
            bad_owned = [
                f.path
                for f in res.files
                if not is_ci_sensitive_path(f.path)
                and allowed_paths is not None
                and not _paths_overlap({f.path}, allowed_paths)
            ]
            if bad_ci or bad_owned:
                async with lock:
                    await SliceWorktreeManager.revert_paths(slice_dir, [*bad_ci, *bad_owned])
                if bad_ci:
                    raise RuntimeToolError(f"Command modified forbidden CI-sensitive path `{bad_ci[0]}`")
                raise RuntimeToolError(
                    f"Command in @{member.name}'s slice modified `{bad_owned[0]}` outside owned_paths {sorted(allowed_paths or ())}"
                )
            return json.dumps(
                {
                    "allocated": True,
                    "isolated": True,
                    "slice": member.name,
                    "exit_code": res.exit_code,
                    "stdout": res.stdout,
                    "stderr": res.stderr,
                    "files": [f.to_dict() for f in res.files],
                    "error": res.error,
                }
            )

        return (
            RuntimeTool(
                name="repo_patch",
                description="Edit, create, or delete a file inside this worker's isolated slice worktree.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "old_text": {"type": "string"},
                        "new_text": {"type": "string"},
                        "delete": {"type": "boolean"},
                    },
                    "required": ["path"],
                },
                execute_scoped=slice_repo_patch,
                idempotent=False,
                writes=True,
            ),
            RuntimeTool(
                name="repo_diff",
                description="Return unified diff of edits made inside this worker's isolated slice worktree.",
                input_schema={"type": "object", "properties": {"path": {"type": "string"}}},
                execute_scoped=slice_repo_diff,
                idempotent=True,
                writes=False,
            ),
            RuntimeTool(
                name="repo_exec",
                description="Run a bounded command inside this worker's isolated slice worktree.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "command": {"type": "string"},
                        "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 300},
                    },
                    "required": ["command"],
                },
                execute_scoped=slice_repo_exec,
                idempotent=False,
                writes=True,
            ),
        )

    async def merge_members(
        self,
        swarm_id: uuid.UUID,
        members: Sequence[SwarmMember],
    ) -> tuple[MergeBackResult, dict[str, SliceDiffResult]]:
        self._swarm_id = swarm_id
        captured: dict[str, SliceDiffResult] = {}
        for member in members:
            entry = self._slices.get(member.name)
            if entry is None:
                continue
            spec, slice_dir = entry
            allowed = set(member.owned_paths) if member.owned_paths else None
            try:
                diff = await SliceWorktreeManager.capture_slice_diff(
                    member.name,
                    slice_dir,
                    branch_name=spec.slice_branch,
                    allowed_paths=allowed,
                )
            except SliceWorktreeError as exc:
                return MergeBackResult(ok=False, error=str(exc)), captured
            self._check_secrets(diff.diff_text)
            captured[member.name] = diff

        if not captured:
            return MergeBackResult(ok=True, merged_diff="", files=(), merged_slices=()), captured

        async with self.sessions() as session:
            ws_row = await session.scalar(
                select(ThreadRepoWorkspace).where(
                    ThreadRepoWorkspace.workspace_id == self.workspace_id,
                    ThreadRepoWorkspace.thread_id == self.thread_id,
                    ThreadRepoWorkspace.owner_user_id == self.owner_user_id,
                )
            )
            existing_diff = ws_row.diff_text or "" if ws_row is not None else ""

        result = await SliceWorktreeManager.merge_slices(
            self.base_repo,
            list(captured.values()),
            base_commit=self.base_commit,
            existing_diff=existing_diff,
        )
        if result.ok:
            files_dicts = [f.to_dict() for f in result.files]
            async with self.sessions() as session:
                ws_row = await session.scalar(
                    select(ThreadRepoWorkspace)
                    .where(
                        ThreadRepoWorkspace.workspace_id == self.workspace_id,
                        ThreadRepoWorkspace.thread_id == self.thread_id,
                        ThreadRepoWorkspace.owner_user_id == self.owner_user_id,
                    )
                    .with_for_update()
                )
                now = _now()
                if ws_row is None:
                    ws_row = ThreadRepoWorkspace(
                        workspace_id=self.workspace_id,
                        project_id=self.project_id,
                        thread_id=self.thread_id,
                        owner_user_id=self.owner_user_id,
                        repo_full_name=self.repo_full_name,
                        base_branch=self.base_branch,
                        base_sha=self.base_commit,
                        location="cloud",
                        status="ready",
                        diff_text=result.merged_diff,
                        files_json=files_dicts,
                        tree_json=_merge_tree([], None, files_dicts),
                        terminal_json=[],
                        review_json=None,
                        revision=1,
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(ws_row)
                else:
                    ws_row.diff_text = result.merged_diff
                    ws_row.files_json = files_dicts
                    ws_row.tree_json = _merge_tree(ws_row.tree_json, None, files_dicts)
                    ws_row.revision += 1
                    ws_row.updated_at = now
                await session.commit()
            if self.on_merged_diff is not None:
                await self.on_merged_diff(result.merged_diff)

        return result, captured

    async def cleanup_member(self, name: str) -> None:
        entry = self._slices.pop(name, None)
        if entry is not None:
            spec, slice_dir = entry
            await SliceWorktreeManager.cleanup_slice(
                self.base_repo,
                slice_dir,
                branch_name=spec.slice_branch,
            )

    async def cleanup_all(self) -> None:
        branches = [spec.slice_branch for spec, _dir in self._slices.values() if spec.slice_branch]
        swarm_id = self._swarm_id
        self._slices.clear()
        if swarm_id is not None:
            await SliceWorktreeManager.cleanup_session(
                self.base_repo,
                self.worktrees_root,
                self._session_key(swarm_id),
                branch_names=branches,
            )


__all__ = ["SwarmSliceWorkspaceAdapter"]
