"""A coding session as it changes, for server-sent events.

Kai's events are written to the database by whoever codes the turn (a worker, or a person's own
runner through the API), so the stream reads them from there: a cheap look at the session's turns
a couple of times a second, and the turns in full only when something moved. Every read checks
again that the session is still the reader's to see. Between those looks, the working turn's message
as Kai writes it (`live.py`), which whoever codes the turn keeps outside the database.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dotrix_backend.core.errors import NotFound
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess

from .live import LiveReplies
from .models import CodingRun, CodingRunStatus
from .service import CodingService

POLL_SECONDS = 0.5
LIVE_POLL_SECONDS = 0.15  # the working turn's message as it's written (`live.py`), between those
PING_SECONDS = 15.0
# Whatever the cheap look misses (a field it doesn't watch) is sent by this time.
REFRESH_SECONDS = 10.0
# A connection ends after this long; the client opens another, and its access is checked afresh.
LIFETIME_SECONDS = 600.0

# Turns that can still change by themselves or wait on a person: the stream stays open for them.
OPEN = frozenset({
    CodingRunStatus.AWAITING_APPROVAL, CodingRunStatus.QUEUED, CodingRunStatus.RUNNING,
    CodingRunStatus.CHANGES_READY,
})


async def follow_session(
    factory: async_sessionmaker[AsyncSession], service: Callable[[AsyncSession], CodingService],
    access: ProjectAccess, session_id: uuid.UUID, *, poll: float = POLL_SECONDS, lifetime: float = LIFETIME_SECONDS,
    live: LiveReplies | None = None, live_poll: float = LIVE_POLL_SECONDS,
) -> AsyncIterator[tuple[str, Any]]:
    """`("turns", turns)` first and whenever the session changed, `("live", {"run_id", "text"})` as the
    working turn's message is written (`live.py`; `text` empty once it's recorded), `("ping", None)` while
    it's quiet, and `("end", None)` once no turn waits or works (or it's no longer the reader's)."""
    seen: tuple[object, ...] | None = None
    started = sent = read = time.monotonic()
    shown: dict[uuid.UUID, str] = {}  # each working turn's live text as last sent
    while True:
        async with factory() as session:
            rows = (await session.execute(
                select(CodingRun.id, CodingRun.status, CodingRun.event_count, CodingRun.commit_sha, CodingRun.pr_number,
                       CodingRun.pr_state, CodingRun.ci_state, CodingRun.review_run_id, CodingRun.finished_at)
                .where(CodingRun.project_id == access.project.id, CodingRun.session_id == session_id)
                .order_by(CodingRun.turn)
            )).all()
            mark = tuple(tuple(row) for row in rows)
            now = time.monotonic()
            if mark != seen or now - read >= REFRESH_SECONDS:
                try:
                    turns = await service(session).session_turns(access, session_id)
                except NotFound:
                    yield "end", None
                    return
                seen, sent, read = mark, now, now
                yield "turns", turns
        if not any(row.status in OPEN for row in rows):
            yield "end", None
            return
        if time.monotonic() - started >= lifetime:
            return
        working = [row.id for row in rows if row.status is CodingRunStatus.RUNNING]
        for gone in set(shown) - set(working):
            del shown[gone]
        # Between looks at the database: the working turn's message as it's written, more often.
        until = time.monotonic() + poll
        while True:
            if live is not None:
                for run_id in working:
                    try:
                        text = await live.get(run_id) or ""
                    except Exception:  # best effort: the recorded message still comes with the turns
                        text = shown.get(run_id, "")
                    if text != shown.get(run_id, ""):
                        shown[run_id] = text
                        sent = time.monotonic()
                        yield "live", {"run_id": str(run_id), "text": text}
            left = until - time.monotonic()
            if left <= 0:
                break
            await asyncio.sleep(min(left, live_poll) if live is not None and working else left)
        if time.monotonic() - sent >= PING_SECONDS:
            sent = time.monotonic()
            yield "ping", None
