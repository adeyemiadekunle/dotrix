"""Private, per-run bindings for chat runtime sessions.

This stores an identity mapping, not the runtime's journal. The caller must derive the
identity from its trusted, effective configuration and isolate the runtime's storage.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import Conflict, Forbidden
from dotrix_backend.modules.intelligence.agent_definitions.repository import (
    AgentDefinitionRepository,
)
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository, visible_to
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository
from dotrix_engine.contracts import PM_HANDLE
from dotrix_engine.permissions import ARCH
from dotrix_engine.pipelines import ARCHITECTURE_DRAFT
from dotrix_engine.runtimes.contracts import validate_session

from .models import AgentRun, AgentRuntimeBinding, RunStatus
from .runtime_tools import RuntimeRunScope
from .storage_backend import SessionFactory

_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,79}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class RuntimeIdentity:
    """A pinned engine and SHA-256 fingerprint derived by the trusted runtime host."""

    runtime: str
    version: str
    config_digest: str

    def __post_init__(self) -> None:
        if (self.runtime not in {"deepagents", "fx", "fx_acp"} or not _VERSION.fullmatch(self.version)
                or not _DIGEST.fullmatch(self.config_digest)):
            raise ValueError("Invalid runtime identity")


async def admit_runtime_run(
    session: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    *, capability: str | None = None,
) -> AgentRun:
    """Validate a run and hold its row lock until the caller's transaction ends."""
    # The lock serializes binding with lease changes and another attempt binding this run.
    run = await session.scalar(select(AgentRun).where(
        AgentRun.workspace_id == workspace_id, AgentRun.id == run_id,
    ).with_for_update())
    if (run is None or run.status is not RunStatus.RUNNING or token < 1 or run.lease_token != token
            or run.lease_expires_at is None or run.lease_expires_at <= datetime.now(UTC)
            or run.project_id is None or run.requested_by_id is None):
        raise Conflict("The run no longer owns this work")
    projects = ProjectRepository(session)
    project = await projects.get(workspace_id, run.project_id)
    member = await MembershipRepository(session).get(workspace_id, run.requested_by_id)
    if (project is None or member is None or not can(member, Permission.CHAT)
            or not await projects.can_see(project, run.requested_by_id)):
        raise Forbidden("The person who asked no longer sees this project")
    if run.mode == ARCHITECTURE_DRAFT and (run.agent != ARCH or not can(member, Permission.MANAGE_PROJECTS)):
        raise Forbidden("An Owner or Admin must request this architecture draft")
    resolved = await AgentDefinitionRepository(session).resolve(workspace_id, run.project_id)
    current = next((item.spec for item in resolved if item.spec.handle == (run.agent or PM_HANDLE)), None)
    if current is None:
        raise Forbidden("The run's agent is no longer available")
    if capability is not None and not current.can(capability):
        raise Forbidden("The agent no longer has this tool")
    # Policy lookups may have consumed the remaining lease while the row was locked.
    if run.lease_expires_at <= datetime.now(UTC):
        raise Conflict("The run no longer owns this work")
    return run


@dataclass(frozen=True)
class WorkspaceRuntimeScope:
    """A binding assembled by the platform for an admitted cross-project workspace run."""

    workspace_id: uuid.UUID
    project_ids: tuple[uuid.UUID, ...]
    run_id: uuid.UUID
    requested_by_id: uuid.UUID
    agent: str
    lease_token: int
    session_id: str


