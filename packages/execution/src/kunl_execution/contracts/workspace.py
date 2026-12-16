"""Workspace checkout, Swarm-ready slice specs, and patch checkpoint contracts."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WorkspaceCheckout:
    """Admitted repository baseline checked out inside a sandbox or local worktree."""

    repo_full_name: str
    base_branch: str
    base_commit: str
    workdir: str
    branch_name: str | None = None


@dataclass(frozen=True, slots=True)
class SliceWorkspaceSpec:
    """Isolated checkout specification for a parallel task slice within one coding session.

    Single-turn sessions leave `slice_id=None`; post-Arch-V2 Swarm execution assigns one unique
    slice branch/worktree per concurrent Kai worker.
    """

    session_id: str
    checkout: WorkspaceCheckout
    slice_id: str | None = None
    slice_branch: str | None = None


@dataclass(frozen=True, slots=True)
class CheckpointPatch:
    """Bounded encrypted git-patch metadata used to restore an interrupted build turn."""

    run_id: str
    base_commit: str
    patch_sha256: str
    size_bytes: int
    repo_full_name: str | None = None
