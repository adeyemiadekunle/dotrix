"""Unit tests for `dotrix_execution.checkpoints` and `dotrix_execution.capabilities`."""
from __future__ import annotations

import uuid

import pytest

from dotrix_execution.capabilities import capability_instructions, describe_capabilities
from dotrix_execution.checkpoints import (
    capture_checkpoint,
    decode_checkpoint,
    encode_checkpoint,
)
from dotrix_execution.providers.base import ExecResult


class _FakeBox:
    def __init__(self, result: ExecResult) -> None:
        self._result = result

    async def exec(self, argv, *, stdin=None, on_line=None, timeout, cancel=None):
        return self._result

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_capture_checkpoint_handles_valid_clean_and_rejected_outputs() -> None:
    diff = b"diff --git a/a.py b/a.py\n+ok\n"
    ok, patch = await capture_checkpoint(
        _FakeBox(ExecResult(code=0, stdout="", stderr="", raw=b"a.py\0\0" + diff)),
        "abc123",
        max_patch_bytes=1024,
        check_paths=lambda paths: [],
        leaks_secret=lambda data: False,
    )
    assert ok is True and patch == diff

    clean_ok, clean_patch = await capture_checkpoint(
        _FakeBox(ExecResult(code=0, stdout="", stderr="", raw=b"\0")),
        "abc123",
        max_patch_bytes=1024,
        check_paths=lambda paths: [],
        leaks_secret=lambda data: False,
    )
    assert clean_ok is True and clean_patch == b""

    for bad_result, check_paths, leaks in [
        (ExecResult(code=1, stdout="", stderr="err"), lambda _: [], lambda _: False),
        (ExecResult(code=0, stdout="", stderr="", truncated=True, raw=b"a.py\0\0" + diff), lambda _: [], lambda _: False),
        (ExecResult(code=0, stdout="", stderr="", raw=b"no-delim"), lambda _: [], lambda _: False),
        (ExecResult(code=0, stdout="", stderr="", raw=b"a.py\0\0" + b"x" * 2048), lambda _: [], lambda _: False),
        (ExecResult(code=0, stdout="", stderr="", raw=b".env\0\0" + diff), lambda p: p, lambda _: False),
        (ExecResult(code=0, stdout="", stderr="", raw=b"a.py\0\0secret"), lambda _: [], lambda d: b"secret" in d),
    ]:
        bad_ok, bad_patch = await capture_checkpoint(
            _FakeBox(bad_result),
            "abc123",
            max_patch_bytes=1024,
            check_paths=check_paths,
            leaks_secret=leaks,
        )
        assert bad_ok is False and bad_patch == b""


def test_encode_and_decode_checkpoint_verify_binding_and_limits() -> None:
    run_id = uuid.uuid4()
    raw = encode_checkpoint(run_id, 42, "deadbeef", b"patch-bytes")
    assert (
        decode_checkpoint(
            raw,
            run_id=run_id,
            repo_id=42,
            base_sha="deadbeef",
            max_patch_bytes=1024,
            leaks_secret=lambda _: False,
        )
        == b"patch-bytes"
    )

    with pytest.raises(ValueError):
        decode_checkpoint(raw, run_id=uuid.uuid4(), repo_id=42, base_sha="deadbeef", max_patch_bytes=1024, leaks_secret=lambda _: False)
    with pytest.raises(ValueError):
        decode_checkpoint(raw, run_id=run_id, repo_id=99, base_sha="deadbeef", max_patch_bytes=1024, leaks_secret=lambda _: False)
    with pytest.raises(ValueError):
        decode_checkpoint(raw, run_id=run_id, repo_id=42, base_sha="other", max_patch_bytes=1024, leaks_secret=lambda _: False)
    with pytest.raises(ValueError):
        decode_checkpoint(raw, run_id=run_id, repo_id=42, base_sha="deadbeef", max_patch_bytes=4, leaks_secret=lambda _: False)
    with pytest.raises(ValueError):
        decode_checkpoint(raw, run_id=run_id, repo_id=42, base_sha="deadbeef", max_patch_bytes=1024, leaks_secret=lambda _: True)


def test_capabilities_cover_local_cloud_and_plan_mode() -> None:
    cloud = {
        c["id"]: c
        for c in describe_capabilities(
            agent="claude-code", location="cloud", work_mode="edit", browser_supported=True, coding_sandbox="docker-cloud",
        )
    }
    assert cloud["browser"]["available"] is True
    assert cloud["repository.write"]["available"] is True

    codex_local = {
        c["id"]: c
        for c in describe_capabilities(
            agent="codex", location="local", work_mode="plan", browser_supported=True, coding_sandbox="local",
        )
    }
    assert codex_local["terminal"]["available"] is True
    assert codex_local["repository.write"]["available"] is False
    assert codex_local["browser"]["available"] is False

    agy_local = {
        c["id"]: c
        for c in describe_capabilities(
            agent="antigravity", location="local", work_mode="edit", browser_supported=False, coding_sandbox="local",
        )
    }
    assert agy_local["terminal"]["available"] is True
    assert "local terminal sandbox" in agy_local["terminal"]["reason"]

    other_local = describe_capabilities(
        agent="fx", location="local", work_mode="edit", browser_supported=False, coding_sandbox="local",
    )
    rendered = capability_instructions(
        other_local,
        {"deploy": {"content": "Description: Deploy.\nRun deploy.", "sha256": "abc", "requires": ["browser"]}},
    )
    assert "requires unavailable tools: browser" in rendered
