"""Effort levels: what each provider's models API says (core/model_effort.py), the table for the rest, and how each
coding engine sends the level (checked on the pinned binaries against a recording API)."""
import asyncio
import base64
import json

import httpx

from dotrix_backend.core import model_effort
from dotrix_backend.core.model_effort import Effort, efforts
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.models import CodingAgent
from dotrix_backend.modules.execution.coding.tools import takes_effort, tool_for


def _settings(**values) -> Settings:
    base = {"database_url": "postgresql+asyncpg://localhost/unused", "jwt_secret": "x" * 40,
            "anthropic_api_key": None, "openai_api_key": None}
    return Settings(**{**base, **values})  # type: ignore[arg-type]


def test_anthropic_reports_each_level_it_supports() -> None:
    found = model_effort.parse_anthropic({"data": [
        {"id": "claude-opus-5-5", "capabilities": {"effort": {
            "supported": True, "low": {"supported": True}, "medium": {"supported": True}, "high": {"supported": True},
            "xhigh": {"supported": True}, "max": {"supported": True}}}},
        {"id": "claude-small", "capabilities": {"effort": {
            "supported": True, "low": {"supported": True}, "medium": {"supported": True}, "high": {"supported": True},
            "xhigh": {"supported": False}, "max": {"supported": False}}}},
        {"id": "claude-haiku-4-5-20251001", "capabilities": {"effort": {"supported": False}}},
    ]})
    assert found["claude-opus-5-5"].levels == ("low", "medium", "high", "xhigh", "max")
    assert found["claude-small"].levels == ("low", "medium", "high")
    assert found["claude-haiku-4-5-20251001"].levels == ()


def test_other_providers_shapes() -> None:
    xai = model_effort.parse_xai({"models": [
        {"id": "grok-4.7", "aliases": ["grok-latest"], "reasoning_effort": ["high", "low"], "default_reasoning_effort": "low"},
        {"id": "grok-plain"},
    ]})
    assert xai["grok-4.7"] == Effort(("low", "high"), "low") == xai["grok-latest"]
    assert xai["grok-plain"].levels == ()
    router = model_effort.parse_openrouter({"data": [
        {"id": "openai/gpt-5.5", "reasoning": {"supported_efforts": ["minimal", "low", "medium", "high"], "default_effort": "medium"}},
        {"id": "meta/llama"},
    ]})
    assert router["openai/gpt-5.5"] == Effort(("minimal", "low", "medium", "high"), "medium")
    assert router["meta/llama"].levels == ()
    deepseek = model_effort.parse_deepseek({"data": [{"id": "deepseek-flash", "effort": {"supported_levels": ["high", "max"], "default_level": "high"}}]})
    assert deepseek["deepseek-flash"] == Effort(("high", "max"), "high")


def test_names_fx_reserves_and_odd_values_are_never_levels() -> None:
    assert model_effort._effort(["auto", "adaptive", "default", "High", "x y", 3, "high"]) == Effort(("high",), None)
    assert model_effort._effort(["low"], "max") == Effort(("low",), None)  # a default it doesn't list: none


def test_the_providers_report_wins_over_the_table_and_a_model_without_levels_gets_none() -> None:
    models = ["anthropic:claude-opus-5-5", "anthropic:claude-sonnet-5", "openai:gpt-5.5", "mistral:mistral-small-latest",
              "nvidia:nvidia/nemotron-3-ultra-550b-a55b"]
    table = efforts(models)
    assert set(table) == {"anthropic:claude-opus-5-5", "anthropic:claude-sonnet-5", "openai:gpt-5.5"}
    assert table["anthropic:claude-opus-5-5"].default == "medium"
    reported = efforts(models, {"anthropic": {"claude-opus-5-5": {"levels": ["low", "high"], "default": "high"},
                                              "claude-sonnet-5": {"levels": [], "default": None}}})
    assert reported["anthropic:claude-opus-5-5"] == Effort(("low", "high"), "high")
    assert "anthropic:claude-sonnet-5" not in reported
    assert model_effort.label("xhigh") == "Extra high" and model_effort.label("turbo") == "Turbo"


