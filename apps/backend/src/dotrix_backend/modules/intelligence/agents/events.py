"""A run's events, kept: the steps it took, its reply as written, and each step's outcome.

The live stream (streams.py) is best effort: in-process, or through Redis with keys that
expire, and gone with the worker that wrote it. These rows are what's durable. The runner
records them as it streams (`RecordingStream`: text coalesced to about a second's worth, each
activity, a `step` marker whenever an attempt at a step begins, its `status` when it ends), so:
- a client that reconnects gets the current step's text even when the live stream is gone
  (the API restarted, Redis lost it, the worker died and the run is being resumed);
- `GET .../runs/{id}/events?after=<seq>` reads them a page at a time, from where a client was;
- the steps stay readable after the run (what the agents did, in order).
Recording never fails a run: a write that doesn't work is logged and skipped.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, delete, func, insert, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from uuid_utils.compat import uuid7

from .activity import WRITING
from .models import AgentRun, AgentRunEvent, RunEventKind, RunStatus
from .storage_backend import SessionFactory
from .streams import Stream, Streams

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 1.0
FLUSH_CHARS = 2_000
KEEP_EVENTS = 2_000  # a run's latest; older ones are pruned when a step ends
PAGE_MAX = 500
POLL_SECONDS = 1.0
HEARTBEAT_SECONDS = 15.0
ACTIVE = (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.WAITING_CHILDREN)


async def add_event(
    session: AsyncSession, run: AgentRun, kind: RunEventKind, data: dict[str, Any], *, attempt: int | None = None,
) -> int:
    """Add an event in the caller's transaction (its seq the run's next)."""
    seq = select(func.coalesce(func.max(AgentRunEvent.seq), 0) + 1).where(
        AgentRunEvent.run_id == run.id).scalar_subquery()
    result = await session.execute(insert(AgentRunEvent).values(
        id=uuid7(), workspace_id=run.workspace_id, run_id=run.id, seq=seq,
        attempt=run.lease_token if attempt is None else attempt, kind=kind, data=data,
        created_at=datetime.now(UTC),
    ).returning(AgentRunEvent.seq))
    return result.scalar_one()


class RunRecorder:
    """Writes one run's events in their own transactions (never the run's)."""

    def __init__(self, session_factory: SessionFactory, workspace_id: uuid.UUID, run_id: uuid.UUID, attempt: int) -> None:
        self.session_factory, self.workspace_id, self.run_id, self.attempt = session_factory, workspace_id, run_id, attempt
        self._write_lock = asyncio.Lock()

    async def write(self, kind: RunEventKind, data: dict[str, Any], *, tool: bool = False) -> int | None:
        # One turn can report several parallel reads at once. Allocate their sequence
        # numbers and commit one at a time so they don't exhaust the conflict retries.
        # This orders recording, not the read operations themselves.
        async with self._write_lock:
            return await self._write(kind, data, tool=tool)

    async def _write(self, kind: RunEventKind, data: dict[str, Any], *, tool: bool = False) -> int | None:
        for _ in range(3):  # a concurrent writer (a fenced-off attempt) may take the same seq
            try:
                async with self.session_factory() as session:
                    query = select(AgentRun).where(
                        AgentRun.workspace_id == self.workspace_id, AgentRun.id == self.run_id)
                    # Fence tool writes against lease updates without conflicting with the
                    # foreign-key key-share locks taken by concurrent event inserts.
                    run = await session.scalar(query.with_for_update(key_share=True) if tool else query)
                    if run is None or (tool and run.lease_token != self.attempt):
                        return None
                    seq = await add_event(session, run, kind, data, attempt=self.attempt)
                    await session.commit()
                    return seq
            except IntegrityError:
                continue
            except Exception:
                logger.warning("agent run %s: couldn't record a %s event", self.run_id, kind, exc_info=True)
                return None
        logger.warning("agent run %s: couldn't allocate a sequence for a %s event", self.run_id, kind)
        return None

    async def prune(self) -> None:
        try:
            async with self.session_factory() as session:
                last = await session.scalar(select(func.max(AgentRunEvent.seq)).where(
                    AgentRunEvent.workspace_id == self.workspace_id, AgentRunEvent.run_id == self.run_id))
                if last and last > KEEP_EVENTS:
                    await session.execute(delete(AgentRunEvent).where(
                        AgentRunEvent.workspace_id == self.workspace_id, AgentRunEvent.run_id == self.run_id,
                        AgentRunEvent.seq <= last - KEEP_EVENTS))
                    await session.commit()
        except Exception:
            logger.warning("agent run %s: couldn't prune its events", self.run_id, exc_info=True)


class RecordingStream:
    """The live stream, with every piece also kept (text coalesced)."""

    def __init__(self, inner: Stream, recorder: RunRecorder) -> None:
        self.inner, self.recorder = inner, recorder
        self._text: list[str] = []
        self._thinking: list[str] = []
        self._since = time.monotonic()
        self._flusher: asyncio.Task[None] | None = None

    async def begin(self, data: dict[str, Any]) -> None:
        await self.recorder.write(RunEventKind.STEP, data)
        self._flusher = asyncio.create_task(self._flush_idle())

    async def publish(self, delta: str) -> None:
        await self.inner.publish(delta)
        if not delta:
            return
        if self._thinking:
            await self.flush()
        self._text.append(delta)
        if sum(map(len, self._text)) >= FLUSH_CHARS or time.monotonic() - self._since >= FLUSH_SECONDS:
            await self.flush()

    async def think(self, delta: str) -> None:
        await self.inner.think(delta)
        if not delta:
            return
        if self._text:  # keep the order: the reply so far, then this thought
            await self.flush()
        self._thinking.append(delta)
        if sum(map(len, self._thinking)) >= FLUSH_CHARS or time.monotonic() - self._since >= FLUSH_SECONDS:
            await self.flush()

    async def activity(self, label: str) -> None:
        await self.inner.activity(label)
        if label and label != WRITING:  # live only: the reply itself is what's kept
            await self.flush()
            await self.recorder.write(RunEventKind.ACTIVITY, {"label": label})

    async def tool_state(
        self,
        call_id: str,
        label: str,
        status: str,
        *,
        approval_id: str | None = None,
        receipt: dict[str, Any] | None = None,
    ) -> None:
        data: dict[str, Any] = {
            "activity_id": call_id,
            "tool_call_id": call_id,
            "label": label,
            "status": status,
        }
        if approval_id is not None:
            data["approval_id"] = approval_id
        if receipt is not None:
            data["receipt"] = receipt
        seq = await self.recorder.write(RunEventKind.ACTIVITY, data, tool=True)
        if seq is not None:
            try:
                await self.inner.tool(json.dumps({**data, "seq": seq}))
            except Exception:
                logger.warning("agent run %s: couldn't stream a saved tool event", self.recorder.run_id)

    async def flush(self) -> None:
        self._since = time.monotonic()
        if self._thinking:
            thought, self._thinking = "".join(self._thinking), []
            await self.recorder.write(RunEventKind.THINKING, {"text": thought})
        if not self._text:
            return
        text, self._text = "".join(self._text), []
        await self.recorder.write(RunEventKind.TEXT, {"text": text})

    async def close(self) -> None:
        if self._flusher is not None:
            self._flusher.cancel()
        await self.flush()
        await self.recorder.prune()

    async def _flush_idle(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_SECONDS)
            if (self._text or self._thinking) and time.monotonic() - self._since >= FLUSH_SECONDS:
                await self.flush()


def trace_event():
    """Only non-empty activity and thinking are shown in the reply's Steps panel."""
    event = AgentRunEvent
    return or_(
        and_(event.kind == RunEventKind.ACTIVITY, func.btrim(event.data["label"].astext) != ""),
        and_(event.kind == RunEventKind.THINKING, func.btrim(event.data["text"].astext) != ""),
    )


