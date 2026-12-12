"""Chat models use only the instructing person's own provider credentials."""
from __future__ import annotations

import re
from http import HTTPStatus

from dotrix_backend.core.errors import DomainError, Unprocessable
from dotrix_backend.core.model_providers import (
    OWN_ENDPOINTS as OWN_ENDPOINTS,
)
from dotrix_backend.core.model_providers import (
    PROVIDERS,
    Provider,
)
from dotrix_backend.core.model_providers import (
    available_models as available_models,
)
from dotrix_backend.core.model_providers import (
    has_key as has_key,
)
from dotrix_backend.core.settings import Settings


class ModelUnavailable(DomainError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "model_unavailable"


class ModelNotAvailable(Unprocessable):
    code = "model_not_available"


# provider -> the requesting person's own key (model_keys.run_keys)
Keys = dict[str, str]


def provider_of(model: str) -> Provider:
    name = model.split(":", 1)[0] if ":" in model else ""
    provider = PROVIDERS.get(name)
    if provider is None:
        raise ModelUnavailable(
            f"Unsupported model {model!r}; use one of: "
            + ", ".join(f"{p}:<model>" for p in PROVIDERS)
        )
    return provider


def key_for(settings: Settings, model: str, keys: Keys | None = None) -> str | None:
    """A run uses only the requesting person's supplied key."""
    provider = model.partition(":")[0]
    if keys and keys.get(provider):
        return keys[provider]
    return None


# -- a provider refusing for its limits ------------------------------------------------------

_LIMIT_MARKERS = (
    "rate limit", "rate_limit", "ratelimit", "resource_exhausted", "resource exhausted", "quota",
    "insufficient_quota", "credit balance", "too many requests",
)


def limit_error(exc: BaseException) -> str | None:
    """When `exc` is a provider refusing for a rate limit, quota, or spent credit (HTTP 429, or
    Anthropic's "credit balance is too low"), what it said in a line; None for anything else."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        status = getattr(current, "status_code", None) or getattr(getattr(current, "response", None), "status_code", None)
        text = str(current)
        name = type(current).__name__.lower()
        if status == 429 or "ratelimit" in name or "resourceexhausted" in name or any(m in text.lower() for m in _LIMIT_MARKERS):
            return " ".join(text.split())[:300] or type(current).__name__
        current = current.__cause__ or current.__context__
    return None


_RESET_IN = re.compile(r"(?:retry|try again)[^0-9]{0,30}?(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|m|min|minutes?)\b", re.I)
_RETRY_DELAY = re.compile(r"retry_?delay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.I)


def limit_resets_in(exc: BaseException) -> float | None:
    """Seconds until a provider's limit resets, when it says (a Retry-After header, Google's
    retryDelay, or "try again in 20s"); None when it doesn't."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        headers = getattr(getattr(current, "response", None), "headers", None) or {}
        try:
            after = headers.get("retry-after")
            if after is not None:
                return max(0.0, float(after))
        except (TypeError, ValueError):
            pass
        text = str(current)
        if m := _RETRY_DELAY.search(text):
            return float(m.group(1))
        if m := _RESET_IN.search(text):
            value, unit = float(m.group(1)), m.group(2).lower()
            return value / 1000 if unit == "ms" else value * 60 if unit.startswith("m") and unit != "ms" else value
        current = current.__cause__ or current.__context__
    return None
