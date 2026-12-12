"""Personal model keys and workspace-scoped access checks."""
from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select

from dotrix_backend.api.deps import (
    CurrentUser,
    SessionDep,
    SettingsDep,
    require_permission,
)
from dotrix_backend.core import model_effort, security
from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Conflict, Forbidden
from dotrix_backend.core.jobs import Jobs, get_jobs
from dotrix_backend.core.openapi import errors
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.identity.auth.models import RemotePairingToken
from dotrix_backend.modules.intelligence.agents.llm import available_models
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import Permission

from .schemas import (
    CodeModeRead,
    CodeModeSave,
    DefaultCodingToolSave,
    DefaultModelSave,
    ModelAccessRead,
    ModelKeySave,
    PersonalModelsRead,
    RemoteControlRead,
    RemoteControlSave,
    RemotePairCreate,
    RemotePairRead,
)
from .service import PersonalKeys, run_keys

REMOTE_PAIR_TTL_SECONDS = 300

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["models"], responses=errors(401, 403, 404))


def get_secrets(request: Request) -> Secrets:
    return request.app.state.secrets


SecretsDep = Annotated[Secrets, Depends(get_secrets)]
JobsDep = Annotated[Jobs, Depends(get_jobs)]
_ASKED: dict[tuple[uuid.UUID, str], float] = {}  # in this process: a refresh queued in the last 10 minutes


async def _refresh_efforts(jobs: Jobs, settings: Settings, user_id: uuid.UUID, providers: list[str], *, now: bool = False) -> None:
    """Queue a read of each provider's models list for its effort levels (once per 10 minutes each, unless the key
    was just saved). A queue that's away only delays it to the next read."""
    if not settings.model_effort_fetch_enabled:
        return
    for provider in providers:
        asked = _ASKED.get((user_id, provider))
        if not now and asked and time.monotonic() - asked < 600:
            continue
        _ASKED[(user_id, provider)] = time.monotonic()
        try:
            await jobs.enqueue("refresh_model_efforts", user_id=str(user_id), provider=provider)
        except Exception:  # noqa: BLE001 - effort levels are a nicety; the table stands in
            _ASKED.pop((user_id, provider), None)


@router.get("/model-access")
async def model_access(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW))], session: SessionDep,
    settings: SettingsDep, secrets: SecretsDep,
) -> ModelAccessRead:
    """Whether your runs have a usable provider here. Only availability is shared, never keys."""
    keys = await run_keys(session, secrets, member.workspace_id, member.user_id)
    models = available_models(settings, connected=set(keys.keys))
    return ModelAccessRead(
        ready=bool(models), models=models, providers=list(dict.fromkeys(m.partition(":")[0] for m in models)),
        can_store_keys=secrets.configured,
    )


me_router = APIRouter(prefix="/me", tags=["models"], responses=errors(401))


@me_router.get("/code-mode")
async def get_my_code_mode(user: CurrentUser, settings: SettingsDep) -> CodeModeRead:
    """Your personal Code Mode preference; the server setting still controls availability."""
    return CodeModeRead(enabled=user.code_mode_enabled, available=settings.agent_scripts_enabled)


@me_router.put("/code-mode")
async def set_my_code_mode(data: CodeModeSave, user: CurrentUser, session: SessionDep, settings: SettingsDep) -> CodeModeRead:
    """Applies to new Nova turns on either chat runtime; bound turns keep their tools."""
    user.code_mode_enabled = data.enabled
    await session.commit()
    return CodeModeRead(enabled=user.code_mode_enabled, available=settings.agent_scripts_enabled)


@me_router.get("/remote-control")
async def get_my_remote_control(user: CurrentUser) -> RemoteControlRead:
    """Whether remote control of local coding runners from Dotrix Web is enabled for your account."""
    return RemoteControlRead(enabled=user.remote_control_enabled)


