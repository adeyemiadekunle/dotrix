"""Pydantic API schemas for Swarm state, roster members, and public board messages."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class SwarmMemberRead(BaseModel):
    name: str
    role_kind: str
    model: str
    brief: str
    owned_paths: list[str] | None = None
    slice_branch: str | None = None
    workspace_status: str = "shared"
    slice_diff_sha: str | None = None
    state: str
    wakeup_count: int = 0
    last_summary: str | None = None
    last_error: str | None = None
    last_active_at: datetime | None = None


class SwarmMessageRead(BaseModel):
    id: uuid.UUID
    seq: int
    sender: str
    mentions: list[str] = Field(default_factory=list)
    kind: str
    body: str
    created_at: datetime


class SwarmStateRead(BaseModel):
    session_id: uuid.UUID
    thread_id: uuid.UUID
    title: str
    goal: str
    status: str
    wakeup_count: int
    max_wakeups: int
    max_active_workers: int
    stall_notice: str | None = None
    members: list[SwarmMemberRead]
    messages: list[SwarmMessageRead]
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None
