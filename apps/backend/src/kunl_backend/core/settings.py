from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    NoDecode,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

# Never load a .env from whichever app happens to be the working directory.
# An explicit backend file is exclusive; the root file is a legacy fallback for
# existing installations that have not moved their server settings yet.
REPO_ROOT_ENV = Path(__file__).resolve().parents[5] / ".env"
BACKEND_ENV = Path(__file__).resolve().parents[3] / ".env"


def settings_env_file(backend: Path = BACKEND_ENV, legacy: Path = REPO_ROOT_ENV) -> Path:
    return backend if backend.is_file() else legacy


_CONFIG = SettingsConfigDict(
    env_prefix="DOTRIX_", env_file=settings_env_file(), extra="ignore"
)
# Settings where an empty value means something of its own, not "unset" (see Settings._empty_is_unset).
EMPTY_MEANS_SOMETHING = frozenset({"embedding_model"})


class DatabaseSettings(BaseSettings):
    """Just what migrations and test setup need, so they don't require app secrets."""

    model_config = _CONFIG

    # Required, no default: credentials only ever come from the environment / .env.
    database_url: str
    database_echo: bool = False

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Prefer `KUNL_*` environment variables while preserving legacy `DOTRIX_*` fallback."""
        kunl_env = EnvSettingsSource(settings_cls, env_prefix="KUNL_")
        kunl_dotenv = DotEnvSettingsSource(
            settings_cls,
            env_file=settings_cls.model_config.get("env_file"),
            env_prefix="KUNL_",
        )
        return (init_settings, kunl_env, env_settings, kunl_dotenv, dotenv_settings, file_secret_settings)


class Settings(DatabaseSettings):
    standalone_code_enabled: bool = False
    model_config = _CONFIG

    @model_validator(mode="before")
    @classmethod
    def _empty_is_unset(cls, data: Any) -> Any:
        """An empty value (`KEY=` in .env, or a Compose variable left blank) is the same as no value,
        so the default applies, except where empty is a choice (an empty embedding model: search
        by keywords only)."""
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if v != "" or k in EMPTY_MEANS_SOMETHING}
        return data

    @field_validator("alert_emails", mode="before")
    @classmethod
    def _alert_emails(cls, value: Any) -> Any:
        """Comma-separated (`a@x.com, b@x.com`) or a JSON list."""
        if isinstance(value, str):
            text = value.strip()
            items = json.loads(text) if text.startswith("[") else text.split(",")
            return [str(item).strip() for item in items if str(item).strip()]
        return value

    # "staging" and "production" are deployed: secure cookies, and the checks in _safe_for_production.
    env: Literal["development", "test", "staging", "production"] = "development"
    deployment_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,64}$")
    log_level: str = "INFO"
    log_json: bool = True
    # 127.0.0.1, not localhost: on Windows "localhost" tries IPv6 first and stalls.
    redis_url: str = "redis://127.0.0.1:6379/0"
    redis_ca_pem: str | None = None
    cors_origins: list[str] = ["http://localhost:3000"]
    # Swagger UI (/docs), ReDoc (/redoc), and /openapi.json. Turn off to hide the API surface.
    docs_enabled: bool = True
    # Team workspaces (invites, roles, members). Personal workspaces launch first, so
    # a deployed server (staging, production) hides Team workspaces unless this is set to true;
    # development and tests keep them. Off: none can be created or opened, invites are refused, and
    # the web app shows only personal workspaces. Their data is kept, so turning it on brings them back.
    teams: bool | None = Field(
        default=None, validation_alias=AliasChoices("DOTRIX_TEAMS", "DOTRIX_ORGANISATIONS", "teams")
    )
    # `run_script` for Nova (agents/scripts.py): several read tool calls in one sandboxed script, so a long read
    # takes fewer model steps. Experimental: on in development and tests, off on a deployed server unless this is
    # set to true, until real runs show what it saves.
    agent_scripts: bool | None = None
    # Unified project conversation default for newly created projects: on in staging, opt-in
    # elsewhere unless explicitly set (`DOTRIX_UNIFIED_CONVERSATION_DEFAULT=true|false`).
    # Disabling rolls back defaults without touching existing runs or history.
    unified_conversation_default: bool | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "KUNL_UNIFIED_CONVERSATION_DEFAULT", "DOTRIX_UNIFIED_CONVERSATION_DEFAULT", "unified_conversation_default"
        ),
    )

    # Pause new Nova-to-Kai handoffs without changing direct coding or admitted runs.
    nova_kai_handoffs_enabled: bool = True

    # Unified single-agent Project Chat over official `fx acp` + on-demand bounded subagents.
    one_agent_acp: bool | None = Field(
        default=None, validation_alias=AliasChoices("KUNL_ONE_AGENT_ACP", "DOTRIX_ONE_AGENT_ACP", "one_agent_acp")
    )
    one_agent_subagents_enabled: bool = True
    one_agent_fx_bin: str = "fx"
    one_agent_fx_upstream_for_new: bool | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "KUNL_ONE_AGENT_FX_UPSTREAM_FOR_NEW", "DOTRIX_ONE_AGENT_FX_UPSTREAM_FOR_NEW", "one_agent_fx_upstream_for_new"
        ),
    )
    one_agent_fx_upstream_bin: str = "/opt/kunl/fx-upstream/fx"
    one_agent_max_subagents: int = Field(default=5, ge=0, le=5)

    # Multi-worker `/swarm` coordination on top of unified `fx acp` Project Chat.
    swarm_enabled: bool | None = Field(
        default=None, validation_alias=AliasChoices("KUNL_SWARM_ENABLED", "DOTRIX_SWARM_ENABLED", "swarm_enabled")
    )
    swarm_max_active_workers: int = Field(default=5, ge=1, le=5)
    swarm_max_wakeups: int = Field(default=30, ge=1, le=200)

    # Auth. The secret is required and never has a default.
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_issuer: str = "dotrix"
    # The secret that opens the admin console's first sign-up (apps/admin). Required to create
    # that account on staging and production; unset there, admin sign-up stays closed.
    admin_bootstrap_token: SecretStr | None = Field(default=None, min_length=24)
    # The admin console's own address, used for links in admin emails (invites). Unset: invites
    # can't be emailed, and the API returns the link's path for the owner to pass on.
    admin_url: str | None = None
    cloudflare_analytics_account_id: str | None = None
    cloudflare_analytics_site_tag: str | None = None
    cloudflare_analytics_api_token: SecretStr | None = None
    # Who is emailed when the deployment needs attention (comma-separated or a JSON list). Empty: the
    # admin console's active owners.
    alert_emails: Annotated[list[str], NoDecode] = []
    # How often the worker checks for conditions worth an email (a condition is emailed once it
    # holds on two checks in a row).
    alert_interval_minutes: int = Field(default=5, ge=1, le=60)
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    email_verification_ttl_hours: int = 48
    password_reset_ttl_minutes: int = 60
    magic_link_ttl_minutes: int = 15

    # Base URL of the web app, used to build links in emails.
    app_url: str = "http://localhost:3000"
    # Console logs email in development. Select Cloudflare explicitly for its Email Sending API.
    # Unset retains the existing default: Sendly when its key is set, otherwise console.
    email_backend: Literal["console", "sendly", "cloudflare"] | None = None
    # The From address, e.g. "dotrix <no-reply@yourdomain.com>", on a domain verified with the
    # provider. Unset: the provider account's default (Sendly's shared address with a test key).
    email_from: str | None = None
    # Sendly API key: sk_test_… (validates and logs, never delivers) or sk_live_…
    sendly_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("DOTRIX_SENDLY_API_KEY", "SENDLY_API_KEY", "SENDLY_EMAIL"),
    )
    sendly_api_url: str = "https://api.sendlyai.com"
    cloudflare_email_account_id: str | None = None
    cloudflare_email_api_token: SecretStr | None = None

    # Sign in with GitHub (a GitHub App or OAuth App). Both unset: the option isn't offered.
    github_client_id: str | None = Field(
        default=None, validation_alias=AliasChoices(
            "DOTRIX_GITHUB_CLIENT_ID", "GITHUB_CLIENT_ID", "GITHUB_APP_CLIENT_ID", "GITHUB_OAUTH_CLIENT_ID"
        ),
    )
    github_client_secret: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices(
            "DOTRIX_GITHUB_CLIENT_SECRET", "GITHUB_CLIENT_SECRET", "GITHUB_APP_CLIENT_SECRET", "GITHUB_OAUTH_CLIENT_SECRET"
        ),
    )
    # Where GitHub sends people back. Unset: the callback URL registered on the app, which
    # should be the web app's {app_url}/api/auth/github/callback or this API's
    # /v1/auth/oauth/github/callback (which forwards there).
    github_redirect_uri: str | None = None

    # The GitHub App's repository access (connecting projects' repos; agents v2 step 5). The same
    # app as sign-in. Unset: connecting repos isn't offered (pasting a repo address still works).
    github_app_id: str | None = Field(default=None, validation_alias=AliasChoices("DOTRIX_GITHUB_APP_ID", "GITHUB_APP_ID"))
    # The app's public name in its URL (github.com/apps/<slug>), for the install page.
    github_app_slug: str | None = Field(
        default=None, validation_alias=AliasChoices("DOTRIX_GITHUB_APP_SLUG", "GITHUB_APP_SLUG")
    )
    # The app's private key (PEM), inline or from a file; it signs the app's tokens to GitHub.
    github_app_private_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("DOTRIX_GITHUB_APP_PRIVATE_KEY", "GITHUB_APP_PRIVATE_KEY")
    )
    github_app_private_key_path: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DOTRIX_GITHUB_APP_PRIVATE_KEY_PATH", "GITHUB_APP_PRIVATE_KEY_PATH"),
    )
    # Checks that webhook deliveries come from GitHub (X-Hub-Signature-256).
    github_webhook_secret: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("DOTRIX_GITHUB_WEBHOOK_SECRET", "GITHUB_WEBHOOK_SECRET")
    )

    # Checkouts of connected repos for agents to read (agents v2 step 5b): a folder on the machine
    # that runs agents (the worker, or the API in local mode), and the largest repo it keeps.
    code_dir: str = "~/.cache/dotrix/code"
    code_max_mb: int = Field(default=500, ge=1)
    # Coding runs (step 5c): Claude Code or Codex editing a checkout in a sandbox.
    # - "openshell" (development): an OpenShell sandbox per run (its gateway set up and selected with
    #   the OpenShell CLI; see infra/coding/README.md), with a policy and the model key injected
    # - "docker-cloud" (staging and production): a Docker Cloud sandbox (microVM) per run, from the
    #   coding image in a registry, its network limited to the model API (modules/coding/docker_cloud.py)
    # - "local": a temporary folder on this machine, no isolation (development only)
    # - "off": "Start coding" is refused
    coding_sandbox: Literal["off", "openshell", "docker-cloud", "local"] = "off"
    openshell_bin: str = "openshell"
    coding_image: str = "dotrix-coding:latest"  # the sandbox image (infra/coding/Dockerfile)
    coding_environment_images: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*@sha256:[0-9a-f]{64}$")]] = Field(default_factory=list)
    # Docker Cloud sandboxes: the Docker ID and a personal access token with Cloud Sandboxes access
    # (sandbox:use); the coding image must then be a registry reference Docker can pull.
    docker_cloud_url: str = "https://connect.docker.com/sandboxes"
    docker_cloud_id: str | None = None
    docker_cloud_pat: SecretStr | None = None
    # The model key as a Docker secret (the sandbox holds a placeholder; Docker writes the key into the model
    # API's requests). Off: the key is in each process's environment, and extra allowed hosts are refused.
    docker_cloud_key_injection: bool = True
    # Between turns a session's Docker Cloud sandbox sleeps (stopped, its files kept) for up to this many days,
    # then is deleted (0: never sleeps); at most this many sleep per workspace (the oldest goes first).
    coding_sleep_days: int = Field(default=7, ge=0, le=30)
    coding_sleep_max: int = Field(default=5, ge=0, le=50)
    # Which tool codes: "auto" picks fx where supported; "legacy" rolls back defaults to Claude Code/Codex/OpenCode.
    coding_agent: Literal["auto", "legacy", "claude-code", "codex", "opencode", "fx", "antigravity"] = "auto"  # Default, overridable per person/run.
    coding_claude_model: str | None = None  # Claude Code's default when unset
    coding_codex_model: str | None = None  # Codex's default when unset
    coding_antigravity_model: str | None = None  # Antigravity's default when unset
    # Antigravity (`agy`) is not installed in the default cloud coding image; enable only with a custom image containing `agy`.
    coding_antigravity_cloud_enabled: bool = False
    # OpenCode's model, as everywhere in dotrix ("anthropic:claude-sonnet-5-5"): its provider decides
    # the key it runs on and the one host the sandbox lets it reach. Required for OpenCode.
    coding_opencode_model: str | None = None
    # fx as Kai's engine (infra/coding/fx-acp.mjs drives `fx acp` in the sandbox): chosen when a person picks it
    # or `coding_agent` is "fx". Its model: "provider:model" on an OpenAI-compatible endpoint (OpenAI,
    # Anthropic, xAI, DeepSeek, Mistral, Groq, OpenRouter, NVIDIA).
    coding_fx_model: str | None = None
    coding_fx_upstream_for_new: bool = False
    coding_fx_driver: str = "/opt/dotrix/fx-acp.mjs"  # where the coding image puts the driver
    coding_browser_engine: Literal["playwright", "agent-browser"] = "playwright"
    coding_timeout_minutes: int = Field(default=30, ge=1, le=240)
    # A working coding run's lease: its worker renews it every third of this. A run whose lease
    # lapses (the worker or its host died) needs recovery, found within about this long.
    coding_lease_seconds: int = Field(default=120, ge=30, le=3600)
    # A working agent (chat) run's lease, renewed every third of it. A run whose lease lapses is
    # picked up again from its last checkpoint by the worker's sweep, at most AGENT_MAX_ATTEMPTS times.
    agent_lease_seconds: int = Field(default=90, ge=15, le=3600)
    # Preserve a bounded private history for read-only built-in specialist tasks.
    specialist_continuity: bool = False
    specialist_concurrency: int = Field(default=4, ge=1, le=6)
    # A session's sandbox stays up between turns (Phase B) until it's unused this long, at most this
    # many per workspace (0: never kept; each turn starts fresh and resumes from the saved transcript).
    coding_idle_minutes: int = Field(default=30, ge=1, le=24 * 60)
    coding_warm_max: int = Field(default=3, ge=0, le=50)
    # A warm sandbox where Kai left commands running (fx: a long test suite, a local CI run) stays up past the
    # idle time while one runs, until this long after its turn ended; then it's let go and they end with it.
    coding_background_minutes: int = Field(default=6 * 60, ge=0, le=48 * 60)
    # Coding runs working at once in one worker; the rest wait for a free sandbox ("Waiting for a
    # free sandbox"). 0: no limit. Size it to the machine: each run may use the memory and CPUs below.
    coding_parallel: bool = False
    coding_max_runs: int = Field(default=2, ge=0, le=100)
    # Each Docker Cloud sandbox's CPUs (docker_cloud.size_for picks the size from them).
    coding_cpus: float = Field(default=2.0, gt=0, le=64)
    # The GitHub organisation coding branches are pushed to: the app forks each repo there (it needs
    # Administration and Contents write on it), so the PR's CI never gets the repo's secrets. Unset:
    # branches go to the repo itself (development only).
    coding_fork_owner: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{1,39}$")

    # Object storage for document originals: any S3-compatible store (RustFS locally).
    # Leave the endpoint and keys unset to run without uploads (they answer 503).
    s3_endpoint_url: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_bucket: str = "dotrix-documents"
    s3_region: str = "us-east-1"
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    # What one workspace may store in uploads (document originals and task attachments), in MB;
    # 0 is unlimited. Unset: 1024 on a deployed server, unlimited in development and tests.
    # A workspace's own `storage_limit_mb` (set in the admin console) overrides it.
    workspace_storage_mb: int | None = Field(default=None, ge=0)

    # Legacy configuration accepted during upgrades. Platform runs never use these keys:
    # every person connects their own encrypted credentials in Account → Your models.
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("ANTHROPIC_API_KEY", "DOTRIX_ANTHROPIC_API_KEY")
    )
    openai_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("OPENAI_API_KEY", "DOTRIX_OPENAI_API_KEY")
    )
    google_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GOOGLE_API_KEY", "DOTRIX_GOOGLE_API_KEY")
    )
    xai_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("XAI_API_KEY", "DOTRIX_XAI_API_KEY"))
    deepseek_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("DEEPSEEK_API_KEY", "DOTRIX_DEEPSEEK_API_KEY"))
    mistral_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("MISTRAL_API_KEY", "DOTRIX_MISTRAL_API_KEY"))
    groq_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("GROQ_API_KEY", "DOTRIX_GROQ_API_KEY"))
    openrouter_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("OPENROUTER_API_KEY", "DOTRIX_OPENROUTER_API_KEY"))
    nvidia_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("NVIDIA_API_KEY", "DOTRIX_NVIDIA_API_KEY"))
    # People connect their own provider keys (Account → Your models), stored encrypted with
    # these Fernet keys: comma-separated, the first encrypts, every one decrypts (to rotate, put
    # a new key first and re-save). None: people can't connect keys.
    encryption_key: SecretStr | None = None
    # Ignored legacy compatibility flag. Every model call requires the instructing user's key.
    server_model_keys: bool = False  # Legacy setting; shared/server fallback is disabled unconditionally.
    # Model for new projects ("provider:model"); each project can change its own.
    default_model: str = "anthropic:claude-sonnet-5"
    # Models a conversation can be started on; only those whose provider has a key are offered.
    models: list[str] = [
        "google_genai:gemini-3.8-flash",
        "google_genai:gemini-helium",
        "google_genai:gemini-4-hydrogen",
        "google_genai:gemini-4-neon",
        "google_genai:gemini-4-carbon",
        "google_genai:gemini-3.1-pro-preview",
        "anthropic:claude-fable-5-2",
        "anthropic:claude-opus-5-5",
        "anthropic:claude-sonnet-5-5",
        "anthropic:claude-sonnet-5",
        "anthropic:claude-haiku-5-5",
        "anthropic:claude-haiku-4-5-20251001",
        "openai:gpt-6.3-astra",
        "openai:gpt-6.3-astra-fast",
        "openai:gpt-5.5",
        "openai:gpt-5.4-mini",
        "xai:grok-4.7",
        "deepseek:deepseek-flash",
        "mistral:mistral-small-latest",
        "groq:openai/gpt-oss-120b",
        "openrouter:openai/gpt-5.5",
        # NVIDIA's hosted models, free to try (rate limited). Each passed a live check (2026-11-10): a streamed
        # tool call with each delta's index and a tool_calls finish (libfx needs both), then an answer from the
        # tool's result, in under ~6 s. Most others NVIDIA lists answer 404 or are too slow.
        "nvidia:nvidia/nemotron-3-ultra-550b-a55b",
        "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b",
        "nvidia:nvidia/nemotron-3.5-bolt-e4b",
        "nvidia:mistralai/mistral-large-4-1t-a52b",
        "nvidia:google/gemma-4-31b-it",
        "nvidia:poolside/laguna-xs-2.1",
    ]
    # Juno's reviews of Kai's PRs, and its look at their failed CI, posted on the PR as comments (never
    # approvals); needs the GitHub App's Pull requests (write). Off: they stay in dotrix only.
    github_pr_reviews: bool = True
    # Watch CI on Kai's PRs (check_suite deliveries): a failure starts Juno on it, with the failed jobs' logs
    # when the App has Actions (read). Off: CI is ignored.
    github_ci_monitor: bool = True
    # How hard the conversation's own model (Nova's) thinks before it answers, per provider, and shows it
    # (agents/llm.py `thinking_options`): Anthropic's effort (low … max; Haiku 5.5 rarely thinks at its
    # default, medium), OpenAI's reasoning effort. A provider left out keeps its own defaults and shows none.
    chat_thinking_effort: dict[str, str] = {"anthropic": "high", "openai": "medium"}
    # Read each provider's models list with a person's own key for the effort levels its models take
    # (core/model_effort.py), when the key is saved and daily. None: on, except in tests (no network there).
    model_effort_fetch: bool | None = None

    @property
    def model_effort_fetch_enabled(self) -> bool:
        return self.model_effort_fetch if self.model_effort_fetch is not None else self.env != "test"
    # USD per million tokens, (input, cached input, cache write, output), for coding engines that report
    # tokens but no cost (Codex, fx); added to and replacing core/model_prices.py's PRICES.
    model_prices: dict[str, list[float]] = {}
    # Automation runs a workspace may start per day (UTC), across all its projects; 0: no limit
    # (the default: creators run on their own keys, and their provider's limits apply).
    automation_daily_runs: int = Field(default=0, ge=0)
    # Tokens (input + output) a workspace's automation runs may use per UTC day; 0: no limit.
    automation_daily_tokens: int = Field(default=0, ge=0)
    # Changes agents may make without a person approving them (owners' standing rules): per run
    # step, and per workspace per UTC day. Past either, the change waits for approval as usual.
    unattended_changes_per_run: int = Field(default=20, ge=0)
    unattended_changes_per_day: int = Field(default=200, ge=0)
    # A conversation's older turns are summarised once its prompt passes this many tokens
    # (the most recent turns are kept word for word).
    summarize_after_tokens: int = Field(default=40_000, ge=5_000)
    # The model that turns documents and issues into vectors for search ("provider:model",
    # google_genai or openai, with that provider's key). Empty: search by keywords only.
    embedding_model: str = "google_genai:gemini-embedding-001"
    # Meaning matches below this cosine similarity are left out (the nearest chunks of an
    # unrelated query are still "nearest"). Depends on the model: measured on
    # gemini-embedding-001, the right passage scored 0.68-0.72 and unrelated queries at most 0.56.
    embedding_min_similarity: float = Field(default=0.6, ge=0, le=1)
    # Shared search for every model: self-hosted SearXNG, or provider-native search.
    # Auto selects SearXNG when its service URL is configured. Fake is for E2E only.
    search_provider: Literal["auto", "searxng", "native", "fake"] = "auto"
    searxng_url: str | None = None
    coding_web_tools: bool = False
    research_max_searches: int = Field(default=10, ge=0, le=100)
    research_max_fetches: int = Field(default=20, ge=0, le=200)
    # Where background work executes (agent runs, emails, password-reset requests):
    # - "local": tasks in the API process (simplest; an API restart cuts runs off)
    # - "worker": queued in Redis and executed by `python -m kunl_backend.worker`; work
    #   survives API restarts and is retried if the worker dies
    # - "inline": inside the request (tests, debugging)
    jobs: Literal["local", "worker", "inline"] = "local"
    # Rate limits on sign-up, login, password reset, and verification emails:
    # "redis" (shared by every API process; required in staging and production), "memory" (this process
    # only), or "off".
    rate_limits: Literal["redis", "memory", "off"] = "memory"
    # Peers whose X-Forwarded-For is believed when finding a caller's IP (the web app's
    # server, a load balancer). Addresses or CIDR ranges.
    trusted_proxies: list[str] = ["127.0.0.1", "::1"]
    # End-to-end tests only: allow the deterministic "e2e:rules" model (no API key, no cost).
    e2e_models: bool = False

    @property
    def is_deployed(self) -> bool:
        return self.env in ("staging", "production")

    @property
    def teams_enabled(self) -> bool:
        return self.teams if self.teams is not None else not self.is_deployed

    @property
    def agent_scripts_enabled(self) -> bool:
        return self.agent_scripts if self.agent_scripts is not None else not self.is_deployed

    @property
    def unified_conversation_enabled(self) -> bool:
        return (
            self.env == "staging"
            if self.unified_conversation_default is None
            else self.unified_conversation_default
        )

    @property
    def one_agent_acp_enabled(self) -> bool:
        return self.env != "test" if self.one_agent_acp is None else self.one_agent_acp

    @property
    def effective_one_agent_max_subagents(self) -> int:
        if not self.one_agent_acp_enabled or not self.one_agent_subagents_enabled:
            return 0
        return max(0, min(5, int(self.one_agent_max_subagents)))

    @property
    def one_agent_fx_upstream_enabled(self) -> bool:
        """Use official fx v0.0.20 for new hosted Project Chat sessions by default when packaged."""
        if self.one_agent_fx_upstream_for_new is not None:
            return self.one_agent_fx_upstream_for_new
        return self.env != "test" and Path(self.one_agent_fx_upstream_bin).is_file()

    @property
    def swarm_available(self) -> bool:
        if not self.one_agent_acp_enabled:
            return False
        return self.env != "test" if self.swarm_enabled is None else self.swarm_enabled

    @property
    def workspace_storage_limit_mb(self) -> int:
        if self.workspace_storage_mb is not None:
            return self.workspace_storage_mb
        return 1024 if self.is_deployed else 0

    @model_validator(mode="after")
    def _safe_for_production(self) -> Settings:
        if self.email_backend is None:
            self.email_backend = "sendly" if self.sendly_api_key else "console"
        if self.email_backend == "sendly" and not self.sendly_api_key:
            raise ValueError("email_backend=sendly needs DOTRIX_SENDLY_API_KEY")
        if self.email_backend == "cloudflare":
            account_id = self.cloudflare_email_account_id or ""
            if len(account_id) != 32 or any(char not in "0123456789abcdefABCDEF" for char in account_id):
                raise ValueError("email_backend=cloudflare needs a valid DOTRIX_CLOUDFLARE_EMAIL_ACCOUNT_ID")
            if not self.cloudflare_email_api_token:
                raise ValueError("email_backend=cloudflare needs DOTRIX_CLOUDFLARE_EMAIL_API_TOKEN")
            if not self.email_from:
                raise ValueError("email_backend=cloudflare needs DOTRIX_EMAIL_FROM")
        if self.is_deployed and self.email_backend == "console":
            raise ValueError("email_backend=console logs tokens; not allowed in staging or production")
        if self.is_deployed and self.rate_limits != "redis":
            raise ValueError("rate_limits must be redis in staging and production (limits shared by every process)")
        if self.search_provider == "searxng" and not self.searxng_url:
            raise ValueError("search_provider=searxng needs DOTRIX_SEARXNG_URL")
        if self.search_provider == "fake" and not self.e2e_models:
            raise ValueError("search_provider=fake is for end-to-end tests (needs DOTRIX_E2E_MODELS=true)")
        if self.coding_sandbox == "docker-cloud":
            if not self.docker_cloud_id or self.docker_cloud_pat is None:
                raise ValueError("coding_sandbox=docker-cloud needs DOTRIX_DOCKER_CLOUD_ID and DOTRIX_DOCKER_CLOUD_PAT")
            if "/" not in self.coding_image.split("@")[0]:
                raise ValueError("coding_sandbox=docker-cloud pulls the coding image from a registry: set "
                                 "DOTRIX_CODING_IMAGE to its reference (e.g. docker.io/acme/dotrix-coding:0.1.0)")
        if self.is_deployed and self.coding_sandbox == "local":
            raise ValueError("coding_sandbox=local runs coding agents unisolated; not allowed in staging or production")
        if self.is_deployed and self.coding_sandbox != "off" and not self.coding_fork_owner:
            raise ValueError("coding runs need DOTRIX_CODING_FORK_OWNER in staging and production (branches pushed "
                             "to the repo itself get its secrets in CI)")
        if self.is_deployed and self.coding_sandbox != "off" and self.coding_max_runs == 0:
            raise ValueError("DOTRIX_CODING_MAX_RUNS must be positive in staging and production")
        if self.is_deployed and self.e2e_models:
            raise ValueError("e2e_models is for end-to-end tests; not allowed in staging or production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment


@lru_cache
def get_database_settings() -> DatabaseSettings:
    return DatabaseSettings()  # type: ignore[call-arg]
