"""Tests for `dotrix remote`: web URL resolution, session start/attach, and CLI bridge."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from dotrix_cli import cli
from dotrix_cli.platform import PlatformError
from dotrix_cli.remote import (
    normalize_approval_mode,
    resolve_workspace_slug,
    session_web_url,
    start_remote_session,
    web_base_url,
)
from dotrix_cli.sync import LinkState


class _FakeClient:
    def __init__(self, *, workspaces: list[dict] | None = None, sessions: list[dict] | None = None) -> None:
        self.workspaces = workspaces if workspaces is not None else [{"id": "ws-1", "slug": "acme"}]
        self.sessions = sessions if sessions is not None else []
        self.posts: list[tuple[str, dict | None]] = []

    def get(self, path: str, params: dict | None = None):
        if path == "/workspaces":
            return self.workspaces
        if path.endswith("/coding/sessions"):
            return self.sessions
        raise AssertionError(f"Unexpected GET {path}")

    def post(self, path: str, body: dict | None = None):
        self.posts.append((path, body))
        if path.endswith("/coding/sessions"):
            return {"id": "run-standalone", "session_id": "sess-standalone"}
        if path.endswith("/runs"):
            return {"id": "run-issue", "session_id": "sess-issue"}
        if path.endswith("/turns"):
            return {"id": "run-followup", "session_id": "sess-existing"}
        raise AssertionError(f"Unexpected POST {path}")


def test_web_base_url_derivation_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOTRIX_WEB_URL", raising=False)
    assert web_base_url("https://api.dotrix.cc/v1") == "https://app.dotrix.cc"
    assert web_base_url("https://app.dotrix.cc/api/v1") == "https://app.dotrix.cc"
    assert web_base_url("http://localhost:8000/v1") == "http://localhost:3000"
    assert web_base_url("http://127.0.0.1:8000") == "http://127.0.0.1:3000"
    assert web_base_url("https://api.dotrix.cc/v1", override="https://staging.dotrix.cc/") == "https://staging.dotrix.cc"

    monkeypatch.setenv("DOTRIX_WEB_URL", "https://custom.dotrix.cc/")
    assert web_base_url("https://api.dotrix.cc/v1") == "https://custom.dotrix.cc"


def test_resolve_workspace_slug_and_session_url() -> None:
    client = _FakeClient(workspaces=[{"id": "ws-1", "slug": "kunemi"}])
    assert resolve_workspace_slug(client, "ws-1") == "kunemi"
    assert resolve_workspace_slug(client, "ws-other") == "ws-other"

    class _FailingClient:
        def get(self, path: str):
            raise PlatformError(500, "err", "down")

    assert resolve_workspace_slug(_FailingClient(), "ws-1") == "ws-1"  # type: ignore[arg-type]

    assert session_web_url("https://app.dotrix.cc", "kunemi", "DOT") == "https://app.dotrix.cc/w/kunemi/codes?project=DOT"
    assert (
        session_web_url("https://app.dotrix.cc", "kunemi", "DOT", "sess-123")
        == "https://app.dotrix.cc/w/kunemi/codes?project=DOT&session=sess-123"
    )


def test_start_remote_session_modes() -> None:
    state = LinkState("https://api.dotrix.cc/v1", "ws-1", "proj-1", "DOT", "Dotrix")

    # Standby mode (no prompt, issue, or session)
    client = _FakeClient()
    assert start_remote_session(client, state) == (None, None)
    assert client.posts == []

    # Standalone prompt
    sid, run = start_remote_session(client, state, prompt="Fix flaky test", tool="fx", approvals="accept-edits", branch="main")
    assert sid == "sess-standalone" and run is not None
    assert client.posts[-1] == (
        "/workspaces/ws-1/projects/proj-1/coding/sessions",
        {"location": "local", "note": "Fix flaky test", "agent": "fx", "approval_mode": "accept_edits", "base_branch": "main"},
    )

    # Issue-linked
    sid, run = start_remote_session(client, state, prompt="Handle edge case", issue="dot-42", approvals="auto")
    assert sid == "sess-issue" and run is not None
    assert client.posts[-1] == (
        "/workspaces/ws-1/projects/proj-1/coding/issues/DOT-42/runs",
        {"location": "local", "note": "Handle edge case", "approval_mode": "auto"},
    )

    # Attach to existing session (with and without follow-up)
    client_existing = _FakeClient(
        sessions=[{"session_id": "sess-existing-999", "project_id": "proj-1", "issue_key": "DOT-7", "updated_at": "2026-12-01T00:00:00Z"}]
    )
    sid, run = start_remote_session(client_existing, state, session="sess-existing")
    assert sid == "sess-existing-999" and run is None
    assert client_existing.posts == []

    sid, run = start_remote_session(client_existing, state, session="DOT-7", prompt="Add tests", approvals="auto")
    assert sid == "sess-existing-999" and run is not None
    assert client_existing.posts[-1] == (
        "/workspaces/ws-1/projects/proj-1/coding/sessions/sess-existing-999/turns",
        {"message": "Add tests", "approval_mode": "auto", "location": "local"},
    )

    with pytest.raises(ValueError, match="Approval mode"):
        normalize_approval_mode("yolo")


def test_remote_cli_command_prints_web_url_and_opens_browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state = LinkState("https://api.dotrix.cc/v1", "ws-1", "proj-1", "DOT", "Dotrix")
    client = _FakeClient()
    monkeypatch.setattr(cli, "_linked", lambda _project: (SimpleNamespace(root_dir=str(tmp_path)), state, client))

    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)

    class _FakeRunner:
        def __init__(self, *args, **kwargs) -> None:
            self.notify = kwargs.get("notify")

        async def register(self) -> dict:
            return {"id": "runner-1", "name": "macbook", "tools": ["fx", "antigravity"], "isolation": "none"}

        async def once(self) -> bool:
            return True

    monkeypatch.setattr("dotrix_cli.runner.LocalRunner", _FakeRunner)

    result = CliRunner().invoke(cli.app, ["remote", "Fix tests", "--once", "--open", "--json"])
    assert result.exit_code == 0, result.output
    events = [json.loads(line) for line in result.output.splitlines() if line.strip()]
    remote_ev = next(ev for ev in events if ev.get("event") == "remote")
    expected_url = "https://app.dotrix.cc/w/acme/codes?project=DOT&session=sess-standalone"
    assert remote_ev["url"] == expected_url
    assert remote_ev["session_id"] == "sess-standalone"
    assert remote_ev["runner_id"] == "runner-1"
    assert opened == [expected_url]
