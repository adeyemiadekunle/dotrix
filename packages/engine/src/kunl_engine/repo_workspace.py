"""Pure repository workspace guardrails, command schemas, and bounded local/worktree executor."""
from __future__ import annotations

import asyncio
import base64
import difflib
import hashlib
import os
import posixpath
import signal
import subprocess
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any, Literal

MAX_REPO_FILE_BYTES = 512 * 1024
MAX_REPO_DIFF_BYTES = 4 * 1024 * 1024
MAX_COMMAND_OUTPUT_BYTES = 256 * 1024
MAX_REPO_LIST_FILES = 1000
MAX_PATH_LEN = 240
MIN_SECRET_LEAK_LEN = 16

CI_CONFIG_FILES = frozenset({
    ".gitlab-ci.yml",
    ".travis.yml",
    "azure-pipelines.yml",
    "bitbucket-pipelines.yml",
    "Jenkinsfile",
    ".drone.yml",
    ".woodpecker.yml",
    "appveyor.yml",
    ".appveyor.yml",
    "cloudbuild.yaml",
    "buildspec.yml",
    ".cirrus.yml",
    "codemagic.yaml",
    "bitrise.yml",
    "wercker.yml",
})
CI_CONFIG_DIRS = frozenset({
    ".github",
    ".circleci",
    ".buildkite",
    ".gitlab",
    ".woodpecker",
    ".azure-pipelines",
    ".semaphore",
    ".tekton",
    ".harness",
    ".gitea",
    ".forgejo",
})
CI_SENSITIVE_PATTERNS = (
    "package.json",
    ".npmrc",
    ".yarnrc*",
    "Makefile",
    "*.mk",
    "justfile",
    "Taskfile.yml",
    "Rakefile",
    "conftest.py",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "tox.ini",
    "noxfile.py",
    ".pre-commit-config.yaml",
    "Dockerfile*",
    "*.dockerfile",
    "docker-compose*.yml",
    "compose*.yml",
    "build.gradle*",
    "settings.gradle*",
    "pom.xml",
    "build.rs",
    "Cargo.toml",
    "go.mod",
    "Gemfile",
    ".husky",
    "lefthook.yml",
    "vitest.config.*",
    "jest.config.*",
    "playwright.config.*",
    "pytest.ini",
)

_CI_CONFIG_FILES_LOWER = frozenset(name.lower() for name in CI_CONFIG_FILES)
_CI_CONFIG_DIRS_LOWER = frozenset(name.lower() for name in CI_CONFIG_DIRS)
_CI_SENSITIVE_LOWER = tuple(pattern.lower() for pattern in CI_SENSITIVE_PATTERNS)


class RepoPathError(ValueError):
    """Raised when a repository path escapes the workspace or targets a forbidden path."""


def validate_repo_path(raw: str) -> str:
    """Validate and normalize a relative POSIX repository path, rejecting traversal, git internals, and CI config."""
    if not isinstance(raw, str):
        raise RepoPathError("Path must be a string")
    if not raw or raw != raw.strip():
        raise RepoPathError("Path must be nonempty without surrounding whitespace")
    if "\\" in raw:
        raise RepoPathError("Backslashes are not allowed in repository paths")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise RepoPathError("Control characters are not allowed in repository paths")
    if raw.startswith("/"):
        raise RepoPathError("Absolute paths are not allowed in repository workspaces")
    if len(raw) > MAX_PATH_LEN:
        raise RepoPathError(f"Path exceeds {MAX_PATH_LEN} characters")
    raw_parts = raw.split("/")
    if any(not part or part in (".", "..") for part in raw_parts):
        raise RepoPathError("Path traversal ('..') or empty segment is not allowed")
    normalized = posixpath.normpath(raw).lstrip("/")
    if not normalized or normalized == ".":
        raise RepoPathError("Repository path must name a file")
    if len(normalized) > MAX_PATH_LEN:
        raise RepoPathError(f"Path exceeds {MAX_PATH_LEN} characters")
    parts = PurePosixPath(normalized).parts
    lower_parts = tuple(part.lower() for part in parts)
    if ".dotrix" in lower_parts:
        raise RepoPathError(f"{normalized}: .dotrix/ stays on the platform, never in a code repo")
    if ".git" in lower_parts:
        raise RepoPathError(f"{normalized}: git's own folder is forbidden")
    if lower_parts and (lower_parts[0] in _CI_CONFIG_DIRS_LOWER or normalized.lower() in _CI_CONFIG_FILES_LOWER):
        raise RepoPathError(f"{normalized}: CI configuration isn't changed by coding turns")
    return normalized


