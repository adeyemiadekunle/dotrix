"""Private Code metadata. Opening a session never schedules execution."""
import re
import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from uuid_utils.compat import uuid7

from dotrix_backend.core.errors import NotFound
from dotrix_backend.modules.governance.audit.models import AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.identity.auth.models import OAuthAccount
from dotrix_backend.modules.integrations.connectors.models import GitHubInstallation
from dotrix_backend.modules.integrations.connectors.service import ConnectorService
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode, effective
from dotrix_backend.modules.workspace.workspaces.models import Membership

from .authorization import repository_scope
from .models import CodingAgent, CodingRepositoryBinding, CodingSession, CodingSessionState
from .service import CodingService, CodingUnavailable


class PrivateSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    installation_ref: uuid.UUID
    github_repo_id: int = Field(strict=True, gt=0, le=2**63 - 1)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    approval_mode: ApprovalMode = ApprovalMode.MANUAL
    title: str | None = Field(default=None, max_length=200)


class PrivateSessionRead(BaseModel):
    session_id: uuid.UUID
    workspace_id: uuid.UUID
    github_repo_id: int
    title: str | None
    initial_branch: str | None
    initial_sha: str | None
    model: str | None
    approval_mode: ApprovalMode
    state: CodingSessionState
    last_active_at: datetime


def _read(row: CodingSession, repo_id: int) -> PrivateSessionRead:
    return PrivateSessionRead(
        session_id=row.id, workspace_id=row.workspace_id, github_repo_id=repo_id,
        initial_branch=row.initial_branch, initial_sha=row.initial_sha,
        model=row.private_model, approval_mode=ApprovalMode(row.private_approval_mode or "manual"),
        title=row.title, state=row.state, last_active_at=row.last_active_at,
    )


def _eligible(coding: CodingService, member: Membership):
    if not coding.settings.standalone_code_enabled:
        raise NotFound("Session not found")
    return (
        GitHubInstallation.workspace_id == member.workspace_id,
        GitHubInstallation.installed_by_id == member.user_id,
        GitHubInstallation.account_type == "User",
        GitHubInstallation.suspended_at.is_(None),
    )


async def _grants(coding: CodingService, member: Membership, installation_id: int) -> set[int]:
    """An app token alone cannot prove the requester owns the personal installation."""
    live = await coding.github.installation(installation_id)
    if live.id != installation_id or live.suspended or live.account_type != "User" or not live.account_id:
        return set()
    linked = await coding.session.scalar(select(OAuthAccount.id).where(
        OAuthAccount.user_id == member.user_id, OAuthAccount.provider == "github",
        OAuthAccount.provider_user_id == str(live.account_id),
    ))
    if linked is None:
        return set()
    return {repo.id for repo in await coding.github.repositories(installation_id)}


async def create(coding: CodingService, member: Membership, data: PrivateSessionCreate) -> PrivateSessionRead:
    db = coding.session
    installation = select(GitHubInstallation.installation_id).where(
        *_eligible(coding, member), GitHubInstallation.id == data.installation_ref,
    )
    installation_id = await db.scalar(installation)
    if installation_id is None or data.github_repo_id not in await _grants(coding, member, installation_id):
        raise NotFound("Repository not found")
    source = await ConnectorService(db, coding.github).repository_readiness(installation_id, data.github_repo_id)
    if not source.ready or not source.default_branch or len(source.default_branch) > 255 or not re.fullmatch(
        r"[0-9a-f]{40}", source.commit_sha or "",
    ):
        raise CodingUnavailable("Choose a repository with a committed default branch.")
    if data.model is not None:
        await coding.cloud_selection(member.workspace_id, member.user_id, model=data.model)
    if await db.scalar(installation.with_for_update()) != installation_id:
        raise NotFound("Repository not found")

    key = dict(workspace_id=member.workspace_id, installation_id=installation_id, github_repo_id=data.github_repo_id)
    await db.execute(insert(CodingRepositoryBinding).values(**key).on_conflict_do_nothing(
        index_elements=list(key),
    ))
    binding = await db.scalar(select(CodingRepositoryBinding).filter_by(**key, revoked_at=None).with_for_update())
    if binding is None:
        raise NotFound("Repository not found")
    now = datetime.now(UTC)
    row = CodingSession(
        id=uuid7(), workspace_id=member.workspace_id, owner_user_id=member.user_id, binding_id=binding.id,
        project_id=None, issue_id=None, agent=CodingAgent.FX, state=CodingSessionState.IDLE,
        private_model=data.model, private_approval_mode=effective(data.approval_mode, member).value,
        initial_branch=source.default_branch, initial_sha=source.commit_sha,
        claude_session=uuid.uuid4(), title=data.title, created_at=now, last_active_at=now,
    )
    db.add(row)
    AuditLog(db).record(
        workspace_id=member.workspace_id, action="coding.session_created", target=str(row.id),
        actor_type=AuthorType.USER, actor_user_id=member.user_id,
    )
    await db.commit()
    return _read(row, binding.github_repo_id)


