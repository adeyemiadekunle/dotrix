"""Backend coding engine selection, provider registry, and re-exports from `dotrix_execution`."""
from __future__ import annotations

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agents.llm import PROVIDERS, available_models
from dotrix_execution.engines import (
    _OPENCODE_TOTALS,
    AGENT_BROWSER_MCP,
    BACKGROUND_STATES,
    BROWSER_MCP,
    BROWSER_OUTPUT,
    BROWSER_RULE,
    BROWSER_SERVER,
    CLAUDE_ENV,
    CLAUDE_TOOLS,
    EFFORT_NAMES,
    FX_DEFAULT_ENDPOINTS,
    FX_EFFORT,
    FX_KEY_HEADERS,
    FX_PROTOCOLS,
    FX_STOPS,
    MAX_OUTPUT,
    MAX_STEP,
    MCP_CHECK,
    OPENCODE_DATA,
    OPENCODE_DENIED,
    OPENCODE_EFFORT,
    RESEARCH_MCP,
    STEER_STATES,
    Antigravity,
    ClaudeCode,
    Codex,
    CodingTool,
    Fx,
    OpenCode,
    OpenCodeProvider,
    Parsed,
    Step,
    Usage,
    _asked,
    _bare,
    _clip,
    _describe_antigravity_tool,
    _describe_browser,
    _describe_claude_tool,
    _describe_fx_tool,
    _describe_opencode_tool,
    _json,
    _plan_step,
    _relative,
    _tokens,
    browser_mcp,
    codex_helpers,
    coding_mcp,
    opencode_session,
    output_step,
    takes_effort,
)

from .models import CODING_AGENT_NAME, CodingAgent

OPENCODE_PROVIDERS = {
    p.name: p
    for p in (
        OpenCodeProvider("anthropic", "anthropic", "Anthropic", "ANTHROPIC_API_KEY", "api.anthropic.com", "anthropic_api_key", PROVIDERS["anthropic"].base_url),
        OpenCodeProvider("openai", "openai", "OpenAI", "OPENAI_API_KEY", "api.openai.com", "openai_api_key", PROVIDERS["openai"].base_url),
        OpenCodeProvider("google_genai", "google", "Google", "GOOGLE_API_KEY", "generativelanguage.googleapis.com", "google_api_key", PROVIDERS["google_genai"].base_url),
        OpenCodeProvider("xai", "xai", "xAI (Grok)", "XAI_API_KEY", "api.x.ai", "xai_api_key", PROVIDERS["xai"].base_url),
        OpenCodeProvider("deepseek", "deepseek", "DeepSeek", "DEEPSEEK_API_KEY", "api.deepseek.com", "deepseek_api_key", PROVIDERS["deepseek"].base_url),
        OpenCodeProvider("mistral", "mistral", "Mistral", "MISTRAL_API_KEY", "api.mistral.ai", "mistral_api_key", PROVIDERS["mistral"].base_url),
        OpenCodeProvider("groq", "groq", "Groq", "GROQ_API_KEY", "api.groq.com", "groq_api_key", PROVIDERS["groq"].base_url),
        OpenCodeProvider("openrouter", "openrouter", "OpenRouter", "OPENROUTER_API_KEY", "openrouter.ai", "openrouter_api_key", PROVIDERS["openrouter"].base_url),
        OpenCodeProvider("nvidia", "nvidia", "NVIDIA", "NVIDIA_API_KEY", "integrate.api.nvidia.com", "nvidia_api_key", PROVIDERS["nvidia"].base_url),
    )
}

FX_ENDPOINTS = {
    **FX_DEFAULT_ENDPOINTS,
    **{name: provider.base_url for name, provider in PROVIDERS.items() if provider.base_url},
}
FX_PROVIDERS = {name: p for name, p in OPENCODE_PROVIDERS.items() if name in FX_ENDPOINTS}

TOOLS: dict[CodingAgent, CodingTool] = {
    CodingAgent.CLAUDE_CODE: ClaudeCode(),
    CodingAgent.CODEX: Codex(),
    CodingAgent.ANTIGRAVITY: Antigravity(),
}


def tool_for(agent: CodingAgent, model: str | None = None, settings: Settings | None = None) -> CodingTool | None:
    """The tool for a run: OpenCode and fx are one per provider, from its model ("anthropic:…"); None
    when that provider isn't one they run on here."""
    if agent in TOOLS:
        return TOOLS[agent]
    name, _, rest = (model or "").partition(":")
    if agent is CodingAgent.FX:
        provider = FX_PROVIDERS.get(name)
        driver = settings.coding_fx_driver if settings is not None else "/opt/dotrix/fx-acp.mjs"
        return Fx(provider, driver, endpoint=FX_ENDPOINTS.get(name)) if provider is not None and rest else None
    provider = OPENCODE_PROVIDERS.get(name)
    return OpenCode(provider) if provider is not None and rest else None


def run_key(tool: CodingTool, settings: Settings, keys: dict[str, str]) -> str | None:
    """Only the requesting person's key for the selected provider."""
    if keys.get(tool.provider):
        return keys[tool.provider]
    return None


def coding_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    return [
        m for m in available_models(
            settings,
            *([settings.coding_opencode_model] if settings.coding_opencode_model else []),
            connected=set(providers),
        )
        if m.partition(":")[0] in OPENCODE_PROVIDERS
    ]


def fx_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    """The models fx can run on for these providers (OpenAI-compatible endpoints)."""
    return [
        m for m in available_models(
            settings,
            *([settings.coding_fx_model] if settings.coding_fx_model else []),
            connected=set(providers),
        )
        if m.partition(":")[0] in FX_PROVIDERS
    ]


