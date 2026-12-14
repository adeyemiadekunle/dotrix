"""Unit tests for E09 Code-to-Projects handoff helpers and schemas."""
from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from dotrix_backend.modules.execution.coding.private_sessions import (
    PrivateTurnHandoffCreate,
    _diff_file_paths,
    _handoff_digest,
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
            summary="ok",
        )
