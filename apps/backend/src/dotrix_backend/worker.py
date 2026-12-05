"""The background worker: `python -m dotrix_backend.worker` (`pnpm dev:worker`).

Executes what the API enqueues when DOTRIX_JOBS=worker (arq on Redis): agent runs, and the
jobs in `dotrix_backend.jobs` (emails, password-reset requests). Work survives API restarts.
If the worker stops mid-run, the run is retried and continues from its last checkpoint; a
job that fails is retried with backoff. Stop (from the API) aborts a run. Run as many
workers as you like: each job goes to one of them.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from typing import Any

from arq import cron, func
from arq.worker import Function, Retry, run_worker
from sqlalchemy.ext.asyncio import AsyncSession

from .api import wiring as _wiring  # noqa: F401
from .core.crypto import Secrets
from .core.email import build_email_sender
from .core.jobs import QUEUE_NAME, JobContext, JobFunction, QueuedJobs
from .core.logging import configure_logging
from .core.operations import ObservedEmailSender, Operations
from .core.redis import redis_connection_settings
from .core.settings import get_settings
from .core.storage import build_storage
from .db.session import create_engine, create_sessionmaker
from .jobs import (
    JOBS,
    check_operator_alerts,
    cleanup_expired,
    email_notifications,
    index_knowledge,
    run_automations,
)
from .modules.execution.coding.inputs import deliver_for_job
from .modules.execution.coding.models import CodingRun
from .modules.execution.coding.recovery import recover_uncertain_runs
from .modules.execution.coding.runner import build_coding_worker, needs_worker
from .modules.execution.coordinator import RunCoordinator
from .modules.execution.service import load_operation
from .modules.intelligence.agents.checkpoints import open_checkpointer
from .modules.intelligence.agents.llm import settings_model_factory
from .modules.intelligence.agents.queue import RunQueue
from .modules.intelligence.agents.runner import AgentRunner
from .modules.intelligence.agents.streams import RedisRunStreams
from .modules.intelligence.research.service import build_web_research
from .modules.knowledge.code.checkouts import build_checkouts
from .modules.knowledge.search.embeddings import build_embedder

logger = logging.getLogger(__name__)

RUN_TIMEOUT_SECONDS = 60 * 60  # an agent run can take a while (research, many approvals' worth of work)
RUN_MAX_TRIES = 3  # a run cut off by a worker restart is retried from its last checkpoint
JOB_TIMEOUT = 60
CODING_TIMEOUT_SECONDS = 4 * 60 * 60 + 30 * 60  # the longest coding_timeout_minutes, plus setting up and pushing
JOB_MAX_TRIES = 5  # e.g. the email provider is briefly down: retried after 10s, 20s, 30s, 40s


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    stack = ctx["stack"] = AsyncExitStack()
    engine = ctx["engine"] = create_engine(settings.database_url, echo=settings.database_echo)
    redis = ctx["redis"]
    operations = ctx["operations"] = Operations(redis)
    ctx["deployment_revision"] = settings.deployment_revision
    sessionmaker = create_sessionmaker(engine)
    embedder = build_embedder(settings)
    checkouts = build_checkouts(settings)
    checkpointer = await open_checkpointer(settings.database_url, stack)
    # Jobs that start runs (automations) queue them, as the API does, rather than running them
    # inside a job that has to finish within a minute.
    dispatcher = AgentRunner(
        session_factory=sessionmaker, checkpointer=checkpointer, model_factory=settings_model_factory(settings),
        queue=RunQueue(redis), secrets=Secrets.from_settings(settings),
    )
    storage = build_storage(settings)
    email = build_email_sender(settings)
    if settings.email_backend != "console":
        email = ObservedEmailSender(email, operations)
    ctx["jobs"] = JobContext(
        sessionmaker, settings, email, storage, embedder, checkouts,
        runner=dispatcher, coding=build_coding_worker(settings, sessionmaker, dispatcher, storage, redis),
        jobs=QueuedJobs(redis, session_factory=sessionmaker),
    )
    runs = RunQueue(redis)
    ctx["runner"] = AgentRunner(
        session_factory=sessionmaker,
        checkpointer=checkpointer,
        model_factory=settings_model_factory(settings),
        embedder=embedder,
        web=build_web_research(settings),
        checkouts=checkouts,
        summarize_after_tokens=settings.summarize_after_tokens,
        unattended_limits=(settings.unattended_changes_per_run, settings.unattended_changes_per_day),
        secrets=Secrets.from_settings(settings),
        settings=settings,
        inline=True,  # this process executes the runs
        stop_reasons=runs,
        outbox=runs,  # follow-ups it delivers are dispatched like the API's runs
        streams=RedisRunStreams(redis, operations=operations),
    )
    # A coding run asked for from a conversation that starts at once: dispatched like any other.
    ctx["runner"].jobs = QueuedJobs(redis, session_factory=sessionmaker)
    # What this process costs to run, for the admin console's Resources page (core/process_stats.py).
    from .core.process_stats import ProcessStats

    stats = ctx["process_stats"] = ProcessStats("worker", settings.deployment_revision)
    stats.ready()
    ctx["process_stats_task"] = asyncio.create_task(stats.run(redis))
    logger.info("worker ready (queue %s)", QUEUE_NAME)


async def shutdown(ctx: dict[str, Any]) -> None:
    if task := ctx.get("process_stats_task"):
        task.cancel()
        await ctx["process_stats"].withdraw(ctx["redis"])
    await ctx["stack"].aclose()
    await ctx["engine"].dispose()


async def run_agent(
    ctx: dict[str, Any], run_id: str, payload: dict[str, Any] | None = None, *,
    workspace_id: str | None = None, dispatch_id: str | None = None,
) -> None:
    runner: AgentRunner = ctx["runner"]
    if dispatch_id is None:
        if payload is None:
            raise ValueError("A legacy agent job requires a payload")
        queue = runner.outbox or RunQueue(ctx["redis"])
        await RunCoordinator.adopt_queued_job(runner.session_factory, queue, uuid.UUID(run_id), "agent", payload)
        return
    if workspace_id is None:
        raise ValueError("A durable agent job requires its workspace")
    operation = await load_operation(
        runner.session_factory, workspace_id=uuid.UUID(workspace_id),
        dispatch_id=uuid.UUID(dispatch_id), run_id=uuid.UUID(run_id), kind="agent",
    )
    if operation is not None:
        await runner.execute(
            operation.run_id, operation.payload, operation=operation,
            retry_operation=ctx.get("job_try", 1) > 1,
        )


def job_function(name: str, job: JobFunction, backoff_seconds: float = 10) -> Function:
    async def run(ctx: dict[str, Any], **kwargs: Any) -> None:
        try:
            await job(ctx["jobs"], **kwargs)
        except Exception as exc:
            tries = ctx.get("job_try", 1)
            if tries >= JOB_MAX_TRIES:
                raise
            if name in {"send_email", "send_password_reset"} and (operations := ctx.get("operations")):
                await operations.count("email_retry")
            logger.warning("job %s failed (try %s), retrying: %s", name, tries, exc)
            raise Retry(defer=backoff_seconds * tries) from exc

    return func(run, name=name, timeout=JOB_TIMEOUT, max_tries=JOB_MAX_TRIES)


async def coding_run(
    ctx: dict[str, Any], *, run_id: str, workspace_id: str | None = None, dispatch_id: str | None = None,
) -> None:
    if dispatch_id is None:
        await RunCoordinator.adopt_queued_job(
            ctx["jobs"].session_factory, RunQueue(ctx["redis"]), uuid.UUID(run_id), "coding", {},
        )
        return
    await JOBS["run_coding"](
        ctx["jobs"], run_id=run_id, workspace_id=workspace_id, dispatch_id=dispatch_id,
    )


async def dispatch_runs(ctx: dict[str, Any]) -> None:
    """Recover committed intent whose queue publication/acceptance was interrupted, and agent runs
    whose worker stopped (their lease lapsed): they go on from their last checkpoint."""
    runner: AgentRunner = ctx["runner"]
    if operations := ctx.get("operations"):
        await operations.heartbeat(ctx.get("deployment_revision"))
    from .modules.intelligence.agents.coding_outcomes import sweep_team
    await sweep_team(runner)
    queue = RunQueue(ctx["redis"])
    await RunCoordinator.reconcile_agent_tick(runner.session_factory, queue, operations=ctx.get("operations"))
    # Messages people sent coding sessions while Kai worked, whose turn ended (here or on another worker).
    await deliver_for_job(ctx["jobs"])


async def reconcile_coding_runs(ctx: dict[str, Any]) -> None:
    """Surface coding runs whose worker ended without a result (its queue job ended, or its lease ran
    out), then settle each from what GitHub shows, once; the rest wait for a person's Recover."""
    runner: AgentRunner = ctx["runner"]
    queue = RunQueue(ctx["redis"])
    await RunCoordinator.reconcile_coding_tick(runner.session_factory, queue, operations=ctx.get("operations"))
    coding = ctx["jobs"].coding
    if coding is not None and coding.app is not None:
        async def requeue(session: AsyncSession, run: CodingRun) -> None:
            if needs_worker(run):  # a local turn waits for its runner to claim it again
                RunCoordinator.prepare_dispatch(session, run, {}, queue_name=queue.queue_name)  # the dispatch sweep publishes it

        await recover_uncertain_runs(runner.session_factory, coding.app, coding.settings, requeue)


