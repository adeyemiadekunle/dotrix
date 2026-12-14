from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from dotrix_backend.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    # Stored lowercased (schemas normalise), so the unique index is case-insensitive.
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    # Null for accounts that only sign in via OAuth or magic link.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terms_version: Mapped[str | None] = mapped_column(String(32))
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    # What they do ("Product designer"), shown next to their name.
    title: Mapped[str | None] = mapped_column(String(100))
    # Their default model for new conversations ("provider:model"; Account → Models); null: the project's.
    default_model: Mapped[str | None] = mapped_column(String(100))
    default_coding_tool: Mapped[str | None] = mapped_column(String(20))
    # Personal opt-out; the server must also enable scripts. Sampled once per Nova turn.
    code_mode_enabled: Mapped[bool] = mapped_column(default=True, server_default=true())
    # Personal opt-in for remote control of local coding runners from Dotrix Web / QR pairing.
    remote_control_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    # When their photo last changed (null: no photo); clients add it to the photo's address.
    avatar_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    onboarding_workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(
        "workspaces.id", name="fk_users_onboarding_workspace", ondelete="SET NULL", use_alter=True,
    ))
    default_experience: Mapped[str] = mapped_column(String(16), default="projects", server_default="projects")
    # Notification kinds they turned off (Settings → Notifications); approvals can't be.
    muted_notifications: Mapped[list[str]] = mapped_column(ARRAY(String(16)), default=list, server_default="{}")
    # How notifications reach their inbox: "immediately" (batched each minute), "daily" (a
    # digest at 08:00 UTC), or "off". Only to a verified address.
    email_notifications: Mapped[str] = mapped_column(String(16), default="immediately", server_default="immediately")
    digest_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None


class RefreshToken(UUIDPrimaryKeyMixin, Base):
    """One row per issued refresh token. Rotation: each use revokes the token and
    issues a new one in the same family. Presenting a revoked token means it was
    stolen or replayed, so the whole family is revoked."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SessionClient(enum.StrEnum):
    WEB = "web"  # a browser, through the web app
    DESKTOP = "desktop"  # the desktop app (Electron)
    OTHER = "other"  # anything else that signed in with a password, link, or GitHub


class AuthSession(Base):
    """One signed-in browser or app: a refresh-token family (its id is the family's), with what
    it runs on and when it was last used, so people can see where they're signed in and sign
    any of them out. The CLI and tools sign in with API tokens instead (`api_tokens`)."""

    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    client: Mapped[SessionClient] = mapped_column(str_enum(SessionClient, 16))
    device: Mapped[str] = mapped_column(String(100))  # "Chrome on macOS"
    ip: Mapped[str | None] = mapped_column(String(64))  # where it last signed in or refreshed from
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActionTokenPurpose(enum.StrEnum):
    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"
    MAGIC_LINK = "magic_link"  # sign in without a password


class ActionToken(UUIDPrimaryKeyMixin, Base):
    """Single-use emailed token (email verification, password reset, magic-link sign-in)."""

    __tablename__ = "action_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[ActionTokenPurpose] = mapped_column(str_enum(ActionTokenPurpose))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailSignup(UUIDPrimaryKeyMixin, Base):
    """A sign-up by email link, before the account exists: someone asked for a sign-in link
    for an address with no account. Following the link (and giving a name) creates it."""

    __tablename__ = "email_signups"

    email: Mapped[str] = mapped_column(String(320), index=True)  # lowercased, like users.email
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthAccount(UUIDPrimaryKeyMixin, Base):
    """A sign-in identity at another provider (GitHub), linked to one account. Found by the
    provider's own id, so a changed username or email there still signs in the same person.
    No provider tokens are stored: signing in needs none."""

    __tablename__ = "oauth_accounts"
    __table_args__ = (UniqueConstraint("provider", "provider_user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    provider_user_id: Mapped[str] = mapped_column(String(64))
    login: Mapped[str | None] = mapped_column(String(100))  # their username there, for display
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserAvatar(Base):
    """A person's profile photo: small (the web app crops and scales it to 256 px before upload),
    so it lives in the database rather than object storage."""

    __tablename__ = "user_avatars"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(32))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class RemotePairingToken(UUIDPrimaryKeyMixin, Base):
    """Short-lived, single-use pairing code for connecting another device via QR code."""

    __tablename__ = "remote_pairing_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    project_key: Mapped[str | None] = mapped_column(String(24))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
