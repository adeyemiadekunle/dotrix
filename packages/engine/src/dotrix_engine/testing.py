"""Test helpers: OpenAI-compatible SSE scripted server and message wrappers without LangChain."""
from __future__ import annotations

import asyncio
import json
import threading
import weakref
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass(frozen=True)
class ReceivedMessage:
    """Normalized representation of a message sent to a scripted model."""

    type: str
    content: Any
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ScriptedReply:
    """One scripted assistant response (text, tool calls, usage, optional SSE gates/errors)."""

    content: Any = ""
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage_metadata: dict[str, Any] | None = None
    response_metadata: dict[str, Any] = field(default_factory=dict)
    started: Any = None
    gate: Any = None
    status_code: int = 200
    error_body: dict[str, Any] | None = None
    retry_after: str | None = None


def assistant_message(
    content: Any = "",
    *,
    tool_calls: list[dict[str, Any]] | None = None,
    usage_metadata: dict[str, Any] | None = None,
    response_metadata: dict[str, Any] | None = None,
    reasoning: str = "",
) -> ScriptedReply:
    """Create a `ScriptedReply`, extracting thinking and text blocks if `content` is a list."""
    extracted_reasoning = reasoning
    extracted_text: Any = content
    if isinstance(content, list):
        thinking_parts = [
            str(part.get("thinking", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "thinking"
        ]
        text_parts = [
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type", "text") == "text"
        ]
        if thinking_parts and not extracted_reasoning:
            extracted_reasoning = "".join(thinking_parts)
        extracted_text = "".join(text_parts)
    normalized_calls = [
        {
            "name": call["name"],
            "args": dict(call.get("args") or {}),
            "id": call.get("id") or f"call_{call['name']}_{index}",
        }
        for index, call in enumerate(tool_calls or ())
    ]
    return ScriptedReply(
        content=extracted_text,
        reasoning=extracted_reasoning,
        tool_calls=normalized_calls,
        usage_metadata=dict(usage_metadata) if usage_metadata is not None else None,
        response_metadata=dict(response_metadata) if response_metadata is not None else {},
    )


def tool_call(name: str, call_id: str | None = None, **args: Any) -> ScriptedReply:
    """Create a `ScriptedReply` requesting a single tool call."""
    return ScriptedReply(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id or f"call_{name}"}],
    )


def _normalize_reply(reply: Any) -> ScriptedReply:
    if isinstance(reply, ScriptedReply):
        return reply
    if isinstance(reply, tuple):
        kind = reply[0]
        if kind == "call":
            _, tool_name, tool_args = reply
            return tool_call(str(tool_name), **dict(tool_args or {}))
        if kind == "text":
            return ScriptedReply(content=str(reply[1]))
    if isinstance(reply, str):
        return ScriptedReply(content=reply)
    raise TypeError(f"Unsupported scripted reply: {reply!r}")


def _received_messages(raw_messages: list[dict[str, Any]]) -> list[ReceivedMessage]:
    role_to_type = {"system": "system", "user": "human", "assistant": "ai", "tool": "tool"}
    tool_names_by_id: dict[str, str] = {}
    parsed: list[ReceivedMessage] = []
    for raw in raw_messages:
        role = str(raw.get("role") or "")
        msg_type = role_to_type.get(role, role)
        calls: list[dict[str, Any]] = []
        for call in raw.get("tool_calls") or ():
            fn = call.get("function") or {}
            fn_name = str(fn.get("name") or "")
            call_id = str(call.get("id") or "")
            if call_id and fn_name:
                tool_names_by_id[call_id] = fn_name
            raw_args = fn.get("arguments")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args or {})
            except ValueError:
                args = {}
            calls.append({"name": fn_name, "args": args, "id": call_id})
        call_id = raw.get("tool_call_id")
        name = raw.get("name") or (tool_names_by_id.get(str(call_id)) if call_id else None)
        parsed.append(
            ReceivedMessage(
                type=msg_type,
                content=raw.get("content", ""),
                name=str(name) if name is not None else None,
                tool_call_id=str(call_id) if call_id is not None else None,
                tool_calls=calls,
            )
        )
    return parsed


