"""Enforce Python workspace dependency direction, application config ownership, and backend domain DAG."""
from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANNED = {
    "packages/engine": {"apps", "dotrix_backend", "dotrix_cli", "fastapi", "typer"},
    "packages/execution": {
        "apps",
        "dotrix_backend",
        "dotrix_cli",
        "fastapi",
        "typer",
        "sqlalchemy",
        "alembic",
    },
    "apps/cli": {"apps", "dotrix_backend"},
    "apps/backend": {"apps", "dotrix_cli"},
}

BACKEND_MODULE_DOMAINS: dict[str, str] = {
    "identity": "identity",
    "workspace": "workspace",
    "knowledge": "knowledge",
    "planning": "planning",
    "intelligence": "intelligence",
    "execution": "execution",
    "automation": "automation",
    "integrations": "integrations",
    "governance": "governance",
    "commercial": "commercial",
    "operations": "operations",
}

BACKEND_SUBMODULE_DOMAINS: dict[str, str] = {
    "auth": "identity",
    "api_tokens": "identity",
    "invites": "identity",
    "web": "identity",
    "workspaces": "workspace",
    "projects": "workspace",
    "documents": "knowledge",
    "repo_knowledge": "knowledge",
    "graph": "knowledge",
    "search": "knowledge",
    "code": "knowledge",
    "issues": "planning",
    "activity": "planning",
    "agents": "intelligence",
    "agent_definitions": "intelligence",
    "rules": "intelligence",
    "research": "intelligence",
    "model_keys": "intelligence",
    "coding": "execution",
    "automations": "automation",
    "connectors": "integrations",
    "audit": "governance",
    "admin": "operations",
    "notifications": "operations",
    "observe": "operations",
}

ALL_BACKEND_DOMAINS = set(BACKEND_MODULE_DOMAINS.values())

BACKEND_DOMAIN_ALLOWED: dict[str, set[str]] = {
    "governance": {"governance", "identity"},
    "identity": {"identity", "governance"},
    "workspace": {"workspace", "identity", "governance"},
    "commercial": {"commercial", "workspace", "identity", "governance"},
    "knowledge": {"knowledge", "workspace", "identity", "governance", "integrations"},
    "planning": {"planning", "workspace", "identity", "governance", "knowledge"},
    "integrations": {"integrations", "workspace", "identity", "governance"},
    "automation": {
        "automation",
        "workspace",
        "identity",
        "governance",
        "planning",
        "knowledge",
        "intelligence",
        "execution",
        "integrations",
    },
    "intelligence": {
        "intelligence",
        "workspace",
        "identity",
        "governance",
        "planning",
        "knowledge",
        "integrations",
        "execution",
    },
    "execution": {
        "execution",
        "workspace",
        "identity",
        "governance",
        "planning",
        "knowledge",
        "integrations",
        "intelligence",
    },
    "operations": ALL_BACKEND_DOMAINS,
}

