"""Unit tests for starter codebase boilerplates and atomic GitHub initial-commit seeding."""
from __future__ import annotations

import json
import tomllib

import httpx
import pytest

from dotrix_backend.modules.integrations.connectors.github_app import (
    GitHubAppClient,
    GitHubUnavailable,
)
from dotrix_engine.boilerplates import BOILERPLATES, render_boilerplate


def test_every_non_blank_boilerplate_renders_valid_configs_ci_and_agents_md() -> None:
    assert render_boilerplate("blank", name="Empty App") == {}

    for spec in BOILERPLATES:
        if spec.id == "blank":
            continue
        files = render_boilerplate(spec.id, name="123 My-Cool App!", description="Starter service")
        assert "README.md" in files
        assert "AGENTS.md" in files
        assert ".github/workflows/ci.yml" in files
        for cmd in spec.verify_commands:
            assert cmd in files["AGENTS.md"]
        for path, content in files.items():
            if path.endswith(".json"):
                json.loads(content)
            if path.endswith(".toml"):
                parsed = tomllib.loads(content)
                assert "project" in parsed

    with pytest.raises(ValueError, match="Unknown boilerplate"):
        render_boilerplate("does-not-exist", name="x")


async def test_github_seed_files_creates_single_atomic_commit() -> None:
    calls: list[tuple[str, str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else None
        calls.append((request.method, request.url.path, body))
        if request.method == "GET" and request.url.path == "/repos/acme/demo/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "parent-sha"}})
        if request.method == "GET" and request.url.path == "/repos/acme/demo/git/commits/parent-sha":
            return httpx.Response(200, json={"tree": {"sha": "base-tree-sha"}})
        if request.method == "POST" and request.url.path == "/repos/acme/demo/git/trees":
            return httpx.Response(201, json={"sha": "new-tree-sha"})
        if request.method == "POST" and request.url.path == "/repos/acme/demo/git/commits":
            return httpx.Response(201, json={"sha": "new-commit-sha"})
        if request.method == "PATCH" and request.url.path == "/repos/acme/demo/git/refs/heads/main":
            return httpx.Response(200, json={"object": {"sha": "new-commit-sha"}})
        raise AssertionError(f"Unexpected request {request.method} {request.url.path}")

    client = GitHubAppClient.__new__(GitHubAppClient)
    client.transport = httpx.MockTransport(handler)

    async def fake_access_token(installation_id: int, **kwargs) -> str:
        assert installation_id == 42 and kwargs.get("write") is True
        return "tok"

    client.access_token = fake_access_token  # type: ignore[method-assign]
    sha = await client.seed_files(
        42, 1001, "acme/demo", "main", {"AGENTS.md": "# Agents\n", "README.md": "# Demo\n"}, message="init"
    )
    assert sha == "new-commit-sha"
    assert [m for m, _, _ in calls] == ["GET", "GET", "POST", "POST", "PATCH"]
    tree_body = calls[2][2]
    assert tree_body is not None and tree_body["base_tree"] == "base-tree-sha"
    assert [entry["path"] for entry in tree_body["tree"]] == ["AGENTS.md", "README.md"]


async def test_github_seed_files_requests_workflows_and_falls_back_when_ungranted() -> None:
    calls: list[tuple[str, str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else None
        calls.append((request.method, request.url.path, body))
        if request.method == "GET" and request.url.path == "/repos/acme/demo/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "parent-sha"}})
        if request.method == "GET" and request.url.path == "/repos/acme/demo/git/commits/parent-sha":
            return httpx.Response(200, json={"tree": {"sha": "base-tree-sha"}})
        if request.method == "POST" and request.url.path == "/repos/acme/demo/git/trees":
            return httpx.Response(201, json={"sha": "new-tree-sha"})
        if request.method == "POST" and request.url.path == "/repos/acme/demo/git/commits":
            return httpx.Response(201, json={"sha": "new-commit-sha"})
        if request.method == "PATCH" and request.url.path == "/repos/acme/demo/git/refs/heads/main":
            return httpx.Response(200, json={"object": {"sha": "new-commit-sha"}})
        raise AssertionError(f"Unexpected request {request.method} {request.url.path}")

    client = GitHubAppClient.__new__(GitHubAppClient)
    client.transport = httpx.MockTransport(handler)
    token_requests: list[bool] = []

    async def fake_access_token(installation_id: int, **kwargs) -> str:
        workflows = bool(kwargs.get("workflows"))
        token_requests.append(workflows)
        if workflows:
            raise GitHubUnavailable("workflows permission not granted")
        return "tok"

    client.access_token = fake_access_token  # type: ignore[method-assign]
    sha = await client.seed_files(
        42,
        1001,
        "acme/demo",
        "main",
        {".github/workflows/ci.yml": "name: CI\n", "AGENTS.md": "# Agents\n"},
        message="init",
    )
    assert sha == "new-commit-sha"
    assert token_requests == [True, False]
    tree_body = calls[2][2]
    assert tree_body is not None
    assert [entry["path"] for entry in tree_body["tree"]] == ["AGENTS.md"]
