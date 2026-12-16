"""Private Code metadata. Opening a session never schedules execution."""
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer
from uuid_utils.compat import uuid7

from dotrix_backend.core.errors import Conflict, Forbidden, NotFound
from dotrix_backend.modules.governance.audit.models import AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.identity.auth.models import OAuthAccount
from dotrix_backend.modules.integrations.connectors.github_app import GitHubApp
from dotrix_backend.modules.integrations.connectors.models import GitHubInstallation
from dotrix_backend.modules.integrations.connectors.service import ConnectorService
from dotrix_backend.modules.planning.issues.schemas import CommentCreate, IssueCreate, Title
from dotrix_backend.modules.planning.issues.service import IssueActor, IssueService
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode, effective
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can

from .authorization import repository_scope
from .brief import coding_contract
from .models import (
    ACTIVE,
    DRAFT_SANDBOXES,
    CodingAgent,
    CodingLocation,
    CodingOrigin,
    CodingRepositoryBinding,
    CodingRun,
    CodingRunner,
    CodingRunStatus,
    CodingSession,
    CodingSessionState,
    ProjectHandoff,
)
from .recovery import lease_live, recover
from .schemas import CodingDecision, CodingEventPage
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


async def repository_grants(db: AsyncSession, github: GitHubApp, member: Membership, installation_id: int) -> set[int]:
    """An app token alone cannot prove the requester owns the personal installation."""
    live = await github.installation(installation_id)
    if live.id != installation_id or live.suspended or live.account_type != "User" or not live.account_id:
        return set()
    linked = await db.scalar(select(OAuthAccount.id).where(
        OAuthAccount.user_id == member.user_id, OAuthAccount.provider == "github",
        OAuthAccount.provider_user_id == str(live.account_id),
    ))
    if linked is None:
        return set()
    return {repo.id for repo in await github.repositories(installation_id)}


async def create(coding: CodingService, member: Membership, data: PrivateSessionCreate) -> PrivateSessionRead:
    db = coding.session
    installation = select(GitHubInstallation.installation_id).where(
        *_eligible(coding, member), GitHubInstallation.id == data.installation_ref,
    )
    installation_id = await db.scalar(installation)
    if installation_id is None or data.github_repo_id not in await repository_grants(coding.session, coding.github, member, installation_id):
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
            grants[installation_id] = await repository_grants(coding.session, coding.github, member, installation_id)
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
    if scope is None or scope.installation_id != installation_id or repo_id not in await repository_grants(
        coding.session, coding.github, member, installation_id,
    ):
        raise NotFound("Session not found")
    return row, repo_id, installation_id


async def open_session(coding: CodingService, member: Membership, session_id: uuid.UUID) -> PrivateSessionRead:
    row, repo_id, _ = await _authorized(coding, member, session_id)
    return _read(row, repo_id)


class CloudTurnReadiness(BaseModel):
    repository: str
    model: str
    approval_mode: ApprovalMode
    base_branch: str
    base_sha: str


async def cloud_readiness(
    coding: CodingService, member: Membership, session_id: uuid.UUID, *, require_execution: bool = False,
) -> CloudTurnReadiness:
    """A fresh check for the first turn. This result never grants execution authority."""
    row, repo_id, installation_id = await _authorized(coding, member, session_id)
    if require_execution:
        _cloud_enabled(coding)
    if not row.initial_branch or not row.initial_sha or row.agent != CodingAgent.FX:
        raise CodingUnavailable("Session source unavailable")
    source = await ConnectorService(coding.session, coding.github).repository_readiness(
        installation_id, repo_id, branch=row.initial_branch,
    )
    if not source.ready or not source.full_name or source.commit_sha != row.initial_sha:
        raise CodingUnavailable("The starting branch changed. Start a new session.")
    _, model = await coding.cloud_selection(
        member.workspace_id, member.user_id, model=row.private_model, fixed=row.private_model is not None,
    )
    if not model or not all(model.partition(":")[::2]):
        raise CodingUnavailable("Choose a provider and model before coding")
    return CloudTurnReadiness(
        repository=source.full_name, model=model, approval_mode=effective(ApprovalMode(row.private_approval_mode or "manual"), member),
        base_branch=row.initial_branch, base_sha=row.initial_sha,
    )


class PrivateTurnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=5000)
    location: CodingLocation = CodingLocation.CLOUD


class PrivateFollowUp(PrivateTurnCreate):
    after_run_id: uuid.UUID


class PrivateTurnSummary(BaseModel):
    turn: int
    run_id: uuid.UUID
    status: CodingRunStatus
    location: CodingLocation = CodingLocation.CLOUD
    model: str
    message: str
    summary: str | None
    error: str | None = None
    stop_requested: bool = False
    event_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class PrivateTurnRead(PrivateTurnSummary):
    diff: str | None


def _summary_fields(run: CodingRun) -> dict:
    return dict(
        turn=run.turn,
        run_id=run.id,
        status=run.status,
        location=run.location,
        model=run.model or "",
        message=run.note or "",
        summary=run.summary,
        error=run.error,
        stop_requested=run.stop_requested,
        event_count=run.event_count,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        cost_usd=run.cost_usd,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def _receipt(run: CodingRun) -> PrivateTurnRead:
    return PrivateTurnRead(
        **_summary_fields(run),
        diff=run.diff if run.status == CodingRunStatus.DRAFT_READY else None,
    )


def _turns(member: Membership, session_id: uuid.UUID):
    return select(CodingRun).where(
        CodingRun.session_id == session_id, CodingRun.project_id.is_(None),
        CodingRun.workspace_id == member.workspace_id, CodingRun.requested_by_id == member.user_id,
    )


async def _turn(
    coding: CodingService, member: Membership, session_id: uuid.UUID, run_id: uuid.UUID | None, *, lock: bool = False,
) -> CodingRun:
    stmt = _turns(member, session_id).options(undefer(CodingRun.diff)).where(CodingRun.id == (run_id or session_id))
    run = await coding.session.scalar(stmt.with_for_update() if lock else stmt)
    if run is None:
        raise NotFound("Turn not found")
    return run


async def turn_history(
    coding: CodingService, member: Membership, session_id: uuid.UUID, before: int | None,
) -> list[PrivateTurnSummary]:
    await _authorized(coding, member, session_id)
    stmt = _turns(member, session_id)
    if before is not None:
        stmt = stmt.where(CodingRun.turn < before)
    rows = await coding.session.scalars(stmt.order_by(CodingRun.turn.desc()).limit(50))
    return [PrivateTurnSummary(**_summary_fields(row)) for row in rows]


async def read_turn(
    coding: CodingService, member: Membership, session_id: uuid.UUID, run_id: uuid.UUID | None = None,
) -> PrivateTurnRead:
    await _authorized(coding, member, session_id)
    return _receipt(await _turn(coding, member, session_id, run_id))


def _cloud_enabled(coding: CodingService) -> None:
    if not coding.settings.coding_fx_upstream_for_new or coding.settings.coding_sandbox not in DRAFT_SANDBOXES:
        raise CodingUnavailable("Private cloud coding is unavailable")


_RUNNER_ONLINE = timedelta(minutes=2)


async def _has_online_local_runner(db: AsyncSession, member: Membership) -> bool:
    cutoff = datetime.now(UTC) - _RUNNER_ONLINE
    rows = await db.scalars(
        select(CodingRunner).where(
            CodingRunner.workspace_id == member.workspace_id,
            CodingRunner.user_id == member.user_id,
            CodingRunner.revoked_at.is_(None),
            CodingRunner.last_seen_at >= cutoff,
        )
    )
    return any(CodingAgent.FX.value in (r.tools or ()) for r in rows)


async def _local_readiness(
    coding: CodingService, member: Membership, session_id: uuid.UUID,
) -> CloudTurnReadiness:
    """A fresh check for a local turn. Never falls back to cloud execution."""
    row, repo_id, installation_id = await _authorized(coding, member, session_id)
    if not row.initial_branch or not row.initial_sha or row.agent != CodingAgent.FX:
        raise CodingUnavailable("Session source unavailable")
    source = await ConnectorService(coding.session, coding.github).repository_readiness(
        installation_id, repo_id, branch=row.initial_branch,
    )
    if not source.ready or not source.full_name or source.commit_sha != row.initial_sha:
        raise CodingUnavailable("The starting branch changed. Start a new session.")
    if not await _has_online_local_runner(coding.session, member):
        raise CodingUnavailable("No online local runner is available. Start `kunl runner` or choose Cloud.")
    return CloudTurnReadiness(
        repository=source.full_name,
        model=row.private_model or "local:fx",
        approval_mode=effective(ApprovalMode(row.private_approval_mode or "manual"), member),
        base_branch=row.initial_branch,
        base_sha=row.initial_sha,
    )


async def request_turn(
    coding: CodingService, member: Membership, session_id: uuid.UUID, data: PrivateTurnCreate,
) -> PrivateTurnRead:
    if not can(member, Permission.APPROVE_ACTIONS):
        raise Forbidden("Approval permission required")
    if data.location == CodingLocation.LOCAL:
        ready = await _local_readiness(coding, member, session_id)
    else:
        ready = await cloud_readiness(coding, member, session_id, require_execution=True)
    db = coding.session
    match = (await db.execute(
        _owned(coding, member).where(CodingSession.id == session_id).with_for_update(of=CodingSession)
    )).one_or_none()
    if match is None:
        raise NotFound("Session not found")
    row, repo_id, _ = match
    latest = await db.scalar(_turns(member, session_id).order_by(CodingRun.turn.desc()).limit(1))
    after = data.after_run_id if isinstance(data, PrivateFollowUp) else None
    if after is not None:
        previous = await _turn(coding, member, session_id, after)
        number = previous.turn + 1
    else:
        number = 1
    if latest is not None and latest.turn >= number:
        existing = await db.scalar(_turns(member, session_id).options(undefer(CodingRun.diff)).where(
            CodingRun.turn == number,
        ))
        if existing and existing.note == data.message:
            return _receipt(existing)
        raise Conflict("A different turn already follows this request")
    if latest and (latest.status in ACTIVE or latest.id != after):
        raise Conflict("Wait for the current turn to finish")
    run_id = uuid7() if after else session_id
    contract = await coding_contract(db, member.workspace_id, None, member.user_id)
    now = datetime.now(UTC)
    if data.location == CodingLocation.CLOUD:
        row.private_model = ready.model
    row.last_active_at = now
    run = CodingRun(
        id=run_id, session_id=session_id, turn=number, workspace_id=member.workspace_id, requested_by_id=member.user_id,
        project_id=None, issue_key="", origin=CodingOrigin.FOLLOW_UP if after else CodingOrigin.START,
        agent=CodingAgent.FX, location=data.location,
        status=CodingRunStatus.AWAITING_APPROVAL, model=ready.model, approval_mode=ApprovalMode.MANUAL.value,
        note=data.message, brief=f"{data.message}\n\n{contract}", base_branch=ready.base_branch,
        source_sha=ready.base_sha, source_repo_id=repo_id, repo_full_name=ready.repository,
        network_snapshot=[], created_at=now,
    )
    db.add(run)
    AuditLog(db).record(workspace_id=member.workspace_id, action="coding.requested", target=str(run.id),
                        actor_type=AuthorType.USER, actor_user_id=member.user_id)
    await db.commit()
    return _receipt(run)


async def decide_turn(
    coding: CodingService, member: Membership, session_id: uuid.UUID, data: CodingDecision,
    run_id: uuid.UUID | None = None,
) -> PrivateTurnRead:
    if not can(member, Permission.APPROVE_ACTIONS):
        raise Forbidden("Approval permission required")
    approve = data.decision == "approve"
    run = await _turn(coding, member, session_id, run_id, lock=True)
    if approve:
        if run.location == CodingLocation.LOCAL:
            ready = await _local_readiness(coding, member, session_id)
            if ready.base_sha != run.source_sha or ready.repository != run.repo_full_name:
                raise Conflict("The approved source or model changed")
        else:
            ready = await cloud_readiness(coding, member, session_id, require_execution=True)
            if ready.model != run.model or ready.base_sha != run.source_sha or ready.repository != run.repo_full_name:
                raise Conflict("The approved source or model changed")
    else:
        await _authorized(coding, member, session_id)
    if run.status != CodingRunStatus.AWAITING_APPROVAL:
        raise Conflict("This turn is no longer waiting for approval")
    run.decided_by_id, run.decided_at = member.user_id, datetime.now(UTC)
    run.decision_reason = data.reason
    run.status = CodingRunStatus.QUEUED if approve else CodingRunStatus.REJECTED
    if not approve:
        run.finished_at = run.decided_at
    AuditLog(coding.session).record(
        workspace_id=member.workspace_id, action="coding.approved" if approve else "coding.rejected",
        target=str(run.id), actor_type=AuthorType.USER, actor_user_id=member.user_id,
    )
    cloud_dispatch = approve and run.location == CodingLocation.CLOUD
    dispatch = coding._dispatch(coding.session, run) if cloud_dispatch else None
    await coding.session.commit()
    if cloud_dispatch:
        await coding._send(run, dispatch)
    return _receipt(run)


async def stop_turn(
    coding: CodingService, member: Membership, session_id: uuid.UUID, run_id: uuid.UUID | None = None,
) -> None:
    # Revoking repository access must never take away the ability to stop work.
    run = await _turn(coding, member, session_id, run_id, lock=True)
    await coding.stop_locked_run(run)
    AuditLog(coding.session).record(
        workspace_id=member.workspace_id, action="coding.stop_requested", target=str(run.id),
        actor_type=AuthorType.USER, actor_user_id=member.user_id,
    )
    await coding.session.commit()


async def turn_events(
    coding: CodingService, member: Membership, session_id: uuid.UUID, run_id: uuid.UUID,
    *, after: int = -1, limit: int = 300,
) -> CodingEventPage:
    await _authorized(coding, member, session_id)
    run = await _turn(coding, member, session_id, run_id)
    return await coding.events_for_run(run, after, limit)


async def _no_requeue(_session: AsyncSession, _run: CodingRun) -> None:
    return None


async def recover_turn(
    coding: CodingService, member: Membership, session_id: uuid.UUID, run_id: uuid.UUID,
) -> PrivateTurnRead:
    # Revoking repository access must never trap a stuck recovery_required turn.
    run = await _turn(coding, member, session_id, run_id, lock=True)
    if run.status != CodingRunStatus.RECOVERY_REQUIRED:
        raise Conflict("Only a turn that needs recovery can be recovered")
    if lease_live(run):
        raise Conflict("The turn's worker lease is still active")
    await recover(coding.session, None, coding.settings, run, _no_requeue, by=member.user_id)
    return _receipt(run)


class PrivateTurnHandoffCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_request_id: str = Field(min_length=1, max_length=128)
    destination_project_id: uuid.UUID
    destination_issue_key: str | None = Field(default=None, max_length=32)
    title: Title | None = None
    summary: str = Field(min_length=1, max_length=16_000)
    include_diff_summary: bool = False

    @field_validator("title", mode="before")
    @classmethod
    def _blank_title_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @model_validator(mode="after")
    def _validate_handoff_inputs(self) -> "PrivateTurnHandoffCreate":
        if not self.summary.strip():
            raise ValueError("Handoff summary cannot be empty")
        if not (self.destination_issue_key or "").strip() and self.title is None:
            raise ValueError("Task title is required when creating a new issue")
        return self


class PrivateTurnHandoffRead(BaseModel):
    handoff_id: uuid.UUID
    destination_project_id: uuid.UUID
    destination_issue_id: uuid.UUID
    destination_issue_key: str
    created_issue: bool
    title: str
    summary: str
    created_at: datetime
    idempotent_replay: bool = False


def _diff_file_paths(diff: str | None) -> list[str]:
    if not diff:
        return []
    paths: list[str] = []
    seen: set[str] = set()
    for line in diff.splitlines():
        if not line.startswith("diff --git "):
            continue
        match = re.match(r"^diff --git a/.+ b/(.+)$", line)
        if not match:
            continue
        path = match.group(1).strip()
        if path and path not in seen:
            seen.add(path)
            paths.append(path)
            if len(paths) >= 50:
                break
    return paths


def _handoff_digest(session_id: uuid.UUID, run_id: uuid.UUID, data: PrivateTurnHandoffCreate) -> str:
    payload = {
        "session_id": str(session_id),
        "run_id": str(run_id),
        "destination_project_id": str(data.destination_project_id),
        "destination_issue_key": (data.destination_issue_key or "").strip().upper(),
        "title": (data.title or "").strip(),
        "summary": data.summary.strip(),
        "include_diff_summary": bool(data.include_diff_summary),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _handoff_read(row: ProjectHandoff, *, replay: bool = False) -> PrivateTurnHandoffRead:
    return PrivateTurnHandoffRead(
        handoff_id=row.id,
        destination_project_id=row.destination_project_id,
        destination_issue_id=row.destination_issue_id,
        destination_issue_key=row.destination_issue_key,
        created_issue=row.created_issue,
        title=row.title,
        summary=row.summary,
        created_at=row.created_at,
        idempotent_replay=replay,
    )


async def _find_existing_handoff(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    client_request_id: str,
) -> ProjectHandoff | None:
    return await session.scalar(
        select(ProjectHandoff).where(
            ProjectHandoff.workspace_id == workspace_id,
            ProjectHandoff.actor_user_id == actor_user_id,
            ProjectHandoff.client_request_id == client_request_id,
        )
    )


async def handoff_turn(
    coding: CodingService,
    member: Membership,
    session_id: uuid.UUID,
    run_id: uuid.UUID,
    data: PrivateTurnHandoffCreate,
) -> PrivateTurnHandoffRead:
    await _authorized(coding, member, session_id)
    run = await _turn(coding, member, session_id, run_id, lock=True)
    digest = _handoff_digest(session_id, run_id, data)

    existing = await _find_existing_handoff(
        coding.session, member.workspace_id, member.user_id, data.client_request_id,
    )
    if existing is not None:
        if existing.payload_digest != digest:
            raise Conflict("This client_request_id was already used with a different handoff payload")
        return _handoff_read(existing, replay=True)

    project = await ProjectRepository(coding.session).visible(member, data.destination_project_id)
    if project is None:
        raise NotFound("Project not found")

    clean_summary = data.summary.strip()
    body = clean_summary
    if data.include_diff_summary:
        paths = _diff_file_paths(run.diff)
        if paths:
            body += "\n\nChanged files:\n" + "\n".join(f"- `{p}`" for p in paths)

    issue_service = IssueService(coding.session)
    actor = IssueActor(member=member)
    issue_key = (data.destination_issue_key or "").strip()
    if issue_key:
        issue = await issue_service._stage_comment(project, issue_key, actor, CommentCreate(body=body))
        created_issue = False
        handoff_title = data.title or issue.title
    else:
        assert data.title is not None
        issue = await issue_service._insert(
            project,
            actor,
            IssueCreate(title=data.title, description=body, as_agent=None),
        )
        created_issue = True
        handoff_title = issue.title

    row = ProjectHandoff(
        id=uuid7(),
        workspace_id=member.workspace_id,
        source_session_id=session_id,
        source_run_id=run_id,
        destination_project_id=project.id,
        destination_issue_id=issue.id,
        destination_issue_key=issue.key,
        actor_user_id=member.user_id,
        client_request_id=data.client_request_id,
        payload_digest=digest,
        title=handoff_title[:240],
        summary=clean_summary,
        created_issue=created_issue,
        created_at=datetime.now(UTC),
    )
    coding.session.add(row)
    AuditLog(coding.session).record(
        workspace_id=member.workspace_id,
        action="coding.project_handoff",
        target=issue.key,
        actor_type=AuthorType.USER,
        actor_user_id=member.user_id,
    )
    try:
        await coding.session.commit()
    except IntegrityError as err:
        await coding.session.rollback()
        existing = await _find_existing_handoff(
            coding.session, member.workspace_id, member.user_id, data.client_request_id,
        )
        if existing is None:
            raise
        if existing.payload_digest != digest:
            raise Conflict(
                "This client_request_id was already used with a different handoff payload"
            ) from err
        return _handoff_read(existing, replay=True)
    return _handoff_read(row, replay=False)


async def list_handoffs(
    coding: CodingService,
    member: Membership,
    session_id: uuid.UUID,
) -> list[PrivateTurnHandoffRead]:
    await _authorized(coding, member, session_id)
    rows = await coding.session.scalars(
        select(ProjectHandoff)
        .where(
            ProjectHandoff.workspace_id == member.workspace_id,
            ProjectHandoff.source_session_id == session_id,
            ProjectHandoff.actor_user_id == member.user_id,
        )
        .order_by(ProjectHandoff.created_at.desc())
        .limit(50)
    )
    return [_handoff_read(row, replay=False) for row in rows]
