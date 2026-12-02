"""Shared domain-neutral value types used across backend domains."""
from __future__ import annotations

import enum


class AuthorType(enum.StrEnum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"  # scaffolding, imports


__all__ = ["AuthorType"]
