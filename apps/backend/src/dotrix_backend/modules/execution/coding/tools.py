"""Backend coding engine selection, provider registry, and re-exports from `dotrix_execution`."""
from __future__ import annotations

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agents.llm import PROVIDERS, available_models
from dotrix_execution.engines import (
    AGENT_BROWSER_MCP,
    BACKGROUND_STATES,
    BROWSER_MCP,
    BROWSER_OUTPUT,
    BROWSER_RULE,
    BROWSER_SERVER,
    EFFORT_NAMES,
    FX_DATA,
    FX_DEFAULT_ENDPOINTS,
    FX_EFFORT,
    FX_KEY_HEADERS,
    FX_PROTOCOLS,
    FX_STOPS,
    MAX_OUTPUT,
    MAX_STEP,
    MCP_CHECK,
    RESEARCH_MCP,
    STEER_STATES,
    CodingTool,
    Fx,
    FxProvider,
    Parsed,
    Step,
    Usage,
    _asked,
    _bare,
    _clip,
    _describe_browser,
    _describe_fx_tool,
    _json,
    _plan_step,
    _relative,
    browser_mcp,
    coding_mcp,
    output_step,
    takes_effort,
)

from .models import CODING_AGENT_NAME, CodingAgent

_ALL_PROVIDERS = {
    p.name: p
    for p in (
        FxProvider("anthropic", "anthropic", "Anthropic", "ANTHROPIC_API_KEY", "api.anthropic.com", "anthropic_api_key", PROVIDERS["anthropic"].base_url),
        FxProvider("openai", "openai", "OpenAI", "OPENAI_API_KEY", "api.openai.com", "openai_api_key", PROVIDERS["openai"].base_url),
        FxProvider("google_genai", "google", "Google", "GOOGLE_API_KEY", "generativelanguage.googleapis.com", "google_api_key", PROVIDERS["google_genai"].base_url),
        FxProvider("xai", "xai", "xAI (Grok)", "XAI_API_KEY", "api.x.ai", "xai_api_key", PROVIDERS["xai"].base_url),
        FxProvider("deepseek", "deepseek", "DeepSeek", "DEEPSEEK_API_KEY", "api.deepseek.com", "deepseek_api_key", PROVIDERS["deepseek"].base_url),
        FxProvider("mistral", "mistral", "Mistral", "MISTRAL_API_KEY", "api.mistral.ai", "mistral_api_key", PROVIDERS["mistral"].base_url),
        FxProvider("groq", "groq", "Groq", "GROQ_API_KEY", "api.groq.com", "groq_api_key", PROVIDERS["groq"].base_url),
        FxProvider("openrouter", "openrouter", "OpenRouter", "OPENROUTER_API_KEY", "openrouter.ai", "openrouter_api_key", PROVIDERS["openrouter"].base_url),
        FxProvider("nvidia", "nvidia", "NVIDIA", "NVIDIA_API_KEY", "integrate.api.nvidia.com", "nvidia_api_key", PROVIDERS["nvidia"].base_url),
    )
}

FX_ENDPOINTS = {
    **FX_DEFAULT_ENDPOINTS,
    **{name: provider.base_url for name, provider in PROVIDERS.items() if provider.base_url},
}
FX_PROVIDERS = {name: p for name, p in _ALL_PROVIDERS.items() if name in FX_ENDPOINTS}
_UPSTREAM_FX_ENDPOINTS = {
    **FX_ENDPOINTS,
    "google_genai": "https://generativelanguage.googleapis.com",
}


def tool_for(
    agent: CodingAgent,
    model: str | None = None,
    settings: Settings | None = None,
    *,
    upstream: bool = False,
) -> CodingTool | None:
    """Return Kai's `Fx` adapter for the requested `provider:model`, or `None` for retired engines."""
    if agent is not CodingAgent.FX:
        return None
    name, _, rest = (model or "").partition(":")
    allow_upstream = upstream or bool(settings and settings.coding_fx_upstream_for_new)
    endpoints = _UPSTREAM_FX_ENDPOINTS if allow_upstream else FX_ENDPOINTS
    provider = _ALL_PROVIDERS.get(name) if name in endpoints else None
    driver = settings.coding_fx_driver if settings is not None else "/opt/dotrix/fx-acp.mjs"
    return Fx(provider, driver, endpoint=endpoints.get(name)) if provider is not None and rest else None


def run_key(tool: CodingTool, settings: Settings, keys: dict[str, str]) -> str | None:
    """Only the requesting person's key for the selected provider."""
    _ = settings
    return keys.get(tool.provider)


def fx_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    """The models Kai (`fx`) can run on for these connected providers."""
    allowed = _UPSTREAM_FX_ENDPOINTS if settings.coding_fx_upstream_for_new else FX_PROVIDERS
    return [
        m
        for m in available_models(
            settings,
            *([settings.coding_fx_model] if settings.coding_fx_model else []),
            connected=set(providers),
        )
        if m.partition(":")[0] in allowed
    ]


def models_for(settings: Settings, agent: CodingAgent, providers: frozenset[str] | set[str]) -> list[str]:
    """The models `agent` can code on with these providers (`[]` for retired engines)."""
    return fx_models(settings, providers) if agent is CodingAgent.FX else []


def kai_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    """Every model Kai can code on with these providers."""
    return fx_models(settings, providers)


def engine_for(
    settings: Settings,
    model: str,
    providers: frozenset[str] | set[str],
    preferred: str | None = None,
) -> CodingAgent | None:
    """Resolve the active coding engine (`CodingAgent.FX`) when `model` is runnable."""
    _ = preferred
    return CodingAgent.FX if model in fx_models(settings, providers) else None


def choose_agent(
    settings: Settings,
    providers: frozenset[str] | set[str] = frozenset(),
    *,
    preferred: str | None = None,
    preferred_model: str | None = None,
) -> CodingAgent | None:
    """Select Kai (`CodingAgent.FX`) when a compatible provider key is connected."""
    _ = preferred
    model = model_for(settings, CodingAgent.FX, providers, preferred_model=preferred_model)
    tool = tool_for(CodingAgent.FX, model, settings)
    if tool and tool.provider in providers:
        return CodingAgent.FX
    return None


def model_for(
    settings: Settings,
    agent: CodingAgent,
    providers: frozenset[str] | set[str] = frozenset(),
    *,
    preferred_model: str | None = None,
) -> str | None:
    """Pick the default model for `agent` (`None` for retired engines)."""
    if agent is not CodingAgent.FX:
        return None
    models = fx_models(settings, providers)
    for model in (settings.coding_fx_model, preferred_model):
        if model in models:
            return model
    return next(iter(models), None)


__all__ = [
    "AGENT_BROWSER_MCP",
    "BACKGROUND_STATES",
    "BROWSER_MCP",
    "BROWSER_OUTPUT",
    "BROWSER_RULE",
    "BROWSER_SERVER",
    "CODING_AGENT_NAME",
    "EFFORT_NAMES",
    "FX_DATA",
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
    "RESEARCH_MCP",
    "STEER_STATES",
    "Fx",
    "FxProvider",
    "CodingTool",
    "Parsed",
    "Step",
    "Usage",
    "_asked",
    "_bare",
    "_clip",
    "_describe_browser",
    "_describe_fx_tool",
    "_json",
    "_plan_step",
    "_relative",
    "browser_mcp",
    "choose_agent",
    "coding_mcp",
    "engine_for",
    "fx_models",
    "kai_models",
    "model_for",
    "models_for",
    "output_step",
    "run_key",
    "takes_effort",
    "tool_for",
]
