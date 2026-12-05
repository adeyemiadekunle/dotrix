"""Shared conversation and coding run lifecycle contracts and event adapters.

Normalizes both Nova/specialist `AgentRun`s and Kai `CodingRun`s into one
conversation-facing summary (`UnifiedRunSummary`) and event envelope
(`UnifiedRunEvent`) without changing either executor's execution model or
leaking internal engine identifiers or secrets.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from dotrix_backend.modules.execution.coding.models import (
    ACTIVE as CODING_ACTIVE,
)
from dotrix_backend.modules.execution.coding.models import (
    CodingRun,
    CodingRunStatus,
)
from dotrix_backend.modules.execution.coding.planning import EscalationKind, escalation_for
from dotrix_backend.modules.intelligence.agents.models import AgentRun, RunStatus
from dotrix_backend.modules.intelligence.agents.titles import title_from_message

ExecutorKind = Literal["conversation", "coding"]
UnifiedRunState = Literal[
    "queued",
    "running",
    "waiting_for_approval",
    "waiting_children",
    "succeeded",
    "failed",
    "cancelled",
    "recovery_required",
]
UnifiedEventType = Literal[
    "run.state",
    "message.delta",
    "approval.required",
    "artifact.ready",
    "escalation",
    "run.completed",
]

_MAX_EVENT_TEXT = 4_000
_SENSITIVE_KEYS = frozenset({"engine", "secrets", "token", "api_key", "env", "raw_command", "terminal"})


class UnifiedRunSummary(BaseModel):
    run_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    parent_run_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    agent: str
    executor_kind: ExecutorKind
    status: UnifiedRunState
    raw_status: str
    escalation: EscalationKind | None = None
    redacted: bool = False
    attempt: int = 1
    work_mode: str | None = None
    approval_mode: str | None = None
    title: str | None = None
    issue_key: str | None = None
    pr_number: int | None = None
    pr_url: str | None = None
    pr_state: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    finished_at: datetime | None = None


class UnifiedRunEvent(BaseModel):
    conversation_id: uuid.UUID | None = None
    run_id: uuid.UUID
    executor_kind: ExecutorKind
    attempt: int = 1
    type: UnifiedEventType
    payload: dict[str, Any] = Field(default_factory=dict)


class UnifiedConversationRunsRead(BaseModel):
    thread_id: uuid.UUID
    runs: list[UnifiedRunSummary]
    active_escalations: list[UnifiedRunSummary]


def agent_state(status: RunStatus) -> UnifiedRunState:
    if status in (RunStatus.QUEUED, RunStatus.WAITING_DEPENDENCY):
        return "queued"
    if status is RunStatus.RUNNING:
        return "running"
    if status is RunStatus.AWAITING_APPROVAL:
        return "waiting_for_approval"
    if status is RunStatus.WAITING_CHILDREN:
        return "waiting_children"
    if status is RunStatus.COMPLETED:
        return "succeeded"
    if status is RunStatus.CANCELLED:
        return "cancelled"
    return "failed"


def coding_state(status: CodingRunStatus) -> UnifiedRunState:
    if status is CodingRunStatus.QUEUED:
        return "queued"
    if status is CodingRunStatus.RUNNING:
        return "running"
    if status in (CodingRunStatus.AWAITING_APPROVAL, CodingRunStatus.CHANGES_READY):
        return "waiting_for_approval"
    if status in (CodingRunStatus.PR_OPENED, CodingRunStatus.NO_CHANGES):
        return "succeeded"
    if status in (CodingRunStatus.REJECTED, CodingRunStatus.STOPPED):
        return "cancelled"
    if status is CodingRunStatus.RECOVERY_REQUIRED:
        return "recovery_required"
    return "failed"


def agent_escalation(run: AgentRun) -> EscalationKind | None:
    if run.status is RunStatus.AWAITING_APPROVAL:
        return "approval.required"
    if run.status is RunStatus.FAILED and run.error_kind == "interrupted":
        return "recovery_required"
    if run.status in (RunStatus.FAILED, RunStatus.BLOCKED):
        return "check.failed"
    return None


def _attempt_for(run: AgentRun | CodingRun) -> int:
    return max(run.lease_token or 0, run.dispatch_generation or 0, 1)


def summarize_agent_run(run: AgentRun, *, redacted: bool = False) -> UnifiedRunSummary:
    if redacted and run.status is RunStatus.COMPLETED:
        status: UnifiedRunState = "failed"
        raw_status = RunStatus.BLOCKED.value
        escalation: EscalationKind | None = "check.failed"
    else:
        status = agent_state(run.status)
        raw_status = run.status.value
        escalation = agent_escalation(run)
    return UnifiedRunSummary(
        run_id=run.id,
        conversation_id=run.thread_id,
        parent_run_id=run.parent_run_id,
        agent=run.agent or "nova",
        executor_kind="conversation",
        status=status,
        raw_status=raw_status,
        escalation=escalation,
        redacted=redacted,
        attempt=_attempt_for(run),
        work_mode=run.work_mode.value if run.work_mode is not None else None,
        approval_mode=run.approval_mode,
        title=None if redacted else (run.title or title_from_message(run.message or "")),
        created_at=run.created_at,
        updated_at=run.updated_at,
        finished_at=run.finished_at,
    )


def summarize_coding_run(run: CodingRun, *, viewer_id: uuid.UUID | None) -> UnifiedRunSummary:
    is_requester = viewer_id is not None and run.requested_by_id == viewer_id
    return UnifiedRunSummary(
        run_id=run.id,
        conversation_id=run.thread_id if is_requester else None,
        parent_run_id=run.origin_run_id if is_requester else None,
        session_id=run.session_id,
        agent="kai",
        executor_kind="coding",
        status=coding_state(run.status),
        raw_status=run.status.value,
        escalation=escalation_for(run),
        attempt=_attempt_for(run),
        work_mode=run.work_mode,
        approval_mode=run.approval_mode,
        title=run.task_title,
        issue_key=run.issue_key or None,
        pr_number=run.pr_number,
        pr_url=run.pr_url,
        pr_state=run.pr_state.value if run.pr_state is not None else None,
        created_at=run.created_at,
        updated_at=run.finished_at or run.started_at or run.created_at,
        finished_at=run.finished_at,
    )


def map_agent_stream_event(run: AgentRun, event: str, data: Any) -> UnifiedRunEvent | None:
    if event == "ping":
        return None
    attempt = _attempt_for(run)
    if event in ("text", "delta"):
        return UnifiedRunEvent(
            conversation_id=run.thread_id,
            run_id=run.id,
            executor_kind="conversation",
            attempt=attempt,
            type="message.delta",
            payload={"text": str(data or "")[:_MAX_EVENT_TEXT], "snapshot": event == "text"},
        )
    if event == "activity":
        return UnifiedRunEvent(
            conversation_id=run.thread_id,
            run_id=run.id,
            executor_kind="conversation",
            attempt=attempt,
            type="run.state",
            payload={"status": agent_state(run.status), "activity": str(data or "")[:300]},
        )
    if event == "approval":
        return UnifiedRunEvent(
            conversation_id=run.thread_id,
            run_id=run.id,
            executor_kind="conversation",
            attempt=attempt,
            type="approval.required",
            payload={"status": "waiting_for_approval"},
        )
    if event == "end":
        return UnifiedRunEvent(
            conversation_id=run.thread_id,
            run_id=run.id,
            executor_kind="conversation",
            attempt=attempt,
            type="run.completed",
            payload={"status": agent_state(run.status), "escalation": agent_escalation(run)},
        )
    return None


def _sanitize_payload(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {}
    return {k: v for k, v in raw.items() if k not in _SENSITIVE_KEYS}


def map_coding_event(
    run: CodingRun,
    event_kind: str,
    payload: dict[str, Any] | None = None,
    *,
    viewer_id: uuid.UUID | None = None,
) -> UnifiedRunEvent | None:
    if event_kind == "ping":
        return None
    is_requester = viewer_id is not None and run.requested_by_id == viewer_id
    conversation_id = run.thread_id if is_requester else None
    attempt = _attempt_for(run)
    safe = _sanitize_payload(payload)
    esc = escalation_for(run)
    state = coding_state(run.status)

    if event_kind in ("status", "turn"):
        if run.status is CodingRunStatus.AWAITING_APPROVAL:
            return UnifiedRunEvent(
                conversation_id=conversation_id,
                run_id=run.id,
                executor_kind="coding",
                attempt=attempt,
                type="approval.required",
                payload={"status": state, "escalation": esc, "issue_key": run.issue_key or None},
            )
        if run.status not in CODING_ACTIVE:
            return UnifiedRunEvent(
                conversation_id=conversation_id,
                run_id=run.id,
                executor_kind="coding",
                attempt=attempt,
                type="run.completed",
                payload={"status": state, "escalation": esc, "pr_number": run.pr_number, "pr_url": run.pr_url},
            )
        if esc is not None:
            return UnifiedRunEvent(
                conversation_id=conversation_id,
                run_id=run.id,
                executor_kind="coding",
                attempt=attempt,
                type="escalation",
                payload={"status": state, "escalation": esc},
            )
        return UnifiedRunEvent(
            conversation_id=conversation_id,
            run_id=run.id,
            executor_kind="coding",
            attempt=attempt,
            type="run.state",
            payload={"status": state, **safe},
        )

    if event_kind in ("artifact", "diff", "pr"):
        return UnifiedRunEvent(
            conversation_id=conversation_id,
            run_id=run.id,
            executor_kind="coding",
            attempt=attempt,
            type="artifact.ready",
            payload={
                "pr_number": run.pr_number,
                "pr_url": run.pr_url,
                "issue_key": run.issue_key or None,
                "files_changed_count": len(run.files_changed or []),
            },
        )

    if event_kind in ("message", "delta", "summary"):
        return UnifiedRunEvent(
            conversation_id=conversation_id,
            run_id=run.id,
            executor_kind="coding",
            attempt=attempt,
            type="message.delta",
            payload={"text": str(safe.get("text", "") or "")[:_MAX_EVENT_TEXT], "snapshot": event_kind == "summary"},
        )

    if event_kind in ("error", "recovery"):
        return UnifiedRunEvent(
            conversation_id=conversation_id,
            run_id=run.id,
            executor_kind="coding",
            attempt=attempt,
            type="escalation",
            payload={"status": state, "escalation": esc or "check.failed"},
        )

    return None
