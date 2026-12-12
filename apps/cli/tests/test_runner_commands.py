"""Tests for dotrix runner Slice 3 ACP workspace command execution and sandboxing."""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

from dotrix_cli.fx_native import build_command_sandbox_argv
from dotrix_cli.runner import LeaseLost, LocalRunner


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        },
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _setup_repo(tmp_path: Path) -> tuple[Path, str]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    repo = tmp_path / "checkout"
    repo.mkdir()
    _git(repo, "init")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    (repo / "app.py").write_text("def val():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    _git(repo, "branch", "-M", "main")
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-u", "origin", "main")
    sha = _git(repo, "rev-parse", "HEAD")
    return repo, sha


def test_build_command_sandbox_argv_current_host_and_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dotrix_cli import fx_native

    root = tmp_path / "repo"
    root.mkdir()
    tmp_dir = tmp_path / "tmp"
    tmp_dir.mkdir()

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(fx_native, "_macos_available", lambda: True)
    argv = build_command_sandbox_argv(root, "echo ok", tmp_dir)
    assert argv[0] == "/usr/bin/sandbox-exec"
    assert "(deny default)" in argv[2]
    assert str(root.resolve()) in argv[2]
    assert str(tmp_dir.resolve()) in argv[2]

    monkeypatch.setattr(fx_native, "_macos_available", lambda: False)
    with pytest.raises(RuntimeError, match="Seatbelt"):
        build_command_sandbox_argv(root, "echo ok", tmp_dir)

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(fx_native, "_linux_bwrap", lambda: "/usr/bin/bwrap")
    monkeypatch.setattr(fx_native, "filesystem_args", lambda: ["--unshare-all", "--cap-drop", "ALL"])
    linux_argv = build_command_sandbox_argv(root, "echo ok", tmp_dir)
    assert linux_argv[0] == "/usr/bin/bwrap"
    assert "--unshare-all" in linux_argv
    assert str(root.resolve()) in linux_argv

    monkeypatch.setattr(fx_native, "_linux_bwrap", lambda: None)
    with pytest.raises(RuntimeError, match="Bubblewrap"):
        build_command_sandbox_argv(root, "echo ok", tmp_dir)

    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(RuntimeError, match="unavailable"):
        build_command_sandbox_argv(root, "echo ok", tmp_dir)


async def test_local_runner_work_command_isolated_worktree_and_heartbeat_stop(tmp_path: Path) -> None:
    repo, sha = _setup_repo(tmp_path)
    proj_id = str(uuid.uuid4())
    ws_id = str(uuid.uuid4())
    runner_id = str(uuid.uuid4())
    tws_id = str(uuid.uuid4())

    queue: list[dict[str, Any]] = [
        {
            "command_id": str(uuid.uuid4()),
            "project_id": proj_id,
            "thread_workspace_id": tws_id,
            "run_id": str(uuid.uuid4()),
            "lease_token": 1,
            "lease_seconds": 30,
            "repo_full_name": "acme/demo",
            "base_branch": "main",
            "base_sha": sha,
            "op": "patch",
            "payload": {"path": "app.py", "old_text": "return 1", "new_text": "return 2"},
        },
        {
            "command_id": str(uuid.uuid4()),
            "project_id": proj_id,
            "thread_workspace_id": tws_id,
            "run_id": str(uuid.uuid4()),
            "lease_token": 1,
            "lease_seconds": 30,
            "repo_full_name": "acme/demo",
            "base_branch": "main",
            "base_sha": sha,
            "op": "exec",
            "payload": {"command": "sleep 10", "timeout_seconds": 10},
        },
    ]
    results: list[dict[str, Any]] = []
    hb_calls = 0

    class FakeApi:
        async def post(self, path: str, body: Any = None) -> Any:
            nonlocal hb_calls
            if path.endswith("/commands/claim"):
                return {"command": queue.pop(0) if queue else None}
            if path.endswith("/heartbeat"):
                hb_calls += 1
                # Stop the second (slow) command immediately on first heartbeat.
                return {"stop": True}
            if path.endswith("/result"):
                results.append({"path": path, "body": body})
                return None
            raise AssertionError(f"Unexpected path {path}")

    async def fake_exec(argv, *, cwd, env, timeout, cancel=None):
        from dotrix_engine.repo_workspace import run_bounded_command

        return await run_bounded_command(argv, cwd=cwd, env=env, timeout=timeout, cancel=cancel)

    runner = LocalRunner(
        api=FakeApi(),
        repo=repo,
        workspace_id=ws_id,
        project_id=proj_id,
        worktrees=tmp_path / "worktrees",
        beat_seconds=0.05,
        command_exec_runner=fake_exec,
    )
    runner.runner_id = runner_id

    assert await runner.once_command() is True
    # Main checkout was never touched.
    assert "return 1" in (repo / "app.py").read_text(encoding="utf-8")
    assert results[0]["body"]["outcome"] == "completed"
    assert "+    return 2" in results[0]["body"]["result"]["diff"]
    assert "app.py" in results[0]["body"]["result"]["data"]["tree"]

    assert await runner.once_command() is True
    assert hb_calls >= 1
    assert results[1]["body"]["outcome"] == "cancelled"
    assert results[1]["body"]["result"]["cancelled"] is True
    assert isinstance(asyncio.get_running_loop(), asyncio.AbstractEventLoop)
    assert LeaseLost  # imported cleanly


async def test_local_runner_work_command_fails_closed_when_base_branch_missing(tmp_path: Path) -> None:
    repo, _sha = _setup_repo(tmp_path)
    proj_id = str(uuid.uuid4())
    ws_id = str(uuid.uuid4())
    tws_id = str(uuid.uuid4())
    cmd_id = str(uuid.uuid4())
    results: list[dict[str, Any]] = []

    class FakeApi:
        async def post(self, path: str, body: Any = None) -> Any:
            if path.endswith("/commands/claim"):
                if getattr(self, "_claimed", False):
                    return {"command": None}
                self._claimed = True
                return {
                    "command": {
                        "command_id": cmd_id,
                        "project_id": proj_id,
                        "thread_workspace_id": tws_id,
                        "run_id": str(uuid.uuid4()),
                        "lease_token": 1,
                        "lease_seconds": 30,
                        "repo_full_name": "acme/demo",
                        "base_branch": "nonexistent-branch",
                        "base_sha": None,
                        "op": "list",
                        "payload": {},
                    }
                }
            if path.endswith("/result"):
                results.append(body)
                return None
            raise AssertionError(f"Unexpected path {path}")

    runner = LocalRunner(
        api=FakeApi(),
        repo=repo,
        workspace_id=ws_id,
        project_id=proj_id,
        worktrees=tmp_path / "worktrees",
        beat_seconds=0.5,
    )
    runner.runner_id = str(uuid.uuid4())
    assert await runner.once_command() is True
    assert len(results) == 1
    assert results[0]["outcome"] == "failed"
    assert "Could not fetch origin/nonexistent-branch" in (results[0]["error"] or "")
    assert not (tmp_path / "worktrees" / ".acp" / proj_id / tws_id).exists()
