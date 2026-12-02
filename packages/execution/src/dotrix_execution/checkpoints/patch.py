"""Bounded git-patch checkpoint capture, encoding, and verification helpers."""
from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Callable

from dotrix_execution.providers.base import SandboxSession

CHECKPOINT_CAPTURE_SCRIPT = (
    """set -e; scratch=$(mktemp -d); trap 'rm -rf "$scratch"' EXIT; """
    'export GIT_INDEX_FILE="$scratch/index"; git read-tree "$1"; git add -A; '
    'git diff --cached --name-only --no-renames -z "$1"; printf "\\0"; '
    'git -c core.quotepath=off diff --cached --binary --no-color --no-ext-diff --no-textconv --no-renames "$1"'
)


async def capture_checkpoint(
    box: SandboxSession,
    baseline: str,
    *,
    max_patch_bytes: int,
    check_paths: Callable[[list[str]], object],
    leaks_secret: Callable[[bytes], bool],
    timeout: float = 25,
) -> tuple[bool, bytes]:
    """Capture working-tree changes via a temporary Git index.

    Returns ``(False, b"")`` if capture fails, truncates, exceeds limits, touches forbidden paths,
    or leaks the credential; returns ``(True, b"")`` for a clean tree and ``(True, patch)`` when valid.
    """
    captured = await box.exec(["sh", "-c", CHECKPOINT_CAPTURE_SCRIPT, "sh", baseline], timeout=timeout)
    if captured.code != 0 or captured.truncated:
        return False, b""
    raw = captured.raw or captured.stdout.encode()
    paths, delimiter, patch = raw.partition(b"\0\0")
    if raw == b"\0":
        paths, delimiter, patch = b"", raw, b""
    if not delimiter or len(patch) > max_patch_bytes or leaks_secret(patch):
        return False, b""
    decoded_paths = [path.decode("utf-8", errors="replace") for path in paths.split(b"\0") if path]
    if check_paths(decoded_paths):
        return False, b""
    return True, patch


def encode_checkpoint(run_id: uuid.UUID | str, repo_id: int, base_sha: str, patch: bytes) -> str:
    """Serialize a verified checkpoint patch bound to run, repository, and base commit."""
    return json.dumps({
        "run": str(run_id),
        "repository": repo_id,
        "base": base_sha,
        "patch": base64.b64encode(patch).decode(),
    })


def decode_checkpoint(
    raw_json: str | None,
    *,
    run_id: uuid.UUID | str,
    repo_id: int,
    base_sha: str,
    max_patch_bytes: int,
    leaks_secret: Callable[[bytes], bool],
) -> bytes:
    """Validate and decode a serialized checkpoint bound to run, repository, and base commit."""
    saved = json.loads(raw_json or "null")
    if not isinstance(saved, dict) or (saved.get("run"), saved.get("repository"), saved.get("base")) != (
        str(run_id),
        repo_id,
        base_sha,
    ):
        raise ValueError("Checkpoint metadata does not match target run, repository, or base commit")
    patch = base64.b64decode(saved["patch"], validate=True)
    if not patch or len(patch) > max_patch_bytes or leaks_secret(patch):
        raise ValueError("Checkpoint patch is empty, oversized, or contains credential material")
    return patch