@me_router.put("/remote-control")
async def set_my_remote_control(data: RemoteControlSave, user: CurrentUser, session: SessionDep) -> RemoteControlRead:
    """Enable or disable remote control of local coding sessions from Dotrix Web."""
    user.remote_control_enabled = data.enabled
    if not data.enabled:
        await session.execute(
            delete(RemotePairingToken).where(
                RemotePairingToken.user_id == user.id,
                RemotePairingToken.used_at.is_(None),
            )
        )
    await session.commit()
    return RemoteControlRead(enabled=user.remote_control_enabled)


@me_router.post("/remote-control/pair", responses=errors(403, 409))
async def create_remote_pair_code(
    data: RemotePairCreate, user: CurrentUser, session: SessionDep,
) -> RemotePairRead:
    """Issue a short-lived, single-use QR pairing code (revoking any earlier unused code)."""
    if not user.remote_control_enabled:
        raise Conflict("Enable remote control before generating a QR code.")
    member = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == data.workspace_id,
            Membership.user_id == user.id,
        )
    )
    if member is None:
        raise Forbidden("You do not belong to that workspace.")
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=REMOTE_PAIR_TTL_SECONDS)
    # Revoke any earlier unused pairing codes for this user so only the latest QR code is valid.
    await session.execute(
        delete(RemotePairingToken).where(
            RemotePairingToken.user_id == user.id,
            RemotePairingToken.used_at.is_(None),
        )
    )
    code = security.generate_token()
    session.add(
        RemotePairingToken(
            user_id=user.id,
            workspace_id=data.workspace_id,
            project_key=data.project_key.upper() if data.project_key else None,
            code_hash=security.hash_token(code),
            created_at=now,
            expires_at=expires_at,
            used_at=None,
        )
    )
    await session.commit()
    return RemotePairRead(code=code, expires_at=expires_at, ttl_seconds=REMOTE_PAIR_TTL_SECONDS)


@me_router.get("/models")
async def get_my_models(
    user: CurrentUser, session: SessionDep, settings: SettingsDep, secrets: SecretsDep, jobs: JobsDep,
) -> PersonalModelsRead:
    """Your own model keys (last four characters only), your default model for new conversations, and the
    effort levels each model takes. Your own key pays for your runs in every workspace."""
    keys = PersonalKeys(session, secrets)
    read = await keys.read(user, settings)
    await _refresh_efforts(jobs, settings, user.id, await keys.stale_efforts(user.id))
    return read


@me_router.put("/models", responses=errors(422))
async def set_my_default_model(
    data: DefaultModelSave, user: CurrentUser, session: SessionDep, settings: SettingsDep, secrets: SecretsDep
) -> PersonalModelsRead:
    """Your default model for new conversations (null: each project's), using your own provider key."""
    return await PersonalKeys(session, secrets).set_default(user, data, settings)


@me_router.put("/coding-tool")
async def set_my_coding_tool(
    data: DefaultCodingToolSave, user: CurrentUser, session: SessionDep, settings: SettingsDep, secrets: SecretsDep,
) -> PersonalModelsRead:
    """Your default for new coding sessions; null chooses a tool with an available provider key."""
    user.default_coding_tool = data.default_coding_tool
    await session.commit()
    return await PersonalKeys(session, secrets).read(user, settings)


@me_router.put("/model-keys/{provider}", responses=errors(404, 422, 503))
async def save_my_model_key(
    provider: str, data: ModelKeySave, user: CurrentUser, session: SessionDep, settings: SettingsDep, secrets: SecretsDep,
    jobs: JobsDep,
) -> PersonalModelsRead:
    """Connect or replace your own key for a supported model provider; stored
    encrypted, never shown again. Its models' effort levels are then read from the provider with it.
    503 `encryption_not_configured` when the server can't store keys."""
    read = await PersonalKeys(session, secrets).save(user, provider, data, settings)
    if provider in model_effort.FETCHED:
        await _refresh_efforts(jobs, settings, user.id, [provider], now=True)
    return read


@me_router.delete("/model-keys/{provider}", responses=errors(404))
async def remove_my_model_key(
    provider: str, user: CurrentUser, session: SessionDep, settings: SettingsDep, secrets: SecretsDep
) -> PersonalModelsRead:
    """Remove your own key; this provider becomes unavailable to your runs."""
    return await PersonalKeys(session, secrets).remove(user, provider, settings)
