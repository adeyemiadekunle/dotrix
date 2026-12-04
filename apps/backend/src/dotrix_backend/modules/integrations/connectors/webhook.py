"""GitHub's webhook deliveries for the app: keep installations and connected repos current.

Only what GitHub signs with the app's webhook secret counts. A delivery names GitHub's ids
(installation, repo), which find the rows in whichever workspaces use them.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import Unauthorized
from dotrix_backend.core.events import AutomationEvent, emit_event, handle_ci_completed
from dotrix_backend.core.settings import Settings
from dotrix_backend.db.base import Base, uuid7
from dotrix_backend.modules.identity.auth.github import GitHubUnavailable

from .models import ConnectedRepo, GitHubDelivery, GitHubInstallation

logger = logging.getLogger(__name__)


def verify_signature(settings: Settings, body: bytes, signature: str | None) -> None:
    """GitHub signs each delivery with the webhook secret (HMAC-SHA256 of the raw body)."""
    if settings.github_webhook_secret is None:
        raise GitHubUnavailable("GitHub webhooks aren't set up (set DOTRIX_GITHUB_WEBHOOK_SECRET in .env)")
    expected = "sha256=" + hmac.new(
        settings.github_webhook_secret.get_secret_value().encode(), body, hashlib.sha256
    ).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise Unauthorized("The delivery isn't signed with the webhook secret")


async def first_delivery(session: AsyncSession, delivery_id: str, event: str) -> bool:
    """Record the delivery; False if it was recorded before (GitHub redelivered it, or someone
    replayed it). Committed with what the delivery changes, so a failed one can be retried."""
    result = await session.execute(
        insert(GitHubDelivery)
        .values(delivery_id=delivery_id, event=event[:100], received_at=datetime.now(UTC))
        .on_conflict_do_nothing()
        .returning(GitHubDelivery.delivery_id)
    )
    return result.first() is not None


async def record_follow_ups(session: AsyncSession, delivery_id: str, follow_ups: list[tuple[str, dict[str, Any]]]) -> None:
    """Keep the jobs a delivery calls for with its record (committed by the caller)."""
    if follow_ups:
        await session.execute(
            update(GitHubDelivery).where(GitHubDelivery.delivery_id == delivery_id)
            .values(pending=[[name, kwargs] for name, kwargs in follow_ups])
        )


async def enqueue_pending(session: AsyncSession, jobs: Any, delivery_id: str) -> bool:
    """Queue the jobs a delivery still has pending and clear them; False if it had none. The row is
    locked while it runs, so two redeliveries (or a redelivery and the sweep) don't both queue."""
    row = await session.scalar(
        select(GitHubDelivery).where(GitHubDelivery.delivery_id == delivery_id).with_for_update()
    )
    if row is None or not row.pending:
        await session.rollback()
        return False
    await _queue(session, jobs, row)
    return True


async def _queue(session: AsyncSession, jobs: Any, row: GitHubDelivery) -> None:
    try:
        for name, kwargs in row.pending or []:
            await jobs.enqueue(name, **kwargs)
    except Exception as exc:
        await session.rollback()  # still pending: a redelivery or the sweep tries again
        raise GitHubUnavailable("The job queue isn't available; GitHub will redeliver") from exc
    row.pending = None
    await session.commit()


async def enqueue_stale_pending(session: AsyncSession, jobs: Any, cutoff: datetime) -> int:
    """The sweep: deliveries whose jobs are still pending a minute on (GitHub didn't redeliver)."""
    rows = list(await session.scalars(
        select(GitHubDelivery).where(GitHubDelivery.pending.is_not(None), GitHubDelivery.received_at < cutoff)
        .with_for_update(skip_locked=True)
    ))
    done = 0
    for row in rows:
        try:
            for name, kwargs in row.pending or []:
                await jobs.enqueue(name, **kwargs)
        except Exception:
            logger.warning("github delivery %s: follow-ups still can't be queued", row.delivery_id, exc_info=True)
            continue
        row.pending = None
        done += 1
    await session.commit()
    return done


async def delete_stale_deliveries(session: AsyncSession, cutoff: datetime) -> int:
    result = await session.execute(delete(GitHubDelivery).where(GitHubDelivery.received_at < cutoff))
    return result.rowcount


async def handle(
    session: AsyncSession, event: str, payload: dict[str, Any], settings: Settings | None = None,
) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    """Apply one delivery; returns what was done (for the log and the response), and the jobs it
    calls for: a sync for each project whose default branch moved, Juno's look at a failed CI."""
    if event == "push":
        done, pushed = await _push(session, payload)
        return done, [("sync_repository", {"project_id": str(project_id)}) for project_id in pushed]
    if event == "installation":
        return await _installation(session, payload), []
    if event == "installation_repositories":
        return await _repositories(session, payload), []
    if event == "pull_request":
        return await _pull_request(session, payload), []
    if event == "check_suite" and settings is not None:
        return await handle_ci_completed(session, settings, payload)
    return "ignored", []