# Pre-existing cross-domain imports locked at Plan 02 baseline. Remove entries as PRs 2B-2D decouple them.
BACKEND_DOMAIN_ALLOWLIST: set[tuple[str, str]] = {
    ("modules/planning/activity/service.py", "agents"),
    ("modules/intelligence/agents/runner.py", "automations"),
    ("modules/intelligence/agents/runner.py", "notifications"),
    ("modules/intelligence/agents/service.py", "notifications"),
    ("modules/governance/audit/router.py", "workspaces"),
    ("modules/identity/auth/router.py", "workspaces"),
    ("modules/identity/auth/service.py", "workspaces"),
    ("modules/execution/coding/runner.py", "notifications"),
    ("modules/execution/coding/service.py", "notifications"),
    ("modules/integrations/connectors/issue_import.py", "issues"),
    ("modules/integrations/connectors/webhook.py", "automations"),
    ("modules/integrations/connectors/webhook.py", "coding"),
    ("modules/integrations/connectors/webhook.py", "issues"),
    ("modules/knowledge/graph/service.py", "issues"),
    ("modules/identity/invites/models.py", "workspaces"),
    ("modules/identity/invites/router.py", "workspaces"),
    ("modules/identity/invites/schemas.py", "workspaces"),
    ("modules/identity/invites/service.py", "workspaces"),
    ("modules/planning/issues/router.py", "coding"),
    ("modules/planning/issues/service.py", "automations"),
    ("modules/planning/issues/service.py", "coding"),
    ("modules/planning/issues/service.py", "notifications"),
    ("modules/knowledge/service.py", "automations"),
    ("modules/knowledge/service.py", "issues"),
    ("modules/workspace/projects/readiness.py", "agents"),
    ("modules/workspace/projects/readiness.py", "connectors"),
    ("modules/workspace/projects/readiness.py", "issues"),
    ("modules/workspace/projects/readiness.py", "knowledge"),
    ("modules/workspace/projects/readiness.py", "model_keys"),
    ("modules/workspace/projects/readiness.py", "repo_knowledge"),
    ("modules/workspace/projects/service.py", "agents"),
    ("modules/workspace/projects/service.py", "connectors"),
    ("modules/workspace/projects/service.py", "documents"),
    ("modules/workspace/projects/service.py", "issues"),
    ("modules/workspace/projects/service.py", "knowledge"),
    ("modules/workspace/projects/service.py", "repo_knowledge"),
    ("modules/workspace/projects/service.py", "research"),
    ("modules/workspace/projects/service.py", "search"),
    ("modules/knowledge/repo_knowledge/router.py", "agents"),
    ("modules/knowledge/repo_knowledge/service.py", "notifications"),
    ("modules/knowledge/search/embeddings.py", "agents"),
    ("modules/knowledge/search/service.py", "issues"),
    ("modules/identity/web/router.py", "connectors"),
    ("modules/identity/web/router.py", "workspaces"),
    ("modules/workspace/workspaces/storage.py", "documents"),
    ("modules/workspace/workspaces/storage.py", "issues"),
}


