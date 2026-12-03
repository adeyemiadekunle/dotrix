"""Shared domain event, notification, and issue-export registration hooks.

Domain modules register concrete implementations at startup via `api/wiring.py` so callers
across domains can emit events, send notifications, and export issues without direct cross-domain
module imports.
"""
from __future__ import annotations

import enum
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


class AutomationEvent(enum.StrEnum):
    """What can set an automation off. Only what people (and pushes) do: an agent's own changes
    never trigger automations, so they can't set each other off in a loop."""

    ISSUE_CREATED = "issue.created"  # someone created an issue
    ISSUE_DONE = "issue.done"  # someone moved an issue to done
    DOCUMENT_CHANGED = "document.changed"  # someone edited a document (not agent-rules/)
    CHANGES_APPROVED = "changes.approved"  # an agent's changes were approved and made (not an automation's)
    CODE_PUSHED = "code.pushed"  # a push to the connected repo's default branch


EventRecorder = Callable[..., Awaitable[None]]
NotifierFactory = Callable[[AsyncSession], Any]
IssueExporter = Callable[[AsyncSession, uuid.UUID], Awaitable[dict[str, str]]]
ProjectScaffolder = Callable[[AsyncSession, Any, dict[str, str]], Awaitable[None]]
BaselineStateLoader = Callable[[AsyncSession, Any], Awaitable[Any]]
CiCompletedHandler = Callable[[AsyncSession, Any, dict[str, Any]], Awaitable[tuple[str, list[tuple[str, dict[str, Any]]]]]]
AgentActivityLoader = Callable[..., Awaitable[list[dict[str, Any]]]]

_event_recorder: EventRecorder | None = None
_notifier_factory: NotifierFactory | None = None
_issue_exporter: IssueExporter | None = None
_project_scaffolder: ProjectScaffolder | None = None
_baseline_state_loader: BaselineStateLoader | None = None
_ci_completed_handler: CiCompletedHandler | None = None
_agent_activity_loader: AgentActivityLoader | None = None


class _NullNotifier:
    """No-op fallback when notifications module is not wired (e.g. isolated unit tests)."""

    async def approvals_waiting(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def coding_waiting(self, *args: Any, **kwargs: Any) -> None:
        return None

    def checkpoint(self, *args: Any, **kwargs: Any) -> None:
        return None

    def findings(self, *args: Any, **kwargs: Any) -> None:
        return None

    def limit(self, *args: Any, **kwargs: Any) -> None:
        return None

    def coding_done(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def mentioned(self, *args: Any, **kwargs: Any) -> set[uuid.UUID]:
        return set()

    async def watched(self, *args: Any, **kwargs: Any) -> None:
        return None

    def assigned(self, *args: Any, **kwargs: Any) -> None:
        return None

    def decided(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def stale_pages(self, *args: Any, **kwargs: Any) -> None:
        return None


def register_event_recorder(fn: EventRecorder) -> None:
    global _event_recorder
    _event_recorder = fn


def register_notifier_factory(factory: NotifierFactory) -> None:
    global _notifier_factory
    _notifier_factory = factory


def register_issue_exporter(fn: IssueExporter) -> None:
    global _issue_exporter
    _issue_exporter = fn


def register_project_scaffolder(fn: ProjectScaffolder) -> None:
    global _project_scaffolder
    _project_scaffolder = fn


def register_baseline_state_loader(fn: BaselineStateLoader) -> None:
    global _baseline_state_loader
    _baseline_state_loader = fn


def register_ci_completed_handler(fn: CiCompletedHandler) -> None:
    global _ci_completed_handler
    _ci_completed_handler = fn


def register_agent_activity_loader(fn: AgentActivityLoader) -> None:
    global _agent_activity_loader
    _agent_activity_loader = fn


async def emit_event(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    event: AutomationEvent,
    summary: str,
    details: dict[str, Any] | None = None,
) -> None:
    if _event_recorder is None:
        return None
    await _event_recorder(
        session,
        workspace_id=workspace_id,
        project_id=project_id,
        event=event,
        summary=summary,
        details=details,
    )


def get_notifier(session: AsyncSession) -> Any:
    if _notifier_factory is None:
        return _NullNotifier()
    return _notifier_factory(session)


async def export_project_issues(session: AsyncSession, project_id: uuid.UUID) -> dict[str, str]:
    if _issue_exporter is None:
        return {}
    return await _issue_exporter(session, project_id)


async def scaffold_project(session: AsyncSession, project: Any, files: dict[str, str]) -> None:
    if _project_scaffolder is None:
        return None
    await _project_scaffolder(session, project, files)


async def load_baseline_state(session: AsyncSession, project: Any) -> Any:
    if _baseline_state_loader is None:
        return None
    return await _baseline_state_loader(session, project)


async def handle_ci_completed(
    session: AsyncSession, settings: Any, payload: dict[str, Any]
) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    if _ci_completed_handler is None:
        return "ignored", []
    return await _ci_completed_handler(session, settings, payload)


async def load_agent_activity(
    session: AsyncSession,
    member: Any,
    project_ids: list[uuid.UUID],
    *,
    before: datetime | None,
    limit: int,
) -> list[dict[str, Any]]:
    if _agent_activity_loader is None:
        return []
    return await _agent_activity_loader(
        session, member, project_ids, before=before, limit=limit
    )
