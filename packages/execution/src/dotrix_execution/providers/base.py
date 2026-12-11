"""Shared sandbox provider contracts, streaming exec result, process runner, and archive helpers."""
from __future__ import annotations

import asyncio
import dataclasses
import io
import logging
import os
import signal
import subprocess
import tarfile
import threading
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dotrix_execution.engines import CodingTool


class HostSecret(Protocol):
    """Structural contract for host-injected secret metadata passed from backend."""

    name: str
    host: str
    port: int
    header: str
    prefix: str
    value: str
    stage: str
    @property
    def entry(self) -> str: ...

logger = logging.getLogger(__name__)

REPO_DIR = "/sandbox/repo"  # the repo's place in an OpenShell sandbox
CAPTURE_LIMIT = 8_000_000  # bytes of a command's output kept when it isn't streamed
STDERR_TAIL = 4_000
CLI_TIMEOUT = 300  # creating, uploading, deleting
EXEC_TIMED_OUT = 124  # `openshell sandbox exec --timeout` ran out (as coreutils' timeout)


class SandboxError(Exception):
    """The sandbox couldn't be set up or used; the message is safe to store and show."""


@dataclass(frozen=True)
class ExecResult:
    code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    raw: bytes = b""  # stdout exactly as the command wrote it (stdout is decoded with replacements)
    exit_confirmed: bool = True


LineHandler = Callable[[str], Awaitable[None]]


class SandboxSession(Protocol):
    async def exec(
        self, argv: list[str], *, stdin: bytes | None = None, on_line: LineHandler | None = None,
        timeout: float, cancel: asyncio.Event | None = None,
    ) -> ExecResult: ...
    async def close(self) -> None: ...


class CodingSandbox(Protocol):
    kind: str

    async def open(
        self, run_id: uuid.UUID, source: Path, tool: CodingTool, model_key: str, *, allow: list[str] | tuple = (),
        secrets: list[HostSecret] | tuple = (),
    ) -> SandboxSession:
        """A sandbox holding a copy of `source` (a folder named `repo`), where commands run in the
        repo, and `tool` can reach its model with `model_key`, and the `allow` hosts (owners' and admins'
        the network policy; exact, `*.domain`, either with :port) besides. Each of `secrets` (secrets.py) is added
        outside the sandbox to its host's requests; commands see a placeholder in its variable."""
        ...




async def run_process(
    argv: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None, stdin: bytes | None = None,
    on_line: LineHandler | None = None, timeout: float, cancel: asyncio.Event | None = None,
) -> ExecResult:
    """Run a command; stream its stdout a line at a time to `on_line`, or keep it (up to a limit).
    Killed (with its process group) on `timeout` or when `cancel` is set."""
    try:
        return await _run_async(argv, cwd=cwd, env=env, stdin=stdin, on_line=on_line, timeout=timeout, cancel=cancel)
    except NotImplementedError:
        # Windows' selector loop (the API and the worker use it there, for psycopg) can't start
        # subprocesses: the same, with threads reading the pipes.
        return await _run_threaded(argv, cwd=cwd, env=env, stdin=stdin, on_line=on_line, timeout=timeout,
                                   cancel=cancel)


