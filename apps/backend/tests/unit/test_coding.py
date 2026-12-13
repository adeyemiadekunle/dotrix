"""Coding runs' pure parts: choosing Kai's fx engine by the person's key, what a run's changes may not touch,
sandbox host policy, and stopping a process."""
import asyncio
import json
import sys
import uuid

import pytest
from pydantic import SecretStr, ValidationError

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding import guard
from dotrix_backend.modules.execution.coding.models import RETIRED_CODING_AGENTS, CodingAgent
from dotrix_backend.modules.execution.coding.sandbox import run_process, sandbox_policy
from dotrix_backend.modules.execution.coding.schemas import RunnerHeartbeat, RunnerResult
from dotrix_backend.modules.execution.coding.tools import (
    FX_PROVIDERS,
    Fx,
    choose_agent,
    model_for,
    run_key,
    tool_for,
)


def _settings(**values) -> Settings:
    base = {"database_url": "postgresql+asyncpg://localhost/unused", "jwt_secret": "x" * 40,
            "anthropic_api_key": None, "openai_api_key": None}
    return Settings(**{**base, **values})  # type: ignore[arg-type]


def test_hosted_research_keeps_the_selected_browser_and_is_opt_in() -> None:
    engine = tool_for(CodingAgent.FX, "openai:test")
    assert engine is not None
    session = "a" * 32
    assert "research-mcp.mjs" not in " ".join(engine.command("openai:test", browser=True))
    argv = " ".join(engine.command("openai:test", browser=True, browser_engine="agent-browser", research=(session, True)))
    assert "agent-browser-mcp.mjs" in argv and "research-mcp.mjs" in argv and session in argv
    for retired in RETIRED_CODING_AGENTS:
        assert tool_for(retired, "openai:test") is None


def test_tools_follow_only_the_persons_own_keys() -> None:
    legacy = _settings(openai_api_key=SecretStr("server"), anthropic_api_key=SecretStr("server"), server_model_keys=True)
    assert choose_agent(legacy) is None
    assert choose_agent(legacy, {"openai"}) is CodingAgent.FX
    assert choose_agent(legacy, {"anthropic"}) is CodingAgent.FX
    assert choose_agent(legacy, {"openai", "anthropic"}) is CodingAgent.FX
    assert choose_agent(legacy, {"openai"}, preferred="claude-code") is CodingAgent.FX
    assert choose_agent(legacy, {"openai"}, preferred="codex") is CodingAgent.FX


def test_a_persons_default_needs_a_compatible_key_and_supports_fx_providers() -> None:
    both = _settings(openai_api_key=SecretStr("o"), anthropic_api_key=SecretStr("a"))
    assert choose_agent(both, {"anthropic", "openai"}, preferred="claude-code") is CodingAgent.FX
    assert choose_agent(both, {"anthropic", "openai"}, preferred="opencode") is CodingAgent.FX
    assert choose_agent(_settings(), {"xai"}) is CodingAgent.FX
    assert model_for(_settings(), CodingAgent.OPENCODE, {"xai"}) is None
    assert choose_agent(_settings(), {"xai"}, preferred="codex") is CodingAgent.FX
    assert choose_agent(_settings(), {"google_genai"}) is None
    assert choose_agent(_settings(openai_api_key=SecretStr("  "))) is None
    for provider in ("xai", "deepseek", "mistral", "groq", "openrouter", "nvidia"):
        spec = FX_PROVIDERS[provider]
        model = f"{provider}:test-model"
        tool = tool_for(CodingAgent.FX, model)
        assert isinstance(tool, Fx)
        assert tool.sandbox_env("only-this-key") == {spec.key_env: "only-this-key"}
        assert tool.api_host == spec.api_host


def test_fx_says_how_it_resumes_and_reaches_its_model() -> None:
    session = uuid.uuid4()
    fx = Fx(FX_PROVIDERS["anthropic"])
    assert fx.session_args(session, resumed=False) == ["--session", session.hex]
    assert fx.session_args(session, resumed=True) == ["--session", session.hex, "--resume"]
    assert fx.resumes and fx.browser and ".fx" in fx.save_state(session)
    assert fx.sandbox_env("k") == {"ANTHROPIC_API_KEY": "k"}
    keys = _settings(anthropic_api_key=SecretStr("a"), coding_fx_model="m1")
    assert run_key(fx, keys, {}) is None
    assert fx.model(keys) == "m1"


