"""Personal provider keys, encrypted at rest; every run uses its requester's credentials."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core import model_effort
from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import NotFound, Unprocessable
from dotrix_backend.core.model_providers import PROVIDERS
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.identity.auth.models import User
from dotrix_backend.modules.workspace.workspaces.models import Membership

from .models import UserModelKey
from .schemas import (
    DefaultModelSave,
    EffortLevelRead,
    ModelEffortRead,
    ModelKeyRead,
    ModelKeySave,
    PersonalModelsRead,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _provider(name: str) -> str:
    if name not in PROVIDERS:
        raise NotFound(f"No provider {name!r}; use one of: {', '.join(PROVIDERS)}")
    return name


def _catalogue(settings: Settings) -> list[str]:
    return list(dict.fromkeys([*settings.models, settings.default_model]))


def effort_read(effort: model_effort.Effort) -> ModelEffortRead:
    return ModelEffortRead(levels=[EffortLevelRead(name=level, label=model_effort.label(level)) for level in effort.levels],
                           default=effort.default)


@dataclass
class RunKeys:
    """The instructing person's keys; no workspace or server fallback."""

    keys: dict[str, str]


async def run_keys(
    session: AsyncSession, secrets: Secrets, workspace_id: uuid.UUID, user_id: uuid.UUID | None,
) -> RunKeys:
    """Only the instructing person's keys, including scheduled runs by their creator."""
    if user_id is None:
        return RunKeys({})
    member = await session.scalar(select(Membership.id).where(
        Membership.workspace_id == workspace_id, Membership.user_id == user_id,
    ))
    keys = await PersonalKeys(session, secrets).keys(user_id) if member is not None else {}
    return RunKeys(keys)


class PersonalKeys:
    """A person's own keys and default model (Account → Models)."""

    def __init__(self, session: AsyncSession, secrets: Secrets) -> None:
        self.session = session
        self.secrets = secrets

    async def _rows(self, user_id: uuid.UUID) -> dict[str, UserModelKey]:
        rows = await self.session.scalars(select(UserModelKey).where(UserModelKey.user_id == user_id))
        return {row.provider: row for row in rows}

    async def keys(self, user_id: uuid.UUID) -> dict[str, str]:
        out: dict[str, str] = {}
        for provider, row in (await self._rows(user_id)).items():
            plain = self.secrets.decrypt(row.encrypted) if self.secrets.configured else None
            if plain and plain.strip():
                out[provider] = plain.strip()
        return out

    async def connected(self, user_id: uuid.UUID) -> set[str]:
        return set(await self._rows(user_id))

    async def read(self, user: User, settings: Settings) -> PersonalModelsRead:
        rows = await self._rows(user.id)
        found = model_effort.efforts(_catalogue(settings), {p: row.efforts for p, row in rows.items() if row.efforts})
        return PersonalModelsRead(
            keys=[self._read(name, rows.get(name), settings) for name in PROVIDERS],
            default_model=user.default_model,
            default_coding_tool=user.default_coding_tool if user.default_coding_tool == "fx" else None,
            models=_catalogue(settings),
            efforts={model: effort_read(effort) for model, effort in found.items()},
        )

    async def efforts(self, user_id: uuid.UUID, models: list[str]) -> dict[str, model_effort.Effort]:
        """The levels each of these models takes for this person (their keys' reports, else the table)."""
        rows = await self._rows(user_id)
        return model_effort.efforts(models, {p: row.efforts for p, row in rows.items() if row.efforts})

    async def stale_efforts(self, user_id: uuid.UUID) -> list[str]:
        """Providers whose models list is worth reading again: never read, or more than a day ago."""
        cutoff = _now() - timedelta(hours=model_effort.REFRESH_HOURS)
        return [p for p, row in (await self._rows(user_id)).items() if p in model_effort.FETCHED
                and (row.efforts_checked_at is None or row.efforts_checked_at < cutoff)]

    async def refresh_efforts(self, user_id: uuid.UUID, provider: str, client=None) -> bool:
        """Read the provider's models list with this person's key and keep each model's levels. A failure keeps
        what was there (and is tried again on the next read a day later)."""
        row = (await self._rows(user_id)).get(provider)
        if row is None or provider not in model_effort.FETCHED or not self.secrets.configured:
            return False
        key = self.secrets.decrypt(row.encrypted)
        saved = row.credential_saved_at
        found = await model_effort.fetch(provider, (key or "").strip(), client) if key else None
        await self.session.refresh(row)
        if row.credential_saved_at != saved:  # replaced meanwhile: the new key's own read will follow
            return False
        row.efforts_checked_at = _now()
        if found is not None:
            row.efforts = model_effort.to_store(found)
        await self.session.commit()
        return found is not None

    async def save(self, user: User, provider: str, data: ModelKeySave, settings: Settings) -> PersonalModelsRead:
        provider = _provider(provider)
        token = self.secrets.encrypt(data.api_key)
        row = (await self._rows(user.id)).get(provider)
        saved_at = _now()
        if row is None:
            self.session.add(UserModelKey(user_id=user.id, provider=provider, encrypted=token,
                                         last4=data.api_key[-4:], credential_saved_at=saved_at))
        else:
            row.encrypted, row.last4 = token, data.api_key[-4:]
            row.updated_at = row.credential_saved_at = saved_at
            row.limit_reached_at = row.limit_message = None
            row.efforts = row.efforts_checked_at = None  # another key may see other models
        await self.session.commit()
        return await self.read(user, settings)

    async def remove(self, user: User, provider: str, settings: Settings) -> PersonalModelsRead:
        provider = _provider(provider)
        row = (await self._rows(user.id)).get(provider)
        if row is None:
            raise NotFound(f"You have no {PROVIDERS[provider].label} key")
        await self.session.delete(row)
        await self.session.commit()
        return await self.read(user, settings)

    async def set_default(self, user: User, data: DefaultModelSave, settings: Settings) -> PersonalModelsRead:
        if data.default_model is not None and data.default_model not in _catalogue(settings):
            raise Unprocessable(f"{data.default_model} isn't a model here; choose one of: {', '.join(_catalogue(settings))}")
        user.default_model = data.default_model
        await self.session.commit()
        return await self.read(user, settings)

    async def limit_reached(self, user_id: uuid.UUID, provider: str, message: str) -> None:
        row = (await self._rows(user_id)).get(provider)
        if row is not None:
            row.limit_reached_at, row.limit_message = _now(), message[:500]
            await self.session.commit()

    async def limit_cleared(self, user_id: uuid.UUID, provider: str) -> None:
        row = (await self._rows(user_id)).get(provider)
        if row is not None and row.limit_reached_at is not None:
            row.limit_reached_at = row.limit_message = None
            await self.session.commit()

    def _read(self, provider: str, row: UserModelKey | None, settings: Settings) -> ModelKeyRead:
        return ModelKeyRead(
            provider=provider, label=PROVIDERS[provider].label, connected=row is not None,
            last4=row.last4 if row else None, added_by_id=row.user_id if row else None,
            updated_at=row.updated_at if row else None,
            limit_reached_at=row.limit_reached_at if row else None,
            limit_message=row.limit_message if row else None,
            models=[m for m in _catalogue(settings) if m.startswith(f"{provider}:")],
        )
