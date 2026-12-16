"""Unit tests for E08 project deletion guards against active agent and coding runs."""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from dotrix_backend.core.errors import Conflict
from dotrix_backend.modules.execution.coding.models import CodingRun  # noqa: F401
from dotrix_backend.modules.intelligence.agents.models import AgentRun  # noqa: F401
from dotrix_backend.modules.workspace.projects.service import ProjectService


def _project_and_actor():
    ws_id = uuid.uuid4()
    project = SimpleNamespace(id=uuid.uuid4(), workspace_id=ws_id, key="PRJ", name="Project")
    actor = SimpleNamespace(user_id=uuid.uuid4())
    return project, actor


@pytest.mark.asyncio
async def test_project_delete_blocks_when_agent_run_is_active() -> None:
    project, actor = _project_and_actor()
    session = MagicMock()
    session.scalar = AsyncMock(return_value=uuid.uuid4())

    with pytest.raises(Conflict, match="agent run"):
        await ProjectService(session).delete(project, actor)


@pytest.mark.asyncio
async def test_project_delete_blocks_when_coding_run_is_active() -> None:
    project, actor = _project_and_actor()
    session = MagicMock()
    # First scalar (agent_runs) -> None, second scalar (coding_runs) -> active coding run id.
    session.scalar = AsyncMock(side_effect=[None, uuid.uuid4()])

    with pytest.raises(Conflict, match="coding run"):
        await ProjectService(session).delete(project, actor)


@pytest.mark.asyncio
async def test_project_delete_succeeds_and_audits_when_idle() -> None:
    project, actor = _project_and_actor()
    session = MagicMock()
    session.scalar = AsyncMock(side_effect=[None, None])
    session.scalars = AsyncMock(side_effect=[["doc-key"], ["att-key"]])
    session.delete = AsyncMock()
    session.commit = AsyncMock()

    with patch("dotrix_backend.modules.workspace.projects.service.AuditLog") as mock_audit:
        mock_audit.return_value.record = MagicMock()
        keys = await ProjectService(session).delete(project, actor)

    assert keys == ["doc-key", "att-key"]
    session.delete.assert_awaited_once_with(project)
    session.commit.assert_awaited_once()
    mock_audit.return_value.record.assert_called_once()
