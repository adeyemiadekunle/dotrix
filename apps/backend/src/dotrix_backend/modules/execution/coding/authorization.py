"""Requester authority shared by the local runner, cloud worker and recovery."""
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

from .models import CODING_AGENT_NAME, CodingRun

AUTHORITY_LOST = f"Whoever asked for this run can no longer instruct {CODING_AGENT_NAME} here."


async def authorized_project(session: AsyncSession, run: CodingRun) -> Project | None:
    if run.requested_by_id is None:
        return None
    projects = ProjectRepository(session)
    project = await projects.get(run.workspace_id, run.project_id)
    member = await MembershipRepository(session).get(run.workspace_id, run.requested_by_id)
    if (
        project is None or member is None or not can(member, Permission.INSTRUCT_CODING_AGENT)
        or not await projects.can_see(project, run.requested_by_id)
    ):
        return None
    return project
