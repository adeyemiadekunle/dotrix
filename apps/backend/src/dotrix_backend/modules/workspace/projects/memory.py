"""Project-scoped personal memory and repository facts from current indexed evidence."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, String, and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from dotrix_backend.db.base import Base, TimestampMixin
from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo, GitHubInstallation
from dotrix_backend.modules.knowledge.repo_knowledge.models import (
    PathStatus,
    RepoPath,
    RepoSnapshot,
)

from .models import Project

NOTE_LIMIT = 1200
LOCKFILES = {
    "pnpm-lock.yaml": "pnpm",
    "package-lock.json": "npm",
    "yarn.lock": "Yarn",
    "bun.lock": "Bun",
    "bun.lockb": "Bun",
}


class ProjectMemoryNote(TimestampMixin, Base):
    __tablename__ = "project_memory_notes"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    note: Mapped[str] = mapped_column(String(NOTE_LIMIT))


class MemoryUpdate(BaseModel):
    note: str = Field(max_length=NOTE_LIMIT)


class RepoMemoryFact(BaseModel):
    package_manager: str
    lockfiles: list[str]
    commit_sha: str


class ProjectMemoryRead(BaseModel):
    note: str
    repository_fact: RepoMemoryFact | None


class ProjectMemory:
    def __init__(self, session: AsyncSession, project: Project) -> None:
        self.session = session
        self.project = project

    async def note(self, user_id: uuid.UUID) -> str:
        return await self.session.scalar(select(ProjectMemoryNote.note).where(
            ProjectMemoryNote.workspace_id == self.project.workspace_id,
            ProjectMemoryNote.project_id == self.project.id,
            ProjectMemoryNote.user_id == user_id,
        )) or ""

    async def save(self, user_id: uuid.UUID, note: str) -> None:
        note = note.strip()
        if note:
            statement = insert(ProjectMemoryNote).values(
                project_id=self.project.id, workspace_id=self.project.workspace_id, user_id=user_id, note=note,
            )
            await self.session.execute(statement.on_conflict_do_update(
                index_elements=[ProjectMemoryNote.workspace_id, ProjectMemoryNote.project_id, ProjectMemoryNote.user_id],
                set_={"note": statement.excluded.note, "updated_at": statement.excluded.updated_at},
            ))
        else:
            await self.session.execute(delete(ProjectMemoryNote).where(
                ProjectMemoryNote.workspace_id == self.project.workspace_id,
                ProjectMemoryNote.project_id == self.project.id,
                ProjectMemoryNote.user_id == user_id,
            ))
        await self.session.commit()

    async def repository_fact(self) -> RepoMemoryFact | None:
        """Read only the connected repo's latest known good checkout, never user logs or commands."""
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
                RepoSnapshot.project_id == self.project.id,
                RepoSnapshot.workspace_id == self.project.workspace_id,
                GitHubInstallation.suspended_at.is_(None),
                ConnectedRepo.checkout_error.is_(None),
                or_(ConnectedRepo.last_push_sha.is_(None), ConnectedRepo.last_push_sha == ConnectedRepo.checkout_sha),
            )
            .order_by(RepoSnapshot.created_at.desc(), RepoSnapshot.id.desc()).limit(1).subquery()
        )
        rows = (await self.session.execute(
            select(RepoPath.path, snapshot.c.commit_sha)
            .join(snapshot, snapshot.c.id == RepoPath.snapshot_id)
            .where(
                RepoPath.workspace_id == self.project.workspace_id, RepoPath.path.in_(LOCKFILES),
                RepoPath.status.in_((PathStatus.PENDING, PathStatus.ANALYZED)),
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
