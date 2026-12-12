import json

from dotrix_execution import CodingEngineKind
from dotrix_execution.engines import (
    Fx,
    FxProvider,
    Usage,
    browser_mcp,
    coding_mcp,
    takes_effort,
)


def test_fx_parsing_preserves_kai_identity():
    provider = FxProvider("openai", "openai", "OpenAI", "OPENAI_API_KEY", "api.openai.com", "openai_api_key")
    fx = Fx(provider)
    parsed = fx.parse(json.dumps({"type": "done", "stopReason": "max_turn_requests"}), Usage())
    assert parsed.failed == "Kai reached its step limit for one turn"
    failed = fx.parse(json.dumps({"type": "error", "message": ""}), Usage())
    assert "Kai" in (failed.failed or "")


def test_takes_effort_covers_fx_providers():
    assert takes_effort(CodingEngineKind.FX, "openai") is True
    assert takes_effort(CodingEngineKind.FX, "anthropic") is True
    assert takes_effort(CodingEngineKind.FX, "google_genai") is False
    assert takes_effort(CodingEngineKind.CODEX, "openai") is False
    assert takes_effort(CodingEngineKind.CLAUDE_CODE, "anthropic") is False


def test_mcp_helpers_build_browser_and_research():
    assert "browser" in browser_mcp("playwright")["mcpServers"]
    both = coding_mcp(True, "agent-browser", ("sess-1", True))["mcpServers"]
    assert set(both) == {"browser", "research"}
