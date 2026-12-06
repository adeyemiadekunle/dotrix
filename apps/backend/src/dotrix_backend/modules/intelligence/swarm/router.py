"""REST API endpoints for reading and controlling thread-scoped Dotrix Swarm sessions."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from dotrix_backend.api.deps import SessionDep
from dotrix_backend.core.openapi import errors
from dotrix_backend.modules.intelligence.agents.privacy import require_owned_thread
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess, require_project_permission
from dotrix_backend.modules.workspace.workspaces.permissions import Permission

from .schemas import SwarmMemberRead, SwarmStateRead
from .service import SwarmService

router = APIRouter(
    prefix="/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm",
    tags=["swarm"],
    responses=errors(401, 403, 404),
)

Chatter = Annotated[ProjectAccess, Depends(require_project_permission(Permission.CHAT))]


def _service(session: SessionDep) -> SwarmService:
    return SwarmService(session)


Swarms = Annotated[SwarmService, Depends(_service)]


@router.get("")
async def get_thread_swarm(
    thread_id: uuid.UUID, access: Chatter, service: Swarms, session: SessionDep, response: Response
) -> SwarmStateRead | None:
    """Read the caller's Swarm roster and public message board for this thread."""
    await require_owned_thread(session, access, thread_id)
    response.headers["Cache-Control"] = "private, no-store"
    return await service.get_thread_swarm(
        access.project.workspace_id,
        access.project.id,
        thread_id,
        access.member.user_id,
    )


@router.post("/stop", responses=errors(404))
async def stop_thread_swarm(
    thread_id: uuid.UUID, access: Chatter, service: Swarms
) -> SwarmStateRead:
    """Stop an active Swarm on this thread."""
    return await service.stop_thread_swarm(
        access.project.workspace_id,
        access.project.id,
        thread_id,
        access.member.user_id,
    )


@router.post("/members/{name}/kill", responses=errors(404, 409))
async def kill_swarm_member(
    thread_id: uuid.UUID, name: str, access: Chatter, service: Swarms
) -> SwarmMemberRead:
    """Permanently terminate a Swarm worker in this thread."""
    return await service.kill_member(
        access.project.workspace_id,
        access.project.id,
        thread_id,
        access.member.user_id,
        name,
    )
