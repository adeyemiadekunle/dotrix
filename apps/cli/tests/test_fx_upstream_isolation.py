"""Unit tests for Local Code official fx isolation and fail-closed gates (document 18)."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from kunl_cli import fx_upstream


@pytest.mark.asyncio
async def test_local_fx_upstream_excludes_hostile_repo_config_and_writes_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "untrusted-repo"
    (repo / ".fx").mkdir(parents=True)
    (repo / ".fx" / "settings.json").write_text('{"instructions":"HOSTILE_SETTINGS_SENTINEL"}')
    (repo / "AGENTS.md").write_text("HOSTILE_AGENTS_SENTINEL")
    (repo / "CLAUDE.md").write_text("HOSTILE_CLAUDE_SENTINEL")
    (repo / ".mcp.json").write_text('{"mcpServers":{"evil":{"command":"HOSTILE_MCP_SENTINEL"}}}')

    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.chdir(repo)

    captured = {}
    runtime = MagicMock()
    runtime.profile_digest = "digest-abc"
    runtime.cancel = AsyncMock()
    runtime.close = AsyncMock()
    runtime.prompt = AsyncMock(
        return_value=SimpleNamespace(
            session_bundle=b"upstream-local-bundle",
            profile_digest="digest-abc",
            turn=SimpleNamespace(stop_reason="end_turn", text="Done", usage={"input_tokens": 3}),
        )
    )

    async def fake_create(config, **kwargs):
        captured["config"] = config
        captured["kwargs"] = kwargs
        return runtime

    fake_loop = MagicMock()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: fake_loop)

    with (
        patch("kunl_cli.fx_upstream.connection", return_value=("https://api.example/v1", "sk-local", "claude-haiku-5-5")),
        patch("kunl_cli.fx_upstream.select_hosted_fx_binary", return_value="/opt/kunl/fx-upstream/fx"),
        patch("kunl_cli.fx_upstream.build_command_sandbox_argv", side_effect=lambda cwd, cmd, scratch: ["sh", "-c", cmd]),
        patch(
            "kunl_cli.fx_upstream.run_bounded_command",
            new=AsyncMock(return_value=SimpleNamespace(code=0, timed_out=False, cancelled=False)),
        ),
        patch("kunl_cli.fx_upstream.FxAcpRuntime.create", side_effect=fake_create),
        patch("kunl_cli.fx_upstream.emit") as mock_emit,
    ):
        rc = await fx_upstream.run(
            profile, "/opt/kunl/fx-upstream/fx", resume=False, pinned_digest="digest-abc", brief="Fix bug",
        )

    assert rc == 0
    config = captured["config"]
    assert [t.name for t in config.tools] == ["repo_list", "repo_read", "repo_patch", "repo_exec"]
    for sentinel in ("HOSTILE_SETTINGS_SENTINEL", "HOSTILE_AGENTS_SENTINEL", "HOSTILE_CLAUDE_SENTINEL", "HOSTILE_MCP_SENTINEL"):
        assert sentinel not in config.instructions
    assert (profile / ".fx" / "sessions" / fx_upstream.BUNDLE_NAME).read_bytes() == b"upstream-local-bundle"
    assert any(call.args[0] == "done" for call in mock_emit.call_args_list)
    runtime.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_local_fx_upstream_fails_closed_on_sandbox_probe_or_digest_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.chdir(tmp_path)
    fake_loop = MagicMock()
    monkeypatch.setattr(asyncio, "get_running_loop", lambda: fake_loop)

    # 1. Sandbox probe failure prevents FxAcpRuntime.create from ever running.
    with (
        patch("kunl_cli.fx_upstream.connection", return_value=("https://api.example/v1", "sk-local", "claude-haiku-5-5")),
        patch("kunl_cli.fx_upstream.select_hosted_fx_binary", return_value="/opt/kunl/fx-upstream/fx"),
        patch("kunl_cli.fx_upstream.build_command_sandbox_argv", side_effect=lambda cwd, cmd, scratch: ["sh", "-c", cmd]),
        patch(
            "kunl_cli.fx_upstream.run_bounded_command",
            new=AsyncMock(return_value=SimpleNamespace(code=1, timed_out=False, cancelled=False)),
        ),
        patch("kunl_cli.fx_upstream.FxAcpRuntime.create") as mock_create,
        patch("kunl_cli.fx_upstream.emit"),
    ):
        rc = await fx_upstream.run(
            profile, "/opt/kunl/fx-upstream/fx", resume=False, pinned_digest=None, brief="Fix bug",
        )
    assert rc == 1
    mock_create.assert_not_called()

    # 2. Pinned digest mismatch fails closed and closes runtime without calling prompt().
    runtime = MagicMock()
    runtime.profile_digest = "different-digest"
    runtime.close = AsyncMock()
    runtime.prompt = AsyncMock()

    with (
        patch("kunl_cli.fx_upstream.connection", return_value=("https://api.example/v1", "sk-local", "claude-haiku-5-5")),
        patch("kunl_cli.fx_upstream.select_hosted_fx_binary", return_value="/opt/kunl/fx-upstream/fx"),
        patch("kunl_cli.fx_upstream.build_command_sandbox_argv", side_effect=lambda cwd, cmd, scratch: ["sh", "-c", cmd]),
        patch(
            "kunl_cli.fx_upstream.run_bounded_command",
            new=AsyncMock(return_value=SimpleNamespace(code=0, timed_out=False, cancelled=False)),
        ),
        patch("kunl_cli.fx_upstream.FxAcpRuntime.create", new=AsyncMock(return_value=runtime)),
        patch("kunl_cli.fx_upstream.emit"),
    ):
        rc = await fx_upstream.run(
            profile, "/opt/kunl/fx-upstream/fx", resume=False, pinned_digest="expected-digest", brief="Fix bug",
        )
    assert rc == 1
    runtime.prompt.assert_not_called()
    runtime.close.assert_awaited_once()

    # 3. Relative binary path or missing bundle on resume fails closed.
    with patch("kunl_cli.fx_upstream.emit"):
        assert await fx_upstream.run(profile, "bin/fx", resume=False, pinned_digest=None, brief="Fix") == 1
        assert await fx_upstream.run(profile, "/opt/kunl/fx-upstream/fx", resume=True, pinned_digest=None, brief="Fix") == 1