def _validate_prefix(raw: str) -> str:
    if not raw:
        return ""
    trimmed = raw.rstrip("/")
    if not trimmed:
        raise RepoPathError("Root prefix '/' is not allowed")
    return validate_repo_path(trimmed)


def is_ci_sensitive_path(path: str) -> bool:
    """Return True when `path` matches a build/test config file that CI executes."""
    try:
        normalized = validate_repo_path(path)
    except RepoPathError:
        return False
    lower_parts = tuple(part.lower() for part in PurePosixPath(normalized).parts)
    return any(fnmatch(part, pattern) for part in lower_parts for pattern in _CI_SENSITIVE_LOWER)


def contains_secret_leak(secret: str | None, *texts: bytes | str | None) -> bool:
    """Return True when `secret` (raw or base64-encoded) appears in any text payload."""
    if not secret or len(secret) < MIN_SECRET_LEAK_LEN:
        return False
    raw = secret.encode("utf-8")
    forms = {
        raw,
        base64.b64encode(raw),
        base64.urlsafe_b64encode(raw),
        base64.b64encode(raw).rstrip(b"="),
        base64.urlsafe_b64encode(raw).rstrip(b"="),
    }
    for text in texts:
        if not text:
            continue
        data = text.encode("utf-8", errors="replace") if isinstance(text, str) else text
        if any(form in data for form in forms):
            return True
    return False


@dataclass(frozen=True, slots=True)
class RepoDiffFile:
    """Summary of one file changed in the repository workspace."""

    path: str
    status: Literal["added", "modified", "deleted"]
    additions: int = 0
    deletions: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "status": self.status,
            "additions": self.additions,
            "deletions": self.deletions,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> RepoDiffFile:
        status = str(raw.get("status") or "modified")
        if status not in ("added", "modified", "deleted"):
            status = "modified"
        return cls(
            path=str(raw.get("path") or ""),
            status=status,  # type: ignore[arg-type]
            additions=int(raw.get("additions") or 0),
            deletions=int(raw.get("deletions") or 0),
        )


@dataclass(frozen=True, slots=True)
class CommandExecResult:
    """Bounded result from running a command subprocess."""

    code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False