def violations(source: str, banned: set[str]) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(ast.parse(source)):
        modules = []
        if isinstance(node, ast.Import):
            modules = [name.name for name in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            function = node.func
            if (isinstance(function, ast.Name) and function.id == "__import__") or (
                isinstance(function, ast.Attribute) and function.attr == "import_module"):
                modules = [node.args[0].value] if isinstance(node.args[0].value, str) else []
        found.extend((node.lineno, name) for name in modules if name.split(".")[0] in banned)
    return found


def _resolve_target(
    mod_parts: list[str],
    alias_name: str | None,
    submodules: dict[str, str],
) -> str | None:
    if not mod_parts:
        return alias_name.split(".")[0] if alias_name and alias_name != "*" else None
    if len(mod_parts) >= 2 and mod_parts[1] in submodules:
        return mod_parts[1]
    if len(mod_parts) == 1 and alias_name and alias_name != "*":
        candidate = alias_name.split(".")[0]
        if candidate in submodules:
            return candidate
    return mod_parts[0]


def _module_targets(
    source: str,
    rel: Path,
    submodules: dict[str, str] = BACKEND_SUBMODULE_DOMAINS,
) -> list[tuple[int, str]]:
    targets: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if len(parts) >= 3 and parts[0] == "dotrix_backend" and parts[1] == "modules":
                    tgt = _resolve_target(parts[2:], None, submodules)
                    if tgt:
                        targets.append((node.lineno, tgt))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                parts = node.module.split(".")
                if parts == ["dotrix_backend", "modules"]:
                    for alias in node.names:
                        tgt = _resolve_target([], alias.name, submodules)
                        if tgt:
                            targets.append((node.lineno, tgt))
                elif len(parts) >= 3 and parts[0] == "dotrix_backend" and parts[1] == "modules":
                    if len(parts) == 3 and any(a.name.split(".")[0] in submodules for a in node.names):
                        for alias in node.names:
                            tgt = _resolve_target(parts[2:], alias.name, submodules)
                            if tgt:
                                targets.append((node.lineno, tgt))
                    else:
                        tgt = _resolve_target(parts[2:], None, submodules)
                        if tgt:
                            targets.append((node.lineno, tgt))
            elif node.level > 0 and len(rel.parts) >= 2:
                # Resolve relative import base against `dotrix_backend/<rel.parent>`.
                pkg_parts = list(rel.parts[:-1])
                up = node.level - 1
                if up <= len(pkg_parts):
                    base = pkg_parts[: len(pkg_parts) - up]
                    mod_parts = node.module.split(".") if node.module else []
                    resolved = base + mod_parts
                    if resolved == ["modules"]:
                        for alias in node.names:
                            tgt = _resolve_target([], alias.name, submodules)
                            if tgt:
                                targets.append((node.lineno, tgt))
                    elif len(resolved) >= 2 and resolved[0] == "modules":
                        if len(resolved) == 2 and any(a.name.split(".")[0] in submodules for a in node.names):
                            for alias in node.names:
                                tgt = _resolve_target(resolved[1:], alias.name, submodules)
                                if tgt:
                                    targets.append((node.lineno, tgt))
                        else:
                            tgt = _resolve_target(resolved[1:], None, submodules)
                            if tgt:
                                targets.append((node.lineno, tgt))
    return targets


def backend_domain_violations(
    backend_root: Path,
    *,
    domains: dict[str, str] = BACKEND_MODULE_DOMAINS,
    allowed: dict[str, set[str]] = BACKEND_DOMAIN_ALLOWED,
    allowlist: set[tuple[str, str]] = BACKEND_DOMAIN_ALLOWLIST,
) -> list[str]:
    errors: list[str] = []
    submodules = BACKEND_SUBMODULE_DOMAINS if domains is BACKEND_MODULE_DOMAINS else {}
    all_domains = {**submodules, **domains}
    modules_dir = backend_root / "modules"
    if modules_dir.is_dir():
        for entry in sorted(modules_dir.iterdir()):
            if entry.is_dir() and not entry.name.startswith("__") and entry.name not in domains:
                errors.append(
                    f"apps/backend/src/dotrix_backend/modules/{entry.name}: unmapped module (add to BACKEND_MODULE_DOMAINS)"
                )

    seen_allowlisted: set[tuple[str, str]] = set()
    for area in ("core", "db", "modules"):
        area_dir = backend_root / area
        if not area_dir.is_dir():
            continue
        for path in sorted(area_dir.rglob("*.py")):
            rel = path.relative_to(backend_root)
            rel_posix = rel.as_posix()
            if rel_posix == "db/models.py":
                continue
            src_domain = area if area != "modules" else domains.get(rel.parts[1], "")
            for line, tgt_mod in _module_targets(path.read_text(), rel, submodules):
                tgt_domain = all_domains.get(tgt_mod, tgt_mod)
                if area in ("core", "db"):
                    edge = (rel_posix, tgt_mod)
                    if edge in allowlist:
                        seen_allowlisted.add(edge)
                    else:
                        errors.append(
                            f"apps/backend/src/dotrix_backend/{rel_posix}:{line}: {area} cannot import modules.{tgt_mod} ({tgt_domain})"
                        )
                elif tgt_domain not in allowed.get(src_domain, set()):
                    edge = (rel_posix, tgt_mod)
                    if edge in allowlist:
                        seen_allowlisted.add(edge)
                    else:
                        errors.append(
                            f"apps/backend/src/dotrix_backend/{rel_posix}:{line}: disallowed {src_domain} -> {tgt_domain} import (modules.{tgt_mod})"
                        )

    for rel_posix, tgt_mod in sorted(allowlist - seen_allowlisted):
        errors.append(
            f"scripts/check_boundaries.py: stale BACKEND_DOMAIN_ALLOWLIST entry ({rel_posix!r}, {tgt_mod!r}) — remove it"
        )
    return errors


def main() -> int:
    failures = []
    for folder, banned in BANNED.items():
        manifest = tomllib.loads((ROOT / folder / 'pyproject.toml').read_text())
        blocked = {name.replace('_', '-') for name in banned}
        for dependency in manifest['project'].get('dependencies', []):
            name = re.split(r'[\s\[<>=!~;]', dependency, maxsplit=1)[0].lower().replace('_', '-')
            if name in blocked:
                failures.append(f'{folder}/pyproject.toml: forbidden dependency {name}')
        for path in sorted((ROOT / folder / "src").rglob("*.py")):
            for line, name in violations(path.read_text(), banned):
                failures.append(f"{path.relative_to(ROOT)}:{line}: forbidden dependency {name}")
    failures.extend(backend_domain_violations(ROOT / "apps/backend/src/dotrix_backend"))
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    print("Python workspace and backend domain boundaries passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
