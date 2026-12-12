"""Run official fx on the worker with repository tools bound to the admitted sandbox."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from dotrix_engine.runtimes import AgentRuntimeConfig, FxAcpRuntime, RuntimeToolError
from dotrix_engine.runtimes.fx_acp import select_hosted_fx_binary
from dotrix_engine.runtimes.repository import repository_tools
from dotrix_execution.engines.fx import EFFORT_NAMES, FX_EFFORT, FX_KEY_HEADERS, FX_PROTOCOLS, Fx
from dotrix_execution.providers.base import ExecResult, LineHandler, SandboxSession
from dotrix_execution.repo_workspace import execute_repo_command_in_sandbox


async def run_upstream(
    box: SandboxSession, tool: Fx, *, binary: str, model: str, key: str, task: str,
    instructions: str, bundle: bytes | None, timeout: float, cancel: asyncio.Event,
    authorize: Callable[[], Awaitable[None]], save: Callable[[bytes], Awaitable[None]],
    on_line: LineHandler, effort: str | None = None,
) -> ExecResult:
    if not Path(binary).is_absolute():
        raise ValueError("The official executable path must be absolute")
    selected = select_hosted_fx_binary(
        existing_bundle=bundle, current_bin="", upstream_bin=binary, upstream_for_new=True,
    )
    if not selected:
        raise RuntimeError("The cloud coding session belongs to a different runtime")

    async def emit(kind: str, **fields):
        await on_line(json.dumps({"type": kind, **fields}))

    async def events(event):
        if event.type == "text_delta":
            await emit("delta", text=event.text)
        elif event.type == "tool_start" and event.tool:
            await emit("tool", name=event.tool)

    lock = asyncio.Lock()

    async def execute(command):
        async with lock:
            if cancel.is_set():
                raise RuntimeToolError("The coding turn was stopped")
            try:
                await authorize()
            except Exception:
                cancel.set()
                raise
            return await execute_repo_command_in_sandbox(box, command, cancel=cancel)

    effort_payload = FX_EFFORT.get(tool.provider)
    runtime = await FxAcpRuntime.create(
        AgentRuntimeConfig("kai", instructions, repository_tools(execute, key)),
        model=model, base_url=tool._base_url(), api_key=key, fx_bin=selected, session_bundle=bundle,
        protocol=FX_PROTOCOLS.get(tool.provider, "openai-chat-completions"),
        key_header=FX_KEY_HEADERS.get(tool.provider), effort=effort,
        efforts={level: effort_payload(level) for level in EFFORT_NAMES} if effort_payload else None,
    )
    async def stop():
        await cancel.wait()
        await runtime.cancel()

    stopper = asyncio.create_task(stop())
    try:
        if cancel.is_set():
            return ExecResult(code=None, stdout="", stderr="", cancelled=True)
        await emit("started", resumed=runtime.resumed, model=model, profileDigest=runtime.profile_digest)
        try:
            async with asyncio.timeout(timeout):
                result = await runtime.prompt(task, on_event=events)
        except TimeoutError:
            cancel.set()
            return ExecResult(code=None, stdout="", stderr="", timed_out=True)
        if cancel.is_set() or result.turn.stop_reason == "cancelled":
            return ExecResult(code=None, stdout="", stderr="", cancelled=True)
        if result.turn.stop_reason != "end_turn":
            return ExecResult(code=1, stdout="", stderr="The model did not complete the coding turn")
        await authorize()
        await save(result.session_bundle)
        if result.turn.text:
            await emit("text", text=result.turn.text)
        await emit("done", final=result.turn.text, stopReason="end_turn", usage=result.turn.usage)
        return ExecResult(code=0, stdout="", stderr="")
    finally:
        cancel.set()
        stopper.cancel()
        await asyncio.gather(stopper, return_exceptions=True)
        async with lock:
            pass
        await runtime.close()
