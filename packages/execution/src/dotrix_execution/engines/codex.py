"""Headless Codex engine adapter."""
from __future__ import annotations

import json
import uuid
from typing import Any

from ..contracts import CodingEngineKind
from . import mcp as _mcp
from .base import (
    _HELPER_ENDS,
    CODING_AGENT_NAME,
    Parsed,
    Step,
    Usage,
    _asked,
    _bare,
    _clip,
    _describe_browser,
    _json,
    _NoUsageCommand,
    _plan_step,
    _relative,
    output_step,
)
from .mcp import BROWSER_SERVER


def codex_helpers(item: dict[str, Any], usage: Usage) -> list[Step]:
    """A Codex `collab_tool_call` (0.169.0) as background worker steps."""
    steps: list[Step] = []
    if item.get("tool") == "spawn_agent":
        task = _clip(str(item.get("prompt") or "help"), 200)
        steps.append(Step("tool", _asked("a helper", task)))
        for thread in item.get("receiver_thread_ids") or []:
            key = _clip(str(thread), 80)
            if key and key not in usage._helpers:
                usage._helpers[key] = _clip(f"a helper: {task}", 300)
                steps.append(Step("background-running", usage._helpers[key], f"worker:{key}"))
    for thread, state in (item.get("agents_states") or {}).items():
        key = _clip(str(thread), 80)
        ended = _HELPER_ENDS.get(str((state or {}).get("status") or ""))
        if key in usage._helpers and ended and key not in usage._helpers_ended:
            usage._helpers_ended.add(key)
            steps.append(Step(f"background-{ended}", usage._helpers[key], f"worker:{key}"))
    return steps


class Codex(_NoUsageCommand):
    """Headless Codex CLI adapter."""

    agent = CodingEngineKind.CODEX
    name = "Codex"
    provider = "openai"
    key_env = "OPENAI_API_KEY"
    provider_type = "dotrix-codex"
    api_host = "api.openai.com"
    resumes = False
    browser = True

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return []

    def save_state(self, session: uuid.UUID) -> str:
        raise NotImplementedError("Codex doesn't resume")

    def restore_state(self, session: uuid.UUID) -> str:
        raise NotImplementedError("Codex doesn't resume")

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key, "CODEX_API_KEY": model_key}

    def model(self, settings: Any) -> str | None:
        return settings.coding_codex_model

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
        from dotrix_engine.coding_helpers import codex_settings

        argv = [
            "codex", "exec", "--json", "--skip-git-repo-check", "--sandbox", "danger-full-access", "--ephemeral",
            "-c", "project_doc_max_bytes=0", *codex_settings(),
        ]
        argv += ["-c", f'model="{_bare(model)}"'] if model else []
        argv += ["-c", f"model_reasoning_effort={json.dumps(effort)}"] if effort else []
        mcp = _mcp.coding_mcp(browser, browser_engine, research)
        if not mcp["mcpServers"]:
            return argv + ["-"]
        for name, server in mcp["mcpServers"].items():
            argv += [
                "-c", f"mcp_servers.{name}.command={json.dumps(server['command'])}",
                "-c", f"mcp_servers.{name}.args={json.dumps(server['args'])}",
            ]
        argv.append("-")
        return ["sh", "-c", 'node "$1" --mcp-config "$2"; shift 2; exec "$@"', "sh", _mcp.MCP_CHECK, json.dumps(mcp), *argv]

    def parse(self, line: str, usage: Usage) -> Parsed:
        out = Parsed()
        event = _json(line)
        if event is None:
            return out
        kind = event.get("type")
        item = event.get("item") or {}
        if kind == "thread.started":
            out.steps.append(Step("step", "Started"))
        elif kind == "warning" and str(event.get("message", "")).strip():
            out.steps.append(Step("error", _clip(str(event["message"]))))
        elif kind == "item.started" and item.get("type") == "mcp_tool_call":
            args = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
            tool = str(item.get("tool") or "")
            said = _describe_browser(tool, args) if item.get("server") == BROWSER_SERVER else f"Used {tool}"
            out.steps.append(Step("tool", said))
        elif kind == "item.completed" and item.get("type") == "mcp_tool_call" and (item.get("error") or item.get("status") == "failed"):
            error = item.get("error")
            detail = error.get("message") if isinstance(error, dict) else error
            out.steps.append(Step("error", _clip(f"The browser: {detail or 'failed'}" if item.get("server") == BROWSER_SERVER else str(detail or "A tool failed"))))
        elif kind in ("item.started", "item.updated", "item.completed") and item.get("type") == "todo_list":
            if plan := _plan_step(item.get("items")):
                out.steps.append(plan)
        elif kind == "item.started" and item.get("type") == "command_execution":
            out.steps.append(Step("tool", f"Ran {_clip(str(item.get('command', '')), 160)}", item.get("id")))
        elif kind == "item.completed" and item.get("type") == "collab_tool_call":
            out.steps += codex_helpers(item, usage)
        elif kind == "item.completed":
            match item.get("type"):
                case "command_execution":
                    out.steps.append(output_step(str(item.get("aggregated_output") or ""), item.get("id"), failed=item.get("exit_code") not in (0, None)))
                case "agent_message" if str(item.get("text", "")).strip():
                    out.steps.append(Step("text", _clip(item["text"])))
                    out.summary = str(item["text"])[:20_000]
                case "file_change":
                    for change in item.get("changes") or []:
                        out.steps.append(Step("tool", f"Edited {_relative(str(change.get('path', '')))}"))
        elif kind == "turn.completed":
            turn = event.get("usage") or {}
            usage.input_tokens += int(turn.get("input_tokens") or 0)
            usage.cached_input_tokens += int(turn.get("cached_input_tokens") or 0)
            usage.output_tokens += int(turn.get("output_tokens") or 0)
        elif kind in ("turn.failed", "error"):
            message = (event.get("error") or {}).get("message") if kind == "turn.failed" else event.get("message")
            out.failed = _clip(str(message or f"{CODING_AGENT_NAME} stopped"), 500)
        return out