def test_fetch_reads_every_page_with_the_persons_key_and_a_failure_keeps_nothing() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "after_id" not in str(request.url):
            return httpx.Response(200, json={"data": [{"id": "a", "capabilities": {"effort": {"supported": True, "low": {"supported": True}}}}],
                                             "has_more": True, "last_id": "a"})
        return httpx.Response(200, json={"data": [{"id": "b", "capabilities": {}}], "has_more": False})

    async def go(handler):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await model_effort.fetch("anthropic", "sk-ant-key", client)

    found = asyncio.run(go(answer))
    assert found == {"a": Effort(("low",)), "b": Effort(())}
    assert seen[0].url.host == "api.anthropic.com" and seen[0].headers["x-api-key"] == "sk-ant-key"
    assert asyncio.run(go(lambda request: httpx.Response(401))) is None
    assert asyncio.run(model_effort.fetch("openai", "sk-key")) is None  # OpenAI publishes none: nothing is asked


def test_each_engine_sends_the_level_its_own_way() -> None:
    settings = _settings()
    claude = tool_for(CodingAgent.CLAUDE_CODE, "anthropic:claude-opus-5-5", settings)
    assert claude.command("anthropic:claude-opus-5-5", effort="xhigh")[-2:] == ["--effort", "xhigh"]
    assert "--effort" not in claude.command("anthropic:claude-opus-5-5")
    codex = tool_for(CodingAgent.CODEX, "openai:gpt-5.5", settings)
    argv = codex.command("openai:gpt-5.5", effort="high")
    assert argv[argv.index("model_reasoning_effort=\"high\"") - 1] == "-c"
    assert not any("reasoning_effort" in part for part in codex.command("openai:gpt-5.5"))

    def opencode_options(model: str, effort: str | None) -> dict:
        argv = tool_for(CodingAgent.OPENCODE, model, settings).command(model, effort=effort)
        config = json.loads(next(p for p in argv if p.startswith("OPENCODE_CONFIG_CONTENT=")).partition("=")[2])
        provider = next(iter(config["provider"].values()))
        return next(iter(provider["models"].values()))

    assert opencode_options("anthropic:claude-opus-5-5", "max") == {"options": {"effort": "max"}}
    assert opencode_options("google_genai:gemini-3.8-flash", "low") == {"options": {"thinkingConfig": {"thinkingLevel": "low"}}}
    assert opencode_options("openrouter:openai/gpt-5.5", "high") == {"options": {"reasoning": {"effort": "high"}}}
    assert opencode_options("groq:openai/gpt-oss-120b", "low") == {"options": {"reasoningEffort": "low"}}
    assert opencode_options("groq:openai/gpt-oss-120b", None) == {}

    fx = tool_for(CodingAgent.FX, "openrouter:openai/gpt-5.5", settings).command("openrouter:openai/gpt-5.5", effort="high")
    assert json.loads(base64.b64decode(fx[fx.index("--efforts") + 1]))["high"] == {"reasoning": {"effort": "high"}}
    assert fx[-2:] == ["--effort", "high"]


def test_which_engines_can_send_effort_to_which_providers() -> None:
    assert takes_effort(CodingAgent.CLAUDE_CODE, "anthropic") and not takes_effort(CodingAgent.CODEX, "anthropic")
    assert takes_effort(CodingAgent.OPENCODE, "anthropic")
    # fx speaks Anthropic's own Messages API, which takes the level (its OpenAI-compatible endpoint ignores it).
    assert takes_effort(CodingAgent.FX, "anthropic") and takes_effort(CodingAgent.FX, "openai")
    assert not any(takes_effort(agent, "nvidia") or takes_effort(agent, "mistral") for agent in CodingAgent)
