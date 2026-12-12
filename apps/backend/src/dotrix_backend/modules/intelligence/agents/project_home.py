"""Default selection and admission for private, resumable project chats."""
from __future__ import annotations

import uuid

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AgentRun, ChatRuntime, RunKind


def resumable_chat_for(viewer_id: uuid.UUID):
    return and_(
        AgentRun.requested_by_id == viewer_id,
        AgentRun.parent_run_id.is_(None),
        AgentRun.kind == RunKind.CHAT,
        AgentRun.chat_runtime.in_((ChatRuntime.FX, ChatRuntime.FX_ACP)),
        AgentRun.automation_id.is_(None),
        AgentRun.mode.is_(None),
        AgentRun.source == "user",
        AgentRun.specialist_session_id.is_(None),
    )


async def primary_thread_id(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, viewer_id: uuid.UUID,
) -> uuid.UUID | None:
    return await session.scalar(
        select(AgentRun.thread_id)
        .where(
            AgentRun.workspace_id == workspace_id,
            AgentRun.project_id == project_id,
            resumable_chat_for(viewer_id),
        )
        .order_by(AgentRun.created_at, AgentRun.id)
        .limit(1)
    )


async def thread_can_resume(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, viewer_id: uuid.UUID, thread_id: uuid.UUID,
) -> bool:
    return (await session.scalar(select(AgentRun.id).where(
        AgentRun.workspace_id == workspace_id, AgentRun.project_id == project_id,
        AgentRun.thread_id == thread_id, resumable_chat_for(viewer_id),
    ).limit(1))) is not None
