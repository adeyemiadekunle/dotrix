"""The message Kai is writing, for Code's live stream (modules/coding/live.py): what each engine streams,
and how the worker coalesces it."""
import asyncio
import json
import uuid

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding import live as live_module
from dotrix_backend.modules.execution.coding.live import LiveWriter, MemoryLiveReplies
from dotrix_backend.modules.execution.coding.models import CodingAgent
from dotrix_backend.modules.execution.coding.tools import Usage, tool_for


def _settings() -> Settings:
    return Settings(database_url="postgresql+asyncpg://localhost/unused", jwt_secret="x" * 40,  # type: ignore[call-arg]
                    anthropic_api_key=None, openai_api_key=None)


def test_fx_streams_its_pieces_and_then_the_whole_message() -> None:
    fx = tool_for(CodingAgent.FX, "openai:gpt-5.5", _settings())
    usage = Usage()
    piece = fx.parse(json.dumps({"type": "delta", "text": "Look"}), usage)
    assert piece.live == "Look" and piece.steps == []
    whole = fx.parse(json.dumps({"type": "text", "text": "Looking now."}), usage)
    assert whole.live == "" and [s.kind for s in whole.steps] == ["text"]
    assert fx.parse(json.dumps({"type": "delta", "text": 3}), usage).live == ""  # not text: nothing live


def test_claude_code_streams_kais_words_not_a_helpers() -> None:
    claude = tool_for(CodingAgent.CLAUDE_CODE, "anthropic:claude-haiku-5-5", _settings())
    assert "--include-partial-messages" in claude.command("anthropic:claude-haiku-5-5")
    usage = Usage()

    def event(delta: dict, parent: str | None = None) -> str:
        return json.dumps({"type": "stream_event", "parent_tool_use_id": parent,
                           "event": {"type": "content_block_delta", "index": 0, "delta": delta}})

    assert claude.parse(event({"type": "text_delta", "text": "Fixing"}), usage).live == "Fixing"
    assert claude.parse(event({"type": "text_delta", "text": "its words"}, parent="toolu_1"), usage).live == ""
    assert claude.parse(event({"type": "input_json_delta", "partial_json": "{\"a\""}), usage).live == ""
    assert claude.parse(event({"type": "thinking_delta", "thinking": "hmm"}), usage).live == ""
    # The other partial events (message and block starts and stops) are neither steps nor live text.
    start = claude.parse(json.dumps({"type": "stream_event", "event": {"type": "message_start"}}), usage)
    assert start.live == "" and start.steps == []


def test_the_writer_coalesces_pieces_and_clears_a_finished_message(monkeypatch) -> None:
    store = MemoryLiveReplies()
    run = uuid.uuid4()
    clock = [100.0]
    monkeypatch.setattr(live_module.time, "monotonic", lambda: clock[0])

    async def go() -> None:
        writer = LiveWriter(store, run, every=0.15)
        await writer.add("Hel")  # the first piece goes out at once
        assert await store.get(run) == "Hel"
        clock[0] += 0.05
        await writer.add("lo")  # too soon: kept for the next write
        assert await store.get(run) == "Hel"
        clock[0] += 0.2
        await writer.add(" there")
        assert await store.get(run) == "Hello there"
        await writer.finished()  # recorded: nothing live until the next message
        assert await store.get(run) is None
        await writer.add("Next")
        assert await store.get(run) == "Next"

    asyncio.run(go())


def test_a_message_left_behind_expires(monkeypatch) -> None:
    store = MemoryLiveReplies()
    run = uuid.uuid4()
    clock = [0.0]
    monkeypatch.setattr(live_module.time, "monotonic", lambda: clock[0])

    async def go() -> None:
        await store.set(run, "x" * (live_module.MAX_CHARS + 10))
        assert len(await store.get(run) or "") == live_module.MAX_CHARS  # its end is kept
        clock[0] += live_module.TTL_SECONDS + 1
        assert await store.get(run) is None

    asyncio.run(go())
