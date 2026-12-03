from __future__ import annotations

import asyncio
import dataclasses
import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from arq import create_pool
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Routers may construct ORM aliases; register all relationship targets first.
from .db import models as _models  # noqa: F401

# isort: split

from .api import health, v1
from .api import wiring as _wiring  # noqa: F401
from .core.crypto import Secrets
from .core.email import build_email_sender
from .core.errors import register_exception_handlers
from .core.jobs import InlineJobs, JobContext, LocalJobs, QueuedEmailSender, QueuedJobs
from .core.logging import configure_logging
from .core.middleware import RequestContextMiddleware
from .core.openapi import install_openapi, operation_id
from .core.ratelimit import build_rate_limiter
from .core.redis import redis_connection_settings
from .core.settings import Settings, get_settings
from .core.storage import build_storage
from .db.session import create_engine, create_sessionmaker
from .jobs import (
    AUTOMATIONS_INTERVAL_SECONDS,
    CLEANUP_INTERVAL_SECONDS,
    CODING_INPUTS_INTERVAL_SECONDS,
    EMAIL_INTERVAL_SECONDS,
    INDEX_INTERVAL_SECONDS,
    JOBS,
)
from .modules.execution.coding.runner import build_coding_worker, end_cut_off_runs
from .modules.identity.web import router as web_session
from .modules.intelligence.agents.checkpoints import open_checkpointer
from .modules.intelligence.agents.llm import settings_model_factory
from .modules.intelligence.agents.queue import RunQueue
from .modules.intelligence.agents.runner import AgentRunner, mark_interrupted_runs
from .modules.intelligence.agents.streams import RedisRunStreams
from .modules.intelligence.research.service import build_web_research
from .modules.knowledge.code.checkouts import build_checkouts
from .modules.knowledge.documents.service import mark_interrupted_conversions
from .modules.knowledge.search.embeddings import build_embedder
from .modules.operations.admin.growth import GrowthMetrics

API_VERSION = "0.4.0"
logger = logging.getLogger(__name__)


async def _every(jobs: LocalJobs, name: str, seconds: float) -> None:
    """Run a job, wait, run it again: one at a time, however long a run takes."""
    while True:
        await jobs.run(name)  # logs its own failures
        await asyncio.sleep(seconds)


