"""Live text of a running agent run, for clients that stream it (server-sent events).

The runner publishes the Project Manager's reply as the model writes it; any number of
subscribers get what's been written so far, then each new piece, then the end. Best effort:
the run's saved reply stays the source of truth, and a client that misses the stream just
shows the reply when the run finishes.

Two implementations with the same interface:
- `RunStreams`: in-process, when runs execute in the API process (or inline in tests).
- `RedisRunStreams`: through Redis, when runs execute in the worker and the API serves
  the stream (a separate process).
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from dotrix_backend.core.operations import Operations

_END = object()
TTL_SECONDS = 3600  # a stream's keys outlive any run


class Stream(Protocol):
    async def publish(self, delta: str) -> None: ...

    async def activity(self, label: str) -> None:
        """What the PM is doing now ("Reading roadmap.md"); replaces the previous one."""
        ...

    async def tool(self, data: str) -> None: ...

    async def think(self, delta: str) -> None:
        """A piece of the PM's thinking before (or between) its replies, as the model reports it."""
        ...


class Streams(Protocol):
    async def open(self, run_id: uuid.UUID, *, observe_nova: bool = False) -> Stream: ...
    async def close(self, run_id: uuid.UUID) -> None: ...
    async def is_open(self, run_id: uuid.UUID) -> bool: ...
    def follow(self, run_id: uuid.UUID, heartbeat_seconds: float = 15) -> AsyncIterator[tuple[str, str]]: ...


# -- in process ---------------------------------------------------------------------------


@dataclass
class RunStream:
    text: str = ""
    thinking: str = ""
    current_activity: str | None = None
    closed: bool = False
    subscribers: set[asyncio.Queue[object]] = field(default_factory=set)

    async def publish(self, delta: str) -> None:
        if not delta or self.closed:
            return
        self.text += delta
        for queue in self.subscribers:
            queue.put_nowait(("delta", delta))

    async def think(self, delta: str) -> None:
        if not delta or self.closed:
            return
        self.thinking += delta
        for queue in self.subscribers:
            queue.put_nowait(("thinking", delta))

    async def activity(self, label: str) -> None:
        if not label or self.closed or label == self.current_activity:
            return
        self.current_activity = label
        for queue in self.subscribers:
            queue.put_nowait(("activity", label))

    async def tool(self, data: str) -> None:
        if not self.closed:
            for queue in self.subscribers:
                queue.put_nowait(("tool", data))

    def close(self) -> None:
        self.closed = True
        for queue in self.subscribers:
            queue.put_nowait(_END)


class RunStreams:
    """One stream per run while it executes (a resumed run gets a fresh one)."""

    def __init__(self) -> None:
        self._streams: dict[uuid.UUID, RunStream] = {}

    async def open(self, run_id: uuid.UUID, *, observe_nova: bool = False) -> RunStream:
        stream = self._streams[run_id] = RunStream()
        return stream

    async def close(self, run_id: uuid.UUID) -> None:
        stream = self._streams.pop(run_id, None)
        if stream is not None:
            stream.close()

    async def is_open(self, run_id: uuid.UUID) -> bool:
        return run_id in self._streams

    async def follow(self, run_id: uuid.UUID, heartbeat_seconds: float = 15) -> AsyncIterator[tuple[str, str]]:
        """Yield ("text", everything so far), ("thinking_text", the thinking so far) and the current
        ("activity", label) if any, then ("delta" | "thinking" | "activity", …) as they happen, then
        ("end", "").
        Heartbeats ("ping", "") keep idle connections open through proxies."""
        stream = self._streams.get(run_id)
        if stream is None:
            yield ("end", "")
            return
        queue: asyncio.Queue[object] = asyncio.Queue()
        stream.subscribers.add(queue)
        try:
            yield ("text", stream.text)
            if stream.thinking:
                yield ("thinking_text", stream.thinking)
            if stream.current_activity:
                yield ("activity", stream.current_activity)
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), heartbeat_seconds)
                except TimeoutError:
                    yield ("ping", "")
                    continue
                if item is _END:
                    break
                event, data = item  # type: ignore[misc]
                yield (event, data)
            yield ("end", "")
        finally:
            stream.subscribers.discard(queue)


# -- through Redis ------------------------------------------------------------------------


class RedisRunStream:
    def __init__(self, redis: Any, keys: _Keys, operations: Operations | None) -> None:
        self.redis, self.keys = redis, keys
        self.operations = operations
        self.opened_at = time.monotonic()

    async def observe_event(self) -> None:
        if self.operations is not None:
            operations, self.operations = self.operations, None
            await operations.first_nova_event(self.opened_at)

    async def publish(self, delta: str) -> None:
        if not delta:
            return
        # APPEND returns the new length (bytes): followers use it to skip what their
        # snapshot already contains.
        end = await self.redis.append(self.keys.text, delta.encode())
        await self.redis.publish(self.keys.channel, json.dumps({"end": end, "text": delta}))
        await self.observe_event()

    async def think(self, delta: str) -> None:
        if not delta:
            return
        await self.redis.append(self.keys.thinking, delta.encode())
        await self.redis.expire(self.keys.thinking, TTL_SECONDS)
        await self.redis.publish(self.keys.channel, json.dumps({"thinking": delta}))
        await self.observe_event()

    async def activity(self, label: str) -> None:
        if not label:
            return
        await self.redis.set(self.keys.activity, label.encode(), ex=TTL_SECONDS)
        await self.redis.publish(self.keys.channel, json.dumps({"activity": label}))
        await self.observe_event()


    async def tool(self, data: str) -> None:
        await self.redis.publish(self.keys.channel, json.dumps({"tool": data}))
        await self.observe_event()


