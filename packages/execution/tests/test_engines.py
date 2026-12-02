import json

from dotrix_execution import CodingEngineKind
from dotrix_execution.engines import (
    Antigravity,
    ClaudeCode,
    Codex,
    Fx,
    OpenCode,
    OpenCodeProvider,
    Usage,
    browser_mcp,
    coding_mcp,
    takes_effort,
)


def test_engine_parsing_preserves_kai_identity():
    for engine_cls in (ClaudeCode, Codex, Antigravity):
        tool = engine_cls()
        parsed = tool.parse(json.dumps({"type": "error", "message": ""}), Usage())
        if parsed.failed:
            assert "Kai" in parsed.failed

    fx = Fx(OpenCodeProvider("openai", "openai", "OpenAI", "OPENAI_API_KEY", "api.openai.com", "openai_api_key"))
    parsed_fx = fx.parse(json.dumps({"type": "done", "stopReason": "max_turn_requests"}), Usage())
    assert parsed_fx.failed == "Kai reached its step limit for one turn"


def test_takes_effort_covers_engines_and_antigravity():
    assert takes_effort(CodingEngineKind.CLAUDE_CODE, "anthropic") is True
    assert takes_effort(CodingEngineKind.CODEX, "openai") is True
    assert takes_effort(CodingEngineKind.FX, "openai") is True
    assert takes_effort(CodingEngineKind.OPENCODE, "google_genai") is True
    assert takes_effort(CodingEngineKind.ANTIGRAVITY, "google_genai") is False


def test_mcp_helpers_build_browser_and_research():
    assert "browser" in browser_mcp("playwright")["mcpServers"]
    both = coding_mcp(True, "agent-browser", ("sess-1", True))["mcpServers"]
    assert set(both) == {"browser", "research"}


def test_opencode_and_antigravity_basics():
    provider = OpenCodeProvider(
        "nvidia", "nvidia", "NVIDIA", "NVIDIA_API_KEY", "integrate.api.nvidia.com", "nvidia_api_key",
        base_url="https://integrate.api.nvidia.com/v1",
    )
    oc = OpenCode(provider)
    cmd = oc.command("nvidia:nemotron", browser=False)
    assert "opencode" in cmd
    agy = Antigravity()
    assert agy.agent == CodingEngineKind.ANTIGRAVITY
    parsed = agy.parse(
        json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "done", "usage": {"input_tokens": 5, "output_tokens": 3}}}),
        Usage(),
    )
    assert parsed.summary == "done"
