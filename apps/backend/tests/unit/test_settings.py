"""Settings: which environments exist, and what a deployed one (staging, production) refuses."""
import pytest
from fastapi import Response
from pydantic import ValidationError

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.identity.auth.schemas import TokenPair
from dotrix_backend.modules.identity.web.session import set_session

BASE = {
    "database_url": "postgresql+asyncpg://localhost/unused",
    "jwt_secret": "test-only-jwt-secret-not-used-anywhere-else",
}
DEPLOYED = {"email_backend": "sendly", "DOTRIX_SENDLY_API_KEY": "sk_test_not_a_real_key", "rate_limits": "redis"}


def settings(**values: object) -> Settings:
    return Settings(**{**BASE, **values})  # type: ignore[arg-type]


def test_an_unknown_environment_is_refused() -> None:
    with pytest.raises(ValidationError, match="env"):
        settings(env="prod", **DEPLOYED)


@pytest.mark.parametrize("env", ["staging", "production"])
def test_deployed_environments_get_the_production_checks(env: str) -> None:
    assert settings(env=env, **DEPLOYED).is_deployed
    with pytest.raises(ValueError, match="rate_limits must be redis"):
        settings(env=env, **{**DEPLOYED, "rate_limits": "memory"})
    with pytest.raises(ValueError, match="email_backend=console"):
        settings(env=env, **{**DEPLOYED, "email_backend": "console"})
    with pytest.raises(ValueError, match="coding_sandbox=local"):
        settings(env=env, **DEPLOYED, coding_sandbox="local")


@pytest.mark.parametrize("env", ["development", "test"])
def test_local_environments_are_not_deployed(env: str) -> None:
    assert not settings(env=env, rate_limits="memory").is_deployed


@pytest.mark.parametrize(("env", "secure"), [("development", False), ("staging", True), ("production", True)])
def test_session_cookies_are_secure_when_deployed(env: str, secure: bool) -> None:
    extra = DEPLOYED if env != "development" else {}
    response = Response()
    tokens = TokenPair(access_token="a", refresh_token="r", expires_in=900)
    set_session(response, tokens, settings(env=env, **extra))
    cookies = [v for k, v in response.raw_headers if k == b"set-cookie" and b"Max-Age=0" not in v]
    session_cookies = [c.decode() for c in cookies if c.split(b"=")[0] in (b"dx_access", b"dx_refresh", b"dx_session")]
    assert session_cookies and all(("; Secure" in c or "; secure" in c) == secure for c in session_cookies)


@pytest.mark.parametrize("env", ["staging", "production"])
def test_deployed_coding_runs_push_to_a_fork(env: str) -> None:
    with pytest.raises(ValueError, match="DOTRIX_CODING_FORK_OWNER"):
        settings(env=env, **DEPLOYED, coding_sandbox="openshell")
    assert settings(env=env, **DEPLOYED, coding_sandbox="openshell", coding_fork_owner="dotrix-fork").coding_fork_owner
    assert settings(env=env, **DEPLOYED).coding_fork_owner is None  # coding off: no fork needed
    with pytest.raises(ValueError):
        settings(coding_fork_owner="not/an-org")


def test_the_docker_sandbox_is_gone() -> None:
    # Development uses OpenShell; staging and production Docker Cloud.
    with pytest.raises(ValueError, match="coding_sandbox"):
        settings(coding_sandbox="docker")


@pytest.mark.parametrize("env", ["staging", "production"])
def test_deployed_coding_cannot_disable_the_worker_capacity_limit(env: str) -> None:
    with pytest.raises(ValueError, match="DOTRIX_CODING_MAX_RUNS must be positive"):
        settings(env=env, **DEPLOYED, coding_sandbox="openshell", coding_fork_owner="dotrix-fork", coding_max_runs=0)
    assert settings(env=env, **DEPLOYED, coding_max_runs=0).coding_sandbox == "off"


def test_development_keeps_unlimited_runs_available() -> None:
    assert settings(coding_sandbox="openshell", coding_max_runs=0).coding_max_runs == 0


def test_the_admin_bootstrap_token_must_be_long_enough() -> None:
    with pytest.raises(ValidationError):
        settings(admin_bootstrap_token="too-short")
    assert settings(admin_bootstrap_token="x" * 24).admin_bootstrap_token is not None


def test_every_required_setting_is_in_env_example() -> None:
    """Whatever the server can't start without is in .env.example, uncommented, so the README's
    `cp .env.example .env` gives a server that starts."""
    from pathlib import Path

    from dotrix_backend.core.settings import Settings

    example = (Path(__file__).resolve().parents[4] / ".env.example").read_text(encoding="utf-8")
    names = {
        line.split("=", 1)[0].strip() for line in example.splitlines() if "=" in line and not line.lstrip().startswith("#")
    }
    required = {f"DOTRIX_{name.upper()}" for name, field in Settings.model_fields.items() if field.is_required()}
    assert required <= names, f"missing from .env.example: {sorted(required - names)}"


