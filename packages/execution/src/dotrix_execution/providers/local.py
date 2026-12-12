"""Unisolated local directory sandbox provider for development."""
from __future__ import annotations

import asyncio
import os
import shutil
import stat
import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from dotrix_execution.engines import CodingTool

from .base import ExecResult, HostSecret, LineHandler, SandboxError, SandboxSession, run_process


def remove_tree(path: Path) -> None:
    """Delete a directory tree including read-only files such as Windows git pack objects."""
    if not path.exists():
        return

    def writable_then_retry(func: Callable[..., object], target: str, _exc: object) -> None:
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=writable_then_retry)
    else:
        shutil.rmtree(path, onerror=writable_then_retry)  # pragma: no cover


class LocalSession:
    def __init__(self, root: Path, env: dict[str, str]) -> None:
        self.root, self.env = root, env

    async def exec(
        self, argv: list[str], *, stdin: bytes | None = None, on_line: LineHandler | None = None,
        timeout: float, cancel: asyncio.Event | None = None,
    ) -> ExecResult:
        return await run_process(argv, cwd=self.root / "repo", env=self.env, stdin=stdin, on_line=on_line,
                                 timeout=timeout, cancel=cancel)

    async def close(self) -> None:
        await asyncio.to_thread(remove_tree, self.root)


class LocalSandbox:
    """No isolation: the agent runs as this machine's user, in a temporary copy of the repo, with
    only PATH, a scratch HOME, and the model key in its environment."""

    kind = "local"

    async def open(
        self, run_id: uuid.UUID, source: Path, tool: CodingTool, model_key: str, *, allow: list[str] | tuple = (),
        secrets: list[HostSecret] | tuple = (),
    ) -> SandboxSession:
        if secrets:
            raise SandboxError("The local sandbox can't keep host secrets out of the agent's reach")
        root = Path(tempfile.mkdtemp(prefix=f"dotrix-coding-{run_id.hex[:8]}-"))
        await asyncio.to_thread(shutil.copytree, source, root / "repo", symlinks=True)
        (root / "home").mkdir()
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(root / "home"), "LANG": "C.UTF-8",
               **tool.sandbox_env(model_key)}
        return LocalSession(root, env)

