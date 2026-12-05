"""Select the one resumable Nova home; archived threads are left in place."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AgentRun, ChatRuntime, RunKind


async def primary_thread_id(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, viewer_id: uuid.UUID,
) -> uuid.UUID | None:
    return await session.scalar(
        select(AgentRun.thread_id)
        .where(
            AgentRun.workspace_id == workspace_id,
            AgentRun.project_id == project_id,
            AgentRun.requested_by_id == viewer_id,
            AgentRun.parent_run_id.is_(None),
            AgentRun.kind == RunKind.CHAT,
            AgentRun.chat_runtime == ChatRuntime.FX,
            AgentRun.automation_id.is_(None),
            AgentRun.mode.is_(None),
            AgentRun.source == "user",
            AgentRun.specialist_session_id.is_(None),
        )
        .order_by(AgentRun.created_at, AgentRun.id)
        .limit(1)
    )