async def _push(session: AsyncSession, payload: dict[str, Any]) -> tuple[str, list[uuid.UUID]]:
    """The default branch moved: remember its latest commit (and the repo's current name)."""
    repo = payload.get("repository") or {}
    repo_id, ref, after = repo.get("id"), payload.get("ref"), payload.get("after")
    if not repo_id or not after or ref != f"refs/heads/{repo.get('default_branch')}":
        return "ignored", []
    values: dict[str, Any] = {
        "last_push_sha": str(after)[:40], "last_push_at": datetime.now(UTC), "default_branch": str(repo["default_branch"]),
    }
    if repo.get("full_name"):
        values["full_name"] = str(repo["full_name"])
    result = await session.execute(
        update(ConnectedRepo).where(ConnectedRepo.github_repo_id == int(repo_id)).values(**values)
        .returning(ConnectedRepo.project_id, ConnectedRepo.workspace_id)
    )
    rows = list(result.all())
    head = payload.get("head_commit") or {}
    lines = str(head.get("message") or "").strip().splitlines()
    message = lines[0][:150] if lines else ""
    for project_id, workspace_id in rows:
        await emit_event(
            session, workspace_id=workspace_id, project_id=project_id, event=AutomationEvent.CODE_PUSHED,
            summary=f"Pushed to {repo['default_branch']} at {str(after)[:7]}" + (f": {message}" if message else ""),
            details={"sha": str(after)[:40], "branch": str(repo["default_branch"])},
        )
    await session.commit()
    return f"push: {len(rows)} connected", [project_id for project_id, _ in rows]


async def _installation(session: AsyncSession, payload: dict[str, Any]) -> str:
    """Uninstalled: forget it everywhere (its projects' repos are disconnected). Suspended or back."""
    installation_id = int((payload.get("installation") or {}).get("id") or 0)
    action = payload.get("action")
    rows = GitHubInstallation.installation_id == installation_id
    if action == "deleted":
        result = await session.execute(delete(GitHubInstallation).where(rows))
    elif action in ("suspend", "unsuspend"):
        result = await session.execute(
            update(GitHubInstallation).where(rows).values(suspended_at=datetime.now(UTC) if action == "suspend" else None)
        )
    else:
        return "ignored"
    await session.commit()
    return f"installation {action}: {result.rowcount}"


async def _repositories(session: AsyncSession, payload: dict[str, Any]) -> str:
    """Repos taken away from the installation: disconnect the projects that used them."""
    installation_id = int((payload.get("installation") or {}).get("id") or 0)
    removed = [int(r["id"]) for r in payload.get("repositories_removed") or [] if r.get("id")]
    if not removed:
        return "ignored"
    refs = select(GitHubInstallation.id).where(GitHubInstallation.installation_id == installation_id)
    result = await session.execute(
        delete(ConnectedRepo).where(ConnectedRepo.installation_ref.in_(refs), ConnectedRepo.github_repo_id.in_(removed))
    )
    await session.commit()
    return f"repositories removed: {result.rowcount} disconnected"


async def _pull_request(session: AsyncSession, payload: dict[str, Any]) -> str:
    """A coding session's PR was merged, closed, or reopened: record it on the session's turns and
    in its issue's log, and release idle sessions' sandboxes to `idle` on merge/close so workers reclaim
    them while keeping the session open for follow-ups on a fresh branch."""
    coding_runs = Base.metadata.tables["coding_runs"]
    coding_sessions = Base.metadata.tables["coding_sessions"]
    issue_events = Base.metadata.tables["issue_events"]

    action, pr = payload.get("action"), payload.get("pull_request") or {}
    repo_id, number = (payload.get("repository") or {}).get("id"), pr.get("number")
    if action not in ("closed", "reopened") or not repo_id or not number:
        return "ignored"
    state = "open" if action == "reopened" else "merged" if pr.get("merged") else "closed"
    projects = select(ConnectedRepo.project_id).where(ConnectedRepo.github_repo_id == int(repo_id))
    runs = (
        await session.execute(
            select(
                coding_runs.c.id,
                coding_runs.c.workspace_id,
                coding_runs.c.issue_id,
                coding_runs.c.session_id,
                coding_runs.c.turn,
                coding_runs.c.agent,
            ).where(
                coding_runs.c.project_id.in_(projects),
                coding_runs.c.pr_number == int(number),
            )
        )
    ).all()
    if not runs:
        return "ignored"
    await session.execute(
        update(coding_runs)
        .where(coding_runs.c.id.in_([r.id for r in runs]))
        .values(pr_state=state)
    )
    latest = max(runs, key=lambda r: r.turn)
    now = datetime.now(UTC)
    if state in ("merged", "closed"):
        session_ids = {r.session_id for r in runs if r.session_id is not None}
        if session_ids:
            active_ids = set(
                await session.scalars(
                    select(coding_runs.c.session_id).where(
                        coding_runs.c.session_id.in_(session_ids),
                        coding_runs.c.status.in_(
                            ("awaiting_approval", "queued", "running", "recovery_required", "changes_ready")
                        ),
                    )
                )
            )
            idle_ids = session_ids - active_ids
            if idle_ids:
                await session.execute(
                    update(coding_sessions)
                    .where(coding_sessions.c.id.in_(idle_ids), coding_sessions.c.state != "closed")
                    .values(state="idle", sandbox_handle=None, sandbox_slept_at=None)
                )
    if latest.issue_id is not None:
        said = {"merged": "merged", "closed": "closed without merging", "open": "reopened"}[state]
        await session.execute(
            insert(issue_events).values(
                id=uuid7(),
                workspace_id=latest.workspace_id,
                issue_id=latest.issue_id,
                kind="updated",
                author_agent=getattr(latest.agent, "value", latest.agent),
                body=f"PR #{number} was {said} on GitHub",
                changes={},
                created_at=now,
                reactions={},
            )
        )
    await session.commit()
    return f"pull_request {action}: {len(runs)} coding runs"
