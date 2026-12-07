"""Service layer for reading and controlling owner-scoped thread Swarm sessions."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import Conflict, NotFound
from dotrix_backend.modules.intelligence.agents.repo_executor import cancel_run_workspace_commands

from .board import detect_stall
from .models import SwarmMember, SwarmMessage, SwarmSession
from .runtime import cancel_active_swarm, kill_active_member
from .schemas import SwarmMemberRead, SwarmMessageRead, SwarmStateRead


def _now() -> datetime:
    return datetime.now(UTC)


def _member_read(row: SwarmMember) -> SwarmMemberRead:
    return SwarmMemberRead(
        name=row.name,
        role_kind=row.role_kind,
        model=row.model,
        brief=row.brief,
        owned_paths=list(row.owned_paths) if row.owned_paths is not None else None,
        slice_branch=row.slice_branch,
        workspace_status=row.workspace_status or "shared",
        slice_diff_sha=row.slice_diff_sha,
        state=row.state,
        wakeup_count=row.wakeup_count,
        last_summary=row.last_summary,
        last_error=row.last_error,
        last_active_at=row.last_active_at,
    )


def _message_read(row: SwarmMessage) -> SwarmMessageRead:
    return SwarmMessageRead(
        id=row.id,
        seq=row.seq,
        sender=row.sender,
        mentions=list(row.mentions or []),
        kind=row.kind,
        body=row.body,
        created_at=row.created_at,
    )


class SwarmService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _latest_session(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> SwarmSession | None:
        stmt = (
            select(SwarmSession)
            .where(
                SwarmSession.workspace_id == workspace_id,
                SwarmSession.project_id == project_id,
                SwarmSession.thread_id == thread_id,
                SwarmSession.owner_user_id == owner_user_id,
            )
            .order_by(SwarmSession.created_at.desc())
            .limit(1)
        )
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def _build_state(self, swarm: SwarmSession) -> SwarmStateRead:
        members = list(
            await self.session.scalars(
                select(SwarmMember)
                .where(SwarmMember.swarm_id == swarm.id)
                .order_by(SwarmMember.created_at, SwarmMember.name)
            )
        )
        messages = list(
            await self.session.scalars(
                select(SwarmMessage)
                .where(SwarmMessage.swarm_id == swarm.id)
                .order_by(SwarmMessage.seq)
            )
        )
        stall = detect_stall(swarm, members, now=_now())
        return SwarmStateRead(
            session_id=swarm.id,
            thread_id=swarm.thread_id,
            title=swarm.title,
            goal=swarm.goal,
            status=swarm.status,
            wakeup_count=swarm.wakeup_count,
            max_wakeups=swarm.max_wakeups,
            max_active_workers=swarm.max_active_workers,
            stall_notice=stall,
            members=[_member_read(m) for m in members],
            messages=[_message_read(msg) for msg in messages],
            created_at=swarm.created_at,
            updated_at=swarm.updated_at,
            finished_at=swarm.finished_at,
        )

    async def _append_status(self, swarm: SwarmSession, body: str) -> None:
        now = _now()
        max_seq = int(
            (
                await self.session.scalar(
                    select(func.max(SwarmMessage.seq)).where(SwarmMessage.swarm_id == swarm.id)
                )
            )
            or 0
        )
        msg = SwarmMessage(
            workspace_id=swarm.workspace_id,
            swarm_id=swarm.id,
            seq=max_seq + 1,
            sender="host",
            mentions=[],
            kind="status",
            body=body,
            created_at=now,
        )
        self.session.add(msg)
        swarm.last_activity_at = now
        swarm.updated_at = now

    async def get_thread_swarm(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
    ) -> SwarmStateRead | None:
        swarm = await self._latest_session(workspace_id, project_id, thread_id, owner_user_id)
        if swarm is None:
            return None
        return await self._build_state(swarm)

    async def stop_thread_swarm(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
    ) -> SwarmStateRead:
        swarm = await self._latest_session(workspace_id, project_id, thread_id, owner_user_id, for_update=True)
        if swarm is None:
            raise NotFound("Swarm session not found")
        now = _now()
        if swarm.status == "active":
            swarm.status = "stopped"
            swarm.finished_at = now
            swarm.updated_at = now
            members = list(
                await self.session.scalars(
                    select(SwarmMember).where(SwarmMember.swarm_id == swarm.id).with_for_update()
                )
            )
            for member in members:
                if member.state != "killed":
                    member.state = "stopped"
                    member.updated_at = now
            await self._append_status(swarm, "Swarm stopped by user.")
            if swarm.coordinator_run_id is not None:
                await cancel_run_workspace_commands(self.session, workspace_id, swarm.coordinator_run_id)
            await self.session.commit()
            await self.session.refresh(swarm)
        await cancel_active_swarm(swarm.id, reason="Stopped by user")
        return await self._build_state(swarm)

    async def kill_member(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        thread_id: uuid.UUID,
        owner_user_id: uuid.UUID,
        name: str,
    ) -> SwarmMemberRead:
        swarm = await self._latest_session(workspace_id, project_id, thread_id, owner_user_id, for_update=True)
        if swarm is None:
            raise NotFound("Swarm session not found")
        clean = name.strip().lstrip("@").lower()
        member = await self.session.scalar(
            select(SwarmMember)
            .where(SwarmMember.swarm_id == swarm.id, SwarmMember.name == clean)
            .with_for_update()
        )
        if member is None:
            raise NotFound(f"Swarm member @{clean} not found")
        if member.role_kind == "coordinator":
            raise Conflict("Cannot kill @coordinator directly; stop the swarm instead")
        now = _now()
        if member.state != "killed":
            member.state = "killed"
            member.updated_at = now
            await self._append_status(swarm, f"@{member.name} was killed by user.")
            await self.session.commit()
            await self.session.refresh(member)
        await kill_active_member(swarm.id, member.name)
        return _member_read(member)
