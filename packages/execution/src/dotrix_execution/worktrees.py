"""Isolated git worktree lifecycle and atomic merge-back for Swarm `SliceWorkspaceSpec` workers."""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .contracts.workspace import SliceWorkspaceSpec
from .repo_workspace import (
    RepoDiffFile,
    RepoPathError,
    RepoWorkspaceCommand,
    execute_repo_command_in_dir,
    validate_repo_path,
)

_SLICE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.-]{0,118}$")


class SliceWorktreeError(RuntimeError):
    """Raised when a Swarm slice worktree cannot be validated, allocated, or captured."""


@dataclass(frozen=True, slots=True)
class SliceDiffResult:
    """Validated unified diff captured from a single isolated worker worktree."""

    slice_id: str
    branch_name: str | None
    diff_text: str
    files: tuple[RepoDiffFile, ...]
    diff_sha256: str


@dataclass(frozen=True, slots=True)
class SliceConflict:
    """Conflict or path collision recorded when merging isolated Swarm slices."""

    slice_id: str
    reason: str
    paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MergeBackResult:
    """Outcome of merging one or more isolated slice diffs into an atomic workspace diff."""

    ok: bool
    merged_diff: str = ""
    files: tuple[RepoDiffFile, ...] = ()
    merged_slices: tuple[str, ...] = ()
    conflicts: tuple[SliceConflict, ...] = ()
    error: str | None = None


def validate_slice_id(raw: str) -> str:
    clean = (raw or "").strip().lower()
    if not _SLICE_ID_RE.fullmatch(clean):
        raise SliceWorktreeError(f"Invalid Swarm slice id {raw!r}")
    return clean


def validate_session_id(raw: str) -> str:
    clean = (raw or "").strip()
    if not _SESSION_ID_RE.fullmatch(clean):
        raise SliceWorktreeError(f"Invalid Swarm workspace session id {raw!r}")
    return clean


def validate_branch_name(raw: str) -> str:
    clean = (raw or "").strip()
    if not _BRANCH_RE.fullmatch(clean) or ".." in clean or clean.endswith("/") or "//" in clean:
        raise SliceWorktreeError(f"Invalid Swarm slice branch name {raw!r}")
    return clean


def _path_within_allowed(path: str, allowed_paths: set[str]) -> bool:
    for allowed in allowed_paths:
        if path == allowed or path.startswith(allowed + "/"):
            return True
    return False


