"""Pure Swarm board helpers: member naming, @mention parsing, wake targeting, and 0-token stall detection."""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import SwarmMember, SwarmSession

MAX_SWARM_MEMBERS = 10
RESERVED_MEMBER_NAMES = frozenset({"all", "user", "host", "coordinator"})
_MEMBER_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
_CODE_SPAN_RE = re.compile(r"```.*?```|`[^`]*`", re.DOTALL)
_MENTION_RE = re.compile(r"(?<![A-Za-z0-9._%+-])@([a-z0-9][a-z0-9_-]{0,23})\b")


def is_swarm_trigger(message: str) -> bool:
    """Return True when a user message starts a `/swarm` coordinator turn."""
    stripped = (message or "").lstrip()
    return stripped == "/swarm" or stripped.startswith("/swarm ") or stripped.startswith("/swarm\n")


def extract_swarm_goal(message: str) -> str:
    """Extract the goal text following `/swarm` (falling back to a concise default if omitted)."""
    stripped = (message or "").lstrip()
    if stripped == "/swarm":
        return "Coordinate this task"
    if stripped.startswith("/swarm"):
        rest = stripped[len("/swarm") :].strip()
        return rest or "Coordinate this task"
    return stripped


def validate_member_name(raw: str) -> str:
    """Validate and normalize a worker's `@mention` roster handle."""
    name = (raw or "").strip().lstrip("@").lower()
    if not _MEMBER_NAME_RE.match(name):
        raise ValueError(
            "Worker name must start with a-z or 0-9 and use up to 24 lowercase letters, digits, '-' or '_'"
        )
    if name in RESERVED_MEMBER_NAMES or name.startswith("coordinator-"):
        raise ValueError(f"Worker name @{name} is reserved")
    return name


def parse_mentions(body: str) -> list[str]:
    """Extract unique lowercase `@mentions` from board text, ignoring inline/fenced code spans and emails."""
    if not body:
        return []
    cleaned = _CODE_SPAN_RE.sub(" ", body)
    seen: list[str] = []
    for match in _MENTION_RE.finditer(cleaned):
        handle = match.group(1)
        if handle not in seen:
            seen.append(handle)
    return seen


def resolve_wakeup_targets(
    sender: str,
    mentions: Sequence[str],
    members: Sequence[SwarmMember],
) -> list[SwarmMember]:
    """Return non-killed worker members to wake for `mentions`, never waking `sender` or `@coordinator`."""
    if not mentions:
        return []
    workers = [
        m
        for m in members
        if m.role_kind != "coordinator" and m.state != "killed" and m.name != sender
    ]
    if "all" in mentions:
        return workers
    by_name = {m.name: m for m in workers}
    targets: list[SwarmMember] = []
    for handle in mentions:
        member = by_name.get(handle)
        if member is not None and member not in targets:
            targets.append(member)
    return targets


def detect_stall(
    session: SwarmSession,
    members: Sequence[SwarmMember],
    *,
    now: datetime,
    stall_seconds: int = 120,
) -> str | None:
    """Zero-token host check returning a concise notice only when an active swarm appears stuck."""
    if session.status != "active":
        return None
    if any(m.state == "awaiting_approval" for m in members):
        return None
    idle_for = (now - session.last_activity_at).total_seconds()
    if idle_for < stall_seconds:
        return None
    working = [m.name for m in members if m.state == "working"]
    if working:
        names = ", ".join(f"@{name}" for name in working)
        return f"Stalled: {names} inactive for {int(idle_for)}s."
    waiting_workers = [m.name for m in members if m.role_kind != "coordinator" and m.state == "waiting"]
    if waiting_workers:
        return (
            f"No board activity for {int(idle_for)}s while workers wait "
            "(@coordinator may post follow-up instructions or call swarm_finish)."
        )
    return f"Swarm inactive for {int(idle_for)}s with no active workers."