async def _run_async(
    argv: list[str], *, cwd: Path | None, env: dict[str, str] | None, stdin: bytes | None,
    on_line: LineHandler | None, timeout: float, cancel: asyncio.Event | None,
) -> ExecResult:
    try:
        process = await asyncio.create_subprocess_exec(
            *argv, cwd=cwd, env=env, start_new_session=True,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=4_000_000,
        )
    except FileNotFoundError as exc:
        raise SandboxError(f"{argv[0]} isn't installed here") from exc
    assert process.stdout is not None and process.stderr is not None
    kept: list[bytes] = []
    size, truncated = 0, False
    err = bytearray()

    async def feed() -> None:
        if stdin is not None and process.stdin is not None:
            try:
                process.stdin.write(stdin)
                await process.stdin.drain()
            finally:
                process.stdin.close()

    async def read_out() -> None:
        nonlocal size, truncated
        async for raw in process.stdout:  # type: ignore[union-attr]
            if on_line is not None:
                await on_line(raw.decode(errors="replace"))
            elif size + len(raw) <= CAPTURE_LIMIT:
                kept.append(raw)
                size += len(raw)
            else:
                truncated = True

    async def read_err() -> None:
        async for raw in process.stderr:  # type: ignore[union-attr]
            err.extend(raw)
            del err[: max(0, len(err) - STDERR_TAIL)]

    work = asyncio.gather(feed(), read_out(), read_err(), process.wait())
    waiters: set[asyncio.Future] = {asyncio.ensure_future(work)}
    stopper = asyncio.ensure_future(cancel.wait()) if cancel is not None else None
    if stopper is not None:
        waiters.add(stopper)
    done, _ = await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    timed_out = not done
    cancelled = stopper is not None and stopper in done
    if timed_out or cancelled:
        _kill(process)
        work.cancel()
        await asyncio.gather(work, return_exceptions=True)  # (collects the cancellation)
    if stopper is not None:
        stopper.cancel()
    if not (timed_out or cancelled):
        await work  # raises what on_line raised
    return ExecResult(
        code=process.returncode, stdout=b"".join(kept).decode(errors="replace"),
        stderr=err.decode(errors="replace"), timed_out=timed_out, cancelled=cancelled, truncated=truncated,
        raw=b"".join(kept),
    )


