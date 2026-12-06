"""Project-scoped personal memory."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import ForeignKey, String, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from dotrix_backend.db.base import Base, TimestampMixin

from .models import Project

NOTE_LIMIT = 1200


class ProjectMemoryNote(TimestampMixin, Base):
    __tablename__ = "project_memory_notes"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    note: Mapped[str] = mapped_column(String(NOTE_LIMIT))


class MemoryUpdate(BaseModel):
    note: str = Field(max_length=NOTE_LIMIT)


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
