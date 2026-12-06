"""Deterministic local OpenAI-compatible SSE server for `e2e:` models on the Kai runtime (`fx`).

Provides deterministic replies for Playwright end-to-end tests so
`DOTRIX_E2E_MODELS=true` exercises the real `fx` runtime across processes, approvals, and resumes.
"""
from __future__ import annotations

import itertools
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

_LOCK = threading.Lock()
_ENDPOINT: str | None = None
_SERVER: ThreadingHTTPServer | None = None


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") in (None, "text")
        )
    return str(content or "")


def _tool_name_for(messages: list[dict[str, Any]], tool_msg: dict[str, Any]) -> str:
    if name := tool_msg.get("name"):
        return str(name)
    call_id = tool_msg.get("tool_call_id")
    if not call_id:
        return ""
    for msg in reversed(messages):
        if msg.get("role") != "assistant":
            continue
        for call in msg.get("tool_calls") or ():
            if call.get("id") == call_id:
                return str((call.get("function") or {}).get("name") or "")
    return ""


def _after_tool(name: str, content: str) -> tuple[str, Any]:
    if name == "web_search" and (url := re.search(r"https?://\S+", content)):
        return ("call", "fetch_page", {"url": url.group(0)})
    if name == "fetch_page" and (label := re.search(r"\[(S\d+)\]", content)):
        body = content.split("<web_content", 1)[-1].split(">", 1)[-1]
        quote = next((s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if len(s.split()) >= 5), "")
        claims = [(quote.rstrip("."), quote), ("It changes every month", "This sentence is not on the page.")]
        return (
            "call",
            "submit_result",
            {
                "items": [
                    {
                        "claim": claim,
                        "sources": [label.group(1)],
                        "confidence": "high",
                        "quotes": [{"source": label.group(1), "text": text}],
                    }
                    for claim, text in claims
                ]
            },
        )
    if name == "save_plan":
        return ("text", "Saved the plan; switch to Build to carry it out.")
    if name == "submit_result":
        return ("text", "Research done: the findings and their sources are below.")
    return ("text", f"Done. {content[:200]}")


def _latest_user_text(messages: list[dict[str, Any]]) -> str:
    last_user = next((m for m in reversed(messages) if m.get("role") == "user"), None)
    text = _text_of(last_user.get("content") if last_user is not None else "")
    if "\n\nLatest message:\n" in text:
        text = text.rsplit("\n\nLatest message:\n", 1)[-1]
    elif "Current task:\n" in text:
        text = text.rsplit("Current task:\n", 1)[-1]
    return text.strip()


