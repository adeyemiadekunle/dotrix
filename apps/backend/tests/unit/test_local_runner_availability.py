"""Unit tests for local runner availability and claim compatibility."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.local import ONLINE, LocalRunners
from dotrix_backend.modules.execution.coding.service import CodingService


def _make_service(runners: object | list[object] | None, *, publishable_reason: str | None = None) -> CodingService:
    items = [] if runners is None else (runners if isinstance(runners, list) else [runners])
    session = SimpleNamespace(scalars=AsyncMock(return_value=items))
    svc = CodingService.__new__(CodingService)
    svc.session = session  # type: ignore[assignment]
    svc._publishable = AsyncMock(return_value=publishable_reason)  # type: ignore[method-assign]
    return svc


@pytest.mark.asyncio
async def test_local_availability_rejects_offline_runner() -> None:
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4(), key="APP")
    stale_runner = SimpleNamespace(
        name="MacBook-Pro",
        last_seen_at=datetime.now(UTC) - ONLINE - timedelta(seconds=30),
    )
    svc = _make_service(stale_runner)

    runner, reason = await svc.local_availability(project, uuid.uuid4())  # type: ignore[arg-type]

    assert runner is stale_runner
    assert reason is not None
    assert "MacBook-Pro is offline" in reason
    assert "switch to Cloud" in reason


@pytest.mark.asyncio
async def test_local_availability_rejects_runner_without_fx() -> None:
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4(), key="APP")
    legacy_runner = SimpleNamespace(
        name="MacBook-Pro",
        tools=["codex"],
        last_seen_at=datetime.now(UTC) - timedelta(seconds=10),
    )
    svc = _make_service(legacy_runner)

    runner, reason = await svc.local_availability(project, uuid.uuid4())  # type: ignore[arg-type]

    assert runner is legacy_runner
    assert reason is not None
    assert "Update dotrix runner" in reason


@pytest.mark.asyncio
async def test_local_availability_prefers_online_fx_runner_over_newer_legacy_runner() -> None:
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4(), key="APP")
    now = datetime.now(UTC)
    legacy_runner = SimpleNamespace(name="Old-Runner", tools=["codex"], last_seen_at=now - timedelta(seconds=2))
    fx_runner = SimpleNamespace(name="Fx-Runner", tools=["fx"], last_seen_at=now - timedelta(seconds=10))
    svc = _make_service([legacy_runner, fx_runner])

    runner, reason = await svc.local_availability(project, uuid.uuid4())  # type: ignore[arg-type]

    assert runner is fx_runner
    assert reason is None


@pytest.mark.asyncio
async def test_local_runner_claim_skips_runner_without_fx() -> None:
    legacy_runner = SimpleNamespace(id=uuid.uuid4(), name="Old-Runner", tools=["codex"], last_seen_at=None)
    session = SimpleNamespace(scalar=AsyncMock(), commit=AsyncMock())
    settings = Settings(database_url="postgresql+asyncpg://localhost/unused", jwt_secret="x" * 40)  # type: ignore[call-arg]
    runners = LocalRunners(session, settings, AsyncMock())  # type: ignore[arg-type]
    runners._own = AsyncMock(return_value=legacy_runner)  # type: ignore[method-assign]
    member = SimpleNamespace(workspace_id=uuid.uuid4(), user_id=uuid.uuid4())

    claimed = await runners.claim(member, legacy_runner.id)  # type: ignore[arg-type]

    assert claimed.run is None
    assert legacy_runner.last_seen_at is not None
    session.commit.assert_awaited_once()
    session.scalar.assert_not_awaited()


@pytest.mark.asyncio
async def test_local_availability_accepts_online_runner() -> None:
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4(), key="APP")
    live_runner = SimpleNamespace(
        name="MacBook-Pro",
        tools=["fx"],
        last_seen_at=datetime.now(UTC) - timedelta(seconds=10),
    )
    svc = _make_service(live_runner)

    runner, reason = await svc.local_availability(project, uuid.uuid4())  # type: ignore[arg-type]

    assert runner is live_runner
    assert reason is None
