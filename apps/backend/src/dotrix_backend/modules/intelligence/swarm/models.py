"""ORM models for Dotrix Swarm sessions, sleeping/awake workers, and ordered board messages."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dotrix_backend.db.base import Base, UUIDPrimaryKeyMixin, WorkspaceScopedMixin


class SwarmSession(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, Base):
    """One coordinated `/swarm` session anchored to a Project Chat thread."""

    __tablename__ = "swarm_sessions"
    __table_args__ = (
        Index("ix_swarm_sessions_thread_owner", "workspace_id", "thread_id", "owner_user_id", "status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    thread_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    coordinator_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="active", server_default="active", index=True)
    max_active_workers: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    max_wakeups: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    wakeup_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SwarmMember(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, Base):
    """Coordinator or named worker participating in a Swarm session."""

    __tablename__ = "swarm_members"
    __table_args__ = (UniqueConstraint("swarm_id", "name"),)

    swarm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("swarm_sessions.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(32))
    role_kind: Mapped[str] = mapped_column(String(20), default="author", server_default="author")
    model: Mapped[str] = mapped_column(String(120))
    brief: Mapped[str] = mapped_column(Text)
    owned_paths: Mapped[list[str] | None] = mapped_column(JSONB)
    slice_branch: Mapped[str | None] = mapped_column(String(120), nullable=True)
    workspace_status: Mapped[str] = mapped_column(String(24), default="shared", server_default="shared")
    slice_diff_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str] = mapped_column(String(24), default="waiting", server_default="waiting", index=True)
    wakeup_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_seen_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    encrypted_session: Mapped[str | None] = mapped_column(Text)
    last_summary: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SwarmMessage(UUIDPrimaryKeyMixin, WorkspaceScopedMixin, Base):
    """Public ordered message on a Swarm session's shared board."""

    __tablename__ = "swarm_messages"
    __table_args__ = (UniqueConstraint("swarm_id", "seq"),)

    swarm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("swarm_sessions.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    sender: Mapped[str] = mapped_column(String(32))
    mentions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    kind: Mapped[str] = mapped_column(String(24), default="message", server_default="message")
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "sender": self.sender,
            "mentions": list(self.mentions or []),
            "kind": self.kind,
            "body": self.body,
            "created_at": self.created_at.isoformat(),
        }
