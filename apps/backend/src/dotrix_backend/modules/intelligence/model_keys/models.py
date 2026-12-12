"""Personal provider keys and the retired encrypted workspace-key storage."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from dotrix_backend.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, WorkspaceScopedMixin


class WorkspaceModelKey(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceScopedMixin, Base):
    """Legacy rows retained for migration compatibility; never read by APIs or model runs."""
    __tablename__ = "workspace_model_keys"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)  # one key per provider

    provider: Mapped[str] = mapped_column(String(32))  # llm.PROVIDERS: anthropic, openai, google_genai
    encrypted: Mapped[str] = mapped_column(Text)  # Fernet token (core/crypto.py); never returned
    last4: Mapped[str] = mapped_column(String(4))  # shown so people can tell keys apart
    added_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # The provider last refused a run for a rate limit or quota; cleared by the next run that works.
    limit_reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    limit_message: Mapped[str | None] = mapped_column(String(500))


class UserModelKey(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A person's own provider key, used only for their instructed runs in any workspace."""

    __tablename__ = "user_model_keys"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    encrypted: Mapped[str] = mapped_column(Text)
    last4: Mapped[str] = mapped_column(String(4))
    # Only credential saves advance this; rate-limit metadata has its own row update time.
    credential_saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    limit_reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    limit_message: Mapped[str | None] = mapped_column(String(500))
    # What the provider's models API said each model can do with this key (core/model_effort.py): the bare model id
    # to {"levels": [...], "default": ...}; None until it first answered. Refreshed when the key is saved and daily.
    efforts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    efforts_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
