"""Shared data structures, step redaction helpers, and CodingTool protocol for engines."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..contracts import CodingEngineKind
from .mcp import BROWSER_SERVER

CODING_AGENT_NAME = "Kai"
MAX_STEP = 300
MAX_OUTPUT = 8_000

_HELPER_ENDS = {
    "completed": "done",
    "failed": "failed",
    "errored": "failed",
    "error": "failed",
    "killed": "stopped",
    "stopped": "stopped",
    "interrupted": "stopped",
    "shutdown": "stopped",
}

_PLAN_STATUS_MAP = {
    "completed": "completed",
    "done": "completed",
    "in_progress": "in_progress",
    "in-progress": "in_progress",
    "active": "in_progress",
    "running": "in_progress",
    "pending": "pending",
    "todo": "pending",
    "not_started": "pending",
}


@dataclass(frozen=True)
class Step:
    """User-visible step emitted while Kai codes."""

    kind: str
    text: str
    ref: str | None = None


def output_step(text: str, ref: str | None, *, failed: bool) -> Step:
    """A command's output as the session's Terminal shows it."""
    text = text.rstrip()
    if len(text) > MAX_OUTPUT:
        text = text[:1_500] + f"\n… ({len(text) - MAX_OUTPUT:,} characters left out) …\n" + text[-(MAX_OUTPUT - 1_500):]
    return Step("output-error" if failed else "output", text, ref)


def _tool_result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(c.get("text", "")) for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


@dataclass
class Usage:
    """Accumulated token, cost, and tool/helper tracking state for one turn."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    _calls: dict[str, tuple[int, int]] = field(default_factory=dict)
    _commands: set[str] = field(default_factory=set)
    _tools: dict[str, str] = field(default_factory=dict)
    _denied: set[str] = field(default_factory=set)
    _inputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    _helpers: dict[str, str] = field(default_factory=dict)
    _helpers_ended: set[str] = field(default_factory=set)
    late: list[Step] = field(default_factory=list)
    _started: bool = False

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class Parsed:
    """Normalized steps, live stream fragment, steering reports, and outcome from one event line."""

    steps: list[Step] = field(default_factory=list)
    summary: str | None = None
    failed: str | None = None
    profile_digest: str | None = None
    steering: list[tuple[str, str, str | None]] = field(default_factory=list)
    steering_open: bool = False
    live: str = ""


class CodingTool(Protocol):
    """Protocol implemented by headless coding tool drivers behind Kai."""

    agent: CodingEngineKind | Any
    name: str
    provider: str
    key_env: str
    provider_type: str
    api_host: str
    resumes: bool
    browser: bool

    def command(
        self,
        model: str | None,
        browser: bool = False,
        browser_engine: str = "playwright",
        *,
        research: tuple[str, bool] | None = None,
        effort: str | None = None,
        tuning: dict | None = None,
    ) -> list[str]: ...

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]: ...
    def save_state(self, session: uuid.UUID) -> str: ...
    def restore_state(self, session: uuid.UUID) -> str: ...
    def usage_command(self, session: uuid.UUID) -> str | None: ...
    def read_usage(self, output: str, usage: Usage) -> None: ...
    def sandbox_env(self, model_key: str) -> dict[str, str]: ...
    def model(self, settings: Any) -> str | None: ...
    def parse(self, line: str, usage: Usage) -> Parsed: ...


class _NoUsageCommand:
    """Tools whose events already carry every token and the cost."""

    def usage_command(self, session: uuid.UUID) -> str | None:
        return None

    def read_usage(self, output: str, usage: Usage) -> None:
        return None


def _bare(model: str) -> str:
    return model.partition(":")[2] or model


def _clip(text: str, limit: int = MAX_STEP) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _relative(path: str) -> str:
    for prefix in ("/sandbox/repo/", "./"):
        if path.startswith(prefix):
            return path[len(prefix):]
    return path.rsplit("/repo/", 1)[-1] if "/repo/" in path else path


def _describe_browser(action: str, args: dict[str, Any]) -> str:
    target = _clip(str(args.get("element") or args.get("target") or args.get("ref") or ""), 80)
    match action:
        case "browser_navigate" | "browser_open":
            return f"Opened {_clip(str(args.get('url', '')), 120)} in the browser"
        case "browser_take_screenshot" | "browser_screenshot":
            return "Took a screenshot"
        case "browser_snapshot":
            return "Read the page"
        case "browser_click":
            return f"Clicked {target}" if target else "Clicked in the page"
        case "browser_fill" | "browser_type" | "browser_fill_form" | "browser_select_option":
            return f"Filled in {target}" if target else "Filled in the page"
        case "browser_close":
            return "Closed the browser"
        case "browser_console_messages":
            return "Read the browser console"
        case "browser_wait_for":
            return "Waited for the page"
        case "browser_run_code" | "browser_run_code_unsafe" | "browser_evaluate":
            return "Ran a script in the page"
        case "browser_find":
            looked = _clip(str(args.get("text") or args.get("query") or args.get("selector") or ""), 80)
            return f"Looked for {looked} in the page" if looked else "Looked through the page"
        case _:
            return f"Used the browser ({action.removeprefix('browser_').replace('_', ' ')})"


def _asked(who: Any, task: Any) -> str:
    return f"Asked {_clip(str(who or 'a helper'), 40)} to {_clip(str(task or 'help'), 120)}"


def _plan_step(entries: Any) -> Step | None:
    """Normalize a coding engine's live task checklist into a bounded `plan` step for Code UI."""
    if not isinstance(entries, list):
        return None
    items: list[dict[str, str]] = []
    for raw in entries[:30]:
        if not isinstance(raw, dict):
            continue
        title = _clip(str(raw.get("content") or raw.get("title") or raw.get("text") or raw.get("subject") or "").strip(), 200)
        if not title:
            continue
        if isinstance(raw.get("completed"), bool):
            status = "completed" if raw["completed"] else "pending"
        else:
            status = _PLAN_STATUS_MAP.get(str(raw.get("status") or "").strip().lower(), "pending")
        items.append({"title": title, "status": status})
    if not items:
        return None
    return Step("plan", json.dumps(items, ensure_ascii=False, separators=(",", ":")), "turn-plan")


def _json(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _tool_target_path(args: dict[str, Any]) -> str:
    return _relative(str(args.get("file_path") or args.get("path") or ""))


def _denied_step(denial: dict[str, Any], usage: Usage) -> Step | None:
    """A refused tool call rendered once per call id."""
    ref = str(denial.get("tool_use_id") or "")
    if ref and ref in usage._denied:
        return None
    if ref:
        usage._denied.add(ref)
    name = str(denial.get("tool_name") or "")
    args = denial.get("tool_input") or usage._inputs.get(ref) or {}
    path = _tool_target_path(args)
    match name:
        case "Bash" if args.get("command"):
            what = f"run {_clip(str(args['command']), 160)}"
        case "Edit" | "MultiEdit" | "Write" | "NotebookEdit" if path:
            what = f"change {path}"
        case "":
            what = "use a tool"
        case _:
            what = f"use {name}"
    return Step("error", f"Not allowed to {what}")


_ = BROWSER_SERVER
