"""Opinionated starter boilerplates for new repositories created from Dotrix.

Pure data: no network or filesystem access. Each boilerplate provides a minimal,
working repository layout with a passing baseline test, linter/typechecker config,
GitHub Actions CI workflow, and a repo-level `AGENTS.md` declaring the exact
verification commands and boundaries so Kai follows project standards from commit 1.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

BoilerplateId = Literal["blank", "web-ts", "python-api", "fullstack", "python-cli"]


@dataclass(frozen=True)
class BoilerplateSpec:
    id: BoilerplateId
    label: str
    summary: str
    stack: tuple[str, ...]
    verify_commands: tuple[str, ...]


BOILERPLATES: tuple[BoilerplateSpec, ...] = (
    BoilerplateSpec(
        id="blank",
        label="Blank repository",
        summary="Only GitHub's initial README — bring your own structure and toolchain.",
        stack=(),
        verify_commands=(),
    ),
    BoilerplateSpec(
        id="web-ts",
        label="Web app (TypeScript + React + Vite)",
        summary="React 19, Vite, TypeScript, Vitest, and CI with a passing smoke test.",
        stack=("TypeScript", "React", "Vite", "Vitest"),
        verify_commands=("npm run typecheck", "npm test", "npm run build"),
    ),
    BoilerplateSpec(
        id="python-api",
        label="Python API (FastAPI + uv)",
        summary="FastAPI service managed with uv, Ruff, Pytest, health endpoint, and CI.",
        stack=("Python", "FastAPI", "uv", "Pytest", "Ruff"),
        verify_commands=("uv run ruff check .", "uv run pytest -q"),
    ),
    BoilerplateSpec(
        id="fullstack",
        label="Full-stack (FastAPI + React/TypeScript)",
        summary="Monorepo with apps/api (FastAPI + uv) and apps/web (React + Vite) plus CI.",
        stack=("Python", "FastAPI", "TypeScript", "React", "Vite"),
        verify_commands=(
            "uv run --project apps/api ruff check apps/api",
            "uv run --project apps/api pytest apps/api/tests -q",
            "npm --prefix apps/web run typecheck",
            "npm --prefix apps/web run build",
        ),
    ),
    BoilerplateSpec(
        id="python-cli",
        label="Python CLI / package (uv + Typer)",
        summary="Typed CLI package with Typer, Ruff, Pytest, and CI.",
        stack=("Python", "Typer", "uv", "Pytest", "Ruff"),
        verify_commands=("uv run ruff check .", "uv run pytest -q"),
    ),
)

BOILERPLATE_MAP: dict[str, BoilerplateSpec] = {spec.id: spec for spec in BOILERPLATES}


def _slug(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return cleaned or "app"


def _py_pkg(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"app_{cleaned}" if cleaned else "app"
    return cleaned


def _agents_md(name: str, spec: BoilerplateSpec, layout_lines: list[str]) -> str:
    commands = "\n".join(f"- `{cmd}`" for cmd in spec.verify_commands)
    layout = "\n".join(f"- `{line}`" for line in layout_lines)
    return (
        f"# AGENTS.md — {name}\n\n"
        f"Template: **{spec.label}**\n\n"
        "## Repository layout\n"
        f"{layout}\n\n"
        "## Verification commands\n"
        "Run these checks before completing any change:\n"
        f"{commands}\n\n"
        "## Engineering rules\n"
        "- Keep changes focused on the requested task and add or update tests for every behavior change.\n"
        "- Never commit secrets, `.env` files, or credentials; document required environment variables in `.env.example`.\n"
        "- Preserve clear module boundaries and keep CI passing on every pull request.\n"
    )


def render_boilerplate(template_id: str, *, name: str, description: str = "") -> dict[str, str]:
    """Return `{relative_path: content}` for the chosen boilerplate, or `{}` for `blank`."""
    if template_id not in BOILERPLATE_MAP:
        raise ValueError(f"Unknown boilerplate template: {template_id!r}")
    if template_id == "blank":
        return {}
    spec = BOILERPLATE_MAP[template_id]
    slug = _slug(name)
    pkg = _py_pkg(name)
    summary = description.strip() or f"{name} repository."

    if template_id == "web-ts":
        package_json = json.dumps(
            {
                "name": slug,
                "version": "0.1.0",
                "private": True,
                "type": "module",
                "scripts": {
                    "dev": "vite",
                    "build": "tsc --noEmit && vite build",
                    "typecheck": "tsc --noEmit",
                    "test": "vitest run",
                },
                "dependencies": {"react": "^19.0.0", "react-dom": "^19.0.0"},
                "devDependencies": {
                    "@types/react": "^19.0.0",
                    "@types/react-dom": "^19.0.0",
                    "@vitejs/plugin-react": "^4.3.4",
                    "typescript": "^5.8.0",
                    "vite": "^6.2.0",
                    "vitest": "^3.0.0",
                },
            },
            indent=2,
        ) + "\n"
        tsconfig = json.dumps(
            {
                "compilerOptions": {
                    "target": "ES2022",
                    "lib": ["ES2022", "DOM", "DOM.Iterable"],
                    "module": "ESNext",
                    "moduleResolution": "bundler",
                    "jsx": "react-jsx",
                    "strict": True,
                    "noEmit": True,
                    "skipLibCheck": True,
                },
                "include": ["src"],
            },
            indent=2,
        ) + "\n"
        return {
            "README.md": f"# {name}\n\n{summary}\n\n## Getting started\n\n```bash\nnpm install\nnpm run dev\n```\n",
            "AGENTS.md": _agents_md(name, spec, ["src/ — application source and tests", ".github/workflows/ci.yml — CI checks"]),
            ".gitignore": "node_modules/\ndist/\n.env\n.env.local\n",
            ".env.example": "VITE_APP_NAME=" + name + "\n",
            "package.json": package_json,
            "tsconfig.json": tsconfig,
            "vite.config.ts": 'import react from "@vitejs/plugin-react";\nimport { defineConfig } from "vite";\n\nexport default defineConfig({\n  plugins: [react()],\n});\n',
            "index.html": f'<!doctype html>\n<html lang="en">\n  <head>\n    <meta charset="UTF-8" />\n    <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n    <title>{name}</title>\n  </head>\n  <body>\n    <div id="root"></div>\n    <script type="module" src="/src/main.tsx"></script>\n  </body>\n</html>\n',
            "src/main.tsx": 'import { StrictMode } from "react";\nimport { createRoot } from "react-dom/client";\nimport { App } from "./App";\n\ncreateRoot(document.getElementById("root")!).render(\n  <StrictMode>\n    <App />\n  </StrictMode>,\n);\n',
            "src/App.tsx": f'export function greeting(target = "{name}"): string {{\n  return `Welcome to ${{target}}`;\n}}\n\nexport function App() {{\n  return (\n    <main style={{{{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}}}>\n      <h1>{{greeting()}}</h1>\n      <p>{summary}</p>\n    </main>\n  );\n}}\n',
            "src/App.test.ts": f'import {{ describe, expect, it }} from "vitest";\nimport {{ greeting }} from "./App";\n\ndescribe("greeting", () => {{\n  it("formats the app title", () => {{\n    expect(greeting("{name}")).toBe("Welcome to {name}");\n  }});\n}});\n',
            ".github/workflows/ci.yml": (
                "name: CI\non:\n  push:\n    branches: [main]\n  pull_request:\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: actions/setup-node@v4\n        with:\n          node-version: 22\n      - run: npm install\n      - run: npm run typecheck\n      - run: npm test\n      - run: npm run build\n"
            ),
        }

    if template_id == "python-api":
        return {
            "README.md": f"# {name}\n\n{summary}\n\n## Getting started\n\n```bash\nuv sync\nuv run uvicorn {pkg}.main:app --reload\n```\n",
            "AGENTS.md": _agents_md(name, spec, [f"src/{pkg}/ — FastAPI application", "tests/ — Pytest test suite", ".github/workflows/ci.yml — CI checks"]),
            ".gitignore": "__pycache__/\n.venv/\n.pytest_cache/\n.ruff_cache/\n.env\n",
            ".env.example": "APP_ENV=development\n",
            "pyproject.toml": (
                f'[project]\nname = "{slug}"\nversion = "0.1.0"\ndescription = {json.dumps(summary)}\n'
                'requires-python = ">=3.12"\n'
                'dependencies = ["fastapi>=0.115.0", "uvicorn>=0.34.0"]\n\n'
                '[dependency-groups]\ndev = ["httpx>=0.28.0", "pytest>=8.3.0", "ruff>=0.9.0"]\n\n'
                '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n\n'
                f'[tool.hatch.build.targets.wheel]\npackages = ["src/{pkg}"]\n\n'
                '[tool.ruff]\nline-length = 120\n'
            ),
            f"src/{pkg}/__init__.py": "",
            f"src/{pkg}/main.py": (
                'from fastapi import FastAPI\n\n'
                f'app = FastAPI(title={json.dumps(name)})\n\n\n'
                '@app.get("/health")\n'
                'def health() -> dict[str, str]:\n'
                '    return {"status": "ok"}\n'
            ),
            "tests/test_health.py": (
                f"from fastapi.testclient import TestClient\n\nfrom {pkg}.main import app\n\n\n"
                "def test_health() -> None:\n"
                "    client = TestClient(app)\n"
                '    res = client.get("/health")\n'
                "    assert res.status_code == 200\n"
                '    assert res.json() == {"status": "ok"}\n'
            ),
            ".github/workflows/ci.yml": (
                "name: CI\non:\n  push:\n    branches: [main]\n  pull_request:\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: astral-sh/setup-uv@v5\n      - run: uv sync\n      - run: uv run ruff check .\n      - run: uv run pytest -q\n"
            ),
        }

    if template_id == "python-cli":
        return {
            "README.md": f"# {name}\n\n{summary}\n\n## Getting started\n\n```bash\nuv sync\nuv run {slug} --help\n```\n",
            "AGENTS.md": _agents_md(name, spec, [f"src/{pkg}/ — CLI package", "tests/ — Pytest test suite", ".github/workflows/ci.yml — CI checks"]),
            ".gitignore": "__pycache__/\n.venv/\n.pytest_cache/\n.ruff_cache/\n.env\n",
            "pyproject.toml": (
                f'[project]\nname = "{slug}"\nversion = "0.1.0"\ndescription = {json.dumps(summary)}\n'
                'requires-python = ">=3.12"\n'
                'dependencies = ["typer>=0.15.0"]\n\n'
                f'[project.scripts]\n{slug} = "{pkg}.cli:app"\n\n'
                '[dependency-groups]\ndev = ["pytest>=8.3.0", "ruff>=0.9.0"]\n\n'
                '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n\n'
                f'[tool.hatch.build.targets.wheel]\npackages = ["src/{pkg}"]\n\n'
                '[tool.ruff]\nline-length = 120\n'
            ),
            f"src/{pkg}/__init__.py": "",
            f"src/{pkg}/cli.py": (
                "import typer\n\n"
                f'app = typer.Typer(help={json.dumps(summary)})\n\n\n'
                "@app.command()\n"
                f'def hello(who: str = {json.dumps(name)}) -> None:\n'
                '    """Print a greeting."""\n'
                '    typer.echo(f"Hello from {who}!")\n'
            ),
            "tests/test_cli.py": (
                f"from typer.testing import CliRunner\n\nfrom {pkg}.cli import app\n\n\n"
                "def test_hello() -> None:\n"
                '    res = CliRunner().invoke(app, ["--who", "Dotrix"])\n'
                "    assert res.exit_code == 0\n"
                '    assert "Hello from Dotrix!" in res.output\n'
            ),
            ".github/workflows/ci.yml": (
                "name: CI\non:\n  push:\n    branches: [main]\n  pull_request:\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: astral-sh/setup-uv@v5\n      - run: uv sync\n      - run: uv run ruff check .\n      - run: uv run pytest -q\n"
            ),
        }

    # fullstack: apps/api (FastAPI) + apps/web (React/Vite)
    web_files = render_boilerplate("web-ts", name=name, description=description)
    api_files = render_boilerplate("python-api", name=name, description=description)
    out: dict[str, str] = {
        "README.md": f"# {name}\n\n{summary}\n\n- `apps/api`: FastAPI backend (`uv`)\n- `apps/web`: React + TypeScript frontend (`vite`)\n",
        "AGENTS.md": _agents_md(
            name,
            spec,
            ["apps/api/ — FastAPI backend and Pytest suite", "apps/web/ — React + TypeScript web app", ".github/workflows/ci.yml — CI checks"],
        ),
        ".gitignore": "node_modules/\ndist/\n__pycache__/\n.venv/\n.pytest_cache/\n.ruff_cache/\n.env\n.env.local\n",
        ".env.example": "APP_ENV=development\nVITE_API_URL=http://localhost:8000\n",
        ".github/workflows/ci.yml": (
            "name: CI\non:\n  push:\n    branches: [main]\n  pull_request:\njobs:\n"
            "  api:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: astral-sh/setup-uv@v5\n"
            "      - run: uv sync --project apps/api\n      - run: uv run --project apps/api ruff check apps/api\n      - run: uv run --project apps/api pytest apps/api/tests -q\n"
            "  web:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: actions/setup-node@v4\n        with:\n          node-version: 22\n"
            "      - run: npm --prefix apps/web install\n      - run: npm --prefix apps/web run typecheck\n      - run: npm --prefix apps/web test\n      - run: npm --prefix apps/web run build\n"
        ),
    }
    for path, content in api_files.items():
        if path not in ("README.md", "AGENTS.md", ".gitignore", ".env.example", ".github/workflows/ci.yml"):
            out[f"apps/api/{path}"] = content
    for path, content in web_files.items():
        if path not in ("README.md", "AGENTS.md", ".gitignore", ".env.example", ".github/workflows/ci.yml"):
            out[f"apps/web/{path}"] = content
    return out
