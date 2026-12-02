"""Run Antigravity (`agy`) headless in its own terminal sandbox for local Dotrix turns.

Uses inline `--settings` so the user's `~/.gemini/antigravity-cli/settings.json` is never mutated:
- When `GEMINI_API_KEY` or `GOOGLE_API_KEY` is present in the environment, configures
  `modelProvider: "gemini"` for BYOK runs; otherwise preserves the user's Google OAuth login.
- When the desktop Browser pane config is provided, attaches it under a fresh MCP server ID.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any


def build_settings(environ: dict[str, str], browser: Path | None = None) -> dict[str, Any]:
    """Build session-only Antigravity settings JSON without mutating user config."""
    from .runner import BROWSER_SERVER

    settings: dict[str, Any] = {}
    if environ.get("GEMINI_API_KEY") or environ.get("GOOGLE_API_KEY"):
        settings["modelProvider"] = "gemini"
    if browser is not None:
        server = json.loads(browser.read_text())["mcpServers"][BROWSER_SERVER]
        owned = f"dotrix_browser_{uuid.uuid4().hex}"
        settings["mcpServers"] = {owned: server}
    return settings


def build_argv(
    binary: str,
    *,
    environ: dict[str, str],
    browser: Path | None = None,
    model: str | None = None,
    sandbox: bool = True,
) -> list[str]:
    argv = [
        binary,
        "-p",
        "--output-format",
        "stream-json",
        "--mode",
        "auto",
        "--dangerously-skip-permissions",
        "--disable-slash-commands",
    ]
    if sandbox:
        argv.append("--sandbox")
    settings = build_settings(environ, browser=browser)
    if settings:
        argv += ["--settings", json.dumps(settings)]
    if model:
        bare = model.split(":", 1)[1] if ":" in model else model
        argv += ["--model", bare]
    return argv


def run(browser: Path | None = None, model: str | None = None) -> int:
    binary = shutil.which("agy")
    if binary is None:
        print(json.dumps({"type": "error", "message": "The local coding tool is not installed"}), flush=True)
        return 1
    try:
        argv = build_argv(binary, environ=dict(os.environ), browser=browser, model=model, sandbox=True)
    except (OSError, ValueError, KeyError, TypeError):
        print(
            json.dumps({"type": "error", "message": "Could not load the local coding configuration; update the tool and try again"}),
            flush=True,
        )
        return 1
    if os.name != "nt":
        os.execvpe(binary, argv, dict(os.environ))
    try:
        return subprocess.call(argv)
    except KeyboardInterrupt:
        return 130


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser-config", type=Path)
    parser.add_argument("--model")
    args = parser.parse_args()
    raise SystemExit(run(args.browser_config, args.model))


if __name__ == "__main__":
    main()
