"""SSRF-safe fetcher for previewing a SKILL.md file from a public GitHub URL or owner/repo."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from http import HTTPStatus
from urllib.parse import urlparse

import httpx

from dotrix_backend.core.errors import DomainError, Unprocessable
from dotrix_engine.skills import describe_skill

from .schemas import MAX_RULE_CHARS


class GitHubSkillUnavailable(DomainError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "github_skill_unavailable"

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,120}$")
_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,240}$")
_SHORT_RE = re.compile(r"^([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})$")
_ALLOWED_HOSTS = frozenset({"github.com", "raw.githubusercontent.com"})


@dataclass(frozen=True)
class GitHubSkillTarget:
    owner: str
    repo: str
    ref: str
    path: str
    source_url: str
    raw_url: str
    suggested_id: str


def _slugify_skill_id(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    if not slug or not slug[0].isalpha():
        slug = f"skill-{slug}" if slug else "custom-skill"
    slug = slug[:40].rstrip("-")
    if len(slug) < 2:
        slug = "custom-skill"
    return slug


def _validate_path(path: str) -> str:
    cleaned = path.strip("/")
    if not cleaned or not _PATH_RE.match(cleaned) or ".." in cleaned.split("/"):
        raise Unprocessable("Invalid GitHub skill path")
    if not cleaned.lower().endswith(".md"):
        cleaned = f"{cleaned}/SKILL.md"
    return cleaned


def parse_github_skill_source(raw: str) -> GitHubSkillTarget:
    """Parse a GitHub URL or `owner/repo` shorthand into a strict raw.githubusercontent.com target."""
    text = raw.strip()
    if not text:
        raise Unprocessable("Enter a GitHub repository or SKILL.md URL")

    short = _SHORT_RE.match(text)
    if short:
        owner, repo = short.group(1), short.group(2).removesuffix(".git")
        ref, path = "HEAD", "SKILL.md"
        return GitHubSkillTarget(
            owner=owner,
            repo=repo,
            ref=ref,
            path=path,
            source_url=f"https://github.com/{owner}/{repo}",
            raw_url=f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}",
            suggested_id=_slugify_skill_id(repo),
        )

    parsed = urlparse(text)
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS or parsed.port is not None:
        raise Unprocessable("Only https://github.com and https://raw.githubusercontent.com URLs are supported")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise Unprocessable("Remove query parameters, credentials, or fragments from the GitHub URL")

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise Unprocessable("Enter a full GitHub repository or SKILL.md URL")

    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not _OWNER_RE.match(owner) or not _REPO_RE.match(repo):
        raise Unprocessable("Invalid GitHub owner or repository name")

    if parsed.hostname == "raw.githubusercontent.com":
        if len(parts) < 4:
            raise Unprocessable("Raw GitHub URL must include branch/ref and file path")
        ref = parts[2]
        path = _validate_path("/".join(parts[3:]))
    else:
        if len(parts) == 2:
            ref, path = "HEAD", "SKILL.md"
        elif len(parts) >= 5 and parts[2] in ("blob", "tree"):
            ref = parts[3]
            path = _validate_path("/".join(parts[4:]))
        else:
            raise Unprocessable("Use a GitHub repository URL or a blob/tree link to a SKILL.md file")

    if not _REF_RE.match(ref) or ".." in ref.split("/"):
        raise Unprocessable("Invalid GitHub branch or revision")

    parent_dir = path.rsplit("/", 1)[0].rsplit("/", 1)[-1] if "/" in path else ""
    base_name = path.rsplit("/", 1)[-1].removesuffix(".md").removesuffix(".MD")
    name_hint = parent_dir if base_name.lower() == "skill" and parent_dir else (repo if base_name.lower() == "skill" else base_name)

    return GitHubSkillTarget(
        owner=owner,
        repo=repo,
        ref=ref,
        path=path,
        source_url=f"https://github.com/{owner}/{repo}/blob/{ref}/{path}" if ref != "HEAD" else f"https://github.com/{owner}/{repo}",
        raw_url=f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}",
        suggested_id=_slugify_skill_id(name_hint),
    )


async def fetch_github_skill(
    source: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, str]:
    """Fetch and validate a public SKILL.md from GitHub without executing any code."""
    target = parse_github_skill_source(source)
    buf = bytearray()
    async with httpx.AsyncClient(transport=transport, timeout=10, follow_redirects=False) as http:
        try:
            async with http.stream(
                "GET",
                target.raw_url,
                headers={"Accept": "text/plain", "User-Agent": "dotrix-skill-fetch/1"},
            ) as res:
                if res.status_code == 404:
                    raise Unprocessable(f"No skill file found at {target.owner}/{target.repo}/{target.path}")
                if res.status_code != 200:
                    raise GitHubSkillUnavailable(f"GitHub answered {res.status_code}; try again shortly")
                async for chunk in res.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_RULE_CHARS:
                        raise Unprocessable(f"Skill file exceeds the {MAX_RULE_CHARS}-character limit")
        except httpx.HTTPError as exc:
            raise GitHubSkillUnavailable("Couldn't reach GitHub; try again shortly") from exc

    try:
        content = bytes(buf).decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise Unprocessable("Skill file must be valid UTF-8 Markdown") from exc
    if not content:
        raise Unprocessable("Skill file is empty")
    if len(content) > MAX_RULE_CHARS:
        raise Unprocessable(f"Skill file exceeds the {MAX_RULE_CHARS}-character limit")

    sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
    description = describe_skill(content) or f"Imported from {target.owner}/{target.repo}"
    return {
        "suggested_id": target.suggested_id,
        "description": description,
        "content": content,
        "sha256": sha256,
        "source_url": target.source_url,
        "raw_url": target.raw_url,
    }
