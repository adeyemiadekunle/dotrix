"""Whose a conversation is: a person's runs are theirs alone (decided 2026-10-09).

In a personal workspace that's simply the owner. In a Team workspace, colleagues — owners and
admins included — don't see each other's conversations; what an agent changed is still public
(documents, issues, the activity of decisions, the audit log). Two exceptions:
- an automation's runs, which belong to the workspace, are also seen by owners and admins;
- someone who may approve agents' changes can open a run while it waits for a decision, so
  they can see what they're deciding.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import NotFound
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import (
    Permission,
    can,
    can_approve_others,
)

from .models import AgentRun, RunStatus


def runs_visible_to(member: Membership) -> Any:
    """The runs `member` sees in lists, threads, and the activity feed."""
    clause = AgentRun.requested_by_id == member.user_id
    if can(member, Permission.MANAGE_WORKSPACE):
        clause = or_(clause, AgentRun.automation_id.is_not(None))
    return clause


def run_openable_by(member: Membership) -> Any:
    """The runs `member` may open one by one: theirs, and those waiting on a decision they may make."""
    clause = runs_visible_to(member)
    if can_approve_others(member):
        clause = or_(clause, AgentRun.status == RunStatus.AWAITING_APPROVAL)
    return clause


async def require_owned_thread(
    session: AsyncSession, access: ProjectAccess, thread_id: uuid.UUID
) -> None:
    owned = await session.scalar(
        select(AgentRun.id)
        .where(
            AgentRun.workspace_id == access.project.workspace_id,
            AgentRun.project_id == access.project.id,
            AgentRun.thread_id == thread_id,
            AgentRun.parent_run_id.is_(None),
            AgentRun.requested_by_id == access.member.user_id,
        )
        .limit(1)
    )
    if owned is None:
        raise NotFound("Thread not found in this project")
