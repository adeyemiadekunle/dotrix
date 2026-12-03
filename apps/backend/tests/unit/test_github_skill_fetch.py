"""Unit tests for SSRF-safe GitHub SKILL.md fetching and preview."""
from __future__ import annotations

import hashlib

import httpx
import pytest

from dotrix_backend.core.errors import Unprocessable
from dotrix_backend.modules.intelligence.rules.github_fetch import (
    GitHubSkillUnavailable,
    fetch_github_skill,
    parse_github_skill_source,
)
from dotrix_backend.modules.intelligence.rules.schemas import MAX_RULE_CHARS


def test_parse_github_skill_source_variants() -> None:
    short = parse_github_skill_source("acme/my-skill")
    assert short.raw_url == "https://raw.githubusercontent.com/acme/my-skill/HEAD/SKILL.md"
    assert short.suggested_id == "my-skill"

    blob = parse_github_skill_source("https://github.com/acme/skills/blob/main/skills/deploy-check/SKILL.md")
    assert blob.raw_url == "https://raw.githubusercontent.com/acme/skills/main/skills/deploy-check/SKILL.md"
    assert blob.suggested_id == "deploy-check"

    tree = parse_github_skill_source("https://github.com/acme/skills/tree/main/skills/perf-audit")
    assert tree.raw_url == "https://raw.githubusercontent.com/acme/skills/main/skills/perf-audit/SKILL.md"
    assert tree.suggested_id == "perf-audit"

    raw = parse_github_skill_source("https://raw.githubusercontent.com/acme/skills/main/docs/api-lint.md")
    assert raw.raw_url == "https://raw.githubusercontent.com/acme/skills/main/docs/api-lint.md"
    assert raw.suggested_id == "api-lint"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "http://github.com/acme/repo",
        "https://evil.example.com/acme/repo/blob/main/SKILL.md",
        "https://127.0.0.1/acme/repo/blob/main/SKILL.md",
        "https://github.com/acme/repo/blob/main/../../etc/passwd",
        "https://github.com/acme/repo?token=secret",
        "https://github.com/acme/repo/blob/main/SKILL.md#frag",
    ],
)
def test_parse_github_skill_source_rejects_unsafe_urls(bad: str) -> None:
    with pytest.raises(Unprocessable):
        parse_github_skill_source(bad)


async def test_fetch_github_skill_returns_preview_and_sha256() -> None:
    body = "# Skill: Deploy Check\nDescription: Verify release safety before deploy.\n\n## Steps\n1. Check CI.\n"

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://raw.githubusercontent.com/acme/skills/main/skills/deploy-check/SKILL.md"
        return httpx.Response(200, text=body)

    preview = await fetch_github_skill(
        "https://github.com/acme/skills/blob/main/skills/deploy-check/SKILL.md",
        transport=httpx.MockTransport(handler),
    )
    assert preview["suggested_id"] == "deploy-check"
    assert preview["description"] == "Verify release safety before deploy."
    assert preview["sha256"] == hashlib.sha256(body.strip().encode("utf-8")).hexdigest()


async def test_fetch_github_skill_rejects_oversized_and_redirects() -> None:
    oversized = "x" * (MAX_RULE_CHARS + 10)
    with pytest.raises(Unprocessable, match="limit"):
        await fetch_github_skill(
            "acme/huge-skill",
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, text=oversized)),
        )

    with pytest.raises(GitHubSkillUnavailable, match="302"):
        await fetch_github_skill(
            "acme/redirect-skill",
            transport=httpx.MockTransport(lambda _r: httpx.Response(302, headers={"Location": "https://evil.example.com"})),
        )
