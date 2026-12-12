"""Shared domain-neutral value types used across backend domains."""
from __future__ import annotations

import enum


class AuthorType(enum.StrEnum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"  # scaffolding, imports


class WorkspaceKind(enum.StrEnum):
    PERSONAL = "personal"  # one per person, just its owner; never invites
    TEAM = "team"  # a team: invites, roles, many projects


class Role(enum.StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    GUEST = "guest"


__all__ = ["AuthorType", "Role", "WorkspaceKind"]
