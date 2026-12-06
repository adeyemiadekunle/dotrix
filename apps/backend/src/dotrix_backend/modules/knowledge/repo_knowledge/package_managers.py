"""Package-manager evidence derived from the repository inventory."""
from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo, GitHubInstallation
from dotrix_backend.modules.workspace.projects.models import Project

from .models import PathStatus, RepoPath, RepoSnapshot

LOCKFILES = {
    "pnpm-lock.yaml": "pnpm",
    "package-lock.json": "npm",
    "yarn.lock": "Yarn",
    "bun.lock": "Bun",
    "bun.lockb": "Bun",
}


class RepoMemoryFact(BaseModel):
    package_manager: str
    lockfiles: list[str]
    commit_sha: str


async def repository_fact(session: AsyncSession, project: Project) -> RepoMemoryFact | None:
    """Use lockfile presence, not eligibility for text analysis, on the current indexed checkout."""
    # Generated and binary lockfiles still count; symlinks and inaccessible entries never do.
    snapshot = (
        select(RepoSnapshot.id, RepoSnapshot.commit_sha)
        .join(ConnectedRepo, and_(
            ConnectedRepo.project_id == RepoSnapshot.project_id,
            ConnectedRepo.workspace_id == RepoSnapshot.workspace_id,
            ConnectedRepo.full_name == RepoSnapshot.repo_full_name,
            ConnectedRepo.checkout_sha == RepoSnapshot.commit_sha,
        ))
        .join(GitHubInstallation, and_(
            GitHubInstallation.id == ConnectedRepo.installation_ref,
            GitHubInstallation.workspace_id == ConnectedRepo.workspace_id,
        ))
        .where(
            RepoSnapshot.project_id == project.id,
            RepoSnapshot.workspace_id == project.workspace_id,
            GitHubInstallation.suspended_at.is_(None),
            ConnectedRepo.checkout_error.is_(None),
            or_(ConnectedRepo.last_push_sha.is_(None), ConnectedRepo.last_push_sha == ConnectedRepo.checkout_sha),
        )
        .order_by(RepoSnapshot.created_at.desc(), RepoSnapshot.id.desc()).limit(1).subquery()
    )
    rows = (await session.execute(
        select(RepoPath.path, snapshot.c.commit_sha)
        .join(snapshot, snapshot.c.id == RepoPath.snapshot_id)
        .where(
            RepoPath.workspace_id == project.workspace_id, RepoPath.path.in_(LOCKFILES),
            RepoPath.status != PathStatus.INACCESSIBLE,
            ~RepoPath.kinds.contains(['symlink']),
        )
        .order_by(RepoPath.path)
    )).all()
    managers = {LOCKFILES[path] for path, _ in rows}
    if len(managers) != 1:
        return None
    return RepoMemoryFact(
        package_manager=managers.pop(), lockfiles=[path for path, _ in rows], commit_sha=rows[0][1],
    )


def repository_hint(fact: RepoMemoryFact) -> str:
    files = ", ".join(fact.lockfiles)
    return (
        f"The indexed default branch has {fact.package_manager} lockfile evidence ({files}) "
        f"at commit {fact.commit_sha}. Verify the active checkout and package scripts before running commands."
    )
