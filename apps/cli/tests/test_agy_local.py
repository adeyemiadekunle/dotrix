"""Tests for local Antigravity (`agy`) CLI adapter, env isolation, and stream-json parsing."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from dotrix_cli import agy_local
from dotrix_cli.runner import Outcome, Tool, found_tools, parse_line
from dotrix_cli.toolenv import tool_environment


def test_antigravity_tool_environment_allowlist() -> None:
    env = tool_environment(
        "antigravity",
        {
            "PATH": "/usr/bin",
            "GEMINI_API_KEY": "gem-secret",
            "GOOGLE_API_KEY": "goog-secret",
            "OPENAI_API_KEY": "openai-should-not-leak",
            "ANTHROPIC_API_KEY": "anthropic-should-not-leak",
            "AWS_SECRET_ACCESS_KEY": "aws-should-not-leak",
        },
    )
    assert env["GEMINI_API_KEY"] == "gem-secret"
    assert env["GOOGLE_API_KEY"] == "goog-secret"
    assert "OPENAI_API_KEY" not in env
    assert "ANTHROPIC_API_KEY" not in env
    assert "AWS_SECRET_ACCESS_KEY" not in env


def test_agy_local_build_settings_and_argv(tmp_path: Path) -> None:
    browser_cfg = tmp_path / "browser.json"
    browser_cfg.write_text(json.dumps({
        "mcpServers": {"browser": {"url": "http://127.0.0.1:9999/mcp", "headers": {"Authorization": "Bearer tok"}}}
    }))

    # With GEMINI_API_KEY: sets modelProvider = gemini and attaches browser under fresh dotrix_browser_* id.
    argv = agy_local.build_argv(
        "/usr/local/bin/agy",
        environ={"GEMINI_API_KEY": "secret"},
        browser=browser_cfg,
        model="google_genai:gemini-2.5-pro",
        sandbox=True,
    )
    assert argv[:4] == ["/usr/local/bin/agy", "-p", "--output-format", "stream-json"]
    assert "--sandbox" in argv
    assert "--disable-slash-commands" in argv
    assert argv[argv.index("--model") + 1] == "gemini-2.5-pro"
    settings = json.loads(argv[argv.index("--settings") + 1])
    assert settings["modelProvider"] == "gemini"
    server_ids = list(settings["mcpServers"].keys())
    assert len(server_ids) == 1 and server_ids[0].startswith("dotrix_browser_")

    # Without API key: omits modelProvider so cached Google OAuth login is preserved.
    argv_oauth = agy_local.build_argv("/usr/local/bin/agy", environ={}, browser=None, model=None, sandbox=True)
    assert "--settings" not in argv_oauth


def test_tool_named_antigravity_and_sbx_refusal() -> None:
    tool = Tool.named("antigravity", model="google_genai:gemini-2.5-pro")
    assert tool.name == "antigravity"
    assert any(part in ("dotrix_cli.agy_local", "_local-antigravity") for part in tool.argv)
    assert "--model" in tool.argv

    with pytest.raises(ValueError, match="Docker Sandboxes"):
        Tool.named("antigravity", isolated=True)


def test_found_tools_includes_antigravity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)
    assert found_tools() == ["antigravity"]


def test_parse_line_handles_antigravity_stream_json(tmp_path: Path) -> None:
    out = Outcome(root=tmp_path)
    parse_line(json.dumps({"event": "init", "init": {"model": "gemini-2.5-pro"}}), out)
    parse_line(json.dumps({
        "event": "step_update",
        "step_update": {
            "step_index": 1,
            "state": "ACTIVE",
            "text_delta": "Checking files",
            "tool_info": {"name": "run_command", "parameters": {"CommandLine": "git status"}},
        },
    }), out)
    parse_line(json.dumps({
        "event": "step_update",
        "step_update": {
            "step_index": 1,
            "state": "DONE",
            "tool_info": {"name": "run_command", "parameters": {"CommandLine": "git status"}, "output": "clean\n"},
        },
    }), out)
    parse_line(json.dumps({
        "event": "result",
        "result": {
            "status": "SUCCESS",
            "response": "All done.",
            "usage": {"input_tokens": 500, "output_tokens": 40, "thinking_tokens": 10},
        },
    }), out)

    assert out.events[0] == {"kind": "step", "text": "Started (gemini-2.5-pro)"}
    assert out.events[1] == {"kind": "text", "text": "Checking files"}
    assert out.events[2]["kind"] == "tool" and "git status" in out.events[2]["text"]
    assert out.events[3]["kind"] == "output" and "clean" in out.events[3]["text"]
    assert out.summary == "All done."
    assert out.usage == {"input_tokens": 500, "output_tokens": 50}
