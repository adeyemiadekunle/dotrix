"""Unit tests for E06/E07 standalone private Code local runner support."""
from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from dotrix_backend.modules.execution.coding.authorization import AUTHORITY_LOST
from dotrix_backend.modules.execution.coding.local import LocalRunners
from dotrix_backend.modules.execution.coding.models import (
    CodingAgent,
    CodingLocation,
    CodingRunner,
    CodingRunStatus,
    CodingSessionState,
)
from dotrix_backend.modules.execution.coding.private_sessions import (
    PrivateTurnCreate,
    decide_turn,
    request_turn,
)
from dotrix_backend.modules.execution.coding.schemas import CodingDecision, RunnerResult
from dotrix_backend.modules.execution.coding.service import CodingUnavailable
from dotrix_backend.modules.workspace.workspaces.models import Role


def _member(ws_id: uuid.UUID, user_id: uuid.UUID):
    return SimpleNamespace(
        workspace_id=ws_id,
        user_id=user_id,
        role=Role.OWNER,
        workspace=SimpleNamespace(kind="personal", approval_mode="manual"),
    )


@pytest.mark.asyncio
async def test_request_turn_local_fails_closed_without_online_runner() -> None:
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    member = _member(ws_id, user_id)

    db = MagicMock()
    db.scalars = AsyncMock(return_value=[])
    coding = SimpleNamespace(
        session=db,
        github=MagicMock(),
        settings=SimpleNamespace(standalone_code_enabled=True),
    )
    row = SimpleNamespace(
        id=session_id,
        initial_branch="main",
        initial_sha="a" * 40,
        agent=CodingAgent.FX,
        private_model=None,
        private_approval_mode="manual",
    )
    source = SimpleNamespace(ready=True, full_name="acme/app", commit_sha="a" * 40)

    with (
        patch(
            "dotrix_backend.modules.execution.coding.private_sessions._authorized",
            new=AsyncMock(return_value=(row, 123, 456)),
        ),
        patch("dotrix_backend.modules.execution.coding.private_sessions.ConnectorService") as mock_conn,
        pytest.raises(CodingUnavailable, match="No online local runner"),
    ):
        mock_conn.return_value.repository_readiness = AsyncMock(return_value=source)
        await request_turn(
            coding,
            member,
            session_id,
            PrivateTurnCreate(message="Fix bug", location=CodingLocation.LOCAL),
        )


