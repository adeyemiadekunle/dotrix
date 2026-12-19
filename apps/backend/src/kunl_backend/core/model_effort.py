"""How hard each model can think: the effort levels a person may pick for a coding session, per model.

Where a provider publishes them, they are read from its models API with the person's own key (`fetch`) when the key
is saved and about once a day after (`modules/model_keys`), and kept on that key's row:

- Anthropic: `GET /v1/models`, each model's `capabilities.effort` (`low` … `max`, each `{"supported": …}`).
- xAI: `GET /v1/language-models`, `reasoning_effort` (a list) and `default_reasoning_effort`.
- OpenRouter: `GET /api/v1/models`, `reasoning.supported_efforts` and `reasoning.default_effort`.
- DeepSeek: `GET /models`, `effort.supported_levels` and `effort.default_level`.

The rest publish none, so their levels are a short table from their documentation (`KNOWN`): OpenAI, Google, Groq.
Mistral (reasoning on or off, no levels) and NVIDIA's hosted models get none, and neither does any model the provider
reports without levels: no effort control is offered for it, and nothing is sent. Before a key's first fetch, or when
one fails, the table stands in (it also covers the Anthropic models offered here).

A level is only ever a provider's own name, lower case (`low`, `xhigh`, `minimal`, …); `auto`, `adaptive` and
`default` are never levels (fx reserves them). Nothing here holds a key or anything a person wrote.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# The names people see. A level without one is shown as the provider names it, capitalised.
LABELS = {
    "none": "Off", "minimal": "Minimal", "low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high",
    "max": "Max",
}
# Anthropic's ladder, lowest first: every level is checked against the model's capabilities.
_ANTHROPIC_LEVELS = ("low", "medium", "high", "xhigh", "max")
_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
_RESERVED = {"auto", "adaptive", "default"}
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,23}$")
FETCHED = frozenset({"anthropic", "xai", "openrouter", "deepseek"})
REFRESH_HOURS = 24
TIMEOUT = 8.0


@dataclass(frozen=True)
class Effort:
    levels: tuple[str, ...]
    default: str | None = None  # the provider's own when the request sends none; None: not published

    def to_json(self) -> dict[str, Any]:
        return {"levels": list(self.levels), "default": self.default}

    @classmethod
    def of(cls, raw: Any) -> Effort | None:
        if not isinstance(raw, dict):
            return None
        return _effort(raw.get("levels"), raw.get("default"))


def _effort(levels: Any, default: Any = None) -> Effort | None:
    if not isinstance(levels, list | tuple):
        return None
    kept = [str(level).strip().lower() for level in levels if isinstance(level, str)]
    kept = [level for level in dict.fromkeys(kept) if _NAME.match(level) and level not in _RESERVED]
    if not kept:
        return None
    kept.sort(key=lambda level: (_ORDER.index(level) if level in _ORDER else len(_ORDER), level))
    chosen = default.strip().lower() if isinstance(default, str) else None
    return Effort(tuple(kept), chosen if chosen in kept else None)


# From each provider's documentation (2026-11). Anthropic's stand in until the person's key has been read.
KNOWN: dict[str, Effort] = {
    "anthropic:claude-fable-5-2": Effort(_ANTHROPIC_LEVELS, "medium"),
    "anthropic:claude-opus-5-5": Effort(_ANTHROPIC_LEVELS, "medium"),
    "anthropic:claude-sonnet-5": Effort(_ANTHROPIC_LEVELS, "medium"),
    "anthropic:claude-sonnet-5-5": Effort(_ANTHROPIC_LEVELS, "medium"),
    "anthropic:claude-haiku-5-5": Effort(_ANTHROPIC_LEVELS, "medium"),
    # OpenAI's reasoning models (`reasoning.effort` / `reasoning_effort`).
    "openai:gpt-6.3-astra": Effort(("low", "medium", "high", "xhigh", "max"), "medium"),
    "openai:gpt-6.3-astra-fast": Effort(("low", "medium", "high", "xhigh", "max"), "medium"),
    "openai:gpt-5.5": Effort(("low", "medium", "high", "xhigh"), "medium"),
    "openai:gpt-5.4-mini": Effort(("low", "medium", "high"), "medium"),
    # Gemini 4, Helium & Gemini 3 thinking levels (`thinking_level`).
    "google_genai:gemini-helium": Effort(("minimal", "low", "medium", "high", "xhigh"), "medium"),
    "google_genai:gemini-4-carbon": Effort(("low", "medium", "high", "xhigh"), "medium"),
    "google_genai:gemini-4-neon": Effort(("minimal", "low", "medium", "high"), "medium"),
    "google_genai:gemini-4-hydrogen": Effort(("minimal", "low", "medium", "high"), "medium"),
    "google_genai:gemini-3.1-pro-preview": Effort(("low", "medium", "high"), "medium"),
    "google_genai:gemini-3.8-flash": Effort(("minimal", "low", "medium", "high"), "medium"),
    # Groq's gpt-oss (`reasoning_effort`).
    "groq:openai/gpt-oss-120b": Effort(("low", "medium", "high"), "medium"),
    "openrouter:openai/gpt-5.5": Effort(("low", "medium", "high", "xhigh"), "medium"),
}


def label(level: str) -> str:
    return LABELS.get(level, level.capitalize())


# -- what each provider's models API says -------------------------------------------------------------------------

def parse_anthropic(body: Any) -> dict[str, Effort]:
    out: dict[str, Effort] = {}
    for model in _items(body):
        effort = (model.get("capabilities") or {}).get("effort")
        if not isinstance(effort, dict) or not _supported(effort):
            out[str(model.get("id"))] = Effort(())
            continue
        levels = [level for level in _ANTHROPIC_LEVELS if _supported(effort.get(level))]
        levels += [name for name, value in effort.items() if name not in _ANTHROPIC_LEVELS and _supported(value)]
        out[str(model.get("id"))] = _effort(levels, effort.get("default")) or Effort(())
    return out


def parse_xai(body: Any) -> dict[str, Effort]:
    out: dict[str, Effort] = {}
    for model in _items(body, "models"):
        caps = model.get("capabilities") if isinstance(model.get("capabilities"), dict) else model
        levels = caps.get("reasoning_effort") or model.get("reasoning_effort")
        default = caps.get("default_reasoning_effort") or model.get("default_reasoning_effort")
        for name in [model.get("id"), *(model.get("aliases") or [])]:
            if isinstance(name, str):
                out[name] = _effort(levels, default) or Effort(())
    return out


def parse_openrouter(body: Any) -> dict[str, Effort]:
    out: dict[str, Effort] = {}
    for model in _items(body):
        reasoning = model.get("reasoning") if isinstance(model.get("reasoning"), dict) else {}
        out[str(model.get("id"))] = _effort(reasoning.get("supported_efforts"), reasoning.get("default_effort")) or Effort(())
    return out


def parse_deepseek(body: Any) -> dict[str, Effort]:
    out: dict[str, Effort] = {}
    for model in _items(body):
        effort = model.get("effort") if isinstance(model.get("effort"), dict) else {}
        out[str(model.get("id"))] = _effort(effort.get("supported_levels"), effort.get("default_level")) or Effort(())
    return out


def _items(body: Any, key: str = "data") -> list[dict[str, Any]]:
    items = body.get(key) if isinstance(body, dict) else None
    return [item for item in items or [] if isinstance(item, dict) and item.get("id")]


def _supported(value: Any) -> bool:
    return isinstance(value, dict) and value.get("supported") is True


@dataclass(frozen=True)
class _Source:
    url: str
    parse: Any
    headers: dict[str, str] = field(default_factory=dict)
    paged: bool = False


def _source(provider: str, key: str) -> _Source | None:
    if provider == "anthropic":
        return _Source("https://api.anthropic.com/v1/models?limit=1000", parse_anthropic,
                       {"x-api-key": key, "anthropic-version": "2023-06-01"}, paged=True)
    if provider == "xai":
        return _Source("https://api.x.ai/v1/language-models", parse_xai, {"Authorization": f"Bearer {key}"})
    if provider == "openrouter":
        return _Source("https://openrouter.ai/api/v1/models", parse_openrouter, {"Authorization": f"Bearer {key}"})
    if provider == "deepseek":
        return _Source("https://api.deepseek.com/models", parse_deepseek, {"Authorization": f"Bearer {key}"})
    return None


async def fetch(provider: str, key: str, client: httpx.AsyncClient | None = None) -> dict[str, Effort] | None:
    """Each model's levels by its bare id, as the provider reports them with this key; None for a provider that
    publishes none, or when the request fails (the caller keeps what it had)."""
    source = _source(provider, key)
    if source is None:
        return None
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)
    try:
        found: dict[str, Effort] = {}
        url: str | None = source.url
        for _ in range(10):  # Anthropic pages its list; the rest answer in one
            response = await client.get(url, headers=source.headers)
            response.raise_for_status()
            body = response.json()
            found.update(source.parse(body))
            after = body.get("last_id") if source.paged and isinstance(body, dict) and body.get("has_more") else None
            if not after:
                break
            url = f"{source.url}&after_id={after}"
        return found
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("model effort: %s's models list didn't load (%s)", provider, exc.__class__.__name__)
        return None
    finally:
        if own:
            await client.aclose()


def efforts(models: list[str], fetched: dict[str, dict[str, Any]] | None = None) -> dict[str, Effort]:
    """The levels of each of these models ("provider:model") that has any: what its provider reported for the
    person's key when it has, else `KNOWN`. A model the provider reported without levels gets none."""
    fetched = fetched or {}
    out: dict[str, Effort] = {}
    for model in models:
        provider, _, bare = model.partition(":")
        reported = fetched.get(provider)
        if isinstance(reported, dict) and bare in reported:
            effort = Effort.of(reported[bare])
        else:
            effort = KNOWN.get(model)
        if effort and effort.levels:
            default = "medium" if "medium" in effort.levels else effort.default
            out[model] = Effort(effort.levels, default)
    return out


def to_store(found: dict[str, Effort]) -> dict[str, Any]:
    return {model: effort.to_json() for model, effort in found.items()}
