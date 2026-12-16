"""Unit tests for private repository remote matching in the CLI runner."""
from __future__ import annotations

from dotrix_cli.runner import _github_repo_from_remote


def test_github_repo_from_remote_parses_https_and_ssh() -> None:
    assert _github_repo_from_remote("https://github.com/Acme/App.git") == "acme/app"
    assert _github_repo_from_remote("https://x-access-token:tok@github.com/Acme/App/") == "acme/app"
    assert _github_repo_from_remote("git@github.com:Acme/App.git") == "acme/app"
    assert _github_repo_from_remote("ssh://git@github.com/Acme/App") == "acme/app"
    assert _github_repo_from_remote("https://gitlab.com/acme/app.git") is None
