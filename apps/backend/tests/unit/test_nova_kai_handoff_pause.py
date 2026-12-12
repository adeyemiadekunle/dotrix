from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, Mock

import pytest

import dotrix_backend.db.models  # noqa: F401
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.admission import NOVA_KAI_PAUSED
from dotrix_backend.modules.execution.coding.schemas import (
    CodingFollowUp,
    CodingRunCreate,
    StandaloneCodingCreate,
)
from dotrix_backend.modules.execution.coding.service import CodingService, CodingUnavailable
from dotrix_backend.modules.intelligence.agents.board_tools import BoardContext, build_board_tools
from dotrix_backend.modules.intelligence.agents.models import WorkMode
from dotrix_backend.modules.intelligence.agents.spawn import SpawnCoding, spawn_coding
from dotrix_backend.modules.intelligence.agents.work_modes import (
    ModeContext,
    StartCoding,
    _start_coding,
    lead_tools,
)


def _settings() -> Settings:
    return Settings(database_url="postgresql+asyncpg://localhost/unused",
                    jwt_secret="test-only-jwt-secret-not-used-anywhere-else")  # type: ignore[arg-type]


def _context(settings: Settings) -> ModeContext:
    return ModeContext(session_factory=Mock(side_effect=AssertionError("paused handoff opened a session")),
                       settings=settings, workspace_id=uuid.uuid4(), project_id=uuid.uuid4(),
                       thread_id=uuid.uuid4(), run_id=uuid.uuid4(), instructed_by_id=uuid.uuid4())


def test_switch_is_opt_in_and_hides_only_build_handoff_tools(monkeypatch):
    monkeypatch.delenv("DOTRIX_NOVA_KAI_HANDOFFS_ENABLED", raising=False)
    assert {t.name for t in lead_tools(WorkMode.BUILD, _context(_settings()))} == {"start_coding", "spawn_coding", "coding_evidence"}

    monkeypatch.setenv("DOTRIX_NOVA_KAI_HANDOFFS_ENABLED", "false")
    ctx = _context(_settings())
    assert {t.name for t in lead_tools(WorkMode.BUILD, ctx)} == {"coding_evidence"}
    assert {t.name for t in lead_tools(WorkMode.PLAN, ctx)} == {"save_plan"}
    assert {t.name for t in lead_tools(WorkMode.REVIEW, ctx)} == {"coding_evidence"}


async def test_paused_handoff_refuses_stale_tools_and_board_assignments():
    ctx = _context(_settings().model_copy(update={"nova_kai_handoffs_enabled": False}))
    error = {"error": NOVA_KAI_PAUSED}
    assert await spawn_coding(ctx, SpawnCoding(objective="Implement refunds")) == error
    assert await _start_coding(ctx, StartCoding(issue_key="KUN-1")) == error

    _, writes, _ = build_board_tools(BoardContext(ctx.session_factory, ctx.workspace_id, ctx.project_id,
                                                ctx.instructed_by_id, uuid.uuid4(), mode_context=ctx))
    by_name = {tool.__name__: tool for tool in writes}
    assert await by_name["create_issue"](type="task", title="Refunds", assignee="coding-agent") == error
    assert await by_name["update_issue"](key="KUN-1", assignee="coding-agent") == error
    ctx.session_factory.assert_not_called()


@pytest.mark.parametrize("method", ["start", "start_standalone", "follow_up"])
async def test_coding_service_checks_origin_at_admission(method):
    ctx = _context(_settings().model_copy(update={"nova_kai_handoffs_enabled": False}))
    session = AsyncMock()
    service = CodingService(session, ctx.settings, Mock())
    args = {
        "start": ("KUN-1", CodingRunCreate()),
        "start_standalone": (StandaloneCodingCreate(note="Implement refunds"),),
        "follow_up": (uuid.uuid4(), CodingFollowUp(message="Follow up")),
    }[method]
    with pytest.raises(CodingUnavailable, match="handoffs are temporarily paused"):
        await getattr(service, method)(Mock(), *args, origin_run_id=ctx.run_id)
    assert not session.mock_calls
    service._require_handoff_enabled(None)  # Direct requests can still enter normal coding admission.
