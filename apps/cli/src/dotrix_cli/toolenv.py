"""What a coding tool started by `dotrix runner` gets in its environment: what it needs to run, and
its own provider's settings, never the rest of this machine's credentials."""
from __future__ import annotations

import re
from collections.abc import Mapping

# Host credentials are not part of the tool's environment. Keep the execution settings it needs
# and explicit provider/tool settings, on every platform.
EXECUTION_ENV = frozenset({
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA",
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "USER", "LOGNAME", "SHELL", "TMP", "TEMP", "TMPDIR",
    "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "TERM", "COLORTERM", "TZ",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
})
ANTHROPIC_ENV = frozenset({
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
})
OPENAI_ENV = frozenset({"OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"})
TOOL_ENV = {
    "claude-code": ANTHROPIC_ENV | {
        "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
    },
    "codex": OPENAI_ENV | {"CODEX_API_KEY", "CODEX_HOME"},
    "fx": {"FX_HOME", "AI_GATEWAY_API_KEY", "VERCEL_OIDC_TOKEN", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"},
    "opencode": ANTHROPIC_ENV | OPENAI_ENV | {
        "GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY", "GOOGLE_GEMINI_BASE_URL",
        "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT", "OPENCODE_DISABLE_AUTOUPDATE",
    },
    "antigravity": {
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION",
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    },
}


def tool_environment(tool: str, environ: Mapping[str, str]) -> dict[str, str]:
    """An allowlist, rather than host inheritance or broad credential-name prefixes."""
    allowed = EXECUTION_ENV | TOOL_ENV[tool]
    if tool == "claude-code":
        allowed = allowed | {"DOTRIX_CODING_NETWORK_ALLOW"}  # read by its native sandbox's relay, never the tool
    if tool == "fx":
        allowed = allowed | {"DOTRIX_CODING_WEB_TOOLS", "DOTRIX_SEARCH_PROVIDER", "DOTRIX_SEARXNG_URL",
                             "DOTRIX_CODING_NETWORK_ALLOW", "DOTRIX_WSL_DISTRO", "DOTRIX_WSL_FX"}
        from .fx_local import profile_source, read_settings

        try:
            settings = read_settings(profile_source(dict(environ)))
            provider = settings.get("provider", "gateway")
            auth = settings.get("providers", {}).get(provider, {}).get("auth", {})
            key = auth.get("env")
            if isinstance(key, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) and key.upper().endswith(("KEY", "TOKEN")):
                allowed = allowed | {key.upper()}
            if provider == "grok":
                allowed = allowed | {"XAI_API_KEY"}
        except (OSError, ValueError, AttributeError):
            pass  # preparing the profile reports malformed settings; never broaden the environment
    return {key: value for key, value in environ.items() if key.upper() in allowed}
