"""Unit tests for `dotrix skills` (`list`, `install`, `import`) CLI commands."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from dotrix_cli import skills_cmd
from dotrix_cli.cli import app
from dotrix_cli.skills_cmd import discover_local_skills, slugify_skill_id


class _FakeClient:
    def __init__(self, *, registry: list[dict[str, Any]] | None = None, preview: dict[str, Any] | None = None) -> None:
        self.registry = registry or []
        self.preview = preview or {}
        self.puts: list[tuple[str, dict[str, Any]]] = []
        self.posts: list[tuple[str, dict[str, Any]]] = []

    def get(self, path: str) -> Any:
        if path.endswith("/skills/registry"):
            return {"categories": [], "items": self.registry}
        raise AssertionError(f"Unexpected GET {path}")

    def post(self, path: str, body: dict[str, Any]) -> Any:
        self.posts.append((path, body))
        return self.preview

    def put(self, path: str, body: dict[str, Any]) -> Any:
        self.puts.append((path, body))
        return {"name": path.rsplit("/", 1)[-1], "version": int(body.get("base_version", 0)) + 1}


def test_discover_local_skills_scans_agents_and_claude_dirs_and_deduplicates(tmp_path: Path) -> None:
    s1 = tmp_path / ".agents" / "skills" / "My Skill!"
    s1.mkdir(parents=True)
    (s1 / "SKILL.md").write_text("Description: Local check.\n\n## Steps\n1. Run tests.\n", encoding="utf-8")

    s2 = tmp_path / ".claude" / "skills" / "deploy-gate"
    s2.mkdir(parents=True)
    (s2 / "SKILL.md").write_text("Description: Gate deploys.\n", encoding="utf-8")

    found = discover_local_skills(tmp_path)
    assert [s.id for s in found] == ["my-skill", "deploy-gate"]
    assert found[0].sha256 == hashlib.sha256(found[0].content.encode("utf-8")).hexdigest()
    assert len(slugify_skill_id("a" * 80)) == 40

    # Identical duplicate ID across .agents/ and .claude/ is deduplicated.
    dup = tmp_path / ".claude" / "skills" / "my-skill"
    dup.mkdir(parents=True)
    (dup / "SKILL.md").write_text("Description: Local check.\n\n## Steps\n1. Run tests.\n", encoding="utf-8")
    assert [s.id for s in discover_local_skills(tmp_path)] == ["my-skill", "deploy-gate"]

    # Conflicting duplicate ID raises before any upload.
    (dup / "SKILL.md").write_text("Description: Different content.\n", encoding="utf-8")
    try:
        discover_local_skills(tmp_path)
        raise AssertionError("Expected ValueError on conflicting duplicate ID")
    except ValueError as exc:
        assert "Duplicate skill ID 'my-skill'" in str(exc)


def test_skills_list_filters_and_outputs_json(monkeypatch) -> None:
    fake = _FakeClient(
        registry=[
            {"id": "frontend-modern-web-guidance", "category": "frontend", "origin": "bundle", "enabled": True, "description": "Web"},
            {"id": "backend-fastapi-service-patterns", "category": "backend", "origin": "bundle", "enabled": False, "description": "API"},
        ]
    )
    monkeypatch.setattr(skills_cmd, "_ctx", lambda _p: (fake, "ws-1"))

    res = CliRunner().invoke(app, ["skills", "list", "--category", "frontend", "--enabled", "--json"])
    assert res.exit_code == 0, res.output
    parsed = json.loads(res.output)
    assert [item["id"] for item in parsed] == ["frontend-modern-web-guidance"]


def test_skills_install_fetches_preview_and_installs_to_workspace_and_local(monkeypatch, tmp_path: Path) -> None:
    content = "# Skill: Audit\nDescription: Audit code."
    fake = _FakeClient(
        preview={
            "suggested_id": "audit-code",
            "description": "Audit code.",
            "content": content,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            "source_url": "https://github.com/acme/skills/blob/main/audit/SKILL.md",
            "raw_url": "https://raw.githubusercontent.com/acme/skills/main/audit/SKILL.md",
        }
    )
    monkeypatch.setattr(skills_cmd, "_ctx", lambda _p: (fake, "ws-1"))

    res = CliRunner().invoke(app, ["skills", "install", "acme/skills", "--yes"])
    assert res.exit_code == 0, res.output
    assert fake.posts == [("/workspaces/ws-1/skills/fetch-github", {"source": "acme/skills"})]
    assert fake.puts == [("/workspaces/ws-1/skills/audit-code", {"content": content, "base_version": 0})]

    local_out = tmp_path / ".agents" / "skills"
    res2 = CliRunner().invoke(app, ["skills", "install", "acme/skills", "--local", str(local_out), "--yes"])
    assert res2.exit_code == 0, res2.output
    assert (local_out / "audit-code" / "SKILL.md").read_text(encoding="utf-8").strip() == content


def test_skills_import_skips_unchanged_and_updates_modified(monkeypatch, tmp_path: Path) -> None:
    unchanged_text = "Description: Same."
    changed_text = "Description: Updated."
    for name, text in (("same-skill", unchanged_text), ("changed-skill", changed_text)):
        d = tmp_path / ".agents" / "skills" / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(text + "\n", encoding="utf-8")

    fake = _FakeClient(
        registry=[
            {
                "id": "same-skill",
                "origin": "workspace",
                "version": 2,
                "sha256": hashlib.sha256(unchanged_text.encode("utf-8")).hexdigest(),
            },
            {
                "id": "changed-skill",
                "origin": "workspace",
                "version": 3,
                "sha256": "0" * 64,
            },
        ]
    )
    monkeypatch.setattr(skills_cmd, "_ctx", lambda _p: (fake, "ws-1"))

    res = CliRunner().invoke(app, ["skills", "import", str(tmp_path), "--yes"])
    assert res.exit_code == 0, res.output
    assert "Synced 1 skill(s) (1 unchanged)." in res.output
    assert fake.puts == [("/workspaces/ws-1/skills/changed-skill", {"content": changed_text, "base_version": 3})]