@pytest.mark.parametrize(("env", "on"), [("development", True), ("test", True), ("staging", False), ("production", False)])
def test_agent_scripts_are_on_locally_and_off_when_deployed_unless_set(env: str, on: bool) -> None:
    deployed = DEPLOYED if env in ("staging", "production") else {}
    assert settings(env=env, **deployed).agent_scripts_enabled is on
    assert settings(env=env, agent_scripts=not on, **deployed).agent_scripts_enabled is (not on)


def test_backend_env_is_exclusive_and_unrelated_cwd_env_is_ignored(tmp_path, monkeypatch):
    from dotrix_backend.core.settings import Settings, settings_env_file

    backend = tmp_path / 'backend.env'
    legacy = tmp_path / 'root.env'
    unrelated = tmp_path / 'other-app'
    unrelated.mkdir()
    monkeypatch.chdir(unrelated)
    for name in ('DOTRIX_DATABASE_URL', 'DOTRIX_JWT_SECRET'):
        monkeypatch.delenv(name, raising=False)
    (unrelated / '.env').write_text('DOTRIX_DATABASE_URL=must-not-load\n')
    legacy.write_text('DOTRIX_DATABASE_URL=legacy\nDOTRIX_JWT_SECRET=' + 'x' * 40 + '\n')
    assert settings_env_file(backend, legacy) == legacy
    backend.write_text('DOTRIX_DATABASE_URL=backend\nDOTRIX_JWT_SECRET=' + 'y' * 40 + '\n')
    monkeypatch.setitem(Settings.model_config, 'env_file', settings_env_file(backend, legacy))
    assert Settings().database_url == 'backend'
    monkeypatch.setenv('DOTRIX_DATABASE_URL', 'process-wins')
    assert Settings().database_url == 'process-wins'
    monkeypatch.delenv('DOTRIX_DATABASE_URL')
    backend.write_text('DOTRIX_DATABASE_URL=backend-only\n')
    with pytest.raises(ValidationError):
        Settings()  # The required JWT key must not leak in from the legacy root file.


def test_one_agent_fx_upstream_enabled_defaults_and_rollback(tmp_path) -> None:
    fx_bin = tmp_path / "fx"
    fx_bin.write_text("#!/bin/sh\n")
    missing = tmp_path / "missing-fx"

    assert settings(env="development", one_agent_fx_upstream_bin=str(fx_bin)).one_agent_fx_upstream_enabled is True
    assert settings(env="staging", one_agent_fx_upstream_bin=str(fx_bin), **DEPLOYED).one_agent_fx_upstream_enabled is True
    assert settings(env="test", one_agent_fx_upstream_bin=str(fx_bin)).one_agent_fx_upstream_enabled is False
    assert settings(env="development", one_agent_fx_upstream_bin=str(missing)).one_agent_fx_upstream_enabled is False
    # Explicit rollback override always wins.
    assert settings(
        env="staging",
        one_agent_fx_upstream_bin=str(fx_bin),
        one_agent_fx_upstream_for_new=False,
        **DEPLOYED,
    ).one_agent_fx_upstream_enabled is False
    assert settings(
        env="test",
        one_agent_fx_upstream_bin=str(missing),
        one_agent_fx_upstream_for_new=True,
    ).one_agent_fx_upstream_enabled is True


def test_kunl_env_prefix_works_and_wins_over_legacy_dotrix(tmp_path, monkeypatch) -> None:
    from dotrix_backend.core.settings import Settings

    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")
    monkeypatch.setitem(Settings.model_config, "env_file", empty_env)
    for var in (
        "DOTRIX_DATABASE_URL",
        "DOTRIX_JWT_SECRET",
        "DOTRIX_APP_URL",
        "DOTRIX_ONE_AGENT_ACP",
        "KUNL_DATABASE_URL",
        "KUNL_JWT_SECRET",
        "KUNL_APP_URL",
        "KUNL_ONE_AGENT_ACP",
    ):
        monkeypatch.delenv(var, raising=False)

    # Pure KUNL_* works without any DOTRIX_* variables.
    monkeypatch.setenv("KUNL_DATABASE_URL", "postgresql+asyncpg://kunl/db")
    monkeypatch.setenv("KUNL_JWT_SECRET", "k" * 40)
    monkeypatch.setenv("KUNL_APP_URL", "https://app.kunl.cc")
    monkeypatch.setenv("KUNL_ONE_AGENT_ACP", "true")
    loaded = Settings()
    assert loaded.database_url == "postgresql+asyncpg://kunl/db"
    assert loaded.app_url == "https://app.kunl.cc"
    assert loaded.one_agent_acp is True

    # KUNL_* takes precedence over legacy DOTRIX_* when both are present.
    monkeypatch.setenv("DOTRIX_APP_URL", "https://app.dotrix.cc")
    assert Settings().app_url == "https://app.kunl.cc"

    # Falling back to legacy DOTRIX_* still works when KUNL_* is unset.
    monkeypatch.delenv("KUNL_APP_URL")
    assert Settings().app_url == "https://app.dotrix.cc"