def _owned(coding: CodingService, member: Membership):
    binding = CodingRepositoryBinding
    return (
        select(CodingSession, binding.github_repo_id, binding.installation_id)
        .join(binding, binding.id == CodingSession.binding_id)
        .join(GitHubInstallation, GitHubInstallation.installation_id == binding.installation_id)
        .where(
            *_eligible(coding, member), CodingSession.workspace_id == member.workspace_id,
            CodingSession.owner_user_id == member.user_id, CodingSession.project_id.is_(None),
            binding.workspace_id == member.workspace_id, binding.revoked_at.is_(None),
        )
    )


async def history(coding: CodingService, member: Membership) -> list[PrivateSessionRead]:
    rows = await coding.session.execute(_owned(coding, member).order_by(
        CodingSession.last_active_at.desc(), CodingSession.id.desc(),
    ).limit(50))
    grants: dict[int, set[int]] = {}
    result = []
    for row, repo_id, installation_id in rows:
        if installation_id not in grants:
            grants[installation_id] = await _grants(coding, member, installation_id)
        if repo_id in grants[installation_id]:
            result.append(_read(row, repo_id))
    return result


async def _authorized(
    coding: CodingService, member: Membership, session_id: uuid.UUID,
) -> tuple[CodingSession, int, int]:
    match = (await coding.session.execute(_owned(coding, member).where(CodingSession.id == session_id))).one_or_none()
    if match is None:
        raise NotFound("Session not found")
    row, repo_id, installation_id = match
    scope = await repository_scope(
        coding.session, workspace_id=member.workspace_id, requester_id=member.user_id,
        session_id=session_id, project_id=None, source_repo_id=repo_id,
    )
    if scope is None or scope.installation_id != installation_id or repo_id not in await _grants(
        coding, member, installation_id,
    ):
        raise NotFound("Session not found")
    return row, repo_id, installation_id


async def open_session(coding: CodingService, member: Membership, session_id: uuid.UUID) -> PrivateSessionRead:
    row, repo_id, _ = await _authorized(coding, member, session_id)
    return _read(row, repo_id)


class CloudTurnReadiness(BaseModel):
    model: str
    approval_mode: ApprovalMode
    base_branch: str
    base_sha: str


async def cloud_readiness(coding: CodingService, member: Membership, session_id: uuid.UUID) -> CloudTurnReadiness:
    """A fresh check for the first turn. This result never grants execution authority."""
    row, repo_id, installation_id = await _authorized(coding, member, session_id)
    if not row.initial_branch or not row.initial_sha or row.agent != CodingAgent.FX:
        raise CodingUnavailable("Session source unavailable")
    source = await ConnectorService(coding.session, coding.github).repository_readiness(
        installation_id, repo_id, branch=row.initial_branch,
    )
    if not source.ready or source.commit_sha != row.initial_sha:
        raise CodingUnavailable("The starting branch changed. Start a new session.")
    _, model = await coding.cloud_selection(
        member.workspace_id, member.user_id, model=row.private_model, fixed=row.private_model is not None,
    )
    if not model or not all(model.partition(":")[::2]):
        raise CodingUnavailable("Choose a provider and model before coding")
    return CloudTurnReadiness(
        model=model, approval_mode=effective(ApprovalMode(row.private_approval_mode or "manual"), member),
        base_branch=row.initial_branch, base_sha=row.initial_sha,
    )
