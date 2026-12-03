"""Project and workspace activity feed entries contributed by agent runs and approvals."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.events import register_agent_activity_loader
from dotrix_backend.modules.workspace.workspaces.models import Membership

from .models import AgentApproval, AgentRun, ApprovalStatus
from .privacy import runs_visible_to


async def _load_agent_activity(
    session: AsyncSession,
    member: Membership,
    project_ids: list[uuid.UUID],
    *,
    before: datetime | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Return run-started and approval-decided items visible to `member`."""
    if not project_ids:
        return []

    items: list[dict[str, Any]] = []
    runs = select(AgentRun).where(AgentRun.project_id.in_(project_ids), runs_visible_to(member))
    if before is not None:
        runs = runs.where(AgentRun.created_at < before)
    for run in await session.scalars(runs.order_by(AgentRun.created_at.desc()).limit(limit)):
        items.append(
            {
                "kind": "run.started",
                "at": run.created_at,
                "project_id": run.project_id,
                "actor_user_id": run.requested_by_id,
                "actor_agent": None,
                "body": run.title or run.message,
                "run_id": run.id,
                "run_kind": run.kind.value,
                "run_status": run.status.value,
            }
        )

    decided = select(AgentApproval).where(
        AgentApproval.project_id.in_(project_ids),
        AgentApproval.status != ApprovalStatus.PENDING,
        AgentApproval.decided_by_id.is_not(None),  # rejected automatically: not a person's act
        AgentApproval.decided_at.is_not(None),
    )
    if before is not None:
        decided = decided.where(AgentApproval.decided_at < before)
    for approval in await session.scalars(
        decided.order_by(AgentApproval.decided_at.desc()).limit(limit)
    ):
        assert approval.decided_at is not None
        items.append(
            {
                "kind": "approval.decided",
                "at": approval.decided_at,
                "project_id": approval.project_id,
                "actor_user_id": approval.decided_by_id,
                "actor_agent": None,
                "run_id": approval.run_id,
                "tool": approval.tool,
                "target": approval.target,
                "decision": approval.status.value,
                "reason": approval.reason,
            }
        )
    return items


register_agent_activity_loader(_load_agent_activity)
