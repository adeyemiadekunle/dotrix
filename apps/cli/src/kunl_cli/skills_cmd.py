"""`dotrix skills`: list, install from GitHub, and import local/npx skills into a workspace."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer

from .platform import PlatformClient, PlatformError

skills_app = typer.Typer(
    help="List, install from GitHub, and import local skills (.fx/skills, .agents/skills, .claude/skills) into your workspace.",
    no_args_is_help=True,
)

MAX_SKILL_CHARS = 20_000
MAX_SKILL_ID_LEN = 40

ProjectOpt = typer.Option(".", "--project", "-p", help="Path to the linked repo")


@dataclass(frozen=True)
class LocalSkill:
    id: str
    path: Path
    content: str
    sha256: str


def slugify_skill_id(raw: str) -> str:
    """Normalize a folder or file name to the backend `SkillName` contract (`^[a-z][a-z0-9-]{1,39}$`)."""
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    if not slug or not slug[0].isalpha():
        slug = f"skill-{slug}" if slug else "custom-skill"
    slug = slug[:MAX_SKILL_ID_LEN].rstrip("-")
    if len(slug) < 2:
        slug = "custom-skill"
    return slug


def _read_skill_file(path: Path) -> LocalSkill:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: must be valid UTF-8 Markdown") from exc
    if not raw:
        raise ValueError(f"{path}: skill file is empty")
    if len(raw) > MAX_SKILL_CHARS:
        raise ValueError(f"{path}: exceeds the {MAX_SKILL_CHARS}-character limit")
    name_hint = path.parent.name if path.name.lower() == "skill.md" else path.stem
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return LocalSkill(id=slugify_skill_id(name_hint), path=path, content=raw, sha256=sha)


def discover_local_skills(target: Path) -> list[LocalSkill]:
    """Find `SKILL.md` files under a repo (`.fx/skills`, `.agents/skills`, `.claude/skills`), a skills folder, or a single file."""
    resolved = target.expanduser().resolve()
    if not resolved.exists():
        raise ValueError(f"Path not found: {target}")
    if resolved.is_file():
        return [_read_skill_file(resolved)]

    candidates: list[Path] = []
    for rel in (".fx/skills", ".agents/skills", ".claude/skills"):
        folder = resolved / rel
        if folder.is_dir():
            candidates.extend(sorted(folder.glob("*/SKILL.md")))
    if (resolved / "SKILL.md").is_file():
        candidates.append(resolved / "SKILL.md")
    if not candidates:
        candidates.extend(sorted(resolved.glob("*/SKILL.md")))

    seen_paths: set[Path] = set()
    by_id: dict[str, LocalSkill] = {}
    skills: list[LocalSkill] = []
    for candidate in candidates:
        real = candidate.resolve()
        if real in seen_paths or not real.is_file():
            continue
        seen_paths.add(real)
        skill = _read_skill_file(real)
        prev = by_id.get(skill.id)
        if prev is not None:
            if prev.sha256 == skill.sha256:
                continue
            raise ValueError(
                f"Duplicate skill ID '{skill.id}' with conflicting content: {prev.path} vs {skill.path}"
            )
        by_id[skill.id] = skill
        skills.append(skill)
    return skills


def _registry_map(client: PlatformClient, workspace_id: str) -> dict[str, dict[str, Any]]:
    registry = client.get(f"/workspaces/{workspace_id}/skills/registry")
    items = registry.get("items") if isinstance(registry, dict) else []
    return {str(item["id"]): item for item in items if isinstance(item, dict) and item.get("id")}


def _ctx(project: str) -> tuple[PlatformClient, str]:
    from . import cli

    _, state, client = cli._linked(project)
    return client, state.workspace_id


@skills_app.command("list")
def list_skills(
    project: str = ProjectOpt,
    category: str | None = typer.Option(None, "--category", "-c", help="Filter by category ID (e.g. backend, frontend)"),
    enabled_only: bool = typer.Option(False, "--enabled", help="Show only enabled skills"),
    as_json: bool = typer.Option(False, "--json", help="Print raw JSON"),
) -> None:
    """List workspace skills (built-in, reviewed bundles, and workspace skills)."""
    try:
        client, ws_id = _ctx(project)
        registry = client.get(f"/workspaces/{ws_id}/skills/registry")
    except PlatformError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc

    items = list(registry.get("items") or []) if isinstance(registry, dict) else []
    if category:
        cat = category.strip().lower()
        items = [i for i in items if str(i.get("category", "")).lower() == cat]
    if enabled_only:
        items = [i for i in items if i.get("enabled")]

    if as_json:
        typer.echo(json.dumps(items, indent=2))
        return

    if not items:
        typer.echo("No matching skills found.")
        return

    for item in items:
        state = typer.style("enabled", fg=typer.colors.GREEN) if item.get("enabled") else typer.style("disabled", dim=True)
        typer.echo(
            f"{item['id']:<40}  {str(item.get('category', '')):<14}  {str(item.get('origin', '')):<10}  {state}  {item.get('description', '')}"
        )


@skills_app.command("install")
def install_skill(
    source: str = typer.Argument(..., help="GitHub repo (owner/repo) or public SKILL.md URL"),
    skill_id: str | None = typer.Option(None, "--id", help="Override the installed skill ID"),
    local_dir: Path | None = typer.Option(None, "--local", help="Write SKILL.md into a local skills directory instead of uploading"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
    project: str = ProjectOpt,
) -> None:
    """Fetch a public SKILL.md from GitHub, preview its SHA-256, and install it."""
    try:
        client, ws_id = _ctx(project)
        preview = client.post(f"/workspaces/{ws_id}/skills/fetch-github", {"source": source})
    except PlatformError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc

    target_id = slugify_skill_id(skill_id) if skill_id else str(preview["suggested_id"])
    content = str(preview["content"])
    sha256 = str(preview["sha256"])

    typer.echo(f"Skill ID:    {target_id}")
    typer.echo(f"Source:      {preview['source_url']}")
    typer.echo(f"SHA-256:     {sha256[:12]}")
    typer.echo(f"Description: {preview['description']}")

    if local_dir is not None:
        dest = local_dir.expanduser().resolve() / target_id / "SKILL.md"
        if not yes and not typer.confirm(f"Write skill to {dest}?", default=True):
            raise typer.Exit(0)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content + "\n", encoding="utf-8")
        typer.secho(f"Saved {target_id} to {dest}", fg=typer.colors.GREEN)
        return

    if not yes and not typer.confirm(f"Install {target_id} into workspace?", default=True):
        raise typer.Exit(0)

    try:
        existing = _registry_map(client, ws_id).get(target_id)
        base_version = int(existing.get("version") or 0) if existing else 0
        saved = client.put(f"/workspaces/{ws_id}/skills/{target_id}", {"content": content, "base_version": base_version})
    except PlatformError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc

    typer.secho(f"Installed {target_id} (v{saved.get('version', 1)})", fg=typer.colors.GREEN)


@skills_app.command("import")
def import_skills(
    path: Path = typer.Argument(Path("."), help="Repo root, skills directory, or single SKILL.md file"),
    dry_run: bool = typer.Option(False, "--dry-run", help="List discovered skills without uploading"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
    project: str = ProjectOpt,
) -> None:
    """Import local skills (including npx-installed .agents/skills or .claude/skills) into your workspace."""
    try:
        discovered = discover_local_skills(path)
    except ValueError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc

    if not discovered:
        typer.echo(f"No SKILL.md files found under {path}.")
        return

    for skill in discovered:
        typer.echo(f"  {skill.id:<40}  sha256:{skill.sha256[:12]}  {skill.path}")

    if dry_run:
        return

    if not yes and not typer.confirm(f"Sync {len(discovered)} skill(s) into workspace?", default=True):
        raise typer.Exit(0)

    try:
        client, ws_id = _ctx(project)
        existing_map = _registry_map(client, ws_id)
        uploaded = 0
        skipped = 0
        for skill in discovered:
            existing = existing_map.get(skill.id)
            base_version = int(existing.get("version") or 0) if existing else 0
            if existing and base_version > 0 and existing.get("sha256") == skill.sha256:
                skipped += 1
                continue
            client.put(
                f"/workspaces/{ws_id}/skills/{skill.id}",
                {"content": skill.content, "base_version": base_version},
            )
            uploaded += 1
    except PlatformError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc

    typer.secho(f"Synced {uploaded} skill(s) ({skipped} unchanged).", fg=typer.colors.GREEN)