def decide_e2e_response(request: dict[str, Any]) -> tuple[str, Any, Any] | tuple[str, str]:
    """Return `('call', tool_name, args)` or `('text', reply)` for a Chat Completions request."""
    messages = list(request.get("messages") or [])
    last = messages[-1] if messages else None
    if last is not None and last.get("role") == "tool":
        name = _tool_name_for(messages, last)
        return _after_tool(name, _text_of(last.get("content")))

    tools_known = {
        str((t.get("function") or {}).get("name") or t.get("name") or "")
        for t in (request.get("tools") or [])
        if isinstance(t, dict)
    }
    text = _latest_user_text(messages)
    lowered = text.lower()
    if not tools_known and any(
        "Classify the latest person's request." in _text_of(message.get("content"))
        for message in messages if message.get("role") == "system"
    ):
        mode = (
            "plan" if lowered.startswith("save plan:")
            else "build" if lowered.startswith("implement ")
            else "review" if lowered.startswith("review ")
            else "discuss"
        )
        return ("text", mode)
    if lowered.startswith("suggest follow-ups:") and "suggest_next_prompts" in tools_known:
        topic = text.split(":", 1)[1].strip()[:90]
        return ("call", "suggest_next_prompts", {"prompts": [f"What is the next decision for {topic}?"]})
    if lowered.startswith("read document:") and "read_file" in tools_known:
        return ("call", "read_file", {"file_path": text.split(":", 1)[1].strip()})
    if lowered.startswith("create issue:"):
        title = text.split(":", 1)[1].strip() or "Untitled"
        return ("call", "create_issue", {"type": "task", "title": title, "priority": "medium"})
    if lowered.startswith("research:"):
        query = text.split(":", 1)[1].strip() or "research"
        return ("call", "web_search", {"query": query})
    if lowered.startswith("save plan:"):
        title, *tasks = [s.strip() for s in text.split(":", 1)[1].split(";") if s.strip()] or ["A plan"]
        return (
            "call",
            "save_plan",
            {
                "title": title,
                "summary": f"The plan for {title}.",
                "acceptance_criteria": [f"{title} works"],
                "tasks": [{"title": t, "depends_on": [i] if i else []} for i, t in enumerate(tasks or ["Do it"])],
                "open_questions": [],
            },
        )
    if lowered.startswith("plan:"):
        steps = [s.strip() for s in text.split(":", 1)[1].split(";") if s.strip()] or ["Do it"]
        return ("call", "checkpoint", {"summary": "A plan for this request", "plan": steps})
    # Fixed, harmless document draft for the real browser/FX approval regression.
    if lowered == "involve documentation: approval parity fixture" and "delegate_tasks" in tools_known:
        return ("call", "delegate_tasks", {"tasks": [{
            "key": "approval-parity", "agent": "documentation", "brief": "Write the approval parity fixture",
            "expected_result": "Guide written after approval", "changes_project": True,
        }]})
    if "write the approval parity fixture" in lowered and {"submit_specialist_result", "write_file"} <= tools_known:
        return ("call", "write_file", {
            "file_path": "/dotrix/docs/approval-parity.md", "content": "# Approval parity\n\nA verified document change.\n",
        })
    if "delegate_tasks" in tools_known and (involved := re.search(r"involve (\w+)", lowered)):
        agent = involved.group(1)
        return (
            "call",
            "delegate_tasks",
            {
                "tasks": [
                    {
                        "key": agent,
                        "agent": agent,
                        "brief": text.rsplit("\n\n", 1)[-1] or text,
                        "expected_result": "Findings",
                    }
                ]
            },
        )
    return ("text", f"Test model reply: {text[:500]}")


def ensure_e2e_fx_endpoint() -> str:
    """Start (once per process) a local OpenAI-compatible endpoint for `e2e:` models on `fx`."""
    global _ENDPOINT, _SERVER
    if _ENDPOINT is not None:
        return _ENDPOINT
    with _LOCK:
        if _ENDPOINT is not None:
            return _ENDPOINT
        calls = itertools.count(1)

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                request = json.loads(self.rfile.read(length) or b"{}")
                outcome = decide_e2e_response(request)
                model = str(request.get("model") or "rules")
                usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
                if outcome[0] == "call":
                    _, tool_name, tool_args = outcome
                    delta: dict[str, Any] = {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": f"call-{next(calls)}",
                                "type": "function",
                                "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
                            }
                        ],
                    }
                    finish = "tool_calls"
                    message: dict[str, Any] = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": delta["tool_calls"][0]["id"],
                                "type": "function",
                                "function": delta["tool_calls"][0]["function"],
                            }
                        ],
                    }
                else:
                    _, reply = outcome
                    delta = {"role": "assistant", "content": reply}
                    finish = "stop"
                    message = {"role": "assistant", "content": reply}

                if request.get("stream", True):
                    base = {"id": "e2e-chat", "object": "chat.completion.chunk", "created": 1, "model": model}
                    chunks = [
                        {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                        {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage},
                    ]
                    payload = ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    self.wfile.write(payload)
                    self.wfile.flush()
                    return

                payload = json.dumps(
                    {
                        "id": "e2e-chat",
                        "object": "chat.completion",
                        "created": 1,
                        "model": model,
                        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                        "usage": usage,
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)
                self.wfile.flush()

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        _SERVER = server
        _ENDPOINT = f"http://127.0.0.1:{server.server_port}/v1"
        return _ENDPOINT
