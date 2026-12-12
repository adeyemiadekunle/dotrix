"""The message Kai is writing now, word by word, for Code's live stream.

A turn's events are recorded as whole steps: a message of Kai's lands once it's finished. While it's being
written, whoever codes the turn (the worker, or the API for a person's own runner) keeps what's written so far
here, and `stream.follow_session` sends it to whoever watches the session. Best effort and short-lived: the
recorded step stays the source of truth, a message replaces its live text once it's recorded, and a client
that misses the live text just sees the message when it lands.

Two stores with the same interface, as `agents/streams.py` has: Redis when coding runs in the worker and the
API serves the stream (another process), and one dictionary per process otherwise (coding inline, tests).
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Protocol

TTL_SECONDS = 600  # a message left behind by a worker that went away is gone by then
MAX_CHARS = 20_000  # of one message: its end, which is what's being written
WRITE_SECONDS = 0.15  # the writer coalesces pieces into at most one write this often

logger = logging.getLogger(__name__)


class LiveReplies(Protocol):
    async def set(self, run_id: uuid.UUID, text: str) -> None: ...
    async def get(self, run_id: uuid.UUID) -> str | None: ...
    async def clear(self, run_id: uuid.UUID) -> None: ...


class MemoryLiveReplies:
    def __init__(self) -> None:
        self._texts: dict[uuid.UUID, tuple[float, str]] = {}

    async def set(self, run_id: uuid.UUID, text: str) -> None:
        self._texts[run_id] = (time.monotonic() + TTL_SECONDS, text[-MAX_CHARS:])

    async def get(self, run_id: uuid.UUID) -> str | None:
        held = self._texts.get(run_id)
        if held is None:
            return None
        if held[0] < time.monotonic():
            self._texts.pop(run_id, None)
            return None
        return held[1]

    async def clear(self, run_id: uuid.UUID) -> None:
        self._texts.pop(run_id, None)


class RedisLiveReplies:
    def __init__(self, redis: Any) -> None:
        self.redis = redis

    @staticmethod
    def _key(run_id: uuid.UUID) -> str:
        return f"coding:live:{run_id}"

    async def set(self, run_id: uuid.UUID, text: str) -> None:
        await self.redis.set(self._key(run_id), json.dumps({"text": text[-MAX_CHARS:]}), ex=TTL_SECONDS)

    async def get(self, run_id: uuid.UUID) -> str | None:
        raw = await self.redis.get(self._key(run_id))
        if not raw:
            return None
        try:
            text = json.loads(raw).get("text")
        except (ValueError, AttributeError):
            return None
        return text if isinstance(text, str) else None

    async def clear(self, run_id: uuid.UUID) -> None:
        await self.redis.delete(self._key(run_id))


_process = MemoryLiveReplies()


def live_replies(redis: Any | None) -> LiveReplies:
    """Redis when this process has a pool (the worker, and the API when the worker codes); else this
    process's own store, which the API shares with coding it runs itself."""
    return RedisLiveReplies(redis) if redis is not None else _process


class LiveWriter:
    """One turn's message as it's written: pieces are added as they come and written at most every
    `WRITE_SECONDS`; a finished message (recorded as a step) or the turn's end clears it."""

    def __init__(self, store: LiveReplies, run_id: uuid.UUID, *, every: float = WRITE_SECONDS) -> None:
        self.store, self.run_id, self.every = store, run_id, every
        self.text = ""
        self._written = ""
        self._at = 0.0

    async def add(self, delta: str) -> None:
        if not delta:
            return
        self.text += delta
        if time.monotonic() - self._at >= self.every:
            await self.write()

    async def write(self) -> None:
        if self.text == self._written:
            return
        self._at = time.monotonic()
        self._written = self.text
        try:
            await self.store.set(self.run_id, self.text)
        except Exception:  # best effort: the recorded message still lands
            logger.debug("coding run %s: live text not kept", self.run_id, exc_info=True)

    async def finished(self) -> None:
        """The message was recorded: what's live starts again with the next one, whose first piece goes out
        at once."""
        self.text = self._written = ""
        self._at = 0.0
        try:
            await self.store.clear(self.run_id)
        except Exception:
            logger.debug("coding run %s: live text not cleared", self.run_id, exc_info=True)
