from __future__ import annotations

import enum
import uuid
from typing import Any

from sqlalchemy import ARRAY, Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dotrix_backend.db.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    WorkspaceScopedMixin,
    str_enum,
)


class WorkspaceKind(enum.StrEnum):
    PERSONAL = "personal"  # one per person, just its owner; never invites
    TEAM = "team"  # a team: invites, roles, many projects


class Role(enum.StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    GUEST = "guest"


class Workspace(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    kind: Mapped[WorkspaceKind] = mapped_column(str_enum(WorkspaceKind, 20))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # Permissions this workspace grants its members beyond the defaults (permissions.py
    # MEMBER_GRANTABLE: edit documents, approve agent changes, instruct the coding agent).
    member_permissions: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), default=list, server_default="{}"
    )
    # Every agent asks before changing anything while set: the standing rules that let agents act
    # without approval are paused (owners and admins pause; owners resume).
    unattended_paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Whether people's own model keys (Account → Models) run what they start here; otherwise
    # every run uses the workspace's key. A personal workspace always uses its owner's.
    personal_keys: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # The highest approval mode its people may work in (approval_modes.py: manual, accept_edits,
    # auto); null: Auto in a personal workspace, Manual in a Team workspace.
    approval_mode_cap: Mapped[str | None] = mapped_column(String(16))
    # The network limit (coding/network.py): the most any project's network policy may allow besides the model
    # API, {"presets": [...], "hosts": [...]}; owners and admins set it. None: no limit.
    sandbox_network: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Kai's workers' models and effort levels (coding/workers.py): {name: {"model": ..., "effort": ...}}; a project's
    # override the workspace's field by field. New coding sessions pin them.
    coding_workers: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # What this workspace may store in uploads, in MB (storage.py); null follows the deployment's
    # `workspace_storage_mb`, 0 is unlimited. Set by the operator in the admin console.
    storage_limit_mb: Mapped[int | None] = mapped_column()


class Membership(UUIDPrimaryKeyMixin, TimestampMixin, WorkspaceScopedMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[Role] = mapped_column(str_enum(Role, 20))

    workspace: Mapped[Workspace] = relationship(lazy="raise")