def models_for(settings: Settings, agent: CodingAgent, providers: frozenset[str] | set[str]) -> list[str]:
    """The models this engine can code on with these providers."""
    if agent is CodingAgent.OPENCODE:
        return coding_models(settings, providers)
    if agent is CodingAgent.FX:
        return fx_models(settings, providers)
    if agent is CodingAgent.ANTIGRAVITY and not settings.coding_antigravity_cloud_enabled:
        return []
    native = TOOLS[agent].provider
    also = [m for m in (TOOLS[agent].model(settings),) if m and ":" in m]
    return [m for m in available_models(settings, *also, connected=set(providers)) if m.partition(":")[0] == native]


AUTO_ENGINE = {"anthropic": CodingAgent.CLAUDE_CODE, "openai": CodingAgent.CODEX}


def kai_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    """Every model Kai can code on with these providers, whatever engine runs it: what a new session offers."""
    found: list[str] = []
    for agent in (CodingAgent.CLAUDE_CODE, CodingAgent.CODEX, CodingAgent.OPENCODE, CodingAgent.FX, CodingAgent.ANTIGRAVITY):
        found += [m for m in models_for(settings, agent, providers) if m not in found]
    return found


def engine_for(
    settings: Settings,
    model: str,
    providers: frozenset[str] | set[str],
    preferred: str | None = None,
) -> CodingAgent | None:
    """The engine Kai codes on for a model."""
    auto = AUTO_ENGINE.get(model.partition(":")[0], CodingAgent.OPENCODE)
    fallbacks = [auto, CodingAgent.OPENCODE] if settings.coding_agent == "legacy" else [CodingAgent.FX, auto, CodingAgent.OPENCODE]
    for name in dict.fromkeys([preferred, settings.coding_agent, *fallbacks]):
        if name in (None, "auto", "legacy") or name not in set(CodingAgent):
            continue
        agent = CodingAgent(name)
        if model in models_for(settings, agent, providers):
            return agent
    return None


def choose_agent(
    settings: Settings,
    providers: frozenset[str] | set[str] = frozenset(),
    *,
    preferred: str | None = None,
    preferred_model: str | None = None,
) -> CodingAgent | None:
    """A compatible personal/server default, otherwise fx, then Codex, Claude Code, and OpenCode."""
    fallbacks = (
        [CodingAgent.CODEX, CodingAgent.CLAUDE_CODE, CodingAgent.OPENCODE]
        if settings.coding_agent == "legacy"
        else [CodingAgent.FX, CodingAgent.CODEX, CodingAgent.CLAUDE_CODE, CodingAgent.OPENCODE]
    )
    order = [preferred, settings.coding_agent, *fallbacks]
    for name in dict.fromkeys(order):
        if name in (None, "auto", "legacy") or name not in set(CodingAgent):
            continue
        agent = CodingAgent(name)
        if agent is CodingAgent.ANTIGRAVITY and not settings.coding_antigravity_cloud_enabled:
            continue
        model = model_for(settings, agent, providers, preferred_model=preferred_model)
        tool = tool_for(agent, model, settings)
        if tool and tool.provider in providers:
            return agent
    return None


def model_for(
    settings: Settings,
    agent: CodingAgent,
    providers: frozenset[str] | set[str] = frozenset(),
    *,
    preferred_model: str | None = None,
) -> str | None:
    if agent is CodingAgent.OPENCODE:
        models = coding_models(settings, providers)
        for model in (settings.coding_opencode_model, preferred_model):
            if model in models:
                return model
        return next((m for m in models if m.partition(":")[0] not in ("openai", "anthropic")), next(iter(models), None))
    if agent is CodingAgent.FX:
        models = fx_models(settings, providers)
        for model in (settings.coding_fx_model, preferred_model):
            if model in models:
                return model
        return next(iter(models), None)
    return TOOLS[agent].model(settings)


__all__ = [
    "AGENT_BROWSER_MCP",
    "AUTO_ENGINE",
    "BACKGROUND_STATES",
    "BROWSER_MCP",
    "BROWSER_OUTPUT",
    "BROWSER_RULE",
    "BROWSER_SERVER",
    "CLAUDE_ENV",
    "CLAUDE_TOOLS",
    "CODING_AGENT_NAME",
    "EFFORT_NAMES",
    "FX_DEFAULT_ENDPOINTS",
    "FX_EFFORT",
    "FX_ENDPOINTS",
    "FX_KEY_HEADERS",
    "FX_PROTOCOLS",
    "FX_PROVIDERS",
    "FX_STOPS",
    "MAX_OUTPUT",
    "MAX_STEP",
    "MCP_CHECK",
    "OPENCODE_DATA",
    "OPENCODE_DENIED",
    "OPENCODE_EFFORT",
    "OPENCODE_PROVIDERS",
    "RESEARCH_MCP",
    "STEER_STATES",
    "TOOLS",
    "Antigravity",
    "ClaudeCode",
    "Codex",
    "CodingTool",
    "Fx",
    "OpenCode",
    "OpenCodeProvider",
    "Parsed",
    "Step",
    "Usage",
    "_OPENCODE_TOTALS",
    "_asked",
    "_bare",
    "_clip",
    "_describe_antigravity_tool",
    "_describe_browser",
    "_describe_claude_tool",
    "_describe_fx_tool",
    "_describe_opencode_tool",
    "_json",
    "_plan_step",
    "_relative",
    "_tokens",
    "browser_mcp",
    "choose_agent",
    "codex_helpers",
    "coding_mcp",
    "coding_models",
    "engine_for",
    "fx_models",
    "kai_models",
    "model_for",
    "models_for",
    "opencode_session",
    "output_step",
    "run_key",
    "takes_effort",
    "tool_for",
]
