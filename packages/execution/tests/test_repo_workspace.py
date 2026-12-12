"""Tests for pure repo workspace guardrails, command transport, and LocalSandbox command execution."""
from __future__ import annotations

import asyncio
import base64
import os
import subprocess
import uuid
from pathlib import Path

import pytest

from dotrix_execution import (
    CommandOnlyTool,
    RepoPathError,
    RepoWorkspaceCommand,
    apply_diff_in_sandbox,
    contains_secret_leak,
    execute_repo_command_in_dir,
    execute_repo_command_in_sandbox,
    is_ci_sensitive_path,
    validate_repo_path,
)
from dotrix_execution.providers.local import LocalSandbox


def _init_git_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    def git(*args: str) -> None:
        subprocess.run(
            ["git", *args],
            cwd=root,
            env={
                **os.environ,
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
            },
            check=True,
            capture_output=True,
        )

    git("init")
    (root / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "initial commit")
    return root


def test_validate_repo_path_blocks_forbidden_paths_and_traversal() -> None:
    assert validate_repo_path("src/app.py") == "src/app.py"
    for bad in (
        "",
        " src/app.py",
        "/etc/passwd",
        "../outside.txt",
        "src/../outside.txt",
        "src/nested/../app.py",
        "a\\b.txt",
        ".git/config",
        ".dotrix/secret.md",
        ".github/workflows/ci.yml",
        ".GITHUB/workflows/ci.yml",
        ".gitlab-ci.yml",
        "Jenkinsfile",
    ):
        with pytest.raises(RepoPathError):
            validate_repo_path(bad)


def test_ci_sensitive_path_and_secret_leak_detection() -> None:
    assert is_ci_sensitive_path("package.json") is True
    assert is_ci_sensitive_path("apps/web/pyproject.toml") is True
    assert is_ci_sensitive_path("Makefile") is True
    assert is_ci_sensitive_path("src/app.py") is False
    assert is_ci_sensitive_path(".github/workflows/ci.yml") is False

    secret = "sk-test-super-secret-value-123456"
    b64 = base64.b64encode(secret.encode()).decode()
    assert contains_secret_leak(secret, f"token={secret}") is True
    assert contains_secret_leak(secret, f"encoded={b64}") is True
    assert contains_secret_leak("short", "short") is False
    assert contains_secret_leak(secret, "safe output only") is False


async def test_execute_repo_command_in_dir_list_read_patch_diff_exec_and_cancel(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path / "repo")
    outside = tmp_path / "outside.txt"
    outside.write_text("host-secret", encoding="utf-8")
    (repo / "escape_link.txt").symlink_to(outside)

    listed = await execute_repo_command_in_dir(repo, RepoWorkspaceCommand("c1", "list", {}))
    assert listed.ok is True
    assert listed.data["files"] == ["README.md", "escape_link.txt", "src/app.py"]

    symlink_read = await execute_repo_command_in_dir(
        repo, RepoWorkspaceCommand("c2", "read", {"path": "escape_link.txt"})
    )
    assert symlink_read.ok is False
    assert "outside repository root" in (symlink_read.error or "")

    read_ok = await execute_repo_command_in_dir(
        repo, RepoWorkspaceCommand("c3", "read", {"path": "src/app.py", "start_line": 2, "end_line": 2})
    )
    assert read_ok.ok is True
    assert read_ok.data["content"] == "    return 'hi'\n"

    patched = await execute_repo_command_in_dir(
        repo,
        RepoWorkspaceCommand(
            "c4",
            "patch",
            {"path": "src/app.py", "old_text": "return 'hi'", "new_text": "return 'hello'"},
        ),
    )
    assert patched.ok is True
    assert any(f.path == "src/app.py" and f.status == "modified" for f in patched.files)
    assert "+    return 'hello'" in patched.diff

    added = await execute_repo_command_in_dir(
        repo,
        RepoWorkspaceCommand("c5", "patch", {"path": "notes/new.md", "content": "# New\n"}),
    )
    assert added.ok is True
    assert {f.path for f in added.files} == {"notes/new.md", "src/app.py"}

    exec_ok = await execute_repo_command_in_dir(
        repo,
        RepoWorkspaceCommand("c6", "exec", {"command": "python3 -c \"print('checked-ok')\""}),
    )
    assert exec_ok.ok is True
    assert exec_ok.exit_code == 0
    assert "checked-ok" in exec_ok.stdout

    # Forbidden file written during exec is caught and rejected.
    exec_bad_path = await execute_repo_command_in_dir(
        repo,
        RepoWorkspaceCommand("c7", "exec", {"command": "mkdir -p .dotrix && echo bad > .dotrix/leak.md"}),
    )
    assert exec_bad_path.ok is False
    assert "Sandbox rule violation" in (exec_bad_path.error or "")
    (repo / ".dotrix" / "leak.md").unlink()
    (repo / ".dotrix").rmdir()

    # Cancellation kills slow exec quickly.
    cancel = asyncio.Event()
    async def _cancel_soon() -> None:
        await asyncio.sleep(0.1)
        cancel.set()

    canceller = asyncio.create_task(_cancel_soon())
    try:
        exec_cancel = await execute_repo_command_in_dir(
            repo,
            RepoWorkspaceCommand("c8", "exec", {"command": "sleep 10"}),
            timeout_seconds=10,
            cancel=cancel,
        )
    finally:
        await canceller
    assert exec_cancel.ok is False
    assert exec_cancel.cancelled is True