def _log_sign_in_options(settings: Settings) -> None:
    """Say at startup whether "Continue with GitHub" is offered, and why not."""
    has_id, has_secret = bool(settings.github_client_id), bool(settings.github_client_secret)
    if has_id and has_secret:
        logger.info("GitHub sign-in is on (client id %s)", settings.github_client_id)
    elif has_id or has_secret:
        missing = "DOTRIX_GITHUB_CLIENT_SECRET" if has_id else "DOTRIX_GITHUB_CLIENT_ID"
        logger.warning("GitHub sign-in is off: %s is missing from .env", missing)
    else:
        logger.info("GitHub sign-in is off: set DOTRIX_GITHUB_CLIENT_ID and DOTRIX_GITHUB_CLIENT_SECRET in .env")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    email_sender = build_email_sender(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        _log_sign_in_options(settings)
        engine = create_engine(settings.database_url, echo=settings.database_echo)
        app.state.engine = engine
        app.state.sessionmaker = sessionmaker = create_sessionmaker(engine)
        async with AsyncExitStack() as stack:
            redis = None
            if settings.jobs == "worker" or settings.rate_limits == "redis":
                redis = await create_pool(redis_connection_settings(settings))
                stack.push_async_callback(redis.aclose)
            app.state.redis = redis
            app.state.rate_limiter = build_rate_limiter(settings, redis)
            job_context = JobContext(
                sessionmaker, settings, email_sender, app.state.storage, app.state.embedder,
                app.state.checkouts,
            )
            queue, streams, local_jobs = None, None, None
            if settings.jobs == "worker":
                # Work executes in the worker; the API enqueues it and serves run streams.
                queue, streams = RunQueue(redis), RedisRunStreams(redis)
                app.state.jobs = QueuedJobs(redis, session_factory=sessionmaker)
            else:
                # Runs execute in this process, so any cut off by the last shutdown are over.
                await mark_interrupted_runs(sessionmaker)
                await mark_interrupted_conversions(sessionmaker)
                async with sessionmaker() as session:
                    await end_cut_off_runs(session, settings, everything=True)
                if settings.jobs == "inline":
                    app.state.jobs = InlineJobs(job_context, JOBS)
                else:
                    app.state.jobs = local_jobs = LocalJobs(job_context, JOBS)
            app.state.email_sender = QueuedEmailSender(app.state.jobs)
            app.state.runner = runner = AgentRunner(
                session_factory=sessionmaker,
                checkpointer=await open_checkpointer(settings.database_url, stack),
                model_factory=settings_model_factory(settings),
                embedder=app.state.embedder,
                web=build_web_research(settings),
                checkouts=app.state.checkouts,
                summarize_after_tokens=settings.summarize_after_tokens,
                unattended_limits=(settings.unattended_changes_per_run, settings.unattended_changes_per_day),
                secrets=app.state.secrets,
                settings=settings,
                inline=settings.jobs == "inline",
                queue=queue,
                streams=streams,
            )
            runner.jobs = app.state.jobs
            if isinstance(app.state.jobs, InlineJobs | LocalJobs):
                # Jobs that start agent runs (automations, the Reviewer after a coding run) need the
                # runner, made just above.
                app.state.jobs.ctx = dataclasses.replace(
                    job_context, runner=runner, jobs=app.state.jobs, coding=build_coding_worker(settings, sessionmaker, runner, app.state.storage, app.state.redis)
                )
            loops: list[asyncio.Task[None]] = []
            # What this process costs to run, for the admin console's Resources page (core/process_stats.py).
            from .core.process_stats import ProcessStats

            app.state.process_stats = stats = ProcessStats("api", settings.deployment_revision)
            stats.ready()
            if redis is not None:
                loops.append(asyncio.create_task(stats.run(redis)))
            if local_jobs is not None:
                # No worker (and so no cron) in local mode: clean up hourly and keep the search
                # index current from here.
                loops += [
                    asyncio.create_task(_every(local_jobs, "cleanup_expired", CLEANUP_INTERVAL_SECONDS)),
                    asyncio.create_task(_every(local_jobs, "index_knowledge", INDEX_INTERVAL_SECONDS)),
                    asyncio.create_task(_every(local_jobs, "run_automations", AUTOMATIONS_INTERVAL_SECONDS)),
                    # What people sent coding sessions while Kai worked, once the turn ended (the worker sweeps too).
                    asyncio.create_task(_every(local_jobs, "deliver_coding_inputs", CODING_INPUTS_INTERVAL_SECONDS)),
                    asyncio.create_task(_every(local_jobs, "email_notifications", EMAIL_INTERVAL_SECONDS)),
                    asyncio.create_task(_every(local_jobs, "check_operator_alerts", settings.alert_interval_minutes * 60)),
                ]
            yield
            for loop in loops:
                loop.cancel()
            if redis is not None:
                await stats.withdraw(redis)
            await runner.shutdown()
            if local_jobs is not None:
                await local_jobs.drain()
        await engine.dispose()

    docs = settings.docs_enabled
    app = FastAPI(
        title="dotrix API",
        version=API_VERSION,
        lifespan=lifespan,
        generate_unique_id_function=operation_id,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
    )
    install_openapi(app, API_VERSION)
    app.state.settings = settings
    app.state.growth_metrics = GrowthMetrics(settings)
    # Reads and writes Team workspaces' own model provider keys (encrypted at rest).
    app.state.secrets = Secrets.from_settings(settings)
    # Replaced in lifespan by a sender that queues each email as a job; until then (and in
    # tests that don't run the lifespan) emails go straight to the provider.
    app.state.email_sender = email_sender
    if settings.e2e_models:
        app.state.e2e_email_sender = email_sender
    app.state.rate_limiter = build_rate_limiter(settings, None)
    app.state.redis = None  # the lifespan sets the pool when worker mode or Redis rate limits need one
    app.state.process_stats = None  # the lifespan's sampler of this process (core/process_stats.py)
    app.state.storage = build_storage(settings)
    app.state.embedder = build_embedder(settings)
    # Checkouts of connected repos: kept where agents run (here in local mode, else the worker).
    app.state.checkouts = build_checkouts(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    # Added last so it is outermost: request ID covers CORS and 500s.
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(v1.router)
    app.include_router(web_session.router)
    return app