def _git_sync(cwd: Path, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    with tempfile.TemporaryDirectory(prefix="dotrix-git-home-") as tmp_home:
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": tmp_home,
            "LANG": "C.UTF-8",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
        return subprocess.run(
            [
                "git",
                "-c",
                "credential.helper=",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.autocrlf=false",
                "-c",
                "core.quotePath=false",
                *args,
            ],
            cwd=cwd,
            input=stdin,
            env=env,
            capture_output=True,
            check=False,
        )


async def _run_git(cwd: Path, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return await asyncio.to_thread(_git_sync, cwd, *args, stdin=stdin)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SliceWorktreeManager:
    """Host-owned manager allocating isolated git worktrees and merging slice diffs cleanly."""

    @staticmethod
    async def allocate_slice(
        spec: SliceWorkspaceSpec,
        *,
        base_repo: Path,
        worktrees_root: Path,
        initial_diff: str = "",
    ) -> Path:
        if spec.slice_id is None:
            raise SliceWorktreeError("SliceWorkspaceSpec.slice_id is required for isolated worktrees")
        session_id = validate_session_id(spec.session_id)
        slice_id = validate_slice_id(spec.slice_id)
        branch = validate_branch_name(spec.slice_branch) if spec.slice_branch else None

        root = worktrees_root.resolve()
        slice_dir = (root / session_id / slice_id).resolve()
        if not slice_dir.is_relative_to(root):
            raise SliceWorktreeError("Slice worktree path escaped worktrees_root")

        if (slice_dir / ".git").exists():
            probe = await _run_git(slice_dir, "rev-parse", "--is-inside-work-tree")
            if probe.returncode == 0 and probe.stdout.strip() == b"true":
                return slice_dir
            shutil.rmtree(slice_dir, ignore_errors=True)
            await _run_git(base_repo, "worktree", "prune")

        slice_dir.parent.mkdir(parents=True, exist_ok=True)
        start_ref = (spec.checkout.base_commit or "HEAD").strip() or "HEAD"
        if branch is not None:
            res = await _run_git(base_repo, "worktree", "add", "-B", branch, str(slice_dir), start_ref)
        else:
            res = await _run_git(base_repo, "worktree", "add", "--detach", str(slice_dir), start_ref)
        if res.returncode != 0:
            err = res.stderr.decode("utf-8", errors="replace").strip()
            raise SliceWorktreeError(err or f"git worktree add failed for slice {slice_id}")

        if initial_diff.strip():
            ap = await _run_git(
                slice_dir,
                "apply",
                "--whitespace=nowarn",
                "-",
                stdin=initial_diff.encode("utf-8"),
            )
            if ap.returncode != 0:
                err = ap.stderr.decode("utf-8", errors="replace").strip()
                raise SliceWorktreeError(f"Couldn't seed slice {slice_id}: {err or 'git apply failed'}")

        return slice_dir

    @staticmethod
    async def capture_slice_diff(
        slice_id: str,
        slice_dir: Path,
        *,
        branch_name: str | None = None,
        allowed_paths: set[str] | None = None,
    ) -> SliceDiffResult:
        clean_id = validate_slice_id(slice_id)
        res = await execute_repo_command_in_dir(
            slice_dir,
            RepoWorkspaceCommand(command_id=f"slice-diff-{clean_id}", op="diff"),
        )
        if not res.ok:
            raise SliceWorktreeError(res.error or f"Failed capturing diff for slice {clean_id}")

        disallowed: list[str] = []
        for item in res.files:
            try:
                norm = validate_repo_path(item.path)
            except RepoPathError as exc:
                raise SliceWorktreeError(f"Slice {clean_id} touched forbidden path {item.path}: {exc}") from exc
            if allowed_paths is not None and not _path_within_allowed(norm, allowed_paths):
                disallowed.append(norm)

        if disallowed:
            raise SliceWorktreeError(
                f"Slice {clean_id} modified paths outside owned_paths {sorted(allowed_paths or ())}: {sorted(disallowed)}"
            )

        return SliceDiffResult(
            slice_id=clean_id,
            branch_name=branch_name,
            diff_text=res.diff,
            files=res.files,
            diff_sha256=_sha256_text(res.diff),
        )

    @staticmethod
    async def merge_slices(
        base_repo: Path,
        slices: Sequence[SliceDiffResult],
        *,
        base_commit: str | None = None,
        existing_diff: str = "",
    ) -> MergeBackResult:
        seen_paths: dict[str, str] = {}
        collisions: dict[str, set[str]] = {}
        for item in slices:
            for f in item.files:
                try:
                    norm = validate_repo_path(f.path)
                except RepoPathError as exc:
                    return MergeBackResult(
                        ok=False,
                        conflicts=(SliceConflict(slice_id=item.slice_id, reason=str(exc), paths=(f.path,)),),
                        error=str(exc),
                    )
                prev = seen_paths.get(norm)
                if prev is not None and prev != item.slice_id:
                    collisions.setdefault(item.slice_id, set()).add(norm)
                    collisions.setdefault(prev, set()).add(norm)
                else:
                    seen_paths[norm] = item.slice_id

        if collisions:
            conflicts = tuple(
                SliceConflict(
                    slice_id=sid,
                    reason=f"Overlapping changes on {', '.join(sorted(paths))}",
                    paths=tuple(sorted(paths)),
                )
                for sid, paths in sorted(collisions.items())
            )
            return MergeBackResult(
                ok=False,
                conflicts=conflicts,
                error="Swarm slices touched overlapping files",
            )

        staging_parent = Path(tempfile.mkdtemp(prefix="dotrix-swarm-merge-"))
        staging_dir = staging_parent / "work"
        ref = (base_commit or "HEAD").strip() or "HEAD"
        added = await _run_git(base_repo, "worktree", "add", "--detach", str(staging_dir), ref)
        if added.returncode != 0:
            shutil.rmtree(staging_parent, ignore_errors=True)
            err = added.stderr.decode("utf-8", errors="replace").strip()
            return MergeBackResult(ok=False, error=err or "Failed to prepare merge staging worktree")

        try:
            if existing_diff.strip():
                base_ap = await _run_git(
                    staging_dir,
                    "apply",
                    "--whitespace=nowarn",
                    "-",
                    stdin=existing_diff.encode("utf-8"),
                )
                if base_ap.returncode != 0:
                    err = base_ap.stderr.decode("utf-8", errors="replace").strip()
                    return MergeBackResult(ok=False, error=f"Couldn't replay thread diff before merge: {err}")

            merged_ids: list[str] = []
            for item in slices:
                if not item.diff_text.strip():
                    merged_ids.append(item.slice_id)
                    continue
                patch_bytes = item.diff_text.encode("utf-8")
                chk = await _run_git(staging_dir, "apply", "--check", "--whitespace=nowarn", "-", stdin=patch_bytes)
                if chk.returncode != 0:
                    err = chk.stderr.decode("utf-8", errors="replace").strip()
                    return MergeBackResult(
                        ok=False,
                        conflicts=(
                            SliceConflict(
                                slice_id=item.slice_id,
                                reason=err or "Patch conflicts with workspace baseline",
                                paths=tuple(f.path for f in item.files),
                            ),
                        ),
                        error=f"Merge conflict in @{item.slice_id}",
                    )
                ap = await _run_git(staging_dir, "apply", "--whitespace=nowarn", "-", stdin=patch_bytes)
                if ap.returncode != 0:
                    err = ap.stderr.decode("utf-8", errors="replace").strip()
                    return MergeBackResult(
                        ok=False,
                        conflicts=(
                            SliceConflict(
                                slice_id=item.slice_id,
                                reason=err or "Patch apply failed",
                                paths=tuple(f.path for f in item.files),
                            ),
                        ),
                        error=f"Merge conflict in @{item.slice_id}",
                    )
                merged_ids.append(item.slice_id)

            combined = await execute_repo_command_in_dir(
                staging_dir,
                RepoWorkspaceCommand(command_id="swarm-merged-diff", op="diff"),
            )
            if not combined.ok:
                return MergeBackResult(ok=False, error=combined.error or "Failed reading merged diff")
            return MergeBackResult(
                ok=True,
                merged_diff=combined.diff,
                files=combined.files,
                merged_slices=tuple(merged_ids),
            )
        finally:
            await _run_git(base_repo, "worktree", "remove", "--force", str(staging_dir))
            shutil.rmtree(staging_parent, ignore_errors=True)
            await _run_git(base_repo, "worktree", "prune")

    @staticmethod
    async def revert_paths(slice_dir: Path, paths: Sequence[str]) -> None:
        clean = [validate_repo_path(p) for p in paths if p]
        if not clean:
            return
        await _run_git(slice_dir, "checkout", "HEAD", "--", *clean)
        await _run_git(slice_dir, "clean", "-fd", "--", *clean)

    @staticmethod
    async def cleanup_slice(
        base_repo: Path,
        slice_dir: Path,
        *,
        branch_name: str | None = None,
    ) -> None:
        if slice_dir.exists():
            await _run_git(base_repo, "worktree", "remove", "--force", str(slice_dir))
            if slice_dir.exists():
                shutil.rmtree(slice_dir, ignore_errors=True)
        await _run_git(base_repo, "worktree", "prune")
        if branch_name:
            await _run_git(base_repo, "branch", "-D", branch_name)

    @staticmethod
    async def cleanup_session(
        base_repo: Path,
        worktrees_root: Path,
        session_id: str,
        *,
        branch_names: Sequence[str] = (),
    ) -> None:
        clean_session = validate_session_id(session_id)
        session_dir = (worktrees_root.resolve() / clean_session).resolve()
        if session_dir.is_relative_to(worktrees_root.resolve()) and session_dir.exists():
            for child in list(session_dir.iterdir()):
                if child.is_dir():
                    await SliceWorktreeManager.cleanup_slice(base_repo, child)
            shutil.rmtree(session_dir, ignore_errors=True)
        await _run_git(base_repo, "worktree", "prune")
        for branch in branch_names:
            if branch:
                await _run_git(base_repo, "branch", "-D", branch)


__all__ = [
    "MergeBackResult",
    "SliceConflict",
    "SliceDiffResult",
    "SliceWorktreeError",
    "SliceWorktreeManager",
    "validate_branch_name",
    "validate_session_id",
    "validate_slice_id",
]