@dataclass(frozen=True)
class _Keys:
    text: str
    active: str
    channel: str
    activity: str
    thinking: str


class RedisRunStreams:
    def __init__(self, redis: Any, prefix: str = "dotrix:stream", *, operations: Operations | None = None) -> None:
        self.redis, self.prefix = redis, prefix
        self.operations = operations

    def _keys(self, run_id: uuid.UUID) -> _Keys:
        base = f"{self.prefix}:{run_id}"
        return _Keys(
            text=f"{base}:text", active=f"{base}:active", channel=f"{base}:events", activity=f"{base}:activity",
            thinking=f"{base}:thinking",
        )

    async def open(self, run_id: uuid.UUID, *, observe_nova: bool = False) -> RedisRunStream:
        keys = self._keys(run_id)
        pipe = self.redis.pipeline()
        pipe.delete(keys.text, keys.activity, keys.thinking)
        pipe.set(keys.text, b"", ex=TTL_SECONDS)
        pipe.set(keys.active, b"1", ex=TTL_SECONDS)
        await pipe.execute()
        return RedisRunStream(self.redis, keys, self.operations if observe_nova else None)

    async def close(self, run_id: uuid.UUID) -> None:
        keys = self._keys(run_id)
        await self.redis.delete(keys.active, keys.activity, keys.thinking)
        await self.redis.expire(keys.text, 60)
        await self.redis.publish(keys.channel, json.dumps({"end": -1}))

    async def is_open(self, run_id: uuid.UUID) -> bool:
        return bool(await self.redis.exists(self._keys(run_id).active))

    async def follow(self, run_id: uuid.UUID, heartbeat_seconds: float = 15) -> AsyncIterator[tuple[str, str]]:
        keys = self._keys(run_id)
        pubsub = self.redis.pubsub()
        # Subscribe before reading the snapshot, so nothing written in between is missed.
        await pubsub.subscribe(keys.channel)
        try:
            if not await self.redis.exists(keys.active):
                yield ("end", "")
                return
            snapshot = await self.redis.get(keys.text) or b""
            position = len(snapshot)
            yield ("text", snapshot.decode(errors="replace"))
            if thought := await self.redis.get(keys.thinking):
                yield ("thinking_text", thought.decode(errors="replace"))
            if current := await self.redis.get(keys.activity):
                yield ("activity", current.decode(errors="replace"))
            loop = asyncio.get_running_loop()
            quiet_since = loop.time()
            while True:
                # get_message returns None for its own subscribe confirmations too, so a None
                # isn't necessarily a quiet second: only ping once the heartbeat interval passes.
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=min(1.0, heartbeat_seconds)
                )
                if message is None:
                    if loop.time() - quiet_since < heartbeat_seconds:
                        continue
                    quiet_since = loop.time()
                    if not await self.redis.exists(keys.active):
                        yield ("lost", "")  # the end message was missed, or the worker died
                        return
                    yield ("ping", "")
                    continue
                quiet_since = loop.time()
                event = json.loads(message["data"])
                if "activity" in event:
                    yield ("activity", event["activity"])
                    continue
                if "tool" in event:
                    yield ("tool", event["tool"])
                    continue
                if "thinking" in event:
                    yield ("thinking", event["thinking"])
                    continue
                if event["end"] == -1:
                    break
                if event["end"] <= position:
                    continue  # already in the snapshot
                position = event["end"]
                yield ("delta", event["text"])
            yield ("end", "")
        finally:
            await pubsub.unsubscribe(keys.channel)
            await pubsub.aclose()


def thinking_of(content: object) -> str:
    """The thinking in a message chunk's content blocks: Anthropic's `thinking` blocks, and the
    summaries in OpenAI's `reasoning` blocks. Redacted thinking has none to show."""
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "thinking" and isinstance(block.get("thinking"), str):
            parts.append(block["thinking"])
        elif block.get("type") == "reasoning":
            if isinstance(block.get("reasoning"), str):
                parts.append(block["reasoning"])
            for summary in block.get("summary") or []:
                if isinstance(summary, dict) and isinstance(summary.get("text"), str):
                    parts.append(summary["text"])
    return "".join(parts)


def text_of(content: object) -> str:
    """The visible text of a message chunk: a string, or the text blocks of a list (skipping
    thinking and tool-call blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "") for block in content if isinstance(block, dict) and block.get("type", "text") == "text"
        )
    return ""
