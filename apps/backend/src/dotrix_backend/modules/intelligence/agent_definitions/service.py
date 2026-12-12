"""Create, change, reset, and restore agents (docs/architecture.md).

Changes are owners' and admins' (the routes check it); only owners may let an agent act without
asking (decided D1). Every save is a new version and an audit event naming what changed.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import Conflict, Forbidden, NotFound, Unprocessable
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.knowledge.models import AuthorType
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role
from dotrix_engine import catalog
from dotrix_engine.builtins import builtin, configure_builtin
from dotrix_engine.contracts import RESERVED_HANDLES, AgentSpec
from dotrix_engine.outputs import PIPELINES
from dotrix_engine.outputs import SCHEMAS as OUTPUT_SCHEMAS
from dotrix_engine.permissions import ISSUE_TYPES, Access

from .models import AgentDefinition, AgentDefinitionVersion
from .repository import AgentDefinitionRepository, ResolvedAgent
from .schemas import AgentCatalog, AgentFields, AgentRead, AgentSave, AgentVersionRead, ToolOption


class AgentChanged(Conflict):
    code = "agent_changed"


class InvalidAgent(Unprocessable):
    code = "invalid_agent"


class CannotAlwaysAllow(Conflict):
    code = "cannot_always_allow"


class AgentModelNotAvailable(Unprocessable):
    code = "model_not_available"


def _now() -> datetime:
    return datetime.now(UTC)


def _fields(spec: AgentSpec) -> AgentFields:
    return AgentFields.model_validate(spec.model_dump(exclude={"handle", "base"}))


def _read(agent: ResolvedAgent) -> AgentRead:
    fields = _fields(agent.spec).model_dump()
    fields["additional_instructions"] = agent.own_guidance
    return AgentRead(
        **fields,
        available_tools=builtin(agent.spec.handle).tools if builtin(agent.spec.handle) else [],
        handle=agent.spec.handle,
        base=agent.spec.base,
        source=agent.source,
        scope=agent.scope,
        version=agent.version,
        updated_at=agent.updated_at,
    )


_TOOL_FOR = {action: g.id for g in catalog.CATALOG for action in g.actions}


def _allowed(spec: AgentSpec | None) -> set[str]:
    return {action for action, rule in (spec.autonomy if spec else {}).items() if rule == "allow"}


def catalog_read() -> AgentCatalog:
    return AgentCatalog(
        tools=[ToolOption(id=g.id, label=g.label, description=g.description, actions=list(g.actions))
               for g in catalog.CATALOG],
        actions=list(catalog.ACTIONS),
        low_risk_actions=sorted(catalog.LOW_RISK_ACTIONS),
        access_levels=list(Access),
        issue_types=list(ISSUE_TYPES),
        reserved_handles=sorted(RESERVED_HANDLES),
        outputs=list(OUTPUT_SCHEMAS),
        pipelines={name: list(stages) for name, stages in PIPELINES.items()},
    )


class AgentDefinitionService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = AgentDefinitionRepository(session)

    async def list(self, workspace_id: uuid.UUID, project_id: uuid.UUID | None = None) -> list[AgentRead]:
        return [_read(agent) for agent in await self.repo.resolve(workspace_id, project_id)]

    async def get(self, workspace_id: uuid.UUID, project_id: uuid.UUID | None, handle: str) -> AgentRead:
        return _read(await self._resolved(workspace_id, project_id, handle))

    async def save(
        self,
        member: Membership,
        project_id: uuid.UUID | None,
        handle: str,
        data: AgentSave,
        *,
        available_models: list[str] | None = None,
        note: str | None = None,
    ) -> AgentRead:
        """Save permitted configuration and additional guidance for a protected built-in role."""
        workspace_id = member.workspace_id
        base = builtin(handle)
        if base is None:
            raise InvalidAgent("Custom agents are no longer supported; configure a built-in agent")
        if data.agent.instructions != base.instructions:
            raise InvalidAgent("Built-in instructions are read-only; use additional_instructions")
        if handle == "coding-agent" and data.agent.model is not None:
            raise InvalidAgent("Choose Kai's coding tool and model in Your models")
        if set(data.agent.tools) - set(base.tools):
            raise InvalidAgent("A built-in cannot be given tools outside its core role")
        if any(h != "*" and (builtin(h) is None or h == "coding-agent") for h in data.agent.can_call):
            raise InvalidAgent("Only built-in specialists may receive delegated work")
        try:
            spec = AgentSpec.model_validate(
                data.agent.model_dump() | {"handle": handle, "base": handle if base else None}
            )
            spec = configure_builtin(spec)
        except ValidationError as exc:
            raise InvalidAgent("; ".join(_messages(exc))) from exc
        if spec.model and available_models is not None and spec.model not in available_models:
            raise AgentModelNotAvailable(
                f"{spec.model} can't run here; choose one of: {', '.join(available_models) or 'none'}"
            )

        definition = await self.repo.get(workspace_id, project_id, handle, for_update=True)
        live = definition is not None and definition.archived_at is None
        if live and data.base_version != definition.current_version:
            raise AgentChanged(
                f"{handle} changed since you opened it (now version {definition.current_version}); reload and try again"
            )
        current = await self._find(workspace_id, project_id, handle)
        previous = current.spec.model_copy(update={"additional_instructions": current.own_guidance}) if current else None
        # A version carries its author's approval for what it allows: adding any allow, or saving
        # a version that keeps one beyond the low-risk actions, is an owner's call.
        if member.role is not Role.OWNER and (
            (_allowed(spec) - _allowed(previous)) or (_allowed(spec) - catalog.LOW_RISK_ACTIONS)
        ):
            raise Forbidden("Only owners can let an agent act without asking")
        if live and previous is not None and previous == spec:
            return await self.get(workspace_id, project_id, handle)  # nothing changed

        now = _now()
        if definition is None:
            definition = AgentDefinition(
                workspace_id=workspace_id, project_id=project_id, handle=handle,
                base=spec.base, current_version=1, created_by_id=member.user_id,
            )
            self.session.add(definition)
            await self.session.flush()
            action = "agent.customised" if base else "agent.created"
        else:
            action = "agent.updated" if live else ("agent.customised" if base else "agent.created")
            definition.current_version += 1
            definition.archived_at = None
            definition.updated_at = now
        self.session.add(
            AgentDefinitionVersion(
                workspace_id=workspace_id, definition_id=definition.id, version=definition.current_version,
                spec=spec.model_dump(mode="json", exclude={"handle"}), note=note or data.note,
                author_user_id=member.user_id, created_at=now,
            )
        )
        changed = sorted(
            field for field in AgentFields.model_fields
            if previous is None or getattr(previous, field) != getattr(spec, field)
        )
        self._audit(member, project_id, action, handle, version=definition.current_version, changed=changed)
        await self.session.commit()
        return await self.get(workspace_id, project_id, handle)

    async def delete(self, member: Membership, project_id: uuid.UUID | None, handle: str) -> None:
        """Remove a custom agent, reset a built-in to its default, or drop a project's override."""
        definition = await self.repo.get(member.workspace_id, project_id, handle, for_update=True)
        if definition is None or definition.archived_at is not None:
            raise NotFound(f"{handle} has no changes here to remove")
        definition.archived_at = _now()
        action = "agent.reset" if definition.base else "agent.removed"
        self._audit(member, project_id, action, handle, version=definition.current_version)
        await self.session.commit()

    async def versions(self, workspace_id: uuid.UUID, project_id: uuid.UUID | None, handle: str) -> list[AgentVersionRead]:
        definition = await self._definition(workspace_id, project_id, handle)
        return [
            AgentVersionRead(
                version=v.version,
                agent=_fields(AgentSpec.model_validate(v.spec | {"handle": handle})),
                note=v.note,
                author_user_id=str(v.author_user_id) if v.author_user_id else None,
                created_at=v.created_at,
            )
            for v in await self.repo.versions(definition)
        ]

    async def restore(
        self, member: Membership, project_id: uuid.UUID | None, handle: str, version: int,
        *, available_models: list[str] | None = None,
    ) -> AgentRead:
        """Save an earlier version as the new current one."""
        if builtin(handle) is None:
            raise InvalidAgent("Custom agents can no longer be restored")
        definition = await self._definition(member.workspace_id, project_id, handle)
        old = await self.repo.version(definition, version)
        if old is None:
            raise NotFound(f"{handle} has no version {version}")
        fields = _fields(configure_builtin(AgentSpec.model_validate(old.spec | {"handle": handle})))
        base_version = definition.current_version if definition.archived_at is None else None
        return await self.save(
            member, project_id, handle, AgentSave(agent=fields, base_version=base_version),
            available_models=available_models, note=f"Restored version {version}",
        )

    # -- helpers ---------------------------------------------------------------------------

    async def always_allow(
        self, member: Membership, project_id: uuid.UUID, handle: str | None, action: str | None
    ) -> AgentRead:
        """"Always allow this" on a change waiting for approval: a new version of the agent's
        contract with `action` allowed, where the agent is defined for this project (its override,
        else the workspace's). Owners only; their approval stands for the changes it lets through."""
        if member.role is not Role.OWNER:
            raise Forbidden("Only owners can let an agent act without asking")
        if handle is None or action is None:
            raise CannotAlwaysAllow("This change doesn't say which agent asked, or isn't one a rule can allow")
        agent = await self._resolved(member.workspace_id, project_id, handle)
        if not agent.spec.can(_TOOL_FOR[action]):
            raise CannotAlwaysAllow(f"@{handle} doesn't have the tool for {action} any more")
        if agent.spec.allowed(action):
            return _read(agent)
        fields = _fields(agent.spec)
        fields.additional_instructions = agent.own_guidance
        fields.autonomy = {**fields.autonomy, action: "allow"}
        return await self.save(
            member,
            project_id if agent.scope == "project" else None,
            handle,
            AgentSave(agent=fields, base_version=agent.version if agent.scope != "default" else None),
            note=f"Always allow {action} (from a change waiting for approval)",
        )

    async def _find(self, workspace_id: uuid.UUID, project_id: uuid.UUID | None, handle: str) -> ResolvedAgent | None:
        if handle == "coding-agent":
            return await self.repo.coding_configuration(workspace_id, project_id)
        return next((a for a in await self.repo.resolve(workspace_id, project_id) if a.spec.handle == handle), None)

    async def _resolved(self, workspace_id: uuid.UUID, project_id: uuid.UUID | None, handle: str) -> ResolvedAgent:
        agent = await self._find(workspace_id, project_id, handle)
        if agent is None:
            raise NotFound(f"No agent @{handle}")
        return agent

    async def _definition(self, workspace_id: uuid.UUID, project_id: uuid.UUID | None, handle: str) -> AgentDefinition:
        definition = await self.repo.get(workspace_id, project_id, handle)
        if definition is None:
            raise NotFound(f"{handle} has no saved versions here")
        return definition

    def _audit(
        self, member: Membership, project_id: uuid.UUID | None, action: str, handle: str, **details: object
    ) -> None:
        AuditLog(self.session).record(
            workspace_id=member.workspace_id,
            project_id=project_id,
            action=action,
            target=f"@{handle}",
            actor_type=AuthorType.USER,
            actor_user_id=member.user_id,
            details={**details, "scope": "project" if project_id else "workspace"},
        )


def _messages(exc: ValidationError) -> list[str]:
    out = []
    for error in exc.errors():
        where = ".".join(str(part) for part in error.get("loc", ()) if part != "__root__")
        message = str(error.get("msg", "")).removeprefix("Value error, ")
        out.append(f"{where}: {message}" if where else message)
    return out