def test_what_a_run_may_not_change() -> None:
    key = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"
    import base64 as b64
    assert guard.leaks(key, b"+API_KEY = '" + key.encode() + b"'\n")
    assert guard.leaks(key, None, f"set it to {b64.b64encode(key.encode()).decode().rstrip('=')}")
    assert guard.leaks(key, b64.urlsafe_b64encode(key.encode()))
    assert not guard.leaks(key, b"+API_KEY = os.environ['ANTHROPIC_API_KEY']\n", "Reads the key from the environment.")
    assert not guard.leaks(None, key) and not guard.leaks("short", "short")  # no key, or too short to tell
    assert guard.check(["src/a.py", "docs/dotrix.md", "docs/.github/notes.md", "src/Jenkinsfile.md"]) == []
    reasons = guard.check([".dotrix/x.md", "app/.dotrix/y.md", ".github/workflows/ci.yml", "lib/.git/config"])
    assert len(reasons) == 4 and ".dotrix/ stays on the platform" in reasons[0] and "CI configuration" in reasons[2]
    ci = [".github/actions/setup/action.yml", ".github/CODEOWNERS", ".gitlab-ci.yml", ".circleci/config.yml", "Jenkinsfile",
          ".semaphore/semaphore.yml", ".cirrus.yml"]
    assert len(guard.check(ci)) == len(ci)
    assert guard.check([f"f{i}" for i in range(guard.MAX_FILES + 1)])[-1].endswith(f"more than {guard.MAX_FILES}")


def test_files_ci_runs_are_named_for_review() -> None:
    changed = ["src/a.py", "package.json", "apps/web/package.json", "tests/conftest.py", "infra/Dockerfile.worker",
               "Makefile", "README.md", ".husky/pre-commit", "apps/web/vitest.config.ts"]
    assert guard.ci_sensitive(changed) == [
        "package.json", "apps/web/package.json", "tests/conftest.py", "infra/Dockerfile.worker", "Makefile",
        ".husky/pre-commit", "apps/web/vitest.config.ts",
    ]


def test_the_policy_reaches_nothing_by_itself() -> None:
    policy = sandbox_policy()
    assert policy["network_policies"] == {} and "/" not in policy["filesystem_policy"]["read_write"]
    assert "/dev/null" in policy["filesystem_policy"]["read_write"]
    assert "/dev/urandom" in policy["filesystem_policy"]["read_only"]
    assert "/dev" not in policy["filesystem_policy"]["read_write"]
    assert policy["landlock"]["compatibility"] == "hard_requirement"


def test_a_sessions_hosts_become_passthrough_endpoints_for_any_program() -> None:
    policy = sandbox_policy(["registry.npmjs.org", "*.example.com", "registry.example.com:8443"])
    [rule] = policy["network_policies"].values()
    assert rule["endpoints"] == [
        {"host": "registry.npmjs.org", "port": 443, "tls": "skip"},
        {"host": "**.example.com", "port": 443, "tls": "skip"},  # *.domain is every host under it, as in the policy
        {"host": "registry.example.com", "port": 8443, "tls": "skip"},
    ]
    assert rule["binaries"] == [{"path": "/**"}]


async def test_openshell_opens_its_sandbox_with_the_sessions_hosts(tmp_path, monkeypatch) -> None:
    import json
    import uuid

    from dotrix_backend.core.settings import Settings
    from dotrix_backend.modules.execution.coding.sandbox import OpenShellSandbox
    from dotrix_backend.modules.execution.coding.tools import FX_PROVIDERS, Fx

    calls, policies = [], []

    async def cli(self, *args, env=None):
        calls.append(list(args))
        if args[:2] == ("sandbox", "create"):
            policies.append(json.loads(open(args[args.index("--policy") + 1]).read()))
        return ""

    monkeypatch.setattr(OpenShellSandbox, "cli", cli)
    (tmp_path / "a.txt").write_text("x")
    sandbox = OpenShellSandbox(Settings(database_url="postgresql+asyncpg://localhost/unused",
                                        jwt_secret="test-only-secret-long-enough-for-settings"))
    session = await sandbox.open(uuid.uuid4(), tmp_path, Fx(FX_PROVIDERS["anthropic"]), "sk-test", allow=["pypi.org"])
    assert policies[0]["network_policies"]["project_hosts"]["endpoints"] == [{"host": "pypi.org", "port": 443, "tls": "skip"}]
    assert "sk-test" not in " ".join(" ".join(c) for c in calls)  # the key goes to the provider by environment
    await session.close()
    assert ["sandbox", "delete", session.name] in calls