async def test_execute_repo_command_in_sandbox_strips_keys_and_reapplies_diff(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path / "source-repo")
    sandbox = LocalSandbox()
    session = await sandbox.open(uuid.uuid4(), repo, CommandOnlyTool(), "")
    try:
        patched = await execute_repo_command_in_sandbox(
            session,
            RepoWorkspaceCommand("s1", "patch", {"path": "src/app.py", "old_text": "'hi'", "new_text": "'sandbox'"}),
        )
        assert patched.ok is True
        assert "+    return 'sandbox'" in patched.diff

        checked = await execute_repo_command_in_sandbox(
            session,
            RepoWorkspaceCommand(
                "s2",
                "exec",
                {"command": "python3 -c \"import os; print('OPENAI=' + os.environ.get('OPENAI_API_KEY', 'NONE'))\""},
            ),
        )
        assert checked.ok is True
        assert "OPENAI=NONE" in checked.stdout
        timeout = await execute_repo_command_in_sandbox(
            session, RepoWorkspaceCommand("timeout", "exec", {"command": "echo saved > before-timeout.txt; sleep 5"}),
            timeout_seconds=1,
        )
        assert timeout.timed_out and not timeout.ok
        assert timeout.snapshot_collected
        assert {file.path for file in timeout.files} == {"src/app.py", "before-timeout.txt"}
        assert "+saved" in timeout.diff
    finally:
        await session.close()

    # Reconnect into a fresh sandbox and replay saved diff.
    session2 = await sandbox.open(uuid.uuid4(), repo, CommandOnlyTool(), "")
    try:
        reapplied = await apply_diff_in_sandbox(session2, patched.diff)
        assert reapplied.ok is True
        assert any(f.path == "src/app.py" for f in reapplied.files)
        re_read = await execute_repo_command_in_sandbox(
            session2, RepoWorkspaceCommand("s3", "read", {"path": "src/app.py"})
        )
        assert re_read.ok is True
        assert "'sandbox'" in re_read.data["content"]
    finally:
        await session2.close()


async def test_untracked_file_without_trailing_newline_roundtrips_in_dir_and_sandbox(tmp_path: Path) -> None:
    repo_dir = _init_git_repo(tmp_path / "dir-repo")
    patched_dir = await execute_repo_command_in_dir(
        repo_dir,
        RepoWorkspaceCommand("n1", "patch", {"path": "no_eol.txt", "content": "line1\nline2"}),
    )
    assert patched_dir.ok is True
    assert "\\ No newline at end of file" in patched_dir.diff

    repo_sb = _init_git_repo(tmp_path / "sb-repo")
    sandbox = LocalSandbox()
    session1 = await sandbox.open(uuid.uuid4(), repo_sb, CommandOnlyTool(), "")
    try:
        patched_sb = await execute_repo_command_in_sandbox(
            session1,
            RepoWorkspaceCommand("n2", "patch", {"path": "no_eol.txt", "content": "line1\nline2"}),
        )
        assert patched_sb.ok is True
        assert "\\ No newline at end of file" in patched_sb.diff
    finally:
        await session1.close()

    session2 = await sandbox.open(uuid.uuid4(), repo_sb, CommandOnlyTool(), "")
    try:
        reapplied = await apply_diff_in_sandbox(session2, patched_sb.diff)
        assert reapplied.ok is True
        re_read = await execute_repo_command_in_sandbox(
            session2,
            RepoWorkspaceCommand("n3", "read", {"path": "no_eol.txt"}),
        )
        assert re_read.ok is True
        assert re_read.data["content"] == "line1\nline2"
    finally:
        await session2.close()
