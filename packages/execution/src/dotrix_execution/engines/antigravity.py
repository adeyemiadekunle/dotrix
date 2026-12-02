"""Headless Google Antigravity CLI (`agy`) engine adapter."""
from __future__ import annotations

import json
import uuid
from typing import Any

from ..contracts import CodingEngineKind
from . import mcp as _mcp
from .base import (
    CODING_AGENT_NAME,
    Parsed,
    Step,
    Usage,
    _bare,
    _clip,
    _describe_browser,
    _json,
    _NoUsageCommand,
    _plan_step,
    _relative,
    output_step,
)


def _describe_antigravity_tool(name: str, args: dict[str, Any]) -> str | None:
    if name.startswith("browser_") or "__browser_" in name:
        action = name.rsplit("__", 1)[-1]
        return _describe_browser(action, args)
    path = _relative(
        str(
            args.get("Path")
            or args.get("TargetFile")
            or args.get("AbsolutePath")
            or args.get("file_path")
            or args.get("path")
            or ""
        )
    )
    match name:
        case "run_command" | "shell" | "bash":
            cmd = str(args.get("CommandLine") or args.get("command") or "")
            return f"Ran {_clip(cmd, 160)}"
        case "edit_file" | "replace_file_content" | "multi_replace_file_content":
            return f"Edited {path}"
        case "write_file" | "write_to_file":
            return f"Wrote {path}"
        case "view_file" | "read_file":
            return f"Read {path}"
        case "grep_search" | "find_by_name" | "glob" | "grep":
            pat = str(args.get("Query") or args.get("Pattern") or args.get("pattern") or "")
            return f"Searched for {_clip(pat, 80)}"
        case "update_focus" | "update_steps":
            return None
        case _:
            return f"Used {name}"


class Antigravity(_NoUsageCommand):
    """Headless Google Antigravity CLI adapter."""

    agent = CodingEngineKind.ANTIGRAVITY
    name = "Antigravity"
    provider = "google_genai"
    key_env = "GEMINI_API_KEY"
    provider_type = "dotrix-antigravity"
    api_host = "generativelanguage.googleapis.com"
    resumes = False
    browser = True

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return []

    def save_state(self, session: uuid.UUID) -> str:
        raise NotImplementedError("Antigravity doesn't resume in cloud mode")

    def restore_state(self, session: uuid.UUID) -> str:
        raise NotImplementedError("Antigravity doesn't resume in cloud mode")

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key, "GOOGLE_API_KEY": model_key}

    def model(self, settings: Any) -> str | None:
        return settings.coding_antigravity_model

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
        settings_payload: dict[str, Any] = {"modelProvider": "gemini"}
        mcp = _mcp.coding_mcp(browser, browser_engine, research)
        if mcp["mcpServers"]:
            settings_payload["mcpServers"] = mcp["mcpServers"]
        argv = [
            "agy", "-p", "--output-format", "stream-json", "--mode", "auto",
            "--dangerously-skip-permissions", "--disable-slash-commands",
            "--settings", json.dumps(settings_payload),
        ]
        if model:
            argv += ["--model", _bare(model)]
        if effort:
            argv += ["--effort", effort]
        if not mcp["mcpServers"]:
            return argv
        return ["sh", "-c", 'node "$1" --mcp-config "$2"; shift 2; exec "$@"', "sh", _mcp.MCP_CHECK, json.dumps(mcp), *argv]

    def parse(self, line: str, usage: Usage) -> Parsed:
        out = Parsed()
        event = _json(line)
        if event is None:
            return out
        kind = event.get("event") or event.get("type")
        if kind == "init":
            init = event.get("init") if isinstance(event.get("init"), dict) else {}
            model = init.get("model")
            out.steps.append(Step("step", f"Started ({model})" if model else "Started"))
        elif kind == "warning" and str(event.get("message", "")).strip():
            out.steps.append(Step("error", _clip(str(event["message"]))))
        elif kind == "step_update":
            update = event.get("step_update") if isinstance(event.get("step_update"), dict) else {}
            delta = str(update.get("text_delta") or "").strip()
            if delta:
                out.steps.append(Step("text", delta[:4_000]))
            tool_info = update.get("tool_info")
            if isinstance(tool_info, dict) and tool_info.get("name"):
                name = str(tool_info["name"])
                params = tool_info.get("parameters") if isinstance(tool_info.get("parameters"), dict) else {}
                ref = str(tool_info.get("id") or f"agy-step-{update.get('step_index', '')}") or None
                if name == "update_steps":
                    if ref not in usage._tools:
                        if ref:
                            usage._tools[ref] = name
                        if plan := _plan_step(params.get("steps")):
                            out.steps.append(plan)
                    return out
                is_cmd = name in ("run_command", "shell", "bash")
                if ref not in usage._tools:
                    said = _describe_antigravity_tool(name, params)
                    if ref:
                        usage._tools[ref] = said or name
                        if is_cmd:
                            usage._commands.add(ref)
                    if said:
                        out.steps.append(Step("tool", said, ref if is_cmd else None))
                output = tool_info.get("output")
                if output is not None and str(output).strip() and ref in usage._commands:
                    failed = bool(tool_info.get("is_error")) or str(update.get("state") or "").upper() == "ERROR"
                    out.steps.append(output_step(str(output), ref, failed=failed))
        elif kind == "result":
            res = event.get("result") if isinstance(event.get("result"), dict) else {}
            totals = res.get("usage") if isinstance(res.get("usage"), dict) else {}
            usage.cached_input_tokens += int(totals.get("cache_read_tokens") or 0)
            usage.input_tokens += int(totals.get("input_tokens") or 0)
            usage.output_tokens += int(totals.get("output_tokens") or 0) + int(totals.get("thinking_tokens") or 0)
            status = str(res.get("status") or "SUCCESS").upper()
            if status != "SUCCESS":
                detail = res.get("error") or res.get("response") or f"{CODING_AGENT_NAME} stopped ({status.lower()})"
                out.failed = _clip(str(detail), 500)
            elif res.get("response"):
                out.summary = str(res["response"])[:20_000]
        elif kind == "error":
            out.failed = _clip(str(event.get("message") or f"{CODING_AGENT_NAME} stopped"), 500)
        return out