def test_a_secret_host_is_inspected_by_its_provider_not_relayed() -> None:
    from dotrix_backend.modules.execution.coding.sandbox import secret_profile
    from dotrix_backend.modules.execution.coding.secrets import HostSecret

    policy = sandbox_policy(["registry.npmjs.org", "pypi.org"], ["registry.npmjs.org"])
    assert policy["network_policies"]["project_hosts"]["endpoints"] == [{"host": "pypi.org", "port": 443, "tls": "skip"}]
    assert sandbox_policy(["registry.npmjs.org"], ["registry.npmjs.org"])["network_policies"] == {}
    npm = secret_profile("ps-x-1", HostSecret("NPM_TOKEN", "registry.npmjs.org", 443, "Authorization", "Bearer ", "v", 1))
    assert npm["credentials"] == [{"name": "value", "description": "Host secret NPM_TOKEN", "env_vars": ["NPM_TOKEN"],
                                   "required": True, "auth_style": "bearer"}]
    assert npm["endpoints"] == [{"host": "registry.npmjs.org", "port": 443, "protocol": "rest", "access": "read-write",
                                 "enforcement": "enforce"}]
    api = secret_profile("ps-x-2", HostSecret("TEST_API", "api.example.com", 8443, "X-Api-Key", "", "v", 1))
    assert api["credentials"][0]["auth_style"] == "header" and api["credentials"][0]["header_name"] == "X-Api-Key"
    assert api["endpoints"][0]["port"] == 8443


async def test_openshell_attaches_a_provider_per_secret_and_removes_them(tmp_path, monkeypatch) -> None:
    import uuid

    from dotrix_backend.core.settings import Settings
    from dotrix_backend.modules.execution.coding.sandbox import OpenShellSandbox
    from dotrix_backend.modules.execution.coding.secrets import HostSecret
    from dotrix_backend.modules.execution.coding.tools import FX_PROVIDERS, Fx

    calls, envs, profiles = [], [], []

    async def cli(self, *args, env=None):
        calls.append(list(args))
        envs.append(env or {})
        if args[:3] == ("provider", "profile", "import"):
            profiles.append(open(args[args.index("-f") + 1]).read())
        return ""

    monkeypatch.setattr(OpenShellSandbox, "cli", cli)
    (tmp_path / "a.txt").write_text("x")
    sandbox = OpenShellSandbox(Settings(database_url="postgresql+asyncpg://localhost/unused",
                                        jwt_secret="test-only-secret-long-enough-for-settings"))
    run_id = uuid.uuid4()
    secret = HostSecret("NPM_TOKEN", "registry.npmjs.org", 443, "Authorization", "Bearer ", "npm-real-value", 1)
    session = await sandbox.open(run_id, tmp_path, Fx(FX_PROVIDERS["anthropic"]), "sk-test", allow=["registry.npmjs.org"],
                                 secrets=[secret])
    provider = f"ps-{run_id.hex[-13:]}-1"
    assert len(provider) <= 19
    assert ["provider", "create", "--name", provider, "--type", provider, "--credential", "NPM_TOKEN"] in calls
    assert any(e.get("NPM_TOKEN") == "npm-real-value" for e in envs)  # by environment only
    assert "npm-real-value" not in " ".join(" ".join(c) for c in calls) and "npm-real-value" not in "".join(profiles)
    create = next(c for c in calls if c[:2] == ["sandbox", "create"])
    assert create[create.index("--provider") + 1] != provider and provider in create
    await session.close()
    assert ["provider", "delete", provider] in calls and ["provider", "profile", "delete", provider] in calls


async def test_openshell_detaches_a_setup_only_secret(tmp_path, monkeypatch) -> None:
    import uuid

    from dotrix_backend.core.settings import Settings
    from dotrix_backend.modules.execution.coding.sandbox import OpenShellSandbox
    from dotrix_backend.modules.execution.coding.secrets import HostSecret
    from dotrix_backend.modules.execution.coding.tools import FX_PROVIDERS, Fx

    calls = []

    async def cli(self, *args, env=None):
        calls.append(list(args))
        return ""

    monkeypatch.setattr(OpenShellSandbox, "cli", cli)
    (tmp_path / "a.txt").write_text("x")
    sandbox = OpenShellSandbox(Settings(database_url="postgresql+asyncpg://localhost/unused",
                                        jwt_secret="test-only-secret-long-enough-for-settings"))
    run_id = uuid.uuid4()
    session = await sandbox.open(run_id, tmp_path, Fx(FX_PROVIDERS["anthropic"]), "sk-test", allow=["pypi.org"], secrets=[
        HostSecret("PYPI_TOKEN", "pypi.org", 443, "Authorization", "Bearer ", "v", 1, "setup")])
    provider = f"ps-{run_id.hex[-13:]}-1"
    await session.drop_secrets(["PYPI_TOKEN"])
    assert ["sandbox", "provider", "detach", session.name, provider] in calls
    assert session.secret_providers == [] and session.profiles == []
    calls.clear()
    await session.close()  # what was already removed isn't removed again
    assert ["provider", "delete", provider] not in calls