async def admit_workspace_runtime_run(
    session: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    *, capability: str | None = None,
) -> tuple[AgentRun, list[Project]]:
    """Validate a workspace-level run, its project visibility, and optionally its active capability."""
    run = await session.scalar(select(AgentRun).where(
        AgentRun.workspace_id == workspace_id, AgentRun.id == run_id,
    ).with_for_update())
    if (run is None or run.status is not RunStatus.RUNNING or token < 1 or run.lease_token != token
            or run.lease_expires_at is None or run.lease_expires_at <= datetime.now(UTC)
            or run.project_id is not None or run.requested_by_id is None):
        raise Conflict("The run no longer owns this work")
    member = await MembershipRepository(session).get(workspace_id, run.requested_by_id)
    if member is None or not can(member, Permission.CHAT):
        raise Forbidden("Whoever asked is no longer in this workspace")
    visible = list(await session.scalars(select(Project).where(
        Project.workspace_id == workspace_id, visible_to(member.user_id, member.role),
    ).order_by(Project.key)))
    by_id = {project.id: project for project in visible}
    wanted = list(run.project_ids or [])
    if any(project_id not in by_id for project_id in wanted):
        raise Forbidden("You can no longer see every project in this conversation")
    resolved = await AgentDefinitionRepository(session).resolve(workspace_id)
    current = next((item.spec for item in resolved if item.spec.handle == (run.agent or PM_HANDLE)), None)
    if current is None:
        raise Forbidden("The run's agent is no longer available")
    if capability is not None and not current.can(capability):
        raise Forbidden("The agent no longer has this tool")
    if run.lease_expires_at <= datetime.now(UTC):
        raise Conflict("The run no longer owns this work")
    return run, [by_id[project_id] for project_id in wanted]


def _scope(run: AgentRun, token: int, session_id: str) -> RuntimeRunScope:
    assert run.project_id is not None and run.requested_by_id is not None
    return RuntimeRunScope(run.workspace_id, run.project_id, run.id, run.requested_by_id,
                           run.agent or PM_HANDLE, token, session_id)


def _workspace_scope(run: AgentRun, token: int, session_id: str) -> WorkspaceRuntimeScope:
    assert run.requested_by_id is not None
    return WorkspaceRuntimeScope(run.workspace_id, tuple(run.project_ids or ()), run.id, run.requested_by_id,
                                 run.agent or PM_HANDLE, token, session_id)


def _matches(binding: AgentRuntimeBinding, identity: RuntimeIdentity) -> bool:
    return (binding.runtime == identity.runtime and binding.runtime_version == identity.version
            and binding.config_digest == identity.config_digest)


async def _bind_session(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    identity: RuntimeIdentity, session_id: str, encrypted_context: str | None,
    admit, make_scope, update_context: bool = False,
):
    validate_session(session_id, "bind")
    async with sessions() as session:
        run = await admit(session, workspace_id, run_id, token)
        binding = await session.scalar(select(AgentRuntimeBinding).where(
            AgentRuntimeBinding.workspace_id == workspace_id, AgentRuntimeBinding.run_id == run_id,
        ))
        if binding is not None:
            if not _matches(binding, identity) or binding.session_id != session_id:
                raise Conflict("The run is already bound to another runtime session or configuration")
            if update_context and encrypted_context is not None:
                binding.encrypted_context = encrypted_context
        else:
            session.add(AgentRuntimeBinding(
                workspace_id=workspace_id, run_id=run_id, runtime=identity.runtime,
                runtime_version=identity.version, config_digest=identity.config_digest,
                session_id=session_id, encrypted_context=encrypted_context, created_at=datetime.now(UTC),
            ))
        scope = make_scope(run, token, session_id)
        if run.lease_expires_at <= datetime.now(UTC):
            raise Conflict("The run no longer owns this work")
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise Conflict("The runtime session is already bound") from None
        return scope


async def bind_runtime_session(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    identity: RuntimeIdentity, session_id: str, encrypted_context: str | None = None,
    update_context: bool = False,
) -> RuntimeRunScope:
    """Bind once, or repeat the identical binding after verifying the live lease and access."""
    return await _bind_session(
        sessions, workspace_id=workspace_id, run_id=run_id, token=token, identity=identity,
        session_id=session_id, encrypted_context=encrypted_context,
        admit=admit_runtime_run, make_scope=_scope, update_context=update_context,
    )


