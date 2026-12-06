"""What this server offers, so clients show only what works here. No sign-in needed: the
sign-in and onboarding pages read it too, and it says nothing about anyone's data."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .deps import SettingsDep

router = APIRouter(prefix="/features", tags=["features"])


class Features(BaseModel):
    teams: bool = Field(
        description="Team workspaces (invites, roles, members) can be created and opened. "
        "When false, only personal workspaces are listed and the API refuses teams."
    )
    unified_conversation_default: bool = Field(
        default=False,
        description="Whether newly created projects enable the unified project conversation experience by default.",
    )
    one_agent_acp: bool = Field(
        default=False,
        description="Whether new Project Chat sessions opt into the unified fx ACP single-agent flow.",
    )


@router.get("")
async def get_features(settings: SettingsDep) -> Features:
    """What this server offers (`DOTRIX_TEAMS`: off on a deployed server unless turned on)."""
    return Features(
        teams=settings.teams_enabled,
        unified_conversation_default=settings.unified_conversation_enabled,
        one_agent_acp=settings.one_agent_acp,
    )
