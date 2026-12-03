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
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.automation.automations.events import record_event
from dotrix_backend.modules.automation.automations.models import AutomationEvent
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
        from dotrix_backend.modules.execution.coding.github_reviews import ci_completed

        return await ci_completed(session, settings, payload)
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
        await record_event(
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
    in its issue's log. The issue itself stays where it is: only a person closes it."""
    from dotrix_backend.modules.execution.coding.models import CodingRun, PrState
    from dotrix_backend.modules.planning.issues.models import IssueEvent, IssueEventKind

    action, pr = payload.get("action"), payload.get("pull_request") or {}
    repo_id, number = (payload.get("repository") or {}).get("id"), pr.get("number")
    if action not in ("closed", "reopened") or not repo_id or not number:
        return "ignored"
    state = PrState.OPEN if action == "reopened" else PrState.MERGED if pr.get("merged") else PrState.CLOSED
    projects = select(ConnectedRepo.project_id).where(ConnectedRepo.github_repo_id == int(repo_id))
    runs = list(await session.scalars(
        select(CodingRun).where(CodingRun.project_id.in_(projects), CodingRun.pr_number == int(number))
    ))
    if not runs:
        return "ignored"
    for run in runs:
        run.pr_state = state
    latest = max(runs, key=lambda r: r.turn)
    now = datetime.now(UTC)
    said = {PrState.MERGED: "merged", PrState.CLOSED: "closed without merging", PrState.OPEN: "reopened"}[state]
    session.add(IssueEvent(
        workspace_id=latest.workspace_id, issue_id=latest.issue_id, kind=IssueEventKind.UPDATED,
        author_agent=latest.agent.value, body=f"PR #{number} was {said} on GitHub", changes={}, created_at=now,
    ))
    await session.commit()
    return f"pull_request {action}: {len(runs)} coding runs"