def has_kept_trace():
    return select(AgentRunEvent.id).where(
        AgentRunEvent.workspace_id == AgentRun.workspace_id,
        AgentRunEvent.run_id == AgentRun.id,
        trace_event(),
    ).correlate(AgentRun).exists()


async def events_after(
    session: AsyncSession, run: AgentRun, after: int, limit: int, *, trace_only: bool = False,
) -> list[AgentRunEvent]:
    events = select(AgentRunEvent).where(
        AgentRunEvent.workspace_id == run.workspace_id, AgentRunEvent.run_id == run.id, AgentRunEvent.seq > after,
    )
    if trace_only:
        events = events.where(trace_event())
    return list(await session.scalars(events.order_by(AgentRunEvent.seq).limit(min(limit, PAGE_MAX))))


async def current_step(session: AsyncSession, run: AgentRun) -> tuple[int, str, str | None, str]:
    """(last seq, the current step's text so far, its latest activity, its thinking so far), from the
    kept events."""
    start = await session.scalar(select(func.max(AgentRunEvent.seq)).where(
        AgentRunEvent.workspace_id == run.workspace_id, AgentRunEvent.run_id == run.id,
        AgentRunEvent.kind == RunEventKind.STEP)) or 0
    rows = list(await session.scalars(select(AgentRunEvent).where(
        AgentRunEvent.workspace_id == run.workspace_id, AgentRunEvent.run_id == run.id, AgentRunEvent.seq >= start,
    ).order_by(AgentRunEvent.seq)))
    text = "".join(r.data.get("text", "") for r in rows if r.kind is RunEventKind.TEXT)
    activity = next((r.data.get("label") for r in reversed(rows) if r.kind is RunEventKind.ACTIVITY
                     and "tool_call_id" not in r.data), None)
    thinking = "".join(r.data.get("text", "") for r in rows if r.kind is RunEventKind.THINKING)
    return (rows[-1].seq if rows else start), text, activity, thinking


