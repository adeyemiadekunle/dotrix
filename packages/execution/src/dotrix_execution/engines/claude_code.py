"""Headless Claude Code engine adapter."""
from __future__ import annotations

import json
import uuid
from typing import Any

from ..contracts import CodingEngineKind
from .base import (
    _HELPER_ENDS,
    CODING_AGENT_NAME,
    Parsed,
    Step,
    Usage,
    _asked,
    _bare,
    _clip,
    _denied_step,
    _describe_browser,
    _json,
    _NoUsageCommand,
    _plan_step,
    _relative,
    _tool_result_text,
    output_step,
)
from .mcp import BROWSER_SERVER, coding_mcp

CLAUDE_TOOLS = "Read,Edit,Write,Glob,Grep,Bash,TodoWrite,Agent"
CLAUDE_ENV = (
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY=1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS=1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1",
)


def _describe_claude_tool(name: str, args: dict[str, Any]) -> str | None:
    if name.startswith(f"mcp__{BROWSER_SERVER}__"):
        return _describe_browser(name.removeprefix(f"mcp__{BROWSER_SERVER}__"), args)
    path = _relative(str(args.get("file_path") or args.get("path") or ""))
    match name:
        case "Bash":
            return f"Ran {_clip(str(args.get('command', '')), 160)}"
        case "Edit" | "MultiEdit":
            return f"Edited {path}"
        case "Write":
            return f"Wrote {path}"
        case "Read":
            return f"Read {path}"
        case "Glob" | "Grep":
            return f"Searched for {_clip(str(args.get('pattern', '')), 80)}"
        case "TodoWrite" | "TaskCreate" | "TaskUpdate" | "TaskGet" | "TaskList":
            return None
        case "Agent" | "Task":
            return _asked(args.get("subagent_type"), args.get("description") or args.get("prompt"))
        case _:
            return f"Used {name}"


def _claude_helper(event: dict[str, Any], usage: Usage) -> Step | None:
    task = _clip(str(event.get("task_id") or ""), 80)
    if not task:
        return None
    if event.get("subtype") == "task_started":
        if event.get("task_type") != "local_agent":
            return None
        label = f"{event.get('subagent_type') or 'a helper'}: {event.get('description') or ''}".rstrip(": ")
        usage._helpers[task] = _clip(label, 300)
        return Step("background-running", usage._helpers[task], f"worker:{task}")
    if task not in usage._helpers or task in usage._helpers_ended:
        return None
    usage._helpers_ended.add(task)
    state = _HELPER_ENDS.get(str(event.get("status") or ""), "ended")
    return Step(f"background-{state}", usage._helpers[task], f"worker:{task}")


