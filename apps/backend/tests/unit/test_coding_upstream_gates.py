"""Unit tests for Cloud Code official fx cutover gates (document 18)."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from kunl_backend.modules.execution.coding.upstream import run_upstream
from kunl_engine.runtimes import RuntimeToolError
from kunl_execution.engines.fx import Fx, FxProvider


def _anthropic_fx() -> Fx:
    return Fx(
        provider=FxProvider(
            name="anthropic",
            slug="anthropic",
            label="Anthropic",
            key_env="ANTHROPIC_API_KEY",
            api_host="api.anthropic.com",
            setting="anthropic",
        )
    )


@pytest.mark.asyncio
async def test_run_upstream_rejects_relative_binary_and_cross_runtime_bundle() -> None:
    box = MagicMock()
    tool = _anthropic_fx()
    cancel = asyncio.Event()
    authorize = AsyncMock()
    save = AsyncMock()
    on_line = AsyncMock()

    with pytest.raises(ValueError, match="absolute"):
        await run_upstream(
            box, tool, binary="bin/fx", model="claude-haiku-5-5", key="sk-ant-test",
            task="Fix bug", instructions="Do work", bundle=None, timeout=10,
            cancel=cancel, authorize=authorize, save=save, on_line=on_line,
        )

    with (
        patch("kunl_backend.modules.execution.coding.upstream.select_hosted_fx_binary", return_value=None),
        patch("kunl_backend.modules.execution.coding.upstream.FxAcpRuntime.create") as mock_create,
        pytest.raises(RuntimeError, match="different runtime"),
    ):
        await run_upstream(
            box, tool, binary="/opt/kunl/fx-upstream/fx", model="claude-haiku-5-5", key="sk-ant-test",
            task="Fix bug", instructions="Do work", bundle=b"legacy-bundle", timeout=10,
            cancel=cancel, authorize=authorize, save=save, on_line=on_line,
        )
    mock_create.assert_not_called()


@pytest.mark.asyncio
async def test_run_upstream_exposes_only_repository_tools_and_enforces_authorize_before_exec() -> None:
    box = MagicMock()
    tool = _anthropic_fx()
    cancel = asyncio.Event()
    authorize = AsyncMock()
    save = AsyncMock()
    lines: list[dict] = []

    async def on_line(raw: str) -> None:
        lines.append(json.loads(raw))

    captured_config = {}
    runtime = MagicMock()
    runtime.resumed = False
    runtime.profile_digest = "digest-1"
    runtime.cancel = AsyncMock()
    runtime.close = AsyncMock()

    async def fake_prompt(task: str, *, on_event):
        # Invoke the mediated repository command tool to verify authorize() runs before sandbox exec.
        exec_tool = next(t for t in captured_config["config"].tools if t.name == "repo_exec")
        await exec_tool.execute_scoped({"command": "pytest"}, SimpleNamespace(execution_id="exec-1"))
        return SimpleNamespace(
            session_bundle=b"upstream-bundle",
            turn=SimpleNamespace(stop_reason="end_turn", text="Done", usage={"input_tokens": 5}),
        )

    runtime.prompt = AsyncMock(side_effect=fake_prompt)

    async def fake_create(config, **kwargs):
        captured_config["config"] = config
        captured_config["kwargs"] = kwargs
        return runtime

    with (
        patch("kunl_backend.modules.execution.coding.upstream.select_hosted_fx_binary", return_value="/opt/kunl/fx-upstream/fx"),
        patch("kunl_backend.modules.execution.coding.upstream.FxAcpRuntime.create", side_effect=fake_create),
        patch(
            "kunl_backend.modules.execution.coding.upstream.execute_repo_command_in_sandbox",
            new=AsyncMock(return_value=SimpleNamespace(ok=True, data=None, stdout="ok", stderr="", exit_code=0, error=None)),
        ) as mock_exec,
    ):
        res = await run_upstream(
            box, tool, binary="/opt/kunl/fx-upstream/fx", model="claude-haiku-5-5", key="sk-ant-test",
            task="Run tests", instructions="Only use repository tools.", bundle=None, timeout=10,
            cancel=cancel, authorize=authorize, save=save, on_line=on_line,
        )

    assert res.code == 0
    tool_names = [t.name for t in captured_config["config"].tools]
    assert tool_names == ["repo_list", "repo_read", "repo_patch", "repo_exec"]
    assert authorize.await_count == 2  # once before repo_exec, once before save()
    mock_exec.assert_awaited_once()
    save.assert_awaited_once_with(b"upstream-bundle")
    runtime.close.assert_awaited_once()
    assert lines[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_run_upstream_cancels_and_blocks_exec_when_authorize_fails() -> None:
    box = MagicMock()
    tool = _anthropic_fx()
    cancel = asyncio.Event()
    authorize = AsyncMock(side_effect=RuntimeError("revoked"))
    save = AsyncMock()
    on_line = AsyncMock()
    runtime = MagicMock()
    runtime.resumed = False
    runtime.profile_digest = "digest-1"
    runtime.cancel = AsyncMock()
    runtime.close = AsyncMock()
    captured_tools = []

    async def fake_create(config, **kwargs):
        captured_tools.extend(config.tools)
        return runtime

    async def fake_prompt(task: str, *, on_event):
        exec_tool = next(t for t in captured_tools if t.name == "repo_exec")
        ctx = SimpleNamespace(execution_id="exec-1")
        with pytest.raises(RuntimeError, match="revoked"):
            await exec_tool.execute_scoped({"command": "ls"}, ctx)
        # Subsequent call after cancel is set must fail immediately with RuntimeToolError.
        with pytest.raises(RuntimeToolError, match="stopped"):
            await exec_tool.execute_scoped({"command": "ls"}, ctx)
        return SimpleNamespace(
            session_bundle=b"x",
            turn=SimpleNamespace(stop_reason="cancelled", text="", usage={}),
        )

    runtime.prompt = AsyncMock(side_effect=fake_prompt)

    with (
        patch("kunl_backend.modules.execution.coding.upstream.select_hosted_fx_binary", return_value="/opt/kunl/fx-upstream/fx"),
        patch("kunl_backend.modules.execution.coding.upstream.FxAcpRuntime.create", side_effect=fake_create),
        patch("kunl_backend.modules.execution.coding.upstream.execute_repo_command_in_sandbox", new=AsyncMock()) as mock_exec,
    ):
        res = await run_upstream(
            box, tool, binary="/opt/kunl/fx-upstream/fx", model="claude-haiku-5-5", key="sk-ant-test",
            task="Run", instructions="Inst", bundle=None, timeout=10,
            cancel=cancel, authorize=authorize, save=save, on_line=on_line,
        )

    assert res.cancelled is True
    mock_exec.assert_not_called()
    save.assert_not_awaited()
    runtime.close.assert_awaited_once()
