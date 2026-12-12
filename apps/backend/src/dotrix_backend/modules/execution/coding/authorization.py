"""Requester authority shared by the local runner, cloud worker and recovery."""
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo, GitHubInstallation
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

from .models import CODING_AGENT_NAME, CodingRepositoryBinding, CodingRun, CodingSession

AUTHORITY_LOST = f"Whoever asked for this run can no longer instruct {CODING_AGENT_NAME} here."


@dataclass(frozen=True)
class RepositoryScope:
    workspace_id: uuid.UUID
    owner_id: uuid.UUID
    binding_id: uuid.UUID
    installation_id: int
    repository_id: int


async def repository_scope(
    session: AsyncSession, *, workspace_id: uuid.UUID, requester_id: uuid.UUID, session_id: uuid.UUID,
    project_id: uuid.UUID | None, source_repo_id: int,
) -> RepositoryScope | None:
    """Resolve local authority. The caller must also check live GitHub rights before use."""
    member = await MembershipRepository(session).get(workspace_id, requester_id)
    if member is None or not can(member, Permission.INSTRUCT_CODING_AGENT):
        return None
    binding = CodingRepositoryBinding
    installation = GitHubInstallation
    stmt = (
        select(binding.id, binding.installation_id)
        .select_from(CodingSession)
        .join(binding, binding.id == CodingSession.binding_id)
        .join(installation, installation.installation_id == binding.installation_id)
        .where(
            CodingSession.id == session_id, CodingSession.workspace_id == workspace_id,
            CodingSession.owner_user_id == requester_id, CodingSession.project_id == project_id,
            binding.workspace_id == workspace_id, binding.github_repo_id == source_repo_id,
            binding.revoked_at.is_(None), installation.workspace_id == workspace_id,
            installation.suspended_at.is_(None),
        )
    )
    if project_id is not None:
        projects = ProjectRepository(session)
        if await projects.visible(member, project_id) is None:
            return None
        stmt = stmt.join(ConnectedRepo, ConnectedRepo.installation_ref == installation.id).where(
            ConnectedRepo.workspace_id == workspace_id, ConnectedRepo.project_id == project_id,
            ConnectedRepo.github_repo_id == source_repo_id,
        )
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        return None
    return RepositoryScope(workspace_id, requester_id, row.id, row.installation_id, source_repo_id)


async def valid_project_binding(session: AsyncSession, run: CodingRun) -> bool:
    """A pending first turn may predate its session. Never fall back on a partial binding."""
    if run.project_id is None or run.requested_by_id is None:
        return False
    row = (await session.execute(
        select(CodingSession.owner_user_id, CodingSession.binding_id, CodingSession.workspace_id, CodingSession.project_id)
        .where(CodingSession.id == run.session_id)
    )).one_or_none()
    if row is None:
        if run.turn == 1:
            return run.id == run.session_id
        # A rejected or stopped first turn can leave only the run ledger.
        first = await session.scalar(select(CodingRun).where(
            CodingRun.id == run.session_id, CodingRun.session_id == run.session_id, CodingRun.turn == 1,
            CodingRun.workspace_id == run.workspace_id, CodingRun.project_id == run.project_id,
            CodingRun.requested_by_id == run.requested_by_id,
        ))
        if first is None or run.turn < 2:
            return False
        if first.source_repo_id is not None:
            return first.source_repo_id == run.source_repo_id
        return first.repo_full_name.casefold() == run.repo_full_name.casefold()
    if row.workspace_id != run.workspace_id or row.project_id != run.project_id:
        return False
    if row.owner_user_id is None and row.binding_id is None:
        return True
    if run.source_repo_id is None:
        return False
    return await repository_scope(
        session, workspace_id=run.workspace_id, requester_id=run.requested_by_id,
        session_id=run.session_id, project_id=run.project_id, source_repo_id=run.source_repo_id,
    ) is not None


async def authorized_project_requester(
    session: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, requester_id: uuid.UUID | None,
) -> Project | None:
    if requester_id is None or project_id is None:
        return None
    projects = ProjectRepository(session)
    project = await projects.get(workspace_id, project_id)
    member = await MembershipRepository(session).get(workspace_id, requester_id)
    if (
        project is None or member is None or not can(member, Permission.INSTRUCT_CODING_AGENT)
        or not await projects.can_see(project, requester_id)
    ):
        return None
    return project


async def authorized_project(session: AsyncSession, run: CodingRun) -> Project | None:
    project = await authorized_project_requester(session, run.workspace_id, run.project_id, run.requested_by_id)
    if project is None or not await valid_project_binding(session, run):
        return None
    return project