@pytest.mark.asyncio
async def test_decide_turn_local_never_dispatches_cloud_job() -> None:
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    member = _member(ws_id, user_id)

    db = MagicMock()
    db.commit = AsyncMock()
    coding = SimpleNamespace(
        session=db,
        github=MagicMock(),
        settings=SimpleNamespace(standalone_code_enabled=True),
        _dispatch=MagicMock(),
        _send=AsyncMock(),
    )
    run = SimpleNamespace(
        id=session_id,
        session_id=session_id,
        turn=1,
        location=CodingLocation.LOCAL,
        status=CodingRunStatus.AWAITING_APPROVAL,
        model="local:fx",
        source_sha="a" * 40,
        repo_full_name="acme/app",
        note="Fix bug",
        summary=None,
        error=None,
        stop_requested=False,
        event_count=0,
        input_tokens=0,
        output_tokens=0,
        cost_usd=None,
        created_at=datetime.now(UTC),
        started_at=None,
        finished_at=None,
        diff=None,
        decided_by_id=None,
        decided_at=None,
        decision_reason=None,
    )
    ready = SimpleNamespace(
        repository="acme/app",
        model="local:fx",
        approval_mode="manual",
        base_branch="main",
        base_sha="a" * 40,
    )

    with (
        patch("dotrix_backend.modules.execution.coding.private_sessions._turn", new=AsyncMock(return_value=run)),
        patch(
            "dotrix_backend.modules.execution.coding.private_sessions._local_readiness",
            new=AsyncMock(return_value=ready),
        ),
        patch("dotrix_backend.modules.execution.coding.private_sessions.AuditLog") as mock_audit,
    ):
        mock_audit.return_value.record = MagicMock()
        res = await decide_turn(coding, member, session_id, CodingDecision(decision="approve"))

    assert res.status == CodingRunStatus.QUEUED
    assert res.location == CodingLocation.LOCAL
    coding._dispatch.assert_not_called()
    coding._send.assert_not_called()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_local_runner_claim_private_turn_checks_repository_scope() -> None:
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    runner_id = uuid.uuid4()
    session_id = uuid.uuid4()
    member = _member(ws_id, user_id)

    runner = CodingRunner(
        id=runner_id,
        workspace_id=ws_id,
        user_id=user_id,
        name="macbook",
        platform="darwin",
        tools=[CodingAgent.FX.value],
        isolation="seatbelt",
        project_ids=[],
        last_seen_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
    )
    run = SimpleNamespace(
        id=session_id,
        session_id=session_id,
        workspace_id=ws_id,
        project_id=None,
        requested_by_id=user_id,
        issue_key="",
        turn=1,
        note="Private refactor",
        brief="Private refactor",
        agent=CodingAgent.FX,
        repo_full_name="acme/app",
        base_branch="main",
        branch=None,
        source_sha="a" * 40,
        source_repo_id=99,
        lease_token=0,
        status=CodingRunStatus.QUEUED,
        events=[],
        event_count=0,
    )
    coding_session = SimpleNamespace(
        id=session_id,
        state=CodingSessionState.IDLE,
        local_worktree_runner_id=None,
    )

    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.get = AsyncMock(return_value=coding_session)
    settings = SimpleNamespace(standalone_code_enabled=True, coding_lease_seconds=120)
    runners = LocalRunners(db, settings, MagicMock())

    # 1. Authorized repository_scope -> claims private turn with empty network policy.
    db.scalar = AsyncMock(side_effect=[runner, run])
    with (
        patch(
            "dotrix_backend.modules.execution.coding.local.repository_scope",
            new=AsyncMock(return_value=SimpleNamespace(installation_id=456)),
        ),
        patch("dotrix_backend.modules.execution.coding.local.add_events"),
    ):
        claimed = await runners.claim(member, runner_id)
    assert claimed.run is not None
    assert claimed.run.project_id is None
    assert claimed.run.network == []
    assert claimed.run.title == "Private refactor"

    # 2. Missing repository_scope -> fails closed with AUTHORITY_LOST.
    run.status = CodingRunStatus.QUEUED
    run.lease_token = 0
    db.scalar = AsyncMock(side_effect=[runner, run])
    with (
        patch(
            "dotrix_backend.modules.execution.coding.local.repository_scope",
            new=AsyncMock(return_value=None),
        ),
        patch("dotrix_backend.modules.execution.coding.local.finish_run") as mock_finish,
    ):
        denied = await runners.claim(member, runner_id)
    assert denied.run is None
    mock_finish.assert_called_once_with(db, run, CodingRunStatus.FAILED, error=AUTHORITY_LOST)


@pytest.mark.asyncio
async def test_local_runner_result_private_turn_stores_draft_without_cloud_push() -> None:
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    runner_id = uuid.uuid4()
    session_id = uuid.uuid4()
    member = _member(ws_id, user_id)

    runner = SimpleNamespace(id=runner_id, last_seen_at=None)
    run = SimpleNamespace(
        id=session_id,
        session_id=session_id,
        workspace_id=ws_id,
        project_id=None,
        requested_by_id=user_id,
        issue_key="",
        model="local:fx",
        source_sha="a" * 40,
        base_sha="a" * 40,
        stop_requested=False,
        approval_mode="manual",
        status=CodingRunStatus.RUNNING,
        diff=None,
        files_changed=None,
        events=[],
        event_count=0,
    )
    patch_text = "diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-old\n+new\n"
    payload = RunnerResult(
        lease_token=1,
        outcome="changes",
        base_sha="a" * 40,
        patch_b64=base64.b64encode(patch_text.encode()).decode(),
        summary="Updated README",
    )

    db = MagicMock()
    db.commit = AsyncMock()
    settings = SimpleNamespace(model_prices={})
    runners = LocalRunners(db, settings, MagicMock())
    runners._held = AsyncMock(return_value=(runner, run))

    with (
        patch("dotrix_backend.modules.execution.coding.local.add_events"),
        patch("dotrix_backend.modules.execution.coding.local.steer_states_in", new=AsyncMock()),
        patch(
            "dotrix_backend.modules.execution.coding.local.patch_files",
            new=AsyncMock(return_value=(["README.md"], [{"path": "README.md", "added": 1, "removed": 1}])),
        ),
        patch("dotrix_backend.modules.execution.coding.local.finish_run") as mock_finish,
        patch("dotrix_backend.modules.execution.coding.local.CodingService") as mock_coding_svc,
    ):
        await runners.result(member, runner_id, session_id, payload)

    assert run.diff == patch_text
    assert run.files_changed == [{"path": "README.md", "added": 1, "removed": 1}]
    mock_finish.assert_called_once_with(db, run, CodingRunStatus.DRAFT_READY, summary="Updated README")
    mock_coding_svc.assert_not_called()
