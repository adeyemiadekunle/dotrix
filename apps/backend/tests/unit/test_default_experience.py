"""Unit tests for User.default_experience persistence on /v1/me."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from dotrix_backend.modules.identity.auth.profile import ProfileService
from dotrix_backend.modules.identity.auth.schemas import ProfileUpdate, UserRead


def test_user_read_and_profile_update_default_experience() -> None:
    user = UserRead(
        id=uuid.uuid4(),
        email="ada@example.com",
        display_name="Ada",
        email_verified=True,
        title=None,
        avatar_updated_at=None,
        created_at=datetime.now(UTC),
    )
    assert user.default_experience == "projects"

    assert ProfileUpdate(default_experience="code").default_experience == "code"
    assert ProfileUpdate(default_experience="projects").default_experience == "projects"
    with pytest.raises(ValidationError):
        ProfileUpdate(default_experience="other")  # type: ignore[arg-type]


async def test_profile_service_updates_default_experience() -> None:
    session = SimpleNamespace(commit=AsyncMock())
    user = SimpleNamespace(
        id=uuid.uuid4(),
        email="ada@example.com",
        display_name="Ada",
        email_verified=True,
        title=None,
        avatar_updated_at=None,
        created_at=datetime.now(UTC),
        onboarding_workspace_id=None,
        default_experience="projects",
    )
    service = ProfileService(session)  # type: ignore[arg-type]
    updated = await service.update(user, ProfileUpdate(default_experience="code"))  # type: ignore[arg-type]
    assert user.default_experience == "code"
    assert updated.default_experience == "code"
    session.commit.assert_awaited_once()
