"""Official fx local Code driver, with repository access through the runner's sandbox."""
from __future__ import annotations

import asyncio
import os
import signal
import tempfile
from collections.abc import Mapping
from pathlib import Path

from dotrix_engine.repo_workspace import (
    execute_repo_command_in_dir,
    run_bounded_command,
)
from dotrix_engine.runtimes import AgentRuntimeConfig, FxAcpRuntime, RuntimeToolError
from dotrix_engine.runtimes.fx_acp import select_hosted_fx_binary
from dotrix_engine.runtimes.repository import repository_tools

from .fx_local import emit, split_contract
from .fx_native import build_command_sandbox_argv, connection

BUNDLE_NAME = "kunl-upstream.bundle"
CANDIDATE_ENV = "DOTRIX_LOCAL_FX_UPSTREAM_BIN"
KUNL_CANDIDATE_ENV = "KUNL_LOCAL_FX_UPSTREAM_BIN"


def candidate_binary(environ: Mapping[str, str] | None = None) -> str | None:
    """Return the configured upstream fx binary path, preferring `KUNL_*` over `DOTRIX_*`."""
    source = os.environ if environ is None else environ
    return source.get(KUNL_CANDIDATE_ENV) or source.get(CANDIDATE_ENV) or None


async def run(profile: Path, binary: str, *, resume: bool, pinned_digest: str | None, brief: str) -> int:
    root = Path.cwd().resolve()
    journal = profile / ".fx" / "sessions" / BUNDLE_NAME
    cancel = asyncio.Event()
    lock = asyncio.Lock()
    task, contract = split_contract(brief)
    instructions = contract or "Use the authorized repository tools to complete the coding task."
    loop = asyncio.get_running_loop()
    signals = (signal.SIGINT, signal.SIGTERM)
    try:
        if not Path(binary).is_absolute() or resume != journal.is_file():
            raise ValueError("The requested local runtime does not match the session")
        bundle = journal.read_bytes() if resume else None
        selected = select_hosted_fx_binary(
            existing_bundle=bundle, current_bin="", upstream_bin=binary, upstream_for_new=True,
        )
        if not selected:
            raise ValueError("The saved coding session belongs to a different runtime")
        endpoint, key, model = connection(profile, dict(os.environ))

        async def shell(argv, *, cwd, env, timeout, cancel):
            with tempfile.TemporaryDirectory(prefix="dotrix-repo-shell-") as scratch:
                sandbox = build_command_sandbox_argv(cwd, argv[-1], Path(scratch))
                return await run_bounded_command(
                    sandbox, cwd=cwd, env={**env, "HOME": scratch, "TMPDIR": scratch},
                    timeout=timeout, cancel=cancel,
                )

        # Check the actual OS boundary before the model sees any repository tools.
        checked = await shell(
            ["true"], cwd=root, env={"PATH": os.defpath}, timeout=5, cancel=cancel,
        )
        if checked.code != 0 or checked.timed_out or checked.cancelled:
            raise RuntimeError("The local command sandbox is unavailable")

        async def execute(command):
            async with lock:
                if cancel.is_set():
                    raise RuntimeToolError("The coding turn was stopped")
                return await execute_repo_command_in_dir(root, command, cancel=cancel, exec_runner=shell)

        config = AgentRuntimeConfig("kai", instructions, repository_tools(execute, key))

        async def events(event):
            if event.type == "text_delta":
                emit("delta", text=event.text)
            elif event.type == "tool_start" and event.tool:
                emit("tool", name=event.tool)

        for sig in signals:
            loop.add_signal_handler(sig, cancel.set)
        runtime = await FxAcpRuntime.create(
            config, model=model, base_url=endpoint, api_key=key, fx_bin=selected, session_bundle=bundle,
        )
        try:
            if pinned_digest and pinned_digest != runtime.profile_digest:
                raise ValueError("The saved coding profile changed")
            if cancel.is_set():
                return 0

            async def stop():
                await cancel.wait()
                await runtime.cancel()

            watcher = asyncio.create_task(stop())
            try:
                output = await runtime.prompt(task, on_event=events)
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
                cancel.set()
                async with lock:
                    pass

            journal.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=journal.parent, delete=False) as staged:
                staged_path = Path(staged.name)
                try:
                    staged.write(output.session_bundle)
                    staged.close()
                    staged_path.replace(journal)
                finally:
                    staged_path.unlink(missing_ok=True)
            emit("started", profileDigest=output.profile_digest)
            if output.turn.text:
                emit("text", text=output.turn.text)
            emit("done", final=output.turn.text, usage=output.turn.usage, stopReason=output.turn.stop_reason)
            return 0 if output.turn.stop_reason in {"end_turn", "cancelled"} else 1
        finally:
            await runtime.close()
    except (OSError, ValueError, RuntimeError):
        emit("error", message="Could not complete the isolated local coding turn")
        return 1
    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)