@dataclass(frozen=True, slots=True)
class RepoWorkspaceCommand:
    """Typed command transported to a Cloud sandbox or Local runner worktree."""

    command_id: str
    op: Literal["list", "read", "patch", "diff", "exec"]
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "op": self.op,
            "payload": dict(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> RepoWorkspaceCommand:
        op = str(raw.get("op") or "diff")
        if op not in ("list", "read", "patch", "diff", "exec"):
            raise ValueError(f"Unsupported repo workspace command op: {op!r}")
        payload = raw.get("payload")
        return cls(
            command_id=str(raw.get("command_id") or ""),
            op=op,  # type: ignore[arg-type]
            payload=dict(payload) if isinstance(payload, dict) else {},
        )


@dataclass(frozen=True, slots=True)
class RepoWorkspaceResult:
    """Structured result returned by a Cloud or Local repository workspace command."""

    ok: bool
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    diff: str = ""
    files: tuple[RepoDiffFile, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)
    timed_out: bool = False
    cancelled: bool = False
    error: str | None = None
    snapshot_collected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "diff": self.diff,
            "files": [f.to_dict() for f in self.files],
            "data": dict(self.data),
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "error": self.error,
            "snapshot_collected": self.snapshot_collected,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> RepoWorkspaceResult:
        raw_files = raw.get("files") or ()
        files = tuple(RepoDiffFile.from_dict(item) for item in raw_files if isinstance(item, dict))
        raw_data = raw.get("data")
        exit_code = raw.get("exit_code")
        return cls(
            ok=bool(raw.get("ok", False)),
            exit_code=int(exit_code) if exit_code is not None else None,
            stdout=str(raw.get("stdout") or ""),
            stderr=str(raw.get("stderr") or ""),
            diff=str(raw.get("diff") or ""),
            files=files,
            data=dict(raw_data) if isinstance(raw_data, dict) else {},
            timed_out=bool(raw.get("timed_out", False)),
            cancelled=bool(raw.get("cancelled", False)),
            error=str(raw["error"]) if raw.get("error") is not None else None,
            snapshot_collected=raw.get("snapshot_collected") is True,
        )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _truncate_text(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text
    suffix = "\n... [output truncated]"
    budget = max(0, max_bytes - len(suffix.encode("utf-8")))
    return encoded[:budget].decode("utf-8", errors="ignore") + suffix


def _kill_process_group(process: asyncio.subprocess.Process) -> None:
    killpg = getattr(os, "killpg", None)
    try:
        if killpg is None:
            raise ProcessLookupError
        killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            process.kill()
        except ProcessLookupError:
            pass


async def run_bounded_command(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: float,
    cancel: asyncio.Event | None = None,
    max_output_bytes: int = MAX_COMMAND_OUTPUT_BYTES,
) -> CommandExecResult:
    """Run an isolated command with timeout and `cancel` termination and bounded stdout/stderr."""
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd,
            env=env,
            start_new_session=True,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=2 * 1024 * 1024,
        )
    except NotImplementedError:
        done = await asyncio.to_thread(
            subprocess.run,
            argv,
            cwd=cwd,
            env=env,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return CommandExecResult(
            code=done.returncode,
            stdout=_truncate_text(done.stdout.decode("utf-8", errors="replace"), max_output_bytes),
            stderr=_truncate_text(done.stderr.decode("utf-8", errors="replace"), max_output_bytes),
        )

    assert process.stdout is not None and process.stderr is not None
    out_buf = bytearray()
    err_buf = bytearray()
    out_truncated = False
    err_truncated = False

    async def _pump(stream: asyncio.StreamReader, buf: bytearray, flag_setter: Callable[[], None]) -> None:
        while chunk := await stream.read(16384):
            room = max_output_bytes - len(buf)
            if room > 0:
                buf.extend(chunk[:room])
            if len(chunk) > room:
                flag_setter()

    def _mark_out() -> None:
        nonlocal out_truncated
        out_truncated = True

    def _mark_err() -> None:
        nonlocal err_truncated
        err_truncated = True

    work = asyncio.gather(
        _pump(process.stdout, out_buf, _mark_out),
        _pump(process.stderr, err_buf, _mark_err),
        process.wait(),
    )
    waiters: set[asyncio.Future[Any]] = {asyncio.ensure_future(work)}
    stopper = asyncio.ensure_future(cancel.wait()) if cancel is not None else None
    if stopper is not None:
        waiters.add(stopper)

    done, _ = await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    timed_out = not done
    cancelled = stopper is not None and stopper in done
    if timed_out or cancelled:
        _kill_process_group(process)
        work.cancel()
        await asyncio.gather(work, return_exceptions=True)
    if stopper is not None:
        stopper.cancel()
    if not (timed_out or cancelled):
        await work

    stdout = out_buf.decode("utf-8", errors="replace")
    stderr = err_buf.decode("utf-8", errors="replace")
    if out_truncated:
        stdout += "\n... [output truncated]"
    if err_truncated:
        stderr += "\n... [output truncated]"
    return CommandExecResult(
        code=None if (timed_out or cancelled) else process.returncode,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        cancelled=cancelled,
    )


def _resolve_contained(root: Path, rel_path: str) -> Path:
    root_resolved = root.resolve()
    candidate = root / rel_path
    # Walk existing parent segments to reject symlinks pointing outside root.
    probe = candidate
    while True:
        if probe.is_symlink():
            target = probe.resolve()
            if not target.is_relative_to(root_resolved):
                raise RepoPathError(f"{rel_path}: symlink resolves outside repository root")
        if probe == root or probe.parent == probe:
            break
        probe = probe.parent
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root_resolved):
        raise RepoPathError(f"{rel_path}: resolves outside repository root")
    return candidate


def _git_cmd(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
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
        cwd=root,
        env={
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": "/tmp",
            "LANG": "C.UTF-8",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        },
        capture_output=True,
        check=False,
    )


def _untracked_diff(path: str, content: str) -> tuple[str, RepoDiffFile]:
    lines = content.splitlines()
    header = [f"diff --git a/{path} b/{path}", "new file mode 100644"]
    body = list(difflib.unified_diff([], lines, fromfile="/dev/null", tofile=f"b/{path}", lineterm=""))
    if not body:
        body = ["--- /dev/null", f"+++ b/{path}"]
    if content and not content.endswith("\n"):
        body.append("\\ No newline at end of file")
    additions = sum(1 for line in body[2:] if line.startswith("+") and not line.startswith("+++"))
    return "\n".join([*header, *body]) + "\n", RepoDiffFile(
        path=path, status="added", additions=additions, deletions=0
    )


def _collect_git_diff(root: Path, *, path_filter: str | None = None) -> tuple[str, tuple[RepoDiffFile, ...]]:
    """Compute unified diff and per-file stats vs HEAD (plus untracked non-ignored files)."""
    has_head = _git_cmd(root, "rev-parse", "--verify", "HEAD").returncode == 0
    diff_chunks: list[str] = []
    summaries: list[RepoDiffFile] = []

    if has_head:
        args = ["diff", "--no-renames", "HEAD", "--"]
        if path_filter is not None:
            args.append(path_filter)
        diff_res = _git_cmd(root, *args)
        tracked_diff = diff_res.stdout.decode("utf-8", errors="replace")
        if tracked_diff:
            diff_chunks.append(tracked_diff if tracked_diff.endswith("\n") else tracked_diff + "\n")

        status_res = _git_cmd(root, "diff", "--no-renames", "--name-status", "HEAD", "--")
        status_map: dict[str, Literal["added", "modified", "deleted"]] = {}
        for line in status_res.stdout.decode("utf-8", errors="replace").splitlines():
            if "\t" not in line:
                continue
            code, p = line.split("\t", 1)
            if path_filter is not None and p != path_filter:
                continue
            if code.startswith("A"):
                status_map[p] = "added"
            elif code.startswith("D"):
                status_map[p] = "deleted"
            else:
                status_map[p] = "modified"

        numstat_res = _git_cmd(root, "diff", "--no-renames", "--numstat", "HEAD", "--")
        seen_paths: set[str] = set()
        for line in numstat_res.stdout.decode("utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            add_s, del_s, p = parts[0], parts[1], parts[2]
            if path_filter is not None and p != path_filter:
                continue
            seen_paths.add(p)
            additions = int(add_s) if add_s.isdigit() else 0
            deletions = int(del_s) if del_s.isdigit() else 0
            summaries.append(
                RepoDiffFile(
                    path=p,
                    status=status_map.get(p, "modified"),
                    additions=additions,
                    deletions=deletions,
                )
            )
        for p, st in status_map.items():
            if p not in seen_paths:
                summaries.append(RepoDiffFile(path=p, status=st))

    untracked_args = ["ls-files", "--others", "--exclude-standard", "-z", "--"]
    if path_filter is not None:
        untracked_args.append(path_filter)
    untracked_res = _git_cmd(root, *untracked_args)
    untracked_paths = [
        item.decode("utf-8", errors="replace")
        for item in untracked_res.stdout.split(b"\x00")
        if item
    ]
    for p in sorted(untracked_paths):
        full = root / p
        if full.is_symlink() or not full.is_file():
            continue
        raw = full.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        chunk, info = _untracked_diff(p, text)
        diff_chunks.append(chunk)
        summaries.append(info)

    summaries.sort(key=lambda item: item.path)
    diff_text = "".join(diff_chunks)
    if len(diff_text.encode("utf-8")) > MAX_REPO_DIFF_BYTES:
        raise ValueError(f"Repository diff exceeds {MAX_REPO_DIFF_BYTES} bytes")
    return diff_text, tuple(summaries)


def _list_repo_files(root: Path, prefix: str = "") -> tuple[list[str], bool]:
    norm_prefix = _validate_prefix(prefix)
    root_resolved = root.resolve()
    files: list[str] = []
    truncated = False
    for folder, dirs, names in os.walk(root_resolved):
        dirs[:] = sorted(d for d in dirs if d not in (".git", ".dotrix"))
        rel_dir = Path(folder).resolve().relative_to(root_resolved)
        for name in sorted(names):
            rel = (rel_dir / name).as_posix() if str(rel_dir) != "." else name
            if norm_prefix and rel != norm_prefix and not rel.startswith(f"{norm_prefix}/"):
                continue
            files.append(rel)
            if len(files) >= MAX_REPO_LIST_FILES:
                truncated = True
                return files, truncated
    return files, truncated


def _changed_paths_any(root: Path) -> list[str]:
    """Return every tracked or untracked modified/added/deleted path in the working tree."""
    res = _git_cmd(root, "status", "--porcelain=v1", "-z", "-uall")
    paths: list[str] = []
    tokens = res.stdout.split(b"\x00")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry or len(entry) < 4:
            continue
        code = entry[:2].decode("ascii", errors="replace")
        path = entry[3:].decode("utf-8", errors="replace")
        paths.append(path)
        if code.startswith("R") or code.startswith("C"):
            if i < len(tokens):
                i += 1
    return paths


async def execute_repo_command_in_dir(
    root: Path,
    command: RepoWorkspaceCommand,
    *,
    timeout_seconds: int = 120,
    cancel: asyncio.Event | None = None,
    exec_runner: Callable[..., Awaitable[Any]] | None = None,
) -> RepoWorkspaceResult:
    """Execute one bounded repository workspace command in `root` with zero model credentials."""
    try:
        op = command.op
        payload = command.payload

        if op == "list":
            prefix = str(payload.get("prefix") or "")
            files, truncated = await asyncio.to_thread(_list_repo_files, root, prefix)
            return RepoWorkspaceResult(ok=True, data={"files": files, "truncated": truncated})

        if op == "read":
            norm = validate_repo_path(str(payload.get("path") or ""))
            target = _resolve_contained(root, norm)
            if not target.is_file():
                return RepoWorkspaceResult(ok=False, error=f"File not found: {norm}")
            raw = target.read_bytes()
            if len(raw) > MAX_REPO_FILE_BYTES:
                return RepoWorkspaceResult(ok=False, error=f"File exceeds {MAX_REPO_FILE_BYTES} bytes: {norm}")
            full_text = raw.decode("utf-8")
            start_line = payload.get("start_line")
            end_line = payload.get("end_line")
            if start_line is not None or end_line is not None:
                lines = full_text.splitlines(keepends=True)
                start = max(1, int(start_line or 1))
                end = len(lines) if end_line is None else min(len(lines), int(end_line))
                content = "" if (start > end and lines) else "".join(lines[start - 1 : end])
            else:
                content = full_text
            return RepoWorkspaceResult(
                ok=True,
                data={
                    "path": norm,
                    "content": content,
                    "sha256": _sha256_bytes(raw),
                    "size_bytes": len(raw),
                },
            )

        if op == "patch":
            norm = validate_repo_path(str(payload.get("path") or ""))
            target = _resolve_contained(root, norm)
            delete = bool(payload.get("delete", False))
            content = payload.get("content")
            old_text = payload.get("old_text")
            new_text = payload.get("new_text")
            modes = int(content is not None) + int(old_text is not None or new_text is not None) + int(delete)
            if modes != 1 or ((old_text is None) != (new_text is None)):
                return RepoWorkspaceResult(
                    ok=False,
                    error="Provide exactly one of content, old_text+new_text, or delete=True",
                )

            if delete:
                if not target.is_file():
                    return RepoWorkspaceResult(ok=False, error=f"File not found: {norm}")
                target.unlink()
                meta = {"path": norm, "deleted": True}
            else:
                if content is not None:
                    updated_text = str(content)
                else:
                    if not target.is_file():
                        return RepoWorkspaceResult(ok=False, error=f"File not found: {norm}")
                    existing_text = target.read_text(encoding="utf-8")
                    count = existing_text.count(str(old_text))
                    if count == 0:
                        return RepoWorkspaceResult(ok=False, error=f"Target text not found in {norm}")
                    if count > 1:
                        return RepoWorkspaceResult(
                            ok=False,
                            error=f"Target text matched {count} times in {norm}; provide more context",
                        )
                    updated_text = existing_text.replace(str(old_text), str(new_text), 1)
                raw_out = updated_text.encode("utf-8")
                if len(raw_out) > MAX_REPO_FILE_BYTES:
                    return RepoWorkspaceResult(ok=False, error=f"Patched file exceeds {MAX_REPO_FILE_BYTES} bytes: {norm}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw_out)
                meta = {"path": norm, "sha256": _sha256_bytes(raw_out), "size_bytes": len(raw_out)}

            diff_text, diff_files = await asyncio.to_thread(_collect_git_diff, root)
            return RepoWorkspaceResult(ok=True, diff=diff_text, files=diff_files, data=meta)

        if op == "diff":
            path_arg = payload.get("path")
            path_filter = validate_repo_path(str(path_arg)) if path_arg else None
            diff_text, diff_files = await asyncio.to_thread(_collect_git_diff, root, path_filter=path_filter)
            return RepoWorkspaceResult(ok=True, diff=diff_text, files=diff_files)

        if op == "exec":
            cmd_str = str(payload.get("command") or "").strip()
            if not cmd_str:
                return RepoWorkspaceResult(ok=False, error="Command must be nonempty")
            clamped_timeout = max(1, min(300, int(payload.get("timeout_seconds") or timeout_seconds)))
            with tempfile.TemporaryDirectory(prefix="dotrix-exec-home-") as tmp_home:
                env = {
                    "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
                    "HOME": tmp_home,
                    "LANG": "C.UTF-8",
                    "NO_COLOR": "1",
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_CONFIG_SYSTEM": "/dev/null",
                }
                runner = exec_runner or run_bounded_command
                argv = ["/bin/sh", "-c", cmd_str]
                if exec_runner is not None:
                    res = await runner(argv, cwd=root, env=env, timeout=float(clamped_timeout), cancel=cancel)
                else:
                    res = await run_bounded_command(
                        argv,
                        cwd=root,
                        env=env,
                        timeout=float(clamped_timeout),
                        cancel=cancel,
                    )

            changed = await asyncio.to_thread(_changed_paths_any, root)
            for p in changed:
                try:
                    validate_repo_path(p)
                except RepoPathError as exc:
                    return RepoWorkspaceResult(
                        ok=False,
                        exit_code=res.code,
                        stdout=res.stdout,
                        stderr=res.stderr,
                        timed_out=bool(res.timed_out),
                        cancelled=bool(res.cancelled),
                        error=f"Sandbox rule violation: command modified forbidden path {p} ({exc})",
                    )

            diff_text, diff_files = await asyncio.to_thread(_collect_git_diff, root)
            return RepoWorkspaceResult(
                ok=(res.code == 0 and not res.timed_out and not res.cancelled),
                exit_code=res.code,
                stdout=res.stdout,
                stderr=res.stderr,
                diff=diff_text,
                files=diff_files,
                snapshot_collected=True,
                timed_out=bool(res.timed_out),
                cancelled=bool(res.cancelled),
                error=(
                    "Command cancelled"
                    if res.cancelled
                    else "Command timed out"
                    if res.timed_out
                    else (None if res.code == 0 else f"Command exited with status {res.code}")
                ),
            )

        return RepoWorkspaceResult(ok=False, error=f"Unsupported op: {op}")
    except (RepoPathError, UnicodeDecodeError, ValueError, OSError) as exc:
        return RepoWorkspaceResult(ok=False, error=str(exc))