async def sandboxes(ctx: dict[str, Any]) -> None:
    """Delete coding sandboxes asleep too long or of closed sessions, and what nothing refers to any more
    (Docker Cloud; a no-op for sandboxes that don't sleep)."""
    coding = ctx["jobs"].coding
    if coding is not None:
        await coding.sweep_sandboxes()


async def cleanup(ctx: dict[str, Any]) -> None:
    await cleanup_expired(ctx["jobs"])


async def index(ctx: dict[str, Any]) -> None:
    await index_knowledge(ctx["jobs"])


async def automations(ctx: dict[str, Any]) -> None:
    await run_automations(ctx["jobs"])


async def emails(ctx: dict[str, Any]) -> None:
    await email_notifications(ctx["jobs"])


async def alerts(ctx: dict[str, Any]) -> None:
    """The operator alerts, every `alert_interval_minutes` (the cron runs each minute; arq's cron entries
    can't read settings when the class is defined)."""
    jobs = ctx["jobs"]
    if datetime.now(UTC).minute % jobs.settings.alert_interval_minutes == 0:
        await check_operator_alerts(jobs)


class WorkerSettings:
    functions = [
        func(run_agent, timeout=RUN_TIMEOUT_SECONDS, max_tries=RUN_MAX_TRIES),
        *(job_function(name, job) for name, job in JOBS.items() if name != "run_coding"),
        # A coding run takes as long as the agent does, and is never retried (it may have pushed).
        func(coding_run, name="run_coding", timeout=CODING_TIMEOUT_SECONDS, max_tries=1),
    ]
    # Hourly; arq gives each run a unique job ID, so with several workers only one does it.
    # The search index every minute (only what changed is re-chunked or embedded).
    cron_jobs = [
        cron(dispatch_runs, second={0, 15, 30, 45}, run_at_startup=True),
        cron(reconcile_coding_runs, second={5}, run_at_startup=True),
        cron(cleanup, minute={17}, run_at_startup=True),
        cron(sandboxes, minute=set(range(3, 60, 10)), timeout=5 * 60),
        cron(index, run_at_startup=True, timeout=10 * 60),
        cron(automations, timeout=2 * 60),
        cron(emails, timeout=2 * 60),
        cron(alerts, timeout=2 * 60),
    ]
    queue_name = QUEUE_NAME
    on_startup = startup
    on_shutdown = shutdown
    allow_abort_jobs = True
    # redis_settings is passed in main(): reading settings at import would need a full environment.


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        # arq's job log lines use arrows and bullets that Windows' console codepage can't encode.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
    if sys.platform == "win32":
        # psycopg (the Postgres checkpointer) can't run on Windows' default Proactor loop.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    run_worker(WorkerSettings, redis_settings=redis_connection_settings(get_settings()))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