class ClaudeCode(_NoUsageCommand):
    """Headless Claude Code CLI adapter."""

    agent = CodingEngineKind.CLAUDE_CODE
    name = "Claude Code"
    provider = "anthropic"
    key_env = "ANTHROPIC_API_KEY"
    provider_type = "dotrix-claude-code"
    api_host = "api.anthropic.com"
    resumes = True
    browser = True

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return ["--resume", str(session)] if resumed else ["--session-id", str(session)]

    def save_state(self, session: uuid.UUID) -> str:
        return 'cd "$HOME" && [ -d .claude ] && tar -cz .claude | base64 -w0'

    def restore_state(self, session: uuid.UUID) -> str:
        return 'cd "$HOME" && base64 -d | tar -xz'

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key}

    def model(self, settings: Any) -> str | None:
        return settings.coding_claude_model

    def command(
        self,
        model: str | None,
        browser: bool = False,
        browser_engine: str = "playwright",
        *,
        research: tuple[str, bool] | None = None,
        effort: str | None = None,
        tuning: dict | None = None,
    ) -> list[str]:
        from dotrix_engine.coding_helpers import claude_agents, workers

        allowed = CLAUDE_TOOLS + (f",mcp__{BROWSER_SERVER}" if browser else "")
        if research is not None:
            allowed += ",mcp__research"
        argv = [
            "env", *CLAUDE_ENV,
            "claude", "-p", "--setting-sources", "", "--disable-slash-commands", "--output-format", "stream-json",
            "--include-partial-messages", "--verbose", "--permission-mode", "dontAsk", "--tools", CLAUDE_TOOLS,
            "--allowedTools", allowed, "--disallowedTools", "WebFetch,WebSearch", "--strict-mcp-config",
            "--agents", claude_agents(workers(tuning=tuning)),
        ]
        if browser or research is not None:
            argv += ["--mcp-config", json.dumps(coding_mcp(browser, browser_engine, research))]
        return argv + (["--model", _bare(model)] if model else []) + (["--effort", effort] if effort else [])

    def parse(self, line: str, usage: Usage) -> Parsed:
        out = Parsed()
        event = _json(line)
        if event is None:
            return out
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            if usage._started:
                return out
            usage._started = True
            out.steps.append(Step("step", f"Started ({event.get('model') or 'default model'})"))
            for server in event.get("mcp_servers") or []:
                if server.get("name") == BROWSER_SERVER and server.get("status") != "connected":
                    out.steps.append(Step("error", f"The browser didn't start ({server.get('status') or 'unknown'})"))
        elif kind == "system" and event.get("subtype") == "api_retry":
            error = str(event.get("error") or event.get("error_status") or "error")
            if event.get("error_status") in (401, 403):
                out.failed = f"The model provider refused the key ({error})"
            else:
                out.steps.append(Step("error", f"A model call failed ({error}); retry {event.get('attempt')}"))
        elif kind == "system" and event.get("subtype") == "permission_denied":
            if step := _denied_step(event, usage):
                out.steps.append(step)
        elif kind == "system" and event.get("subtype") in ("task_started", "task_notification"):
            if step := _claude_helper(event, usage):
                out.steps.append(step)
        elif kind == "stream_event":
            delta = (event.get("event") or {}).get("delta") or {}
            if not event.get("parent_tool_use_id") and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                out.live = delta["text"]
        elif kind == "assistant":
            message = event.get("message") or {}
            parent = str(event.get("parent_tool_use_id") or "")
            helper = str((usage._inputs.get(parent) or {}).get("subagent_type") or "a helper") if parent else None
            for block in message.get("content") or []:
                if block.get("type") == "text" and block.get("text", "").strip() and helper is None:
                    out.steps.append(Step("text", _clip(block["text"])))
                elif block.get("type") == "tool_use":
                    name = str(block.get("name"))
                    args = block.get("input") or {}
                    if name == "TodoWrite" and helper is None and isinstance(args, dict):
                        if plan := _plan_step(args.get("todos")):
                            out.steps.append(plan)
                        continue
                    said = _describe_claude_tool(name, args)
                    ref = str(block.get("id") or "") or None
                    if ref and isinstance(args, dict):
                        usage._inputs[ref] = args
                    if name == "Bash" and ref:
                        usage._commands.add(ref)
                    if said and helper:
                        said = f"{said} ({_clip(helper, 40)})"
                    if said:
                        out.steps.append(Step("tool", said, ref if name == "Bash" else None))
            calls = message.get("usage") or {}
            if message.get("id") and calls:
                usage._calls[message["id"]] = (
                    int(calls.get("input_tokens") or 0)
                    + int(calls.get("cache_creation_input_tokens") or 0)
                    + int(calls.get("cache_read_input_tokens") or 0),
                    int(calls.get("output_tokens") or 0),
                )
                usage.input_tokens = sum(i for i, _ in usage._calls.values())
                usage.output_tokens = sum(o for _, o in usage._calls.values())
        elif kind == "user":
            for block in (event.get("message") or {}).get("content") or []:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_result"
                    and block.get("tool_use_id") in usage._commands
                    and block.get("tool_use_id") not in usage._denied
                ):
                    out.steps.append(
                        output_step(
                            _tool_result_text(block.get("content")),
                            block["tool_use_id"],
                            failed=bool(block.get("is_error")),
                        )
                    )
        elif kind == "result":
            totals = event.get("usage") or {}
            if totals:
                usage.input_tokens = max(
                    usage.input_tokens,
                    int(totals.get("input_tokens") or 0)
                    + int(totals.get("cache_creation_input_tokens") or 0)
                    + int(totals.get("cache_read_input_tokens") or 0),
                )
                usage.output_tokens = max(usage.output_tokens, int(totals.get("output_tokens") or 0))
            if event.get("total_cost_usd") is not None:
                usage.cost_usd = float(event["total_cost_usd"])
            for denial in event.get("permission_denials") or []:
                if isinstance(denial, dict) and (step := _denied_step(denial, usage)):
                    out.steps.append(step)
            if event.get("is_error") or str(event.get("subtype", "")).startswith("error"):
                out.failed = _clip(str(event.get("result") or event.get("subtype") or f"{CODING_AGENT_NAME} stopped"), 500)
            elif event.get("result"):
                out.summary = str(event["result"])[:20_000]
        return out
