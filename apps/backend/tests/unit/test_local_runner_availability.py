"""Unit tests for local runner online/offline availability enforcement."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dotrix_backend.modules.execution.coding.local import ONLINE
from dotrix_backend.modules.execution.coding.service import CodingService


def _make_service(runner: object | None, *, publishable_reason: str | None = None) -> CodingService:
    session = SimpleNamespace(scalar=AsyncMock(return_value=runner))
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
