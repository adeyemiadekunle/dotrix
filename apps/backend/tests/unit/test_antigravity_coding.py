"""Unit tests for Antigravity (`agy`) as a Kai coding engine."""
from __future__ import annotations

import json
from types import SimpleNamespace

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding import capabilities
from dotrix_backend.modules.execution.coding.models import CodingAgent, CodingLocation
from dotrix_backend.modules.execution.coding.tools import (
    Antigravity,
    Usage,
    choose_agent,
    engine_for,
    kai_models,
    models_for,
    tool_for,
)


def test_antigravity_command_and_env() -> None:
    tool = Antigravity()
    assert tool.provider == "google_genai"
    assert tool.sandbox_env("test-key") == {"GEMINI_API_KEY": "test-key", "GOOGLE_API_KEY": "test-key"}

    argv = tool.command("google_genai:gemini-2.5-pro", browser=False)
    assert argv[:4] == ["agy", "-p", "--output-format", "stream-json"]
    assert "--dangerously-skip-permissions" in argv
    assert "--disable-slash-commands" in argv
    assert "--model" in argv and argv[argv.index("--model") + 1] == "gemini-2.5-pro"
    settings_json = json.loads(argv[argv.index("--settings") + 1])
    assert settings_json == {"modelProvider": "gemini"}

    argv_browser = tool.command("google_genai:gemini-2.5-pro", browser=True)
    assert argv_browser[0] == "sh"
    settings_idx = argv_browser.index("--settings")
    settings_browser = json.loads(argv_browser[settings_idx + 1])
    assert settings_browser["modelProvider"] == "gemini"
    assert "browser" in settings_browser["mcpServers"]


def test_antigravity_parse_stream_json_events() -> None:
    tool = Antigravity()
    usage = Usage()

    init = tool.parse(json.dumps({"event": "init", "conversation_id": "c1", "init": {"model": "gemini-2.5-pro"}}), usage)
    assert len(init.steps) == 1
    assert init.steps[0].kind == "step" and "gemini-2.5-pro" in init.steps[0].text

    cmd_start = tool.parse(json.dumps({
        "event": "step_update",
        "step_update": {
            "step_index": 1,
            "state": "ACTIVE",
            "text_delta": "Running tests...",
            "tool_info": {"name": "run_command", "parameters": {"CommandLine": "pytest -q"}},
        },
    }), usage)
    assert [s.kind for s in cmd_start.steps] == ["text", "tool"]
    assert "pytest -q" in cmd_start.steps[1].text
    ref = cmd_start.steps[1].ref
    assert ref == "agy-step-1"

    # Repeated step_update for the same step_index does not duplicate the tool step, and emits command output.
    cmd_done = tool.parse(json.dumps({
        "event": "step_update",
        "step_update": {
            "step_index": 1,
            "state": "DONE",
            "tool_info": {"name": "run_command", "parameters": {"CommandLine": "pytest -q"}, "output": "3 passed\n"},
        },
    }), usage)
    assert len(cmd_done.steps) == 1
    assert cmd_done.steps[0].kind == "output" and cmd_done.steps[0].ref == ref
    assert "3 passed" in cmd_done.steps[0].text

    edit = tool.parse(json.dumps({
        "event": "step_update",
        "step_update": {
            "step_index": 2,
            "state": "DONE",
            "tool_info": {"name": "edit_file", "parameters": {"Path": "/home/sandbox/repo/src/app.py"}},
        },
    }), usage)
    assert len(edit.steps) == 1
    assert edit.steps[0].kind == "tool" and edit.steps[0].text == "Edited src/app.py"

    done = tool.parse(json.dumps({
        "event": "result",
        "result": {
            "status": "SUCCESS",
            "response": "Fixed the bug and verified tests.",
            "usage": {"input_tokens": 1200, "output_tokens": 150, "thinking_tokens": 50, "cache_read_tokens": 300},
        },
    }), usage)
    assert done.summary == "Fixed the bug and verified tests."
    assert done.failed is None
    assert usage.input_tokens == 1200
    assert usage.output_tokens == 200
    assert usage.cached_input_tokens == 300

    failed = tool.parse(json.dumps({
        "event": "result",
        "result": {"status": "ERROR", "error": "quota exceeded"},
    }), usage)
    assert failed.failed == "quota exceeded"


def test_antigravity_selection_and_capabilities() -> None:
    default_settings = Settings(database_url="sqlite+aiosqlite:///:memory:", jwt_secret="x" * 32, google_api_key="test")
    cloud_settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        jwt_secret="x" * 32,
        google_api_key="test",
        coding_antigravity_cloud_enabled=True,
    )
    providers = frozenset({"google_genai"})
    google_models = models_for(cloud_settings, CodingAgent.ANTIGRAVITY, providers)
    assert google_models
    first_google = google_models[0]
    assert first_google in kai_models(cloud_settings, providers)

    # Cloud selection stays disabled by default (falls back to OpenCode) until an image with `agy` is configured.
    assert models_for(default_settings, CodingAgent.ANTIGRAVITY, providers) == []
    assert engine_for(default_settings, first_google, providers, preferred="antigravity") is CodingAgent.OPENCODE
    assert choose_agent(default_settings, providers, preferred="antigravity") is CodingAgent.OPENCODE

    # When cloud image support is explicitly enabled, preferred engine routes Google models to Antigravity; Auto stays OpenCode.
    assert engine_for(cloud_settings, first_google, providers, preferred="antigravity") is CodingAgent.ANTIGRAVITY
    assert engine_for(cloud_settings, first_google, providers) is CodingAgent.OPENCODE
    assert choose_agent(cloud_settings, providers, preferred="antigravity") is CodingAgent.ANTIGRAVITY
    assert isinstance(tool_for(CodingAgent.ANTIGRAVITY, first_google, cloud_settings), Antigravity)

    run = SimpleNamespace(agent=CodingAgent.ANTIGRAVITY, model=first_google, location=CodingLocation.LOCAL, work_mode="manual")
    caps = {c["id"]: c for c in capabilities.describe(run, default_settings)}
    assert caps["terminal"]["available"] is True
    reason = caps["terminal"]["reason"] or ""
    assert "local terminal sandbox" in reason
    assert "Antigravity" not in reason
