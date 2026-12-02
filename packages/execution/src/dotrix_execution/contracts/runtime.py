"""Coding engine driver contracts (Kai runtime ACP, Claude Code, Codex, OpenCode, Antigravity).

Engine identifiers remain internal to execution drivers and logs; user-facing steps and errors
must still present Kai only per Dotrix product policy.
"""
from __future__ import annotations

import enum
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .usage import ExecutionUsage


class CodingEngineKind(enum.StrEnum):
    """Headless coding engines wrapped behind Kai."""

    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    OPENCODE = "opencode"
    FX = "fx"
    ANTIGRAVITY = "antigravity"


class TurnMode(enum.StrEnum):
    """Permitted coding turn modes admitted by the backend."""

    PLAN = "plan"
    BUILD = "build"


@dataclass(frozen=True, slots=True)
class SteeringMessage:
    """Active-turn steering payload delivered to runtimes that support mid-turn steering."""

    input_id: str
    content: str


@dataclass(frozen=True, slots=True)
class TurnRequest:
    """Normalized engine-agnostic request handed from backend orchestration to an execution driver."""

    run_id: str
    session_id: str
    engine: CodingEngineKind | str
    model: str
    provider: str
    prompt: str
    mode: TurnMode = TurnMode.BUILD
    effort: str | None = None
    workdir: str = "/sandbox/repo"
    resume_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TurnEvent:
    """Normalized streaming event emitted by an execution driver during a turn."""

    kind: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TurnResult:
    """Normalized final outcome produced by a coding engine turn."""

    status: str
    summary: str = ""
    resume_id: str | None = None
    usage: ExecutionUsage | None = None
    error: str | None = None


EventSink = Callable[[TurnEvent], Awaitable[None]]


@runtime_checkable
class CodingEngine(Protocol):
    """Protocol implemented by headless coding engine adapters in `dotrix_execution.engines`."""

    name: str
    supports_steering: bool

    async def run_turn(
        self,
        request: TurnRequest,
        *,
        on_event: EventSink | None = None,
    ) -> TurnResult: ...

    async def cancel(self, run_id: str) -> None: ...
