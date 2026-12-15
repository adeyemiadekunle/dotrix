"""Unit tests for E09 Code-to-Projects handoff helpers and schemas."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from dotrix_backend.core.errors import Conflict
from dotrix_backend.modules.execution.coding.models import ProjectHandoff
from dotrix_backend.modules.execution.coding.private_sessions import (
    PrivateTurnHandoffCreate,
    _diff_file_paths,
    _handoff_digest,
    handoff_turn,
)


def test_diff_file_paths_extracts_unique_sanitized_paths() -> None:
    diff = (
        "diff --git a/src/auth.py b/src/auth.py\n"
        "--- a/src/auth.py\n"
        "+++ b/src/auth.py\n"
        "@@ -1 +1 @@\n"
        "-old\n"
        "+new\n"
        "diff --git a/tests/test_auth.py b/tests/test_auth.py\n"
        "diff --git a/src/auth.py b/src/auth.py\n"
    )
    assert _diff_file_paths(diff) == ["src/auth.py", "tests/test_auth.py"]
    assert _diff_file_paths(None) == []


def test_handoff_schema_and_digest_determinism() -> None:
    sid = uuid.uuid4()
    rid = uuid.uuid4()
    pid = uuid.uuid4()
    a = PrivateTurnHandoffCreate(
        client_request_id="req-1",
        destination_project_id=pid,
        destination_issue_key=" web-12 ",
        title="  Fix login  ",
        summary="  Updated token validation  ",
        include_diff_summary=True,
    )
    b = PrivateTurnHandoffCreate(
        client_request_id="req-1",
        destination_project_id=pid,
        destination_issue_key="WEB-12",
        title="Fix login",
        summary="Updated token validation",
        include_diff_summary=True,
    )
    assert _handoff_digest(sid, rid, a) == _handoff_digest(sid, rid, b)

    c = PrivateTurnHandoffCreate(
        client_request_id="req-1",
        destination_project_id=pid,
        destination_issue_key="WEB-12",
        title="Fix login",
        summary="Different summary",
        include_diff_summary=True,
    )
    assert _handoff_digest(sid, rid, a) != _handoff_digest(sid, rid, c)

    with pytest.raises(ValidationError):
        PrivateTurnHandoffCreate(
            client_request_id="",
            destination_project_id=pid,
            title="Fix login",
            summary="ok",
        )


def test_handoff_title_validation_matches_issue_schema() -> None:
    pid = uuid.uuid4()
    ok_200 = PrivateTurnHandoffCreate(
        client_request_id="req-200",
        destination_project_id=pid,
        title="a" * 200,
        summary="Valid summary",
    )
    assert ok_200.title == "a" * 200

    with pytest.raises(ValidationError):
        PrivateTurnHandoffCreate(
            client_request_id="req-201",
            destination_project_id=pid,
            title="a" * 201,
            summary="Too long title",
        )

    with pytest.raises(ValidationError):
        PrivateTurnHandoffCreate(
            client_request_id="req-blank",
            destination_project_id=pid,
            title="   ",
            summary="Missing title for new task",
        )

    comment_handoff = PrivateTurnHandoffCreate(
        client_request_id="req-comment",
        destination_project_id=pid,
        destination_issue_key="WEB-12",
        title="   ",
        summary="Comment summary",
    )
    assert comment_handoff.title is None


@pytest.mark.asyncio
async def test_handoff_turn_commits_atomically_and_handles_integrity_conflict() -> None:
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    run_id = uuid.uuid4()
    project_id = uuid.uuid4()
    issue_id = uuid.uuid4()

    member = SimpleNamespace(workspace_id=ws_id, user_id=user_id)
    session = MagicMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.scalar = AsyncMock(return_value=None)
    coding = SimpleNamespace(session=session)
    run = SimpleNamespace(diff=None)
    project = SimpleNamespace(id=project_id, workspace_id=ws_id, key="WEB")
    staged_issue = SimpleNamespace(id=issue_id, key="WEB-1", title="Fix login")

    data = PrivateTurnHandoffCreate(
        client_request_id="req-atomic",
        destination_project_id=project_id,
        title="Fix login",
        summary="Updated token validation",
    )

    with (
        patch("dotrix_backend.modules.execution.coding.private_sessions._authorized", new=AsyncMock()),
        patch("dotrix_backend.modules.execution.coding.private_sessions._turn", new=AsyncMock(return_value=run)) as mock_turn,
        patch("dotrix_backend.modules.execution.coding.private_sessions.ProjectRepository") as mock_proj_repo,
        patch("dotrix_backend.modules.execution.coding.private_sessions.IssueService") as mock_issue_cls,
        patch("dotrix_backend.modules.execution.coding.private_sessions.AuditLog") as mock_audit,
    ):
        mock_proj_repo.return_value.visible = AsyncMock(return_value=project)
        issue_svc = mock_issue_cls.return_value
        issue_svc._insert = AsyncMock(return_value=staged_issue)
        issue_svc.create = AsyncMock()
        issue_svc.comment = AsyncMock()
        mock_audit.return_value.record = MagicMock()

        result = await handoff_turn(coding, member, session_id, run_id, data)

        mock_turn.assert_awaited_once_with(coding, member, session_id, run_id, lock=True)
        issue_svc._insert.assert_awaited_once()
        issue_svc.create.assert_not_called()
        issue_svc.comment.assert_not_called()
        session.commit.assert_awaited_once()
        assert result.destination_issue_key == "WEB-1"
        assert result.idempotent_replay is False

    # Now simulate IntegrityError on commit() when a concurrent request wins the unique constraint.
    digest = _handoff_digest(session_id, run_id, data)
    winner = ProjectHandoff(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        source_session_id=session_id,
        source_run_id=run_id,
        destination_project_id=project_id,
        destination_issue_id=issue_id,
        destination_issue_key="WEB-1",
        actor_user_id=user_id,
        client_request_id="req-atomic",
        payload_digest=digest,
        title="Fix login",
        summary="Updated token validation",
        created_issue=True,
        created_at=datetime.now(UTC),
    )

    session.commit = AsyncMock(side_effect=IntegrityError("insert", {}, Exception("duplicate")))
    session.rollback = AsyncMock()
    session.scalar = AsyncMock(side_effect=[None, winner])

    with (
        patch("dotrix_backend.modules.execution.coding.private_sessions._authorized", new=AsyncMock()),
        patch("dotrix_backend.modules.execution.coding.private_sessions._turn", new=AsyncMock(return_value=run)),
        patch("dotrix_backend.modules.execution.coding.private_sessions.ProjectRepository") as mock_proj_repo,
        patch("dotrix_backend.modules.execution.coding.private_sessions.IssueService") as mock_issue_cls,
        patch("dotrix_backend.modules.execution.coding.private_sessions.AuditLog") as mock_audit,
    ):
        mock_proj_repo.return_value.visible = AsyncMock(return_value=project)
        mock_issue_cls.return_value._insert = AsyncMock(return_value=staged_issue)
        mock_audit.return_value.record = MagicMock()

        replay = await handoff_turn(coding, member, session_id, run_id, data)
        session.rollback.assert_awaited_once()
        assert replay.idempotent_replay is True
        assert replay.handoff_id == winner.id

    # Digest mismatch on concurrent conflict raises Conflict.
    different_data = PrivateTurnHandoffCreate(
        client_request_id="req-atomic",
        destination_project_id=project_id,
        title="Fix login",
        summary="Different summary",
    )
    session.commit = AsyncMock(side_effect=IntegrityError("insert", {}, Exception("duplicate")))
    session.rollback = AsyncMock()
    session.scalar = AsyncMock(side_effect=[None, winner])

    with (
        patch("dotrix_backend.modules.execution.coding.private_sessions._authorized", new=AsyncMock()),
        patch("dotrix_backend.modules.execution.coding.private_sessions._turn", new=AsyncMock(return_value=run)),
        patch("dotrix_backend.modules.execution.coding.private_sessions.ProjectRepository") as mock_proj_repo,
        patch("dotrix_backend.modules.execution.coding.private_sessions.IssueService") as mock_issue_cls,
        patch("dotrix_backend.modules.execution.coding.private_sessions.AuditLog") as mock_audit,
        pytest.raises(Conflict),
    ):
        mock_proj_repo.return_value.visible = AsyncMock(return_value=project)
        mock_issue_cls.return_value._insert = AsyncMock(return_value=staged_issue)
        mock_audit.return_value.record = MagicMock()
        await handoff_turn(coding, member, session_id, run_id, different_data)
