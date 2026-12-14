"""Tests for workspace-scoped `codes private` CLI commands (no project link required)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

sys.path.insert(0, str(Path(__file__).parent))

from dotrix_cli import cli as cli_module  # noqa: E402
from dotrix_cli.platform import PlatformClient, PlatformError  # noqa: E402

WS_ID = "01920000-0000-7000-8000-000000000001"
SID = "0192abcd-0000-7000-8000-000000000001"
OLD_SID = "0192abcd-0000-7000-8000-000000000099"
RID1 = "0192eeee-0000-7000-8000-000000000001"
RID2 = "0192eeee-0000-7000-8000-000000000002"


class FakePrivatePlatform:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.workspaces = [{"id": WS_ID, "slug": "acme", "name": "Acme"}]
        self.repos = [{"installation_ref": "inst-1", "github_repo_id": 9001, "full_name": "kunemi/api"}]
        self.sessions = [
            {
                "session_id": SID,
                "workspace_id": WS_ID,
                "github_repo_id": 9001,
                "title": "Fix auth",
                "initial_branch": "main",
                "initial_sha": "a" * 40,
                "model": "openai:gpt-5.5",
                "approval_mode": "manual",
                "state": "active",
                "last_active_at": "2026-12-14T10:00:00Z",
            }
        ]
        self.turns: list[dict[str, Any]] = [
            {
                "turn": 1,
                "run_id": RID1,
                "status": "draft_ready",
                "model": "openai:gpt-5.5",
                "message": "Add tests",
                "summary": "Added unit tests",
                "error": None,
                "stop_requested": False,
                "event_count": 2,
                "input_tokens": 1200,
                "output_tokens": 300,
                "cost_usd": 0.015,
                "created_at": "2026-12-14T10:00:00Z",
                "diff": "diff --git a/a.py b/a.py\n+ok\n",
            }
        ]

    def get(self, path: str, params: dict | None = None) -> Any:
        self.calls.append(("GET", path, params))
        if path == "/workspaces":
            return self.workspaces
        if path == f"/workspaces/{WS_ID}/github/repos":
            return self.repos
        if path == f"/workspaces/{WS_ID}/coding/private-sessions":
            return self.sessions
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{OLD_SID}":
            return {**self.sessions[0], "session_id": OLD_SID, "title": "Older session"}
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{OLD_SID}/turns":
            return []
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/turns":
            return self.turns
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/turns/{RID1}":
            return self.turns[0]
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/turns/{RID1}/events":
            after = (params or {}).get("after", -1)
            if after == -1:
                return {"events": [{"seq": 0, "kind": "step", "text": "Start"}], "next": 0}
            return {"events": [{"seq": 1, "kind": "tool", "text": "Read a.py"}], "next": None}
        raise PlatformError(404, "not_found", f"Unexpected GET {path}")

    def post(self, path: str, json: dict | None = None) -> Any:
        self.calls.append(("POST", path, json))
        if path == f"/workspaces/{WS_ID}/coding/private-sessions":
            return {"session_id": SID, **self.sessions[0], **(json or {})}
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/first-turn":
            return {"turn": 1, "run_id": RID1, "status": "awaiting_approval"}
        if path == f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/turns":
            return {"turn": 2, "run_id": RID2, "status": "awaiting_approval"}
        if path.endswith("/decision"):
            status = "queued" if (json or {}).get("decision") == "approve" else "rejected"
            return {"turn": 1, "run_id": RID1, "status": status}
        if path.endswith("/stop"):
            return None
        if path.endswith("/recover"):
            return {"turn": 1, "run_id": RID1, "status": "failed"}
        raise PlatformError(404, "not_found", f"Unexpected POST {path}")


@pytest.fixture
def fake_private(monkeypatch) -> FakePrivatePlatform:
    fake = FakePrivatePlatform()
    monkeypatch.setattr(PlatformClient, "signed_in", classmethod(lambda cls, url=None: fake))
    return fake


def invoke(*args: str):
    return CliRunner().invoke(cli_module.app, ["codes", "private", *args])


def test_private_list_and_create_without_linked_project(fake_private: FakePrivatePlatform) -> None:
    res = invoke("--workspace", "acme")
    assert res.exit_code == 0, res.output
    assert "Fix auth" in res.output

    created = invoke("create", "--repo", "kunemi/api", "--approvals", "auto", "--title", "New work")
    assert created.exit_code == 0, created.output
    assert SID[:8] in created.output
    post = [c for c in fake_private.calls if c[0] == "POST" and c[1].endswith("/private-sessions")][0]
    assert post[2]["github_repo_id"] == 9001
    assert post[2]["approval_mode"] == "auto"


def test_private_show_with_events_and_diff(fake_private: FakePrivatePlatform) -> None:
    res = invoke("show", SID[:8], "--events", "--diff")
    assert res.exit_code == 0, res.output
    assert "1200 in / 300 out" in res.output
    assert "[0] step: Start" in res.output
    assert "[1] tool: Read a.py" in res.output
    assert "+ok" in res.output


def test_private_send_first_and_followup_and_controls(fake_private: FakePrivatePlatform) -> None:
    follow = invoke("send", SID[:8], "Follow up")
    assert follow.exit_code == 0, follow.output
    assert ("POST", f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/turns", {"message": "Follow up", "after_run_id": RID1}) in fake_private.calls

    fake_private.turns = []
    first = invoke("send", SID[:8], "First prompt")
    assert first.exit_code == 0, first.output
    assert ("POST", f"/workspaces/{WS_ID}/coding/private-sessions/{SID}/first-turn", {"message": "First prompt"}) in fake_private.calls

    fake_private.turns = [{"turn": 1, "run_id": RID1, "status": "awaiting_approval", "message": "x"}]
    assert invoke("approve", SID[:8]).exit_code == 0
    assert invoke("reject", SID[:8], "--reason", "nope").exit_code == 0
    stopped = invoke("stop", SID[:8])
    assert stopped.exit_code == 0, stopped.output
    assert "Requested stop on turn 1." in stopped.output

    fake_private.turns = [{"turn": 1, "run_id": RID1, "status": "recovery_required", "message": "x"}]
    rec = invoke("recover", SID[:8])
    assert rec.exit_code == 0, rec.output
    assert "failed" in rec.output


def test_full_uuid_resolves_session_outside_recent_history(fake_private: FakePrivatePlatform) -> None:
    res = invoke("show", OLD_SID)
    assert res.exit_code == 0, res.output
    assert "Older session" in res.output


def test_ambiguous_workspace_fails_cleanly(fake_private: FakePrivatePlatform) -> None:
    fake_private.workspaces.append({"id": "01920000-0000-7000-8000-000000000002", "slug": "beta", "name": "Beta"})
    res = invoke()
    assert res.exit_code != 0
    assert "--workspace" in res.output
