"""The background jobs, by name (see `core/jobs.py` for where they run)."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from .api import wiring as _wiring  # noqa: F401
from .core.email import EmailMessage, EmailSendError
from .core.jobs import JobContext, JobFunction
from .modules.automation.automations.service import AutomationService
from .modules.execution.coding.github_reviews import post_review as post_coding_review
from .modules.execution.coding.github_reviews import triage_ci
from .modules.execution.coding.inputs import deliver_for_job
from .modules.execution.coding.models import CodingRun, CodingRunStatus
from .modules.execution.service import accept_operation, load_operation
from .modules.identity.api_tokens.repository import DeviceAuthorizationRepository
from .modules.identity.auth.repository import (
    ActionTokenRepository,
    AuthSessionRepository,
    EmailSignupRepository,
    RefreshTokenRepository,
)
from .modules.identity.auth.service import AuthService
from .modules.identity.invites.repository import InviteRepository
from .modules.integrations.connectors.webhook import delete_stale_deliveries, enqueue_stale_pending
from .modules.intelligence.agents.service import continue_due_runs
from .modules.intelligence.research.service import KEEP_PAGES_FOR, delete_stale_pages
from .modules.knowledge.code.service import CodeService
from .modules.knowledge.documents.service import DocumentService
from .modules.knowledge.repo_knowledge.service import RepoKnowledgeService
from .modules.knowledge.search.service import KnowledgeIndex
from .modules.operations.admin.trail import delete_older
from .modules.operations.notifications.emails import NotificationEmails
from .modules.workspace.projects.models import Project

logger = logging.getLogger(__name__)

# How long finished rows are kept before cleanup deletes them.
TOKEN_RETENTION = timedelta(days=7)  # refresh tokens after expiry; email links after use or expiry; device logins
ADMIN_TRAIL_RETENTION = timedelta(days=400)  # the admin console's trail
INVITE_RETENTION = timedelta(days=30)  # after expiry, revocation, or acceptance
FOLLOW_UP_GRACE = timedelta(minutes=1)  # a GitHub delivery's jobs unqueued this long are queued by the sweep
CLEANUP_INTERVAL_SECONDS = 3600
INDEX_INTERVAL_SECONDS = 60
AUTOMATIONS_INTERVAL_SECONDS = 60
CODING_INPUTS_INTERVAL_SECONDS = 15  # as often as the worker's sweep
EMAIL_INTERVAL_SECONDS = 60


async def send_email(ctx: JobContext, *, to: str, subject: str, body: str, html: str | None = None) -> None:
    try:
        await ctx.email.send(EmailMessage(to=to, subject=subject, body=body, html=html))
    except EmailSendError as exc:
        if exc.retryable:
            raise  # the worker tries again later
        # Retrying won't help (a rejected address, a bad key): record it and move on.
        logger.error("email not sent (%s): subject=%r: %s", exc.status, subject, exc.detail)


async def send_password_reset(ctx: JobContext, *, email: str) -> None:
    """The whole reset request runs here, not in the request: looking the account up and
    creating a token would otherwise make responses for real accounts measurably slower."""
    async with ctx.session_factory() as session:
        await AuthService(session, ctx.settings, ctx.email).send_password_reset(email)


async def cleanup_expired(ctx: JobContext, *, now: str | None = None) -> dict[str, int]:
    """Delete rows nothing will use again: expired refresh tokens and sessions, used or expired email-link
    tokens, finished device logins, old invites, web pages read over a month ago, GitHub deliveries
    recorded over a week ago, and checkouts of repos
    no longer connected (on this machine). Runs hourly (the worker's cron, or a loop
    in the API process in local mode); safe to run any time, from any number of processes."""
    # Imported here: it imports the issues service, which needs every model loaded first.
    from .modules.execution.coding.runner import end_cut_off_runs
    from .modules.integrations.connectors.issue_import import cleanup_import_previews

    at = datetime.fromisoformat(now) if now else datetime.now(UTC)
    token_cutoff, invite_cutoff = at - TOKEN_RETENTION, at - INVITE_RETENTION
    async with ctx.session_factory() as session:
        # Deliveries whose follow-up jobs never got queued (GitHub didn't redeliver): queue them now.
        queued = await enqueue_stale_pending(session, ctx.jobs, at - FOLLOW_UP_GRACE) if ctx.jobs is not None else 0
        deleted = {
            "refresh_tokens": await RefreshTokenRepository(session).delete_stale(token_cutoff),
            "auth_sessions": await AuthSessionRepository(session).delete_stale(
                token_cutoff, token_cutoff - timedelta(days=ctx.settings.refresh_token_ttl_days)
            ),
            "action_tokens": await ActionTokenRepository(session).delete_stale(token_cutoff),
            "email_signups": await EmailSignupRepository(session).delete_stale(token_cutoff),
            "device_authorizations": await DeviceAuthorizationRepository(session).delete_stale(token_cutoff),
            "invites": await InviteRepository(session).delete_stale(invite_cutoff),
            "web_pages": await delete_stale_pages(session, at - KEEP_PAGES_FOR),
            # Worker-mode coding runs use queue-state reconciliation. Age alone
            # cannot prove an external push or PR creation failed.
            "cut_off_coding_runs": await end_cut_off_runs(session, ctx.settings)
            if ctx.settings.jobs != "worker" else 0,
            "github_deliveries": await delete_stale_deliveries(session, token_cutoff),
            "github_import_previews": await cleanup_import_previews(session, at),
            "admin_events": await delete_older(session, at - ADMIN_TRAIL_RETENTION),
        }
        await session.commit()
        if ctx.checkouts is not None:
            deleted["checkouts"] = await CodeService(session, ctx.checkouts).prune()
    if queued:
        logger.info("cleanup queued the follow-ups of %d GitHub deliveries that GitHub never redelivered", queued)
    if any(deleted.values()):
        logger.info("cleanup deleted %s", ", ".join(f"{n} {name}" for name, n in deleted.items() if n))
    return deleted


async def sync_repository(ctx: JobContext, *, project_id: str) -> None:
    """Check out a connected repo's default branch afresh for agents to read (after it's
    connected, and after each push). A failure is recorded on the repo, not retried: the next
    push or agent run tries again."""
    if ctx.checkouts is None:
        return
    async with ctx.session_factory() as session:
        sha = await CodeService(session, ctx.checkouts).sync(uuid.UUID(project_id))
        project = await session.get(Project, uuid.UUID(project_id)) if sha else None
        if project is not None:
            try:  # the new commit's inventory: what the repository's knowledge has to cover now
                await RepoKnowledgeService(session, ctx.checkouts).snapshot(project)
            except Exception:
                logger.warning("couldn't take %s's inventory", project_id, exc_info=True)


async def run_coding(
    ctx: JobContext, *, run_id: str, workspace_id: str | None = None, dispatch_id: str | None = None,
) -> None:
    """An approved coding run: the agent in a sandbox, then the branch and the PR. Never retried
    (it may have pushed); it records its own failure."""
    operation = None
    if dispatch_id is not None:
        if workspace_id is None:
            raise ValueError("A durable coding job requires its workspace")
        operation = await load_operation(
            ctx.session_factory, workspace_id=uuid.UUID(workspace_id),
            dispatch_id=uuid.UUID(dispatch_id), run_id=uuid.UUID(run_id), kind="coding",
        )
        if operation is None:
            return
    if ctx.coding is None:
        async with ctx.session_factory() as session:
            query = select(CodingRun).where(CodingRun.id == uuid.UUID(run_id))
            if operation is not None:
                query = query.where(CodingRun.workspace_id == operation.workspace_id)
            run = await session.scalar(query.with_for_update())
            if (
                run is not None and run.status is CodingRunStatus.QUEUED
                and await accept_operation(session, run, operation)
            ):
                run.status, run.error = CodingRunStatus.FAILED, "Coding runs aren't executed on this server"
                run.finished_at = datetime.now(UTC)
                await session.commit()
        return
    try:
        if operation is None:
            await ctx.coding.execute(uuid.UUID(run_id))
        else:
            await ctx.coding.execute(uuid.UUID(run_id), operation=operation)
    finally:
        # What the person sent while Kai worked: steers the turn didn't take, and queued messages, as its next turn.
        try:
            await deliver_for_job(ctx, uuid.UUID(run_id))
        except Exception:
            logger.exception("coding run %s: messages sent while it worked weren't delivered", run_id)


async def deliver_coding_inputs(ctx: JobContext) -> int:
    """Messages people sent coding sessions while Kai worked, whose turn has ended however it ended (a cloud turn's
    job, a local runner's report, a rejected turn or discarded changes): local mode's sweep, as the worker's."""
    return await deliver_for_job(ctx)


async def run_automations(ctx: JobContext) -> dict[str, int]:
    """Start the automations whose events happened or whose schedule came round. Every minute
    (the worker's cron, or a loop in the API in local mode)."""
    if ctx.runner is None:
        return {}
    async with ctx.session_factory() as session:
        done = await AutomationService(
            session, ctx.runner, workspace_daily_runs=ctx.settings.automation_daily_runs,
            workspace_daily_tokens=ctx.settings.automation_daily_tokens
        ).run_due()
        # Runs whose person asked to continue once their model's limit reset.
        done["continued"] = await continue_due_runs(session, ctx.runner)
    from .modules.intelligence.agents.chat_inputs import deliver_queued
    done["chat_queued"] = await deliver_queued(ctx.session_factory, ctx.runner)
    if done.get("fired") or done.get("skipped") or done.get("continued") or done.get("chat_queued"):
        logger.info("automations: %s", done)
    return done


async def email_notifications(ctx: JobContext) -> dict[str, int]:
    """Email new notifications to people who want them as they happen, and the daily digests
    from 08:00 UTC. Every minute (the worker's cron, or a loop in the API in local mode)."""
    async with ctx.session_factory() as session:
        emails = NotificationEmails(session, ctx.email, ctx.settings.app_url)
        done = await emails.send_due()
        done["digests"] = await emails.send_digests()
    if done["emails"] or done["digests"]:
        logger.info("notification emails: %s", done)
    return done


async def check_operator_alerts(ctx: JobContext) -> dict[str, int]:
    """Email the operators when the deployment needs attention, and when it clears (modules/admin/alerts.py).
    Runs in the worker every `alert_interval_minutes`, or a loop in the API in local mode."""
    from .modules.operations.admin.alerts import (
        evaluate,  # imported here: the admin console's reads pull in most models
    )

    done = await evaluate(ctx, getattr(ctx.jobs, "redis", None))
    if done["opened"] or done["cleared"]:
        logger.info("operator alerts: %s", done)
    return done


async def convert_document(ctx: JobContext, *, document_id: str) -> None:
    """An uploaded document's markdown, made outside the request (big PDFs take a while)."""
    if ctx.storage is None:
        raise RuntimeError("File storage isn't configured")  # retried; the API refuses uploads anyway
    async with ctx.session_factory() as session:
        await DocumentService(session, ctx.storage).convert(uuid.UUID(document_id))


async def send_magic_link(ctx: JobContext, *, email: str, next_path: str | None = None) -> None:
    """Like password resets: the lookup happens here, so the response can't reveal accounts."""
    async with ctx.session_factory() as session:
        await AuthService(session, ctx.settings, ctx.email).send_magic_link(email, next_path=next_path)


async def index_knowledge(ctx: JobContext, *, project_id: str | None = None) -> int:
    """Bring the search index up to date: re-chunk changed documents and issues and embed what
    has no vector yet, for one project or every project that's behind. Runs every minute (the
    worker's cron, or a loop in the API in local mode); searches keep keyword results current
    themselves, so this mostly adds the vectors."""
    done = 0
    async with ctx.session_factory() as session:
        index = KnowledgeIndex(session, ctx.embedder)
        ids = [uuid.UUID(project_id)] if project_id else await index.stale_projects()
        for pid in ids:
            project = await session.get(Project, pid)
            if project is None:
                continue
            await index.sync(project)
            done += await index.embed_pending(project)
    return done



async def discard_coding_sandbox(ctx: JobContext, *, handle: dict) -> None:
    """Delete a session's sleeping cloud sandbox (its session was closed or deleted, or someone deleted
    the sandbox). The worker's sweep catches what this misses."""
    sandbox = getattr(ctx.coding, "sandbox", None) if ctx.coding is not None else None
    if sandbox is not None and hasattr(sandbox, "discard"):
        await sandbox.discard(handle)

async def refresh_model_efforts(ctx: JobContext, *, user_id: str, provider: str) -> bool:
    """The effort levels a person's key can use, from its provider's models list (core/model_effort.py)."""
    from dotrix_backend.core.crypto import Secrets
    from dotrix_backend.modules.intelligence.model_keys.service import PersonalKeys

    async with ctx.session_factory() as session:
        return await PersonalKeys(session, Secrets.from_settings(ctx.settings)).refresh_efforts(uuid.UUID(user_id), provider)


JOBS: dict[str, JobFunction] = {
    "refresh_model_efforts": refresh_model_efforts,
    "deliver_coding_inputs": deliver_coding_inputs,
    "discard_coding_sandbox": discard_coding_sandbox,
    "send_email": send_email,
    "send_password_reset": send_password_reset,
    "send_magic_link": send_magic_link,
    "cleanup_expired": cleanup_expired,
    "convert_document": convert_document,
    "index_knowledge": index_knowledge,
    "sync_repository": sync_repository,
    "run_automations": run_automations,
    "run_coding": run_coding,
    "post_coding_review": post_coding_review,
    "triage_ci": triage_ci,
    "email_notifications": email_notifications,
    "check_operator_alerts": check_operator_alerts,
}
