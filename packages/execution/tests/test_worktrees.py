"""Unit tests for isolated git worktree allocation, path enforcement, atomic merge-back, and cleanup."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dotrix_execution import (
    RepoDiffFile,
    SliceDiffResult,
    SliceWorkspaceSpec,
    SliceWorktreeError,
    SliceWorktreeManager,
    WorkspaceCheckout,
)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=cwd,
        capture_output=True,
        check=True,
    )
    return res.stdout.decode("utf-8").strip()


def _init_repo(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "src").mkdir()
    (path / "tests").mkdir()
    (path / "src" / "parser.py").write_text("def parse():\n    return 1\n", encoding="utf-8")
    (path / "tests" / "test_parser.py").write_text("assert True\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "initial")
    return _git(path, "rev-parse", "HEAD")


async def test_parallel_slices_merge_back_and_cleanup(tmp_path: Path) -> None:
    base = tmp_path / "repo"
    root = tmp_path / "worktrees"
    base_sha = _init_repo(base)
    checkout = WorkspaceCheckout(
        repo_full_name="acme/demo",
        base_branch="main",
        base_commit=base_sha,
        workdir=str(base),
    )

    spec_a = SliceWorkspaceSpec(
        session_id="swarm-1234",
        checkout=checkout,
        slice_id="parser",
        slice_branch="swarm/1234/parser",
    )
    spec_b = SliceWorkspaceSpec(
        session_id="swarm-1234",
        checkout=checkout,
        slice_id="tests",
        slice_branch="swarm/1234/tests",
    )

    dir_a = await SliceWorktreeManager.allocate_slice(spec_a, base_repo=base, worktrees_root=root)
    dir_b = await SliceWorktreeManager.allocate_slice(spec_b, base_repo=base, worktrees_root=root)
    assert dir_a != dir_b
    assert (dir_a / ".git").exists()
    assert (dir_b / ".git").exists()

    # Re-allocating an existing worktree reuses it without wiping edits.
    (dir_a / "src" / "parser.py").write_text("def parse():\n    return 2\n", encoding="utf-8")
    assert await SliceWorktreeManager.allocate_slice(spec_a, base_repo=base, worktrees_root=root) == dir_a

    (dir_b / "tests" / "test_parser.py").write_text("assert 2 == 2\n", encoding="utf-8")

    diff_a = await SliceWorktreeManager.capture_slice_diff(
        "parser",
        dir_a,
        branch_name=spec_a.slice_branch,
        allowed_paths={"src"},
    )
    diff_b = await SliceWorktreeManager.capture_slice_diff(
        "tests",
        dir_b,
        branch_name=spec_b.slice_branch,
        allowed_paths={"tests"},
    )

    merged = await SliceWorktreeManager.merge_slices(base, [diff_a, diff_b], base_commit=base_sha)
    assert merged.ok is True
    assert merged.merged_slices == ("parser", "tests")
    assert {f.path for f in merged.files} == {"src/parser.py", "tests/test_parser.py"}
    assert "return 2" in merged.merged_diff
    assert "assert 2 == 2" in merged.merged_diff
    # Base repo checkout itself stays clean.
    assert _git(base, "status", "--porcelain") == ""

    await SliceWorktreeManager.cleanup_session(
        base,
        root,
        "swarm-1234",
        branch_names=["swarm/1234/parser", "swarm/1234/tests"],
    )
    assert not dir_a.exists()
    assert not dir_b.exists()


async def test_capture_refuses_changes_outside_owned_paths(tmp_path: Path) -> None:
    base = tmp_path / "repo"
    root = tmp_path / "worktrees"
    base_sha = _init_repo(base)
    checkout = WorkspaceCheckout(repo_full_name="acme/demo", base_branch="main", base_commit=base_sha, workdir=str(base))
    spec = SliceWorkspaceSpec(session_id="swarm-owned", checkout=checkout, slice_id="parser", slice_branch="swarm/owned/parser")

    slice_dir = await SliceWorktreeManager.allocate_slice(spec, base_repo=base, worktrees_root=root)
    (slice_dir / "tests" / "test_parser.py").write_text("assert False\n", encoding="utf-8")

    with pytest.raises(SliceWorktreeError, match="outside owned_paths"):
        await SliceWorktreeManager.capture_slice_diff("parser", slice_dir, allowed_paths={"src"})

    await SliceWorktreeManager.cleanup_session(base, root, "swarm-owned", branch_names=["swarm/owned/parser"])


async def test_merge_slices_detects_overlapping_paths_and_patch_conflicts(tmp_path: Path) -> None:
    base = tmp_path / "repo"
    base_sha = _init_repo(base)

    overlap_a = SliceDiffResult(
        slice_id="alpha",
        branch_name=None,
        diff_text="diff --git a/src/parser.py b/src/parser.py\n--- a/src/parser.py\n+++ b/src/parser.py\n@@ -1,2 +1,2 @@\n def parse():\n-    return 1\n+    return 10\n",
        files=(RepoDiffFile(path="src/parser.py", status="modified", additions=1, deletions=1),),
        diff_sha256="a" * 64,
    )
    overlap_b = SliceDiffResult(
        slice_id="beta",
        branch_name=None,
        diff_text="diff --git a/src/parser.py b/src/parser.py\n--- a/src/parser.py\n+++ b/src/parser.py\n@@ -1,2 +1,2 @@\n def parse():\n-    return 1\n+    return 20\n",
        files=(RepoDiffFile(path="src/parser.py", status="modified", additions=1, deletions=1),),
        diff_sha256="b" * 64,
    )
    res_overlap = await SliceWorktreeManager.merge_slices(base, [overlap_a, overlap_b], base_commit=base_sha)
    assert res_overlap.ok is False
    assert len(res_overlap.conflicts) == 2
    assert res_overlap.conflicts[0].paths == ("src/parser.py",)

    # Context mismatch conflict on a stale patch against base_repo.
    stale = SliceDiffResult(
        slice_id="gamma",
        branch_name=None,
        diff_text="diff --git a/src/parser.py b/src/parser.py\n--- a/src/parser.py\n+++ b/src/parser.py\n@@ -1,2 +1,2 @@\n def nope():\n-    return 999\n+    return 30\n",
        files=(RepoDiffFile(path="src/parser.py", status="modified", additions=1, deletions=1),),
        diff_sha256="c" * 64,
    )
    res_stale = await SliceWorktreeManager.merge_slices(base, [stale], base_commit=base_sha)
    assert res_stale.ok is False
    assert res_stale.conflicts[0].slice_id == "gamma"
