"""Tests for dotrix_execution.providers (local, warm, docker_cloud, openshell, cloudflare skeleton)."""
from __future__ import annotations

import os
import stat
import sys
import uuid
from types import SimpleNamespace

import pytest

from dotrix_execution.contracts import SandboxKind, SandboxProvider, SandboxSpec
from dotrix_execution.engines import Fx, OpenCodeProvider
from dotrix_execution.providers import (
    CloudflareSandboxError,
    CloudflareSandboxProvider,
    DockerCloudSandbox,
    LocalSandbox,
    OpenShellSandbox,
    SandboxError,
    WarmPool,
    build_sandbox,
    key_injection,
)

_ANTHROPIC = OpenCodeProvider(
    "anthropic", "anthropic", "Anthropic", "ANTHROPIC_API_KEY", "api.anthropic.com", "anthropic_api_key"
)
_OPENAI = OpenCodeProvider("openai", "openai", "OpenAI", "OPENAI_API_KEY", "api.openai.com", "openai_api_key")


def _settings(**overrides) -> SimpleNamespace:
    defaults = {
        "coding_sandbox": "local",
        "coding_image": "docker.io/acme/dotrix-coding:0.1.0",
        "openshell_bin": "openshell",
        "openshell_gateway": None,
        "coding_timeout_minutes": 30,
        "coding_idle_minutes": 15,
        "coding_memory_mib": 4096,
        "coding_cpus": 2,
        "docker_cloud_id": "acme",
        "docker_cloud_pat": "dckr_pat_test",
        "docker_cloud_url": "https://connect.docker.com/sandboxes",
        "docker_cloud_key_injection": True,
    }
    return SimpleNamespace(**{**defaults, **overrides})


def test_build_sandbox_selects_configured_provider() -> None:
    assert isinstance(build_sandbox(_settings(coding_sandbox="local")), LocalSandbox)
    assert isinstance(build_sandbox(_settings(coding_sandbox="openshell")), OpenShellSandbox)
    assert isinstance(build_sandbox(_settings(coding_sandbox="docker-cloud")), DockerCloudSandbox)
    assert build_sandbox(_settings(coding_sandbox=None)) is None


def test_fx_key_injection_uses_expected_headers() -> None:
    assert key_injection(Fx(_ANTHROPIC)) == {
        "header": "x-api-key",
        "format": "%s",
        "placeholderTemplate": "sk-ant-api03-{rand}",
    }
    assert key_injection(Fx(_OPENAI)) == {
        "header": "Authorization",
        "format": "Bearer %s",
        "placeholderTemplate": "sk-proj-{rand}",
    }


@pytest.mark.asyncio
async def test_cloudflare_skeleton_conforms_to_contract_and_fails_closed() -> None:
    provider = CloudflareSandboxProvider(account_id="acct-1")
    assert isinstance(provider, SandboxProvider)
    assert provider.kind is SandboxKind.CLOUDFLARE
    spec = SandboxSpec(session_id="sess-1", run_id="run-1")
    with pytest.raises(CloudflareSandboxError, match="sess-1"):
        await provider.acquire(spec)


@pytest.mark.asyncio
async def test_local_sandbox_executes_and_cleans_readonly_files(tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "hello.txt").write_text("hi\n")
    git_obj = repo / "ro.txt"
    git_obj.write_text("locked\n")
    os.chmod(git_obj, stat.S_IRUSR)

    sandbox = LocalSandbox()
    session = await sandbox.open(uuid.uuid4(), repo, Fx(_ANTHROPIC), "sk-ant-test")
    try:
        res = await session.exec([sys.executable, "-c", "print('ok')"], timeout=10)
        assert res.code == 0
        assert res.stdout.strip() == "ok"
    finally:
        if (session.root / "repo" / "ro.txt").exists():
            os.chmod(session.root / "repo" / "ro.txt", stat.S_IRUSR)
        await session.close()
    assert not session.root.exists()


@pytest.mark.asyncio
async def test_local_sandbox_refuses_host_secrets(tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    secret = SimpleNamespace(
        name="NPM_TOKEN",
        host="registry.npmjs.org",
        port=443,
        header="Authorization",
        prefix="Bearer ",
        value="secret",
        stage="run",
        entry="registry.npmjs.org",
    )
    with pytest.raises(SandboxError, match="host secrets"):
        await LocalSandbox().open(uuid.uuid4(), repo, Fx(_ANTHROPIC), "sk-ant-test", secrets=[secret])


@pytest.mark.asyncio
async def test_warm_pool_reuses_and_retires_session() -> None:
    closed: list[str] = []

    class _FakeSession:
        def __init__(self, tag: str) -> None:
            self.tag = tag

        async def exec(self, argv, *, stdin=None, on_line=None, timeout, cancel=None):
            raise AssertionError("unused")

        async def close(self) -> None:
            closed.append(self.tag)

    pool = WarmPool(idle_seconds=60.0, per_workspace=1)
    ws_id = uuid.uuid4()
    sess_id = uuid.uuid4()
    box = _FakeSession("one")
    retired = await pool.put(sess_id, ws_id, box, "cred-a")
    assert retired == []

    taken = await pool.take(sess_id, "cred-a")
    assert taken is box

    assert await pool.put(sess_id, ws_id, box, "cred-a") == []
    assert await pool.close(sess_id) is True
    assert closed == ["one"]
