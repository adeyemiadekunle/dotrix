"""Resolve defaults for fresh project conversations without starting a run."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.modules.identity.auth.models import User
from dotrix_backend.modules.intelligence.agent_definitions.preferences import preferences_for
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.workspaces.approval_modes import (
    ApprovalMode,
    cap_of,
    default_of,
    effective,
)


class ModelDefault(BaseModel):
    value: str
    source: Literal["project", "personal_default", "personal_agent_preference"]


class ChatDefaultsRead(BaseModel):
    model: ModelDefault
    model_listed_available: bool
    project_model: str
    specialist_model: str | None
    automatic_model_routing: bool
    approval_default: ApprovalMode
    approval_workspace_cap: ApprovalMode


async def default_model(
    session: AsyncSession, access: ProjectAccess, handle: str, providers: set[str], available: list[str] | None,
) -> ModelDefault:
    """The same model and provenance for admission and read-only preview."""
    project, member = access.project, access.member
    user = await session.get(User, member.user_id)
    pref = (await preferences_for(session, project.workspace_id, member.user_id)).get(handle)
    has_agent_model = bool(pref and pref.model)
    preferred = (pref.model if pref else None) or (user.default_model if user else None)
    if preferred and preferred.partition(":")[0] in providers and (available is None or preferred in available):
        return ModelDefault(value=preferred, source="personal_agent_preference" if has_agent_model else "personal_default")
    return ModelDefault(value=project.model, source="project")


async def chat_defaults(
    session: AsyncSession, access: ProjectAccess, handle: str, providers: set[str], available: list[str],
) -> ChatDefaultsRead:
    model = await default_model(session, access, handle, providers, available)
    project, member = access.project, access.member
    return ChatDefaultsRead(
        model=model, model_listed_available=model.value in available, project_model=project.model,
        specialist_model=project.specialist_model, automatic_model_routing=project.automatic_model_routing,
        approval_default=effective(default_of(member.workspace), member),
        approval_workspace_cap=cap_of(member.workspace),
    )