class ScriptedModel:
    """In-order scripted responses and request log for FxRuntime tests."""

    def __init__(
        self,
        replies: Iterable[Any] = (),
        *,
        responder: Callable[[dict[str, Any]], Any] | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._replies: list[Any] = list(replies)
        self._cursor = 0
        self._responder = responder
        self.loop = loop
        self.received: list[list[ReceivedMessage]] = []
        self.tools_received: list[list[str]] = []
        self.requests: list[dict[str, Any]] = []

    @classmethod
    def of(cls, *replies: Any) -> ScriptedModel:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        return cls(replies, loop=loop)

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        if loop is not None and self.loop is None:
            self.loop = loop

    def reply_for(self, request: dict[str, Any]) -> ScriptedReply:
        self.requests.append(request)
        self.received.append(_received_messages(list(request.get("messages") or [])))
        self.tools_received.append(
            [str((tool.get("function") or {}).get("name") or "") for tool in (request.get("tools") or ())]
        )
        if self._responder is not None:
            return _normalize_reply(self._responder(request))
        if not self._replies:
            return ScriptedReply(content="")
        idx = self._cursor if self._cursor < len(self._replies) else len(self._replies) - 1
        self._cursor += 1
        return _normalize_reply(self._replies[idx])


def _signal_event(event: Any, loop: asyncio.AbstractEventLoop | None) -> None:
    if event is None:
        return
    if hasattr(event, "set") and not asyncio.iscoroutinefunction(event.set):
        if loop is not None and isinstance(event, asyncio.Event):
            loop.call_soon_threadsafe(event.set)
        else:
            event.set()


def _wait_event(event: Any, loop: asyncio.AbstractEventLoop | None, timeout: float = 30.0) -> None:
    if event is None:
        return
    if isinstance(event, asyncio.Event):
        if loop is None:
            raise RuntimeError("Gated asyncio.Event requires a bound running event loop")
        asyncio.run_coroutine_threadsafe(event.wait(), loop).result(timeout=timeout)
    elif hasattr(event, "wait"):
        event.wait(timeout=timeout)


class ScriptedServer:
    """OpenAI-compatible SSE server dispatching requests to an active `ScriptedModel`."""

    def __init__(self, resolve_model: Callable[[dict[str, Any]], ScriptedModel], *,
                 default_usage: dict[str, Any] | None = None) -> None:
        self._resolve_model = resolve_model
        self._lock = threading.Lock()
        self._gates: weakref.WeakSet[Any] = weakref.WeakSet()
        self._loops: dict[int, asyncio.AbstractEventLoop] = {}
        self._call_seq = 0
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                request = json.loads(self.rfile.read(length))
                model = owner._resolve_model(request)
                reply = model.reply_for(request)
                loop = model.loop
                if reply.gate is not None:
                    with owner._lock:
                        owner._gates.add(reply.gate)
                        if loop is not None:
                            owner._loops[id(reply.gate)] = loop
                _signal_event(reply.started, loop)
                if reply.gate is not None:
                    try:
                        _wait_event(reply.gate, loop)
                    except Exception:
                        return
                if reply.status_code != 200:
                    body = json.dumps(reply.error_body or {"error": {"message": "Request refused"}}).encode()
                    self.send_response(reply.status_code)
                    self.send_header("Content-Type", "application/json")
                    if reply.retry_after is not None:
                        self.send_header("Retry-After", reply.retry_after)
                    self.end_headers()
                    self.wfile.write(body)
                    return

                model_name = str(request.get("model") or "gpt-5-mini")
                base = {"id": "test", "object": "chat.completion.chunk", "created": 1, "model": model_name}
                chunks: list[dict[str, Any]] = []
                if reply.reasoning:
                    chunks.append({
                        **base,
                        "choices": [{"index": 0, "delta": {"role": "assistant", "reasoning_content": reply.reasoning}, "finish_reason": None}],
                    })
                text = str(reply.content) if reply.content is not None else ""
                if text:
                    words = text.split(" ")
                    for idx, word in enumerate(words):
                        piece = word if idx == 0 else f" {word}"
                        delta: dict[str, Any] = {"content": piece}
                        if idx == 0 and not reply.reasoning:
                            delta["role"] = "assistant"
                        chunks.append({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
                if reply.tool_calls:
                    formatted_calls = []
                    for idx, call in enumerate(reply.tool_calls):
                        with owner._lock:
                            owner._call_seq += 1
                            fallback_id = f"call-{owner._call_seq}"
                        formatted_calls.append({
                            "index": idx,
                            "id": call.get("id") or fallback_id,
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": json.dumps(call.get("args") or {}),
                            },
                        })
                    delta = {"tool_calls": formatted_calls}
                    if not text and not reply.reasoning:
                        delta["role"] = "assistant"
                    chunks.append({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
                if not chunks:
                    chunks.append({
                        **base,
                        "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
                    })
                finish = "tool_calls" if reply.tool_calls else "stop"
                final_chunk: dict[str, Any] = {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}
                usage = default_usage if reply.usage_metadata is None else reply.usage_metadata
                if usage:
                    details = usage.get("input_token_details") or {}
                    final_chunk["usage"] = {
                        "prompt_tokens": int(usage.get("input_tokens") or 0),
                        "completion_tokens": int(usage.get("output_tokens") or 0),
                        "prompt_tokens_details": {"cached_tokens": int(details.get("cache_read") or 0)},
                    }
                chunks.append(final_chunk)

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    for chunk in chunks:
                        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except OSError:
                    pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/v1"

    def close(self) -> None:
        with self._lock:
            gates = list(self._gates)
            loops = dict(self._loops)
        for gate in gates:
            _signal_event(gate, loops.get(id(gate)))
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