async def _tool_history(session: AsyncSession, run: AgentRun, *, through: int | None = None) -> list[str]:
    query = select(AgentRunEvent).where(
        AgentRunEvent.run_id == run.id, AgentRunEvent.workspace_id == run.workspace_id,
        AgentRunEvent.kind == RunEventKind.ACTIVITY, AgentRunEvent.data["tool_call_id"].astext.is_not(None),
    )
    if through is not None:
        query = query.where(AgentRunEvent.seq <= through)
    rows = list(await session.scalars(query.order_by(AgentRunEvent.seq.desc()).limit(PAGE_MAX)))
    latest = {row.data["tool_call_id"]: row for row in reversed(rows)}
    return [json.dumps({**row.data, "seq": row.seq}) for row in latest.values()]


async def follow_kept(
    session_factory: SessionFactory, workspace_id: uuid.UUID, run_id: uuid.UUID, *,
    poll_seconds: float = POLL_SECONDS, until_live: Streams | None = None,
) -> AsyncIterator[tuple[str, str]]:
    """The stream's events from the kept rows, for when the live stream is gone but the run is
    still active (being resumed, or its worker's stream lost): ("text", the step so far), then
    ("delta" | "activity", …) as rows arrive, ("text", …) again when a new step starts over, and
    ("end", "") once the run isn't active. When the live stream becomes available, return the
    internal ("live", "") marker so the caller can follow it instead."""
    async with session_factory() as session:
        run = await session.scalar(select(AgentRun).where(AgentRun.workspace_id == workspace_id, AgentRun.id == run_id))
        if run is None:
            yield ("end", "")
            return
        seq, text, activity, thinking = await current_step(session, run)
        tools = await _tool_history(session, run, through=seq)
    yield ("text", text)
    for tool in tools:
        yield ("tool", tool)
    if thinking:
        yield ("thinking_text", thinking)
    if activity:
        yield ("activity", activity)
    quiet = 0.0
    while True:
        await asyncio.sleep(poll_seconds)
        if until_live is not None and await until_live.is_open(run_id):
            yield ("live", "")
            return
        async with session_factory() as session:
            run = await session.scalar(select(AgentRun).where(AgentRun.workspace_id == workspace_id, AgentRun.id == run_id))
            if run is None:
                break
            rows = await events_after(session, run, seq, PAGE_MAX)
            active = run.status in ACTIVE
        for row in rows:
            seq = row.seq
            if row.kind is RunEventKind.STEP:
                yield ("text", "")
            elif row.kind is RunEventKind.TEXT:
                yield ("delta", row.data.get("text", ""))
            elif row.kind is RunEventKind.THINKING:
                yield ("thinking", row.data.get("text", ""))
            elif row.kind is RunEventKind.ACTIVITY:
                if "tool_call_id" in row.data:
                    yield ("tool", json.dumps({**row.data, "seq": row.seq}))
                else:
                    yield ("activity", row.data.get("label", ""))
        if not active and not rows:
            break
        quiet = 0.0 if rows else quiet + poll_seconds
        if quiet >= HEARTBEAT_SECONDS:
            quiet = 0.0
            yield ("ping", "")
    yield ("end", "")


async def follow_run(
    streams: Streams, session_factory: SessionFactory, workspace_id: uuid.UUID, run_id: uuid.UUID,
) -> AsyncIterator[tuple[str, str]]:
    """Prefer live deltas. Before dispatch or after a lost worker stream, replay the durable
    events while the run is active and switch back when a worker opens its stream."""
    while True:
        seen = False
        async for event, data in streams.follow(run_id):
            if event == "end":
                if seen:
                    yield ("end", "")
                    return
                break  # no live stream here yet
            if event == "lost":
                break
            first_snapshot = not seen and event == "text"
            seen = True
            yield (event, data)
            if first_snapshot:
                # The live follower has subscribed. Anything it buffers during this read
                # is reconciled against the saved event sequence by the client.
                async with session_factory() as session:
                    run = await session.scalar(select(AgentRun).where(
                        AgentRun.workspace_id == workspace_id, AgentRun.id == run_id))
                    tools = await _tool_history(session, run) if run is not None else []
                for tool in tools:
                    yield ("tool", tool)
        async with session_factory() as session:
            status = await session.scalar(select(AgentRun.status).where(
                AgentRun.workspace_id == workspace_id, AgentRun.id == run_id))
        if status not in ACTIVE:
            yield ("end", "")
            return
        async with aclosing(follow_kept(session_factory, workspace_id, run_id, until_live=streams)) as kept:
            async for event, data in kept:
                if event == "live":
                    # The next live snapshot replaces the kept prefix instead of duplicating it.
                    break
                yield (event, data)
            else:
                return