async def test_a_process_is_streamed_and_killed_on_cancel_or_timeout() -> None:
    lines: list[str] = []

    async def on_line(line: str) -> None:
        lines.append(line.strip())

    done = await run_process([sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"],
                             stdin=b"brief", on_line=on_line, timeout=10)
    assert done.code == 0 and lines == ["BRIEF"]
    cancel = asyncio.Event()
    asyncio.get_running_loop().call_later(0.2, cancel.set)
    stopped = await run_process([sys.executable, "-c", "import time; time.sleep(30)"], timeout=10, cancel=cancel)
    assert stopped.cancelled and stopped.code != 0
    slow = await run_process([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.3)
    assert slow.timed_out


def test_processes_run_on_a_selector_loop_too(tmp_path) -> None:
    """The API and the worker use a selector loop on Windows (for psycopg), which can't start
    subprocesses: commands and git still run there, with threads reading the pipes."""
    from dotrix_backend.modules.knowledge.code.checkouts import run_git

    async def check() -> None:
        lines: list[str] = []

        async def on_line(line: str) -> None:
            lines.append(line.strip())

        done = await run_process([sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"],
                                 stdin=b"brief", on_line=on_line, timeout=10)
        assert done.code == 0 and lines == ["BRIEF"]
        kept = await run_process([sys.executable, "-c", "print('kept')"], timeout=10)
        assert kept.stdout.strip() == "kept"
        cancel = asyncio.Event()
        asyncio.get_running_loop().call_later(0.2, cancel.set)
        stopped = await run_process([sys.executable, "-c", "import time; time.sleep(30)"], timeout=10, cancel=cancel)
        assert stopped.cancelled
        slow = await run_process([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.3)
        assert slow.timed_out
        await run_git(tmp_path, "init", "-q")
        assert (await run_git(tmp_path, "rev-parse", "--is-inside-work-tree")).strip() == "true"

    loop = asyncio.SelectorEventLoop()
    try:
        loop.run_until_complete(check())
    finally:
        loop.close()


def test_the_agent_gets_files_exactly_as_committed(tmp_path) -> None:
    """No line-ending conversion on the way to the sandbox, whatever this machine's git does
    (Git for Windows sets core.autocrlf=true): otherwise every line of an edited file changes."""
    from dotrix_backend.modules.execution.coding.runner import _export
    from dotrix_backend.modules.knowledge.code.checkouts import run_git

    async def check() -> None:
        repo = tmp_path / "host"
        repo.mkdir()
        await run_git(repo, "init", "-q")
        (repo / "a.py").write_bytes(b"x = 1\ny = 2\n")
        await run_git(repo, "add", "-A")
        await run_git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
        await run_git(repo, "config", "core.autocrlf", "true")  # a CRLF-minded machine, on any OS
        await _export(repo, tmp_path / "copy")
        assert (tmp_path / "copy" / "a.py").read_bytes() == b"x = 1\ny = 2\n"

    asyncio.run(check())


def test_a_run_uses_only_a_supplied_personal_key() -> None:
    fx = Fx(FX_PROVIDERS["anthropic"])
    server = _settings(anthropic_api_key=SecretStr("server"))
    assert run_key(fx, server, {"anthropic": "theirs"}) == "theirs"
    assert run_key(fx, server, {"openai": "other"}) is None
    hosted = server.model_copy(update={"server_model_keys": False})  # everyone brings their own
    assert run_key(fx, hosted, {}) is None
    # A run can code only where there's a key for a supported fx provider.
    assert choose_agent(_settings()) is None
    assert choose_agent(_settings(), {"anthropic"}) is CodingAgent.FX
    assert choose_agent(_settings(), {"openai"}) is CodingAgent.FX
    assert choose_agent(hosted) is None and choose_agent(hosted, {"anthropic"}) is CodingAgent.FX
    assert choose_agent(_settings(), {"google_genai"}) is None
    assert tool_for(CodingAgent.OPENCODE, "google_genai:gemini-3-pro") is None


def test_a_session_codes_on_its_model_and_the_engine_follows_it() -> None:
    from dotrix_backend.modules.execution.coding.tools import engine_for, kai_models

    settings = _settings(coding_fx_model="openai:gpt-6.1")
    keys = {"anthropic", "openai", "xai", "google_genai"}
    models = kai_models(settings, keys)
    claude = next(m for m in models if m.startswith("anthropic:"))
    gpt = next(m for m in models if m.startswith("openai:"))
    grok = next(m for m in models if m.startswith("xai:"))
    assert not any(m.startswith("google_genai:") for m in models)
    assert engine_for(settings, claude, keys) is CodingAgent.FX
    assert engine_for(settings, gpt, keys) is CodingAgent.FX
    assert engine_for(settings, grok, keys) is CodingAgent.FX
    assert engine_for(settings, "google_genai:gemini-3-pro", keys) is None
    # Retired preferred engines still select fx where fx can run the model.
    assert engine_for(settings, gpt, keys, "opencode") is CodingAgent.FX
    assert engine_for(settings, gpt, keys, "codex") is CodingAgent.FX
    assert engine_for(settings, grok, keys, "fx") is CodingAgent.FX
    assert engine_for(settings, claude, keys, "claude-code") is CodingAgent.FX
    assert "anthropic:x" not in kai_models(settings, {"openai"})


@pytest.mark.parametrize("value", ["-" + "a" * 39, "A" * 40, "g" * 40, "a" * 39, "a" * 41, "--upload-pack=" + "x" * 26])
def test_a_runner_base_commit_must_be_a_full_hex_id(value):
    with pytest.raises(ValidationError):
        RunnerHeartbeat(lease_token=1, base_sha=value)
    with pytest.raises(ValidationError):
        RunnerResult(lease_token=1, outcome="no_changes", base_sha=value)


def test_a_runner_base_commit_accepts_a_real_id_or_none():
    for value in ("0123456789abcdef0123456789abcdef01234567", None):
        assert RunnerHeartbeat(lease_token=1, base_sha=value).base_sha == value
        assert RunnerResult(lease_token=1, outcome="no_changes", base_sha=value).base_sha == value


def test_agent_browser_mcp_selector_and_step_descriptions() -> None:
    from dotrix_backend.modules.execution.coding.tools import (
        AGENT_BROWSER_MCP,
        BROWSER_MCP,
        Fx,
        _describe_browser,
        browser_mcp,
        tool_for,
    )

    assert browser_mcp() == BROWSER_MCP
    assert browser_mcp("agent-browser") == AGENT_BROWSER_MCP
    fx = tool_for(CodingAgent.FX, "openai:gpt-5.5", _settings())
    assert isinstance(fx, Fx)
    argv = fx.command("openai:gpt-5.5", browser=True, browser_engine="agent-browser")
    assert json.loads(argv[argv.index("--mcp-config") + 1]) == AGENT_BROWSER_MCP

    assert _describe_browser("browser_open", {"url": "http://localhost:3000"}) == "Opened http://localhost:3000 in the browser"
    assert _describe_browser("browser_snapshot", {}) == "Read the page"
    assert _describe_browser("browser_click", {"ref": "@e2"}) == "Clicked @e2"
    assert _describe_browser("browser_fill", {"ref": "@e3", "text": "ada"}) == "Filled in @e3"
    assert _describe_browser("browser_screenshot", {"filename": "proof.png"}) == "Took a screenshot"
    assert _describe_browser("browser_close", {}) == "Closed the browser"


def test_a_runner_may_report_kai_s_helpers_as_background_tasks() -> None:
    """A local turn's helpers are listed as a cloud turn's (`background-<state>`, `ref` `worker:<id>`), and a claim says
    the platform takes them: a runner that doesn't see it (an older platform) reports them as steps."""
    from dotrix_backend.modules.execution.coding.schemas import CodingClaim

    beat = RunnerHeartbeat.model_validate({"lease_token": 1, "events": [
        {"kind": "background-running", "text": "explorer: find the answer", "ref": "worker:ae4ac377"},
        {"kind": "background-done", "text": "explorer: find the answer", "ref": "worker:ae4ac377"}]})
    assert [e.kind for e in beat.events] == ["background-running", "background-done"]
    with pytest.raises(ValidationError):
        RunnerHeartbeat.model_validate({"lease_token": 1, "events": [{"kind": "background-anything", "text": "x"}]})
    assert CodingClaim.model_fields["helper_events"].default is True