async def _run_threaded(
    argv: list[str], *, cwd: Path | None, env: dict[str, str] | None, stdin: bytes | None,
    on_line: LineHandler | None, timeout: float, cancel: asyncio.Event | None,
) -> ExecResult:
    loop = asyncio.get_running_loop()
    try:
        process = subprocess.Popen(
            argv, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise SandboxError(f"{argv[0]} isn't installed here") from exc
    assert process.stdout is not None and process.stderr is not None
    lines: asyncio.Queue[bytes | None] = asyncio.Queue()
    err = bytearray()
    lock = threading.Lock()

    def pump_out() -> None:
        for raw in iter(process.stdout.readline, b""):  # type: ignore[union-attr]
            loop.call_soon_threadsafe(lines.put_nowait, raw)
        loop.call_soon_threadsafe(lines.put_nowait, None)

    def pump_err() -> None:
        for raw in iter(process.stderr.readline, b""):  # type: ignore[union-attr]
            with lock:
                err.extend(raw)
                del err[: max(0, len(err) - STDERR_TAIL)]

    def feed() -> None:
        try:
            process.stdin.write(stdin or b"")  # type: ignore[union-attr]
            process.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass

    for target in (pump_out, pump_err, *([feed] if stdin is not None else [])):
        threading.Thread(target=target, daemon=True).start()
    kept: list[bytes] = []
    size, truncated = 0, False

    async def consume() -> None:
        nonlocal size, truncated
        while (raw := await lines.get()) is not None:
            if on_line is not None:
                await on_line(raw.decode(errors="replace"))
            elif size + len(raw) <= CAPTURE_LIMIT:
                kept.append(raw)
                size += len(raw)
            else:
                truncated = True
        await asyncio.to_thread(process.wait)

    work = asyncio.ensure_future(consume())
    waiters: set[asyncio.Future] = {work}
    stopper = asyncio.ensure_future(cancel.wait()) if cancel is not None else None
    if stopper is not None:
        waiters.add(stopper)
    done, _ = await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    timed_out = not done
    cancelled = stopper is not None and stopper in done
    if timed_out or cancelled:
        process.kill()
        work.cancel()
        await asyncio.gather(work, return_exceptions=True)
        await asyncio.to_thread(process.wait)
    if stopper is not None:
        stopper.cancel()
    if not (timed_out or cancelled):
        await work  # raises what on_line raised
    with lock:
        stderr = err.decode(errors="replace")
    return ExecResult(code=process.returncode, stdout=b"".join(kept).decode(errors="replace"), stderr=stderr,
                      timed_out=timed_out, cancelled=cancelled, truncated=truncated, raw=b"".join(kept))


def _kill(process: asyncio.subprocess.Process) -> None:
    killpg = getattr(os, "killpg", None)  # not on Windows: there, the process alone
    try:
        if killpg is None:
            raise ProcessLookupError
        killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            process.kill()
        except ProcessLookupError:
            pass


# -- Stopping inside a sandbox ---------------------------------------------------------

TURN_PID = "/tmp/dotrix-turn.pid"  # the command a stoppable exec runs, so Stop can signal it in the sandbox
STOP_GRACE = 5.0  # seconds between SIGINT (finish cleanly) and SIGKILL
# Every process under the turn's, frozen as it's found (so none forks or is reparented away while the
# tree is read), then killed. POSIX sh and procps' pgrep, which the coding image and OpenShell have.
_KILL_TREE = (
    'p=$(cat {pid} 2>/dev/null) || exit 0; kill -STOP "$p" 2>/dev/null; all="$p"; level="$p"; '
    'while [ -n "$level" ]; do next=""; for q in $level; do '
    'for c in $(pgrep -P "$q" 2>/dev/null); do kill -STOP "$c" 2>/dev/null; next="$next $c"; done; done; '
    'all="$all $next"; level="$next"; done; kill -KILL $all 2>/dev/null; exit 0'
)

Exec = Callable[..., Awaitable[ExecResult]]


async def interruptible(
    run: Exec, argv: list[str], *, stdin: bytes | None, on_line: LineHandler | None, timeout: float,
    cancel: asyncio.Event | None,
) -> ExecResult:
    """Run `argv` in a sandbox (with `run`, an exec that goes through the sandbox's CLI) so that Stop
    reaches it there: interrupting the CLI client leaves the command running in the sandbox. On
    `cancel`, SIGINT inside (Claude Code ends its turn cleanly, with its final result), then SIGKILL
    to it and its children after a grace; on the time limit, SIGKILL inside too."""
    if cancel is None:
        return await run(argv, stdin=stdin, on_line=on_line, timeout=timeout, cancel=None)

    async def signal_inside(sig: str) -> None:
        # SIGINT goes to the engine alone, so it ends its turn cleanly. SIGKILL ends the whole tree it
        # started: a test runner or dev server under its shell tool, not just its direct children.
        script = f'p=$(cat {TURN_PID} 2>/dev/null) && kill -INT "$p"' if sig == "INT" else _KILL_TREE.format(pid=TURN_PID)
        try:
            await run(["sh", "-c", script], stdin=None, on_line=None, timeout=30, cancel=None)
        except SandboxError as exc:
            logger.warning("couldn't signal the sandbox (%s): %s", sig, exc)

    inner = asyncio.Event()  # stops the CLI client: only after the command inside has had its chance
    wrapped = ["sh", "-c", f'echo $$ > {TURN_PID}; exec "$@"', "sh", *argv]
    work = asyncio.ensure_future(run(wrapped, stdin=stdin, on_line=on_line, timeout=timeout, cancel=inner))
    stopper = asyncio.ensure_future(cancel.wait())
    done, _ = await asyncio.wait({work, stopper}, return_when=asyncio.FIRST_COMPLETED)
    if work in done:
        stopper.cancel()
        result = work.result()
        if result.timed_out:
            await signal_inside("KILL")
        return result
    await signal_inside("INT")
    try:
        result = await asyncio.wait_for(asyncio.shield(work), STOP_GRACE)
    except TimeoutError:
        await signal_inside("KILL")
        inner.set()
        result = await work
    return dataclasses.replace(result, cancelled=True)


# -- OpenShell -------------------------------------------------------------------------



# -- Docker Cloud's upload -------------------------------------------------------------


def _tar_of(source: Path) -> bytes:
    """`source` as a tar of one folder, `repo` (extracted by the sandbox's own user, so it owns it)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        tar.add(source, arcname="repo")
    return buffer.getvalue()


# -- Local (development) ---------------------------------------------------------------

