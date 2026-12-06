"""Tests for OpenAI-compatible SSE scripted model helpers in dotrix_engine.testing."""
import asyncio
import json

import httpx

from dotrix_engine.testing import ScriptedModel, ScriptedServer, assistant_message, tool_call


def test_scripted_server_streams_text_thinking_tool_calls_and_usage() -> None:
    model = ScriptedModel.of(
        tool_call("read_file", call_id="c1", file_path="/dotrix/project.md"),
        assistant_message(
            [{"type": "thinking", "thinking": "Check done."}, {"type": "text", "text": "Hello world"}],
            usage_metadata={"input_tokens": 12, "output_tokens": 4, "input_token_details": {"cache_read": 3}},
        ),
    )
    server = ScriptedServer(lambda _req: model)
    try:
        r1 = httpx.post(
            f"{server.url}/chat/completions",
            json={
                "model": "gpt-5-mini",
                "tools": [{"type": "function", "function": {"name": "read_file"}}],
                "messages": [{"role": "system", "content": "You are Nova."}, {"role": "user", "content": "hi"}],
            },
        )
        assert r1.status_code == 200 and '"name": "read_file"' in r1.text
        r2 = httpx.post(
            f"{server.url}/chat/completions",
            json={
                "model": "gpt-5-mini",
                "tools": [{"type": "function", "function": {"name": "read_file"}}],
                "messages": [
                    {"role": "system", "content": "You are Nova."},
                    {"role": "user", "content": "hi"},
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": json.dumps({"file_path": "/dotrix/project.md"})}}],
                    },
                    {"role": "tool", "tool_call_id": "c1", "content": "ok"},
                ],
            },
        )
        assert r2.status_code == 200
        assert '"reasoning_content": "Check done."' in r2.text
        assert '"cached_tokens": 3' in r2.text
    finally:
        server.close()

    assert len(model.received) == 2
    assert model.tools_received == [["read_file"], ["read_file"]]
    assert model.received[0][0].type == "system" and model.received[0][0].content == "You are Nova."
    assert model.received[1][-1].type == "tool" and model.received[1][-1].name == "read_file"


def test_scripted_server_supports_asyncio_gates() -> None:
    async def run() -> None:
        started, gate = asyncio.Event(), asyncio.Event()
        reply = assistant_message("Word one two three.")
        reply.started, reply.gate = started, gate
        model = ScriptedModel.of(reply)
        server = ScriptedServer(lambda _req: model)
        try:
            async with httpx.AsyncClient() as client:
                req = asyncio.create_task(
                    client.post(f"{server.url}/chat/completions", json={"model": "gpt-5-mini", "messages": [{"role": "user", "content": "hi"}]})
                )
                await asyncio.wait_for(started.wait(), 5)
                assert not req.done()
                gate.set()
                resp = await asyncio.wait_for(req, 5)
                assert resp.status_code == 200 and "Word" in resp.text and "three." in resp.text
        finally:
            server.close()

    asyncio.run(run())