async def bind_workspace_runtime_session(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    identity: RuntimeIdentity, session_id: str, encrypted_context: str | None = None,
) -> WorkspaceRuntimeScope:
    """Bind once (or repeat identically) for a workspace-level run after verifying live lease and access."""
    async def admit(session: AsyncSession, ws_id: uuid.UUID, r_id: uuid.UUID, tok: int) -> AgentRun:
        return (await admit_workspace_runtime_run(session, ws_id, r_id, tok))[0]

    return await _bind_session(
        sessions, workspace_id=workspace_id, run_id=run_id, token=token, identity=identity,
        session_id=session_id, encrypted_context=encrypted_context,
        admit=admit, make_scope=_workspace_scope,
    )


async def upgrade_runtime_binding(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int, identity: RuntimeIdentity,
    earlier: dict[str, bool], encrypted_context: str | None = None,
) -> None:
    """Move a run bound by an earlier version of the same runtime to `identity`, keeping its session.

    `earlier` names the versions that may be upgraded, each True when this version can't read its journal:
    then the journal and checkpoint are dropped and the turn starts again from its message (its changes,
    if any, are still claimed once in `agent_runtime_calls`). A binding without a pinned context gets
    `encrypted_context`. Any other binding is left alone, to fail closed as before."""
    from .models import AgentRuntimeCheckpoint, AgentRuntimeJournal

    async with sessions() as session:
        await admit_runtime_run(session, workspace_id, run_id, token)
        binding = await session.scalar(select(AgentRuntimeBinding).where(
            AgentRuntimeBinding.workspace_id == workspace_id, AgentRuntimeBinding.run_id == run_id,
        ).with_for_update())
        if binding is None or binding.runtime != identity.runtime or binding.runtime_version not in earlier:
            return
        if earlier[binding.runtime_version]:
            for table in (AgentRuntimeJournal, AgentRuntimeCheckpoint):
                await session.execute(delete(table).where(table.workspace_id == workspace_id,
                                                          table.binding_id == binding.id))
        binding.runtime_version, binding.config_digest = identity.version, identity.config_digest
        binding.encrypted_context = binding.encrypted_context or encrypted_context
        await session.commit()


async def _get_session(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    identity: RuntimeIdentity, admit, make_scope,
):
    async with sessions() as session:
        run = await admit(session, workspace_id, run_id, token)
        binding = await session.scalar(select(AgentRuntimeBinding).where(
            AgentRuntimeBinding.workspace_id == workspace_id, AgentRuntimeBinding.run_id == run_id,
        ))
        if binding is None or not _matches(binding, identity):
            raise Conflict("The run has no matching runtime session and configuration")
        if run.lease_expires_at <= datetime.now(UTC):
            raise Conflict("The run no longer owns this work")
        return make_scope(run, token, binding.session_id)


async def get_runtime_session(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    identity: RuntimeIdentity, capability: str | None = None,
) -> RuntimeRunScope:
    """Find an existing binding for a new lease; this does not resume the runtime itself."""
    async def admit(session: AsyncSession, ws_id: uuid.UUID, r_id: uuid.UUID, tok: int) -> AgentRun:
        return await admit_runtime_run(session, ws_id, r_id, tok, capability=capability)

    return await _get_session(
        sessions, workspace_id=workspace_id, run_id=run_id, token=token, identity=identity,
        admit=admit, make_scope=_scope,
    )


async def get_workspace_runtime_session(
    sessions: SessionFactory, *, workspace_id: uuid.UUID, run_id: uuid.UUID, token: int,
    identity: RuntimeIdentity, capability: str | None = None,
) -> WorkspaceRuntimeScope:
    """Find an existing workspace runtime binding after rechecking project visibility and optional capability."""
    async def admit(session: AsyncSession, ws_id: uuid.UUID, r_id: uuid.UUID, tok: int) -> AgentRun:
        return (await admit_workspace_runtime_run(session, ws_id, r_id, tok, capability=capability))[0]

    return await _get_session(
        sessions, workspace_id=workspace_id, run_id=run_id, token=token, identity=identity,
        admit=admit, make_scope=_workspace_scope,
    )
