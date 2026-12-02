"""The coding tools we wrap, run headless: the command line, and their JSON events read into
what the run page shows (steps) and what the run used (tokens).

- Claude Code: `claude -p --setting-sources "" --output-format stream-json --verbose`, the brief on stdin.
  Headless has no prompts, so the tools it may use are pre-allowed (`--permission-mode dontAsk`
  refuses the rest); the sandbox's policy is the boundary for what Bash can reach. No settings file,
  CLAUDE.md, skill, command, agent or MCP server of the repository's (or of its home folder's) loads.
- Codex: `codex exec --json … -`, the brief on stdin, with Codex's own sandbox off
  (`danger-full-access`) because the run is already in one, and the repo's AGENTS.md not read
  (`project_doc_max_bytes=0`).
- OpenCode 2: `opencode run --standalone --format json --auto`, the brief on stdin, on any provider's
  model (one OpenCode per provider: its key and the one host the sandbox lets it reach). Its config
  is ours, never the repo's (`OPENCODE_DISABLE_PROJECT_CONFIG`, `OPENCODE_CONFIG_CONTENT`).
- fx: `fx acp` driven by infra/coding/fx-acp.mjs, the brief on stdin, on an
  OpenAI-compatible provider's model (one per provider, like OpenCode), in fx's full-access mode.
"""
from __future__ import annotations

import base64
import json
import re
import shlex
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.agents.llm import PROVIDERS, available_models

from .models import CODING_AGENT_NAME, CodingAgent

MAX_STEP = 300  # characters of one step shown on the run page
# Claude Code's built-in tools on a cloud turn (`--tools`; MCP servers' are added to `--allowedTools`). `Agent` starts
# its subagents: Kai's workers (`--agents`) and its own general-purpose one, each within these tools.
CLAUDE_TOOLS = "Read,Edit,Write,Glob,Grep,Bash,TodoWrite,Agent"
# Before `claude` (`env …`), since the sandbox is given nothing but the key: no memory of its own carried between
# turns, no CLAUDE.md, and none of its own side calls to the model (summaries and the like) on the person's key.
CLAUDE_ENV = ("CLAUDE_CODE_DISABLE_AUTO_MEMORY=1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS=1",
              "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1")

# The agent's browser: Playwright MCP in the sandbox (infra/coding/Dockerfile), headless Chromium with
# its profile in memory. It opens what the agent serves on localhost; the sandbox's network rules apply
# to everything else. Only the platform's MCP servers load (--strict-mcp-config), never a repo's.
# It runs in its output folder with --ignore-roots, so that folder is the only one it writes to: started in the
# repository, it would save a screenshot the agent names ("page.png") there, and the turn would commit it
# (checked on Playwright MCP 0.0.85, 2026-11-13). All four cloud engines get the same server.
BROWSER_SERVER = "browser"
BROWSER_OUTPUT = "/tmp/playwright"
_BROWSER_ARGS = ["--headless", "--isolated", "--ignore-roots", "--browser", "chromium", "--no-sandbox", "--output-dir", BROWSER_OUTPUT]
BROWSER_MCP = {
    "mcpServers": {
        BROWSER_SERVER: {
            "command": "sh",
            "args": [
                "-c",
                f"mkdir -p {BROWSER_OUTPUT} && cd {BROWSER_OUTPUT} && "
                # Some MCP clients start with a filtered environment.
                'export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/opt/ms-playwright}" && '
                f"exec playwright-mcp {' '.join(_BROWSER_ARGS)}",
            ],
        }
    }
}
AGENT_BROWSER_MCP = {
    "mcpServers": {
        BROWSER_SERVER: {
            "command": "node",
            "args": ["/opt/dotrix/agent-browser-mcp.mjs", "--output-dir", BROWSER_OUTPUT],
        }
    }
}


def browser_mcp(engine: str = "playwright") -> dict[str, Any]:
    """Return the sandbox MCP server configuration for the configured browser engine."""
    return AGENT_BROWSER_MCP if engine == "agent-browser" else BROWSER_MCP
# fx 0.0.16 and Codex 0.169.0 go on silently when an MCP server doesn't start, so the image's mcp-check.mjs checks it
# first and prints {"type":"warning","message":"The browser didn't start"} (fx-acp.mjs imports it; Codex runs it).
MCP_CHECK = "/opt/dotrix/mcp-check.mjs"
RESEARCH_MCP = "/opt/dotrix/research-mcp.mjs"


def coding_mcp(browser: bool, browser_engine: str, research: tuple[str, bool] | None) -> dict:
    servers = dict(browser_mcp(browser_engine)["mcpServers"]) if browser else {}
    if research is not None:
        session, search = research
        servers["research"] = {"command": "node", "args": [RESEARCH_MCP, "serve", session, "search" if search else "fetch"]}
    return {"mcpServers": servers}
BROWSER_RULE = """\
- You have a headless browser (the `browser` tools). When the change shows in a web page, start
  the app's dev server on localhost. Use a managed shell session if available and keep its session
  ID. Otherwise, start the server in the background and note its process ID (for example
  `python3 -m http.server 8080 >/tmp/server.log 2>&1 & echo $! >/tmp/server.pid` for static files,
  or the project's dev script), open it, check the change works, and take a screenshot of it: the
  browser saves screenshots in /tmp/playwright, never in the repository, and the person sees them.
  Read `browser_snapshot` for current element targets before clicking or typing; navigation may
  return a snapshot file link rather than the element list. Read relative snapshot paths under
  /tmp/playwright. For a screenshot, call `browser_take_screenshot` with a PNG filename such as
  `proof.png`. In Code Mode, call `await tools.browser.browser_take_screenshot({filename: "proof.png", type: "png"})`.
  When you're done, stop the managed shell session or kill the background process by its PID.
  The browser is for pages served inside the sandbox.
- If the browser tools are in your Code Mode catalog, call them through `execute`, for example
  `await tools.browser.browser_navigate({url: "http://localhost:8080"})`. Keep the results you need.
"""


@dataclass(frozen=True)
class Step:
    kind: str  # "text" (the agent's words), "tool" (what it did), "output" / "output-error", "step", "error"
    text: str
    ref: str | None = None  # a command and its output share it (the tool call's id)


MAX_OUTPUT = 8_000  # of a command's output: its start and, mostly, its end (where errors are)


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
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    # Of input_tokens: read from and written to the provider's cache (to price them when no cost is reported).
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    # Claude Code repeats a model call's usage on each of its content blocks: counted once.
    _calls: dict[str, tuple[int, int]] = field(default_factory=dict)
    # The tool calls of this run that ran a command: their results are kept as the command's output.
    _commands: set[str] = field(default_factory=set)
    # fx: each tool call's description, for when it fails (its result comes on a later line).
    _tools: dict[str, str] = field(default_factory=dict)
    # Claude Code: the tool calls it refused (`dontAsk`), said once whether its event or its result names them,
    # and each call's input, which its refusal event leaves out.
    _denied: set[str] = field(default_factory=set)
    _inputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The helpers (subagents) this turn started, by the engine's id for each: what Codes lists them as.
    _helpers: dict[str, str] = field(default_factory=dict)
    _helpers_ended: set[str] = field(default_factory=set)
    # Steps only `read_usage` learns, after the turn (OpenCode: how its subagents ended): the runner adds them.
    late: list[Step] = field(default_factory=list)
    _started: bool = False  # Claude Code: its start was said

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class Parsed:
    steps: list[Step] = field(default_factory=list)
    summary: str | None = None  # the agent's final message, when this line carried it
    failed: str | None = None  # the tool reported it couldn't finish
    profile_digest: str | None = None  # the session's system profile, when the tool reported one (fx)
    # A person's messages to the running turn (fx): (id, state, message) as the driver reports them, and
    # whether the turn's inbox is open to take them.
    steering: list[tuple[str, str, str | None]] = field(default_factory=list)
    steering_open: bool = False
    # A piece of the message Kai is writing now, as the engine streams it (its whole message is a "text" step,
    # later): Code shows it live (`live.py`). Only an engine that streams its words sets it.
    live: str = ""


class CodingTool(Protocol):
    """What the runner and sandboxes need from a coding tool; nothing outside this module names one."""

    agent: CodingAgent
    name: str  # the engine, for logs and the record only: people see Kai (`CODING_AGENT_NAME`), never this
    provider: str  # whose model it runs on, as dotrix names it ("anthropic"): the key it takes (`run_key`)
    key_env: str  # the model key's environment variable
    provider_type: str  # its OpenShell provider profile
    api_host: str  # where its model API is (the Docker sandbox lets it through, nothing else)
    resumes: bool  # its conversation carries over between turns (saved, and restored in a fresh sandbox)
    browser: bool  # it can use the sandbox's browser (Playwright MCP)

    def command(self, model: str | None, browser: bool = False, browser_engine: str = "playwright", *, research: tuple[str, bool] | None = None, effort: str | None = None, tuning: dict | None = None) -> list[str]: ...
    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]: ...
    # Shell, run in the sandbox: the session's conversation as base64 on stdout, and back from stdin.
    def save_state(self, session: uuid.UUID) -> str: ...
    def restore_state(self, session: uuid.UUID) -> str: ...
    # Shell whose stdout `read_usage` reads after a turn, for totals its events leave out (or None).
    def usage_command(self, session: uuid.UUID) -> str | None: ...
    def read_usage(self, output: str, usage: Usage) -> None: ...
    def sandbox_env(self, model_key: str) -> dict[str, str]: ...
    def model(self, settings: Settings) -> str | None: ...
    def parse(self, line: str, usage: Usage) -> Parsed: ...


class _NoUsageCommand:
    """Tools whose events already carry every token and the cost."""

    def usage_command(self, session: uuid.UUID) -> str | None:
        return None

    def read_usage(self, output: str, usage: Usage) -> None:
        return None


def _bare(model: str) -> str:
    """A model as its engine names it: "anthropic:claude-sonnet-5-5" → "claude-sonnet-5-5" (a bare name stays)."""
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
        case "TodoWrite" | "TaskCreate" | "TaskUpdate" | "TaskGet" | "TaskList":  # its own checklist
            return None
        case "Agent" | "Task":  # a subagent: one of Kai's workers, or its own general-purpose one
            return _asked(args.get("subagent_type"), args.get("description") or args.get("prompt"))
        case _:
            return f"Used {name}"


def _asked(who: Any, task: Any) -> str:
    return f"Asked {_clip(str(who or 'a helper'), 40)} to {_clip(str(task or 'help'), 120)}"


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


# A helper's states as Codes lists them (`background-<state>`, as fx's driver reports its workers).
_HELPER_ENDS = {"completed": "done", "failed": "failed", "errored": "failed", "error": "failed",
                "killed": "stopped", "stopped": "stopped", "interrupted": "stopped", "shutdown": "stopped"}


def _claude_helper(event: dict[str, Any], usage: Usage) -> Step | None:
    """A subagent starting (`task_started`, `local_agent`) or ending (`task_notification`), as Claude Code 2.1.323
    reports them: Codes lists it with Kai's background tasks, by its task id. Its other tasks aren't helpers."""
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


def _denied_step(denial: dict[str, Any], usage: Usage) -> Step | None:
    """A tool call Claude Code refused, as a step: once per call (its `permission_denied` event and its
    result's `permission_denials` both name it; only the result carries the call's input)."""
    ref = str(denial.get("tool_use_id") or "")
    if ref and ref in usage._denied:
        return None
    if ref:
        usage._denied.add(ref)
    name = str(denial.get("tool_name") or "")
    args = denial.get("tool_input") or usage._inputs.get(ref) or {}
    path = _relative(str(args.get("file_path") or args.get("path") or ""))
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


class ClaudeCode(_NoUsageCommand):
    agent = CodingAgent.CLAUDE_CODE
    name = "Claude Code"
    provider = "anthropic"
    key_env = "ANTHROPIC_API_KEY"
    provider_type = "dotrix-claude-code"
    api_host = "api.anthropic.com"
    resumes = True
    browser = True

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return ["--resume", str(session)] if resumed else ["--session-id", str(session)]

    def save_state(self, session: uuid.UUID) -> str:  # its transcript: ~/.claude
        return 'cd "$HOME" && [ -d .claude ] && tar -cz .claude | base64 -w0'

    def restore_state(self, session: uuid.UUID) -> str:
        return 'cd "$HOME" && base64 -d | tar -xz'

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key}

    def model(self, settings: Settings) -> str | None:
        return settings.coding_claude_model

    def command(self, model: str | None, browser: bool = False, browser_engine: str = "playwright", *, research: tuple[str, bool] | None = None, effort: str | None = None, tuning: dict | None = None) -> list[str]:
        """`browser`: give it the browser (a sandbox with the coding image; not the local one).

        Not `--bare`: it offers only Bash, Edit and Read, whatever `--tools` says, so no subagents. What `--bare`
        kept out stays out another way (checked on 2.1.323 against a scripted model, with the repository's and the
        home folder's settings hooks, agents, skills, CLAUDE.md and AGENTS.md planted): `--setting-sources ""` loads
        no settings file, `--disable-slash-commands` no skill or command, `--strict-mcp-config` no MCP server, and
        `CLAUDE_ENV` the rest. A subagent gets only tools inside `--tools`, under the same `dontAsk` rules."""
        from dotrix_engine.coding_helpers import claude_agents, workers

        allowed = CLAUDE_TOOLS + (f",mcp__{BROWSER_SERVER}" if browser else "")
        if research is not None:
            allowed += ",mcp__research"
        argv = [
            "env", *CLAUDE_ENV,
            "claude", "-p", "--setting-sources", "", "--disable-slash-commands", "--output-format", "stream-json",
            "--include-partial-messages", "--verbose", "--permission-mode", "dontAsk", "--tools", CLAUDE_TOOLS, "--allowedTools", allowed,
            "--disallowedTools", "WebFetch,WebSearch", "--strict-mcp-config", "--agents", claude_agents(workers(tuning=tuning)),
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
            if usage._started:  # again, when a subagent's report comes back: the same turn going on
                return out
            usage._started = True
            out.steps.append(Step("step", f"Started ({event.get('model') or 'default model'})"))
            for server in event.get("mcp_servers") or []:  # a server that didn't start is said, not skipped
                if server.get("name") == BROWSER_SERVER and server.get("status") != "connected":
                    out.steps.append(Step("error", f"The browser didn't start ({server.get('status') or 'unknown'})"))
        elif kind == "system" and event.get("subtype") == "api_retry":
            error = str(event.get("error") or event.get("error_status") or "error")
            if event.get("error_status") in (401, 403):  # retrying won't help: stop now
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
            # Its words as the model writes them (`--include-partial-messages`): Kai's own, not a subagent's. The
            # whole message follows as an `assistant` event.
            delta = (event.get("event") or {}).get("delta") or {}
            if not event.get("parent_tool_use_id") and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                out.live = delta["text"]
        elif kind == "assistant":
            message = event.get("message") or {}
            # A subagent's own messages carry the Agent call that started it: its words are its report's, not Kai's,
            # and what it does is named for it.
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
                    int(calls.get("input_tokens") or 0) + int(calls.get("cache_creation_input_tokens") or 0)
                    + int(calls.get("cache_read_input_tokens") or 0),
                    int(calls.get("output_tokens") or 0),
                )
                usage.input_tokens = sum(i for i, _ in usage._calls.values())
                usage.output_tokens = sum(o for _, o in usage._calls.values())
        elif kind == "user":  # the results of its tool calls: a command's output is kept
            for block in (event.get("message") or {}).get("content") or []:
                # A refused call's result is the engine's own refusal text (which names it): its step says it.
                if isinstance(block, dict) and block.get("type") == "tool_result" \
                        and block.get("tool_use_id") in usage._commands and block.get("tool_use_id") not in usage._denied:
                    out.steps.append(output_step(_tool_result_text(block.get("content")), block["tool_use_id"],
                                                 failed=bool(block.get("is_error"))))
        elif kind == "result":
            totals = event.get("usage") or {}
            if totals:
                usage.input_tokens = max(usage.input_tokens, int(totals.get("input_tokens") or 0)
                                         + int(totals.get("cache_creation_input_tokens") or 0)
                                         + int(totals.get("cache_read_input_tokens") or 0))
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


class Codex(_NoUsageCommand):
    agent = CodingAgent.CODEX
    name = "Codex"
    provider = "openai"
    key_env = "OPENAI_API_KEY"
    provider_type = "dotrix-codex"
    api_host = "api.openai.com"
    resumes = False  # `--ephemeral`: each turn starts afresh
    browser = True  # Playwright MCP as `mcp_servers.browser` (checked on Codex 0.169.0, 2026-11-13)

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return []

    def save_state(self, session: uuid.UUID) -> str:
        raise NotImplementedError("Codex doesn't resume")

    def restore_state(self, session: uuid.UUID) -> str:
        raise NotImplementedError("Codex doesn't resume")

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key, "CODEX_API_KEY": model_key}  # CODEX_API_KEY: what `codex exec` reads

    def model(self, settings: Settings) -> str | None:
        return settings.coding_codex_model

    def command(self, model: str | None, browser: bool = False, browser_engine: str = "playwright", *, research: tuple[str, bool] | None = None, effort: str | None = None, tuning: dict | None = None) -> list[str]:
        # `project_doc_max_bytes=0`: the repository's AGENTS.md is data, never Codex's instructions (it would
        # otherwise reach the model as `<INSTRUCTIONS>`; checked on 0.166.0 and 0.169.0 against a scripted model).
        # Its subagents (`multi_agent`, on by default) inherit this sandbox and are capped (`codex_settings`); checked
        # on 0.169.0 against a scripted model: `spawn_agent` and `wait` come as `collab_tool_call` items.
        from dotrix_engine.coding_helpers import codex_settings

        argv = ["codex", "exec", "--json", "--skip-git-repo-check", "--sandbox", "danger-full-access", "--ephemeral",
                "-c", "project_doc_max_bytes=0", *codex_settings()]
        argv += ["-c", f'model="{_bare(model)}"'] if model else []
        argv += ["-c", f"model_reasoning_effort={json.dumps(effort)}"] if effort else []  # `reasoning.effort`
        mcp = coding_mcp(browser, browser_engine, research)
        if not mcp["mcpServers"]:
            return argv + ["-"]
        # The browser as a Codex MCP server (`-c` takes TOML values, which these JSON strings and arrays are). Codex
        # calls it without asking (danger-full-access) and goes on silently if it doesn't start, so mcp-check.mjs says
        # so first; it never fails the turn, and a missing check (an older image) only goes unsaid.
        for name, server in mcp["mcpServers"].items():
            argv += ["-c", f"mcp_servers.{name}.command={json.dumps(server['command'])}",
                     "-c", f"mcp_servers.{name}.args={json.dumps(server['args'])}"]
        argv.append("-")
        return ["sh", "-c", 'node "$1" --mcp-config "$2"; shift 2; exec "$@"', "sh", MCP_CHECK, json.dumps(mcp), *argv]

    def parse(self, line: str, usage: Usage) -> Parsed:
        out = Parsed()
        event = _json(line)
        if event is None:
            return out
        kind = event.get("type")
        item = event.get("item") or {}
        if kind == "thread.started":
            out.steps.append(Step("step", "Started"))
        elif kind == "warning" and str(event.get("message", "")).strip():  # mcp-check.mjs: the browser didn't start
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
                    out.steps.append(output_step(str(item.get("aggregated_output") or ""), item.get("id"),
                                                 failed=item.get("exit_code") not in (0, None)))
                case "agent_message" if str(item.get("text", "")).strip():
                    out.steps.append(Step("text", _clip(item["text"])))
                    out.summary = str(item["text"])[:20_000]
                case "file_change":
                    for change in item.get("changes") or []:
                        out.steps.append(Step("tool", f"Edited {_relative(str(change.get('path', '')))}"))
        elif kind == "turn.completed":
            turn = event.get("usage") or {}
            usage.input_tokens += int(turn.get("input_tokens") or 0)  # cached reads included, as OpenAI counts
            usage.cached_input_tokens += int(turn.get("cached_input_tokens") or 0)
            usage.output_tokens += int(turn.get("output_tokens") or 0)
        elif kind in ("turn.failed", "error"):
            message = (event.get("error") or {}).get("message") if kind == "turn.failed" else event.get("message")
            out.failed = _clip(str(message or f"{CODING_AGENT_NAME} stopped"), 500)
        return out


def codex_helpers(item: dict[str, Any], usage: Usage) -> list[Step]:
    """A Codex `collab_tool_call` (0.169.0) as steps: `spawn_agent` starts helpers (`receiver_thread_ids`, listed with
    Kai's background tasks by thread id), and any call's `agents_states` says how each is doing. Shared with the
    local runner, whose turns print the same events."""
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
        if key in usage._helpers and ended and key not in usage._helpers_ended:  # closing a finished one isn't news
            usage._helpers_ended.add(key)
            steps.append(Step(f"background-{ended}", usage._helpers[key], f"worker:{key}"))
    return steps


@dataclass(frozen=True)
class OpenCodeProvider:
    """A provider OpenCode can run on: dotrix's name for it (as in "anthropic:claude-sonnet-5-5",
    and in `run_keys`), OpenCode's, and what the sandbox needs to let it through."""

    name: str
    opencode: str  # OpenCode's provider id ("anthropic/claude-sonnet-5-5")
    label: str
    key_env: str  # the key's variable, which OpenCode reads
    api_host: str
    setting: str  # Settings attribute with the server's key


OPENCODE_PROVIDERS = {
    p.name: p for p in (
        OpenCodeProvider("anthropic", "anthropic", "Anthropic", "ANTHROPIC_API_KEY", "api.anthropic.com",
                         "anthropic_api_key"),
        OpenCodeProvider("openai", "openai", "OpenAI", "OPENAI_API_KEY", "api.openai.com",
                         "openai_api_key"),
        OpenCodeProvider("google_genai", "google", "Google", "GOOGLE_API_KEY", "generativelanguage.googleapis.com",
                         "google_api_key"),
        OpenCodeProvider("xai", "xai", "xAI (Grok)", "XAI_API_KEY", "api.x.ai", "xai_api_key"),
        OpenCodeProvider("deepseek", "deepseek", "DeepSeek", "DEEPSEEK_API_KEY", "api.deepseek.com", "deepseek_api_key"),
        OpenCodeProvider("mistral", "mistral", "Mistral", "MISTRAL_API_KEY", "api.mistral.ai", "mistral_api_key"),
        OpenCodeProvider("groq", "groq", "Groq", "GROQ_API_KEY", "api.groq.com", "groq_api_key"),
        OpenCodeProvider("openrouter", "openrouter", "OpenRouter", "OPENROUTER_API_KEY", "openrouter.ai", "openrouter_api_key"),
        OpenCodeProvider("nvidia", "nvidia", "NVIDIA", "NVIDIA_API_KEY", "integrate.api.nvidia.com", "nvidia_api_key"),
    )
}
# Never offered to the model: the sandbox can't reach the web, and a run has nobody to answer.
OPENCODE_DENIED = ("webfetch", "websearch", "question")
OPENCODE_DATA = ".local/share/opencode"  # under $HOME; also holds a git copy of the worktree, so never saved whole


def opencode_session(session: uuid.UUID) -> str:
    """OpenCode's id for a dotrix session: `-s` makes the session with it, then continues it."""
    return f"ses_{session.hex}"


def _describe_opencode_tool(name: str, args: dict[str, Any]) -> str | None:
    if name.startswith(f"{BROWSER_SERVER}_"):
        return _describe_browser(name.removeprefix(f"{BROWSER_SERVER}_"), args)
    path = _relative(str(args.get("path") or ""))
    match name:
        case "shell":
            return f"Ran {_clip(str(args.get('command', '')), 160)}"
        case "edit":
            return f"Edited {path}"
        case "write":
            return f"Wrote {path}"
        case "read":
            return f"Read {path}"
        case "glob" | "grep":
            return f"Searched for {_clip(str(args.get('pattern', '')), 80)}"
        case "execute":
            return "Used the browser" if f"tools.{BROWSER_SERVER}" in str(args.get("code", "")) else "Ran a script"
        case "subagent":
            return _asked(args.get("agent"), args.get("description") or args.get("prompt"))
        case "skill":
            return None
        case _:
            return f"Used {name}"


def _opencode_helper(state: dict[str, Any], said: str | None, usage: Usage) -> list[Step]:
    steps = [Step("tool", said)] if said else []
    child = _clip(str(((state.get("metadata") or {}).get("metadata") or {}).get("sessionID") or ""), 80)
    if child and child not in usage._helpers:
        args = state.get("input") or {}
        usage._helpers[child] = _clip(f"{args.get('agent') or 'a helper'}: {args.get('description') or ''}".rstrip(": "), 300)
        steps.append(Step("background-running", usage._helpers[child], f"worker:{child}"))
    return steps


def _tokens(part: dict[str, Any]) -> tuple[int, int]:
    tokens = part.get("tokens") or {}
    cache = tokens.get("cache") or {}
    return (int(tokens.get("input") or 0) + int(cache.get("read") or 0) + int(cache.get("write") or 0),
            int(tokens.get("output") or 0) + int(tokens.get("reasoning") or 0))


# After a turn: the session's running cost, this turn's steps (each step is an assistant message;
# the last one never reaches the event stream) and how its subagents ended (each one's report comes back
# as a `synthetic` message, `<subagent sessionID="…" state="…">`, which the stream doesn't show either; checked
# on 2.3.0), read in the sandbox so a long session's export never has to come back whole.
_OPENCODE_TOTALS = (
    "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const d=JSON.parse(s);let turn=[],helpers=[];"
    "for(const m of d.messages||[]){if(m.type==='user'){turn=[];helpers=[]}"
    "else if(m.type==='assistant')turn.push({id:m.id,tokens:m.tokens});"
    "else if(m.type==='synthetic'){const f=/^<subagent sessionID=\"([^\"]+)\" state=\"([^\"]+)\"/.exec(m.text||'');"
    "if(f)helpers.push([f[1],f[2]])}}"
    "console.log(JSON.stringify({cost:(d.info||{}).cost,turn,helpers}))})"
)


class OpenCode:
    """OpenCode 2 on one provider. Checked against a fake model (2.1.4, 2.3.0): the brief on stdin, `-s` our
    session id, events `step_start` / `text` / `tool_use` / `step_finish` / `error`, SIGINT stops it."""

    agent = CodingAgent.OPENCODE
    name = "OpenCode"
    resumes = True
    browser = True  # Playwright MCP through the pinned CLI's Code Mode catalog

    def __init__(self, provider: OpenCodeProvider) -> None:
        self.opencode_provider = provider
        self.provider = provider.name
        self.key_env, self.api_host = provider.key_env, provider.api_host
        self.provider_type = f"dotrix-opencode-{provider.opencode}"  # infra/coding/dotrix-opencode-*.yaml

    def _env(self, model: str | None = None, *, browser: bool = False, browser_engine: str = "playwright", research: tuple[str, bool] | None = None,
             effort: str | None = None, tuning: dict | None = None) -> list[str]:
        """Its settings, before every command (`env …`): the same in each sandbox, OpenShell's too,
        which passes the sandbox nothing but the key. None of them is a secret."""
        from dotrix_engine.coding_helpers import opencode_agents, workers

        config: dict[str, Any] = {
            "enabled_providers": [self.opencode_provider.opencode],  # not every provider it finds credentials for
            "permission": {tool: "deny" for tool in OPENCODE_DENIED},
            "autoupdate": False,
            # Kai's workers beside OpenCode's own `general` and `explore`, which its `subagent` tool starts (2.3.0).
            "agents": opencode_agents(workers(tuning=tuning), OPENCODE_DENIED, self.opencode_provider.opencode),
        }
        # Always the provider's own API: nothing in the worker's environment redirects the key.
        if endpoint := PROVIDERS[self.provider].base_url:
            config["provider"] = {self.opencode_provider.opencode: {"options": {"baseURL": endpoint}}}
        if model:
            # The pinned CLI's built-in catalogue may predate a platform-configured model.
            options = OPENCODE_EFFORT[self.provider](effort) if effort and self.provider in OPENCODE_EFFORT else None
            config.setdefault("provider", {}).setdefault(self.opencode_provider.opencode, {})["models"] = {
                model.partition(":")[2]: {"options": options} if options else {},
                # A worker's own model, described like Kai's (the pinned CLI's catalogue may not list it).
                **{w["model"].partition(":")[2]: {} for w in workers(tuning=tuning)
                   if w.get("model") and w["model"] != model},
            }
        if servers := coding_mcp(browser, browser_engine, research)["mcpServers"]:
            config["mcp"] = {name: {"type": "local", "command": [server["command"], *server["args"]]}
                             for name, server in servers.items()}
        return [
            f"OPENCODE_CONFIG_CONTENT={json.dumps(config, separators=(',', ':'))}",
            "OPENCODE_DISABLE_PROJECT_CONFIG=1",  # the repo's opencode.json is data, not config
            "OPENCODE_DISABLE_MODELS_FETCH=1",  # its built-in model list: the sandbox reaches one host only
            "OPENCODE_DISABLE_AUTOUPDATE=1",
        ]

    def _shell(self, args: str) -> str:
        return "env " + " ".join(shlex.quote(pair) for pair in self._env()) + f" opencode {args}"

    def command(self, model: str | None, browser: bool = False, browser_engine: str = "playwright", *, research: tuple[str, bool] | None = None, effort: str | None = None, tuning: dict | None = None) -> list[str]:
        argv = ["env", *self._env(model, browser=browser, browser_engine=browser_engine, research=research, effort=effort,
                                  tuning=tuning),
                "opencode", "run", "--standalone", "--format", "json", "--auto"]
        if model:
            argv += ["-m", f"{self.opencode_provider.opencode}/{model.partition(':')[2] or model}"]
        if not browser and research is None:
            return argv
        mcp = coding_mcp(browser, browser_engine, research)
        return ["sh", "-c", 'node "$1" --mcp-config "$2"; shift 2; exec "$@"', "sh", MCP_CHECK, json.dumps(mcp), *argv]

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return ["-s", opencode_session(session)]  # made the first time, continued after

    def save_state(self, session: uuid.UUID) -> str:
        sid = shlex.quote(opencode_session(session))
        return self._shell(f"session export --standalone {sid} </dev/null") + " | gzip | base64 -w0"

    def restore_state(self, session: uuid.UUID) -> str:
        return ("base64 -d | gunzip > /tmp/opencode-session.json && "
                + self._shell("session import --standalone /tmp/opencode-session.json </dev/null >/dev/null"))

    def usage_command(self, session: uuid.UUID) -> str | None:
        sid = shlex.quote(opencode_session(session))
        return self._shell(f"session export --standalone {sid} </dev/null") + f" | node -e {shlex.quote(_OPENCODE_TOTALS)}"

    def read_usage(self, output: str, usage: Usage) -> None:
        totals = _json(output.strip().splitlines()[-1] if output.strip() else "")
        if totals is None:
            return
        for step in totals.get("turn") or []:  # the steps the stream didn't report
            if step.get("id") and step["id"] not in usage._calls:
                usage._calls[step["id"]] = _tokens(step)
        usage.input_tokens = sum(i for i, _ in usage._calls.values())
        usage.output_tokens = sum(o for _, o in usage._calls.values())
        if totals.get("cost") is not None:
            usage.cost_usd = float(totals["cost"])  # the session's running total, like Claude Code's
        for helper, state in totals.get("helpers") or []:
            key = _clip(str(helper), 80)
            if key in usage._helpers and key not in usage._helpers_ended:
                usage._helpers_ended.add(key)
                ended = _HELPER_ENDS.get(str(state), "ended")
                usage.late.append(Step(f"background-{ended}", usage._helpers[key], f"worker:{key}"))

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key}

    def model(self, settings: Settings) -> str | None:
        return settings.coding_opencode_model

    def parse(self, line: str, usage: Usage) -> Parsed:
        out = Parsed()
        event = _json(line)
        if event is None:
            return out
        part = event.get("part") or {}
        match event.get("type"):
            case "warning" if str(event.get("message", "")).strip():
                out.steps.append(Step("error", _clip(str(event["message"]))))
            case "text" if str(part.get("text", "")).strip():
                out.steps.append(Step("text", _clip(part["text"])))
                out.summary = str(part["text"])[:20_000]  # the last one is its final message
            case "tool_use":
                state = part.get("state") or {}
                # OpenCode 2.3.0 records the actual MCP calls made by execute here. Use that
                # evidence for browser steps rather than treating the whole script as one action.
                nested = (state.get("metadata") or {}).get("metadata") or {}
                browser_calls = [call for call in nested.get("toolCalls", [])
                                 if str(call.get("tool", "")).startswith(f"{BROWSER_SERVER}.")]
                if part.get("tool") == "execute" and browser_calls:
                    for call in browser_calls:
                        if call.get("status") == "error":
                            out.steps.append(Step("error", _clip(f"The browser: {state.get('output') or 'action failed'}")))
                        else:
                            out.steps.append(Step("tool", _describe_browser(
                                call["tool"].removeprefix(f"{BROWSER_SERVER}."), call.get("input") or {},
                            )))
                    if ((nested.get("error") or state.get("status") == "error")
                            and not any(call.get("status") == "error" for call in browser_calls)):
                        detail = state.get("error") or state.get("output") or "failed"
                        out.steps.append(Step("error", _clip(f"The browser script: {detail}")))
                    return out
                if part.get("tool") in ("todowrite", "TodoWrite") and isinstance(state.get("input"), dict):
                    if plan := _plan_step(state["input"].get("todos")):
                        out.steps.append(plan)
                    return out
                said = _describe_opencode_tool(str(part.get("tool")), state.get("input") or {})
                if part.get("tool") == "subagent" and state.get("status") == "completed":
                    # It works in the background, in a child session (its id in the call's metadata): listed with
                    # Kai's background tasks; how it ended comes from the session's export after the turn.
                    out.steps += _opencode_helper(state, said, usage)
                    return out
                command = part.get("tool") in ("shell", "bash")
                ref = str(part.get("callID") or part.get("id") or "") or None if command else None
                script_error = part.get("tool") == "execute" and nested.get("error")
                if (state.get("status") == "error" or script_error) and not command:  # commands show in the Terminal instead
                    detail = state.get("error") or (state.get("output") if script_error else None) or "failed"
                    out.steps.append(Step("error", _clip(f"{said or part.get('tool')}: {detail}")))
                elif said:
                    out.steps.append(Step("tool", said, ref))
                if command and state.get("status") in ("completed", "error") and (state.get("output") or state.get("error")):
                    metadata = state.get("metadata") or {}
                    out.steps.append(output_step(str(state.get("output") or state.get("error") or ""), ref,
                                                 failed=state.get("status") == "error" or metadata.get("exit") not in (0, None)))
            case "step_finish":
                if part.get("messageID"):
                    usage._calls[part["messageID"]] = _tokens(part)
                    usage.input_tokens = sum(i for i, _ in usage._calls.values())
                    usage.output_tokens = sum(o for _, o in usage._calls.values())
            case "error":
                error = event.get("error") or {}
                out.failed = _clip(str(error.get("message") or error.get("type") or f"{CODING_AGENT_NAME} stopped"), 500)
        return out


# fx: OpenAI-compatible endpoints only (fx's custom providers speak Chat Completions): those of its chat preview
# (agents/fx_pilot.py), and Anthropic's OpenAI-compatible endpoint (checked with fx 0.0.16 on Claude Haiku 5.5,
# 2026-10-30); the key's variable and host as OpenCode has them.
# How each engine asks a provider for an effort level (core/model_effort.py), checked on the pinned binaries against
# a recording model API (2026-11-28): Claude Code's `--effort` (`output_config.effort`), Codex's
# `model_reasoning_effort` (`reasoning.effort`), OpenCode's per-model options below, and fx's `reasoning_efforts`
# (each level's request fields; fx on Anthropic speaks Anthropic's own Messages API, `FX_PROTOCOLS`, since its
# OpenAI-compatible endpoint ignores effort).
EFFORT_NAMES = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
OPENCODE_EFFORT: dict[str, Any] = {
    "anthropic": lambda level: {"effort": level},
    "google_genai": lambda level: {"thinkingConfig": {"thinkingLevel": level}},
    "openrouter": lambda level: {"reasoning": {"effort": level}},
    **{name: (lambda level: {"reasoningEffort": level}) for name in ("openai", "xai", "deepseek", "groq")},
}
FX_EFFORT: dict[str, Any] = {
    "anthropic": lambda level: {"output_config": {"effort": level}},
    "openrouter": lambda level: {"reasoning": {"effort": level}},
    **{name: (lambda level: {"reasoning_effort": level}) for name in ("openai", "xai", "deepseek", "groq")},
}


def takes_effort(agent: CodingAgent, provider: str) -> bool:
    """Whether this engine can send an effort level to this provider's models."""
    return {
        CodingAgent.CLAUDE_CODE: provider == "anthropic",
        CodingAgent.CODEX: provider == "openai",
        CodingAgent.OPENCODE: provider in OPENCODE_EFFORT,
        CodingAgent.FX: provider in FX_EFFORT,
    }.get(agent, False)


# The API fx speaks to a provider where it isn't the OpenAI-compatible one: Anthropic's Messages API takes an effort
# level and keeps Claude's thinking between turns. A session keeps the protocol it started with (fx-acp.mjs saves it
# with the session).
FX_PROTOCOLS = {"anthropic": "anthropic-messages"}
# The header a provider reads its key from, when it isn't `Authorization: Bearer` (on either API): fx sends it from the
# key's variable, and both sandboxes write the key into it (`docker_cloud.key_injection`, dotrix-fx-anthropic.yaml).
FX_KEY_HEADERS = {"anthropic": "x-api-key"}

FX_ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    **{name: provider.base_url for name, provider in PROVIDERS.items() if provider.base_url},
}
FX_PROVIDERS = {name: p for name, p in OPENCODE_PROVIDERS.items() if name in FX_ENDPOINTS}
FX_DATA = ".fx"  # under $HOME: fx's sessions, and ours (`.fx/dotrix`: the fx session of each dotrix session)
FX_STOPS = {  # a turn that ended any other way than end_turn: what the person reads
    "cancelled": "Stopped",
    "max_tokens": "The model's output limit was reached",
    "max_turn_requests": f"{CODING_AGENT_NAME} reached its step limit for one turn",
    "refusal": "The model refused",
    "refused": "The model refused",
}


def _describe_fx_tool(name: str, title: str, args: dict[str, Any]) -> str | None:
    if name.startswith(f"mcp_{BROWSER_SERVER}_"):  # fx names an MCP server's tools mcp_<server>_<tool>
        return _describe_browser(name.removeprefix(f"mcp_{BROWSER_SERVER}_"), args)
    path = _relative(str(args.get("path") or args.get("file_path") or ""))
    request = args.get("request") if isinstance(args.get("request"), dict) else {}
    match name:
        case "shell":
            command = request.get("command") or args.get("command")
            return f"Ran {_clip(str(command), 160)}" if command else None  # its other actions read a running one
        case "edit_file":
            return f"Edited {path}"
        case "write_file":
            return f"Wrote {path}"
        case "read_file":
            return f"Read {path}"
        case "glob_files" | "grep_files":
            return f"Searched for {_clip(str(args.get('pattern') or args.get('query') or ''), 80)}"
        case "subagent":  # fx: {"action": "message", "agent": ..., "message": ...}, flat or under "request"
            sent = request or args
            if sent.get("action") not in (None, "message"):
                return None  # wait, status, stop and close only read or end a worker
            who = str(sent.get("agent") or "a worker")
            task = sent.get("message") or args.get("description") or args.get("prompt") or ""
            return f"Asked {_clip(who, 40)} to {_clip(str(task), 120)}"
        case "read_tool_result" | "skill" | "skill_search" | "capability_search":
            return None
        case _:
            return _clip(title, 160) if title else f"Used {name}"


STEER_STATES = frozenset({"sent", "accepted", "delivered", "cancelled", "rejected"})
# A background task's states as the fx driver reports them. "ended": a worker still at work when the turn ended, or a
# command still running when its sandbox was let go (the worker records that between turns, runner.watch_background).
BACKGROUND_STATES = frozenset({"running", "done", "failed", "stopped", "ended"})


class Fx:
    """fx on one OpenAI-compatible provider, through ACP (infra/coding/fx-acp.mjs prints its JSON lines). Checked
    with the real fx 0.0.16 against a fake model and on Claude Haiku 5.5 (a turn, resume, a restored session, Stop),
    and against a fake ACP server in tests/unit/test_fx_coding.py."""

    agent = CodingAgent.FX
    name = "fx"
    resumes = True  # fx saves its sessions under ~/.fx; the driver continues ours with --resume
    browser = True  # Playwright MCP, as Claude Code has it, passed to fx by the driver (checked on fx 0.0.16, 2026-11-13)

    def __init__(self, provider: OpenCodeProvider, driver: str = "/opt/dotrix/fx-acp.mjs") -> None:
        self.fx_provider = provider
        self.driver = driver
        self.provider = provider.name
        self.key_env, self.api_host = provider.key_env, provider.api_host
        self.provider_type = f"dotrix-fx-{provider.opencode}"  # infra/coding/dotrix-fx-*.yaml

    def _base_url(self) -> str:
        return FX_ENDPOINTS[self.provider]  # always the provider's own API

    def command(self, model: str | None, browser: bool = False, browser_engine: str = "playwright", *, research: tuple[str, bool] | None = None, effort: str | None = None, tuning: dict | None = None) -> list[str]:
        name = (model or "").partition(":")[2] or (model or "")
        argv = ["node", self.driver, "--base-url", self._base_url(), "--key-env", self.key_env, "--model", name]
        if protocol := FX_PROTOCOLS.get(self.provider):
            argv += ["--protocol", protocol]
        if header := FX_KEY_HEADERS.get(self.provider):
            argv += ["--key-header", header]
        if body := FX_EFFORT.get(self.provider):
            # Every level name with this provider's request field (fx's `reasoning_efforts`): the same for each turn,
            # so the session's engine is kept when the level changes; `--effort` picks this turn's (none: `auto`).
            levels = {level: body(level) for level in EFFORT_NAMES}
            argv += ["--efforts", base64.b64encode(json.dumps(levels).encode()).decode(), "--effort", effort or "auto"]
        return argv + (["--mcp-config", json.dumps(coding_mcp(browser, browser_engine, research))] if browser or research is not None else [])

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return ["--session", session.hex, *(["--resume"] if resumed else [])]

    # Kai's contract goes to fx as the session's system profile, not in the prompt (`profile_args`).
    takes_profile = True
    # A person can steer a running turn: the driver's inbox (`steer_args`), each message sent to fx as a steering
    # prompt that joins the turn at its next step.
    steers = True

    def steer_args(self, run: uuid.UUID) -> list[str]:
        return ["--steer-dir", run.hex]

    def profile_args(self, contract: str, pinned: str | None, *, plan: bool = False, tuning: dict | None = None) -> list[str]:
        """The driver's arguments for Kai's profile: the contract and Kai's workers (`workers.WORKERS`, with the
        session's tuned models and effort levels), which a new session starts with, and the digest Dotrix recorded for
        this session, which a resumed one must match (and whose saved workers it keeps)."""
        from dotrix_engine.coding_helpers import workers

        workers_list = [{**w, **({"model": _bare(w["model"])} if w.get("model") else {})}
                        for w in workers(commands=not plan, tuning=tuning)]
        encoded = base64.b64encode(contract.encode()).decode()
        workers = base64.b64encode(json.dumps(workers_list).encode()).decode()
        return ["--profile", encoded, "--workers", workers,
                *(["--profile-digest", pinned] if pinned else []), *(["--plan"] if plan else [])]

    def save_state(self, session: uuid.UUID) -> str:  # its sessions and ours; the settings are written each turn
        return f'cd "$HOME" && [ -d {FX_DATA} ] && tar -cz --exclude={FX_DATA}/settings.json {FX_DATA} | base64 -w0'

    def restore_state(self, session: uuid.UUID) -> str:
        return 'cd "$HOME" && base64 -d | tar -xz'

    def usage_command(self, session: uuid.UUID) -> str | None:
        return None  # the turn's end carries its usage

    def read_usage(self, output: str, usage: Usage) -> None:
        return None

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key}

    def model(self, settings: Settings) -> str | None:
        return settings.coding_fx_model

    def parse(self, line: str, usage: Usage) -> Parsed:
        out = Parsed()
        event = _json(line)
        if event is None:
            return out
        match event.get("type"):
            case "started":
                said = "Continued the conversation" if event.get("resumed") else "Started"
                if event.get("fresh"):
                    said = "Started a new conversation (the earlier one couldn't be restored)"
                out.steps.append(Step("step", f"{said} ({event.get('model') or 'default model'})"))
                digest = event.get("profileDigest")
                if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
                    out.profile_digest = digest
            case "delta" if isinstance(event.get("text"), str):
                out.live = event["text"]
            case "text" if str(event.get("text", "")).strip():
                out.steps.append(Step("text", str(event["text"]).strip()[:4_000]))
            case "plan" if isinstance(event.get("entries"), list):
                if plan := _plan_step(event["entries"]):
                    out.steps.append(plan)
            case "warning" if str(event.get("message", "")).strip():  # the turn goes on: the browser didn't start
                out.steps.append(Step("error", _clip(str(event["message"]))))
            case "background" if event.get("task") in ("command", "worker") and event.get("state") in BACKGROUND_STATES:
                # A command Kai left running, or one of its workers: Codes lists each by `ref`, at its latest state.
                key = _clip(str(event.get("id") or ""), 80)
                if key:
                    out.steps.append(Step(f"background-{event['state']}", _clip(str(event.get("label") or key), 300),
                                          f"{event['task']}:{key}"))
            case "steering" if event.get("open") is True:
                out.steering_open = True
            case "steer" if event.get("state") in STEER_STATES and re.fullmatch(r"[0-9a-f-]{36}", str(event.get("id", ""))):
                message = _clip(str(event["message"]), 200) if event.get("message") else None
                out.steering.append((str(event["id"]), str(event["state"]), message))
                if event["state"] == "accepted":
                    out.steps.append(Step("step", "Took your message"))
            case "tool":
                ref = str(event.get("id") or "") or None
                name, args = str(event.get("name") or ""), event.get("input") if isinstance(event.get("input"), dict) else {}
                said = _describe_fx_tool(name, str(event.get("title") or ""), args)
                if said and event.get("agent"):  # one of Kai's workers (a subagent), named for the session
                    said = f"{said} ({_clip(str(event['agent']), 40)})"
                command = name == "shell" and said is not None
                if ref:
                    usage._tools[ref] = said or name
                    if command:
                        usage._commands.add(ref)
                if said:
                    out.steps.append(Step("tool", said, ref if command else None))
            case "tool_result":
                ref = str(event.get("id") or "")
                failed = event.get("status") == "failed"
                if ref in usage._commands:
                    out.steps.append(output_step(str(event.get("output") or ""), ref, failed=failed))
                elif failed:
                    detail = str(event.get("output") or "failed")
                    out.steps.append(Step("error", _clip(f"{usage._tools.get(ref) or 'A tool'}: {detail}")))
            case "done":
                totals = event.get("usage") or {}
                usage.cached_input_tokens = int(totals.get("cacheReadTokens") or 0)
                usage.cache_write_tokens = int(totals.get("cacheWriteTokens") or 0)
                usage.input_tokens = int(totals.get("inputTokens") or 0) + usage.cached_input_tokens + usage.cache_write_tokens
                usage.output_tokens = int(totals.get("outputTokens") or 0) + int(totals.get("reasoningTokens") or 0)
                reason = str(event.get("stopReason") or "end_turn")
                if reason != "end_turn":
                    out.failed = FX_STOPS.get(reason, f"{CODING_AGENT_NAME} stopped ({reason})")
                elif event.get("final"):
                    out.summary = str(event["final"])[:20_000]
            case "error":
                out.failed = _clip(str(event.get("message") or f"{CODING_AGENT_NAME} stopped"), 500)
        return out


def _json(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _describe_antigravity_tool(name: str, args: dict[str, Any]) -> str | None:
    if name.startswith("browser_") or "__browser_" in name:
        action = name.rsplit("__", 1)[-1]
        return _describe_browser(action, args)
    path = _relative(str(
        args.get("Path") or args.get("TargetFile") or args.get("AbsolutePath")
        or args.get("file_path") or args.get("path") or ""
    ))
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
    agent = CodingAgent.ANTIGRAVITY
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

    def model(self, settings: Settings) -> str | None:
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
        mcp = coding_mcp(browser, browser_engine, research)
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
        return ["sh", "-c", 'node "$1" --mcp-config "$2"; shift 2; exec "$@"', "sh", MCP_CHECK, json.dumps(mcp), *argv]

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


TOOLS: dict[CodingAgent, CodingTool] = {
    CodingAgent.CLAUDE_CODE: ClaudeCode(),
    CodingAgent.CODEX: Codex(),
    CodingAgent.ANTIGRAVITY: Antigravity(),
}


def tool_for(agent: CodingAgent, model: str | None = None, settings: Settings | None = None) -> CodingTool | None:
    """The tool for a run: OpenCode and fx are one per provider, from its model ("anthropic:…"); None
    when that provider isn't one they run on here."""
    if agent in TOOLS:
        return TOOLS[agent]
    name, _, rest = (model or "").partition(":")
    if agent is CodingAgent.FX:
        provider = FX_PROVIDERS.get(name)
        driver = settings.coding_fx_driver if settings is not None else "/opt/dotrix/fx-acp.mjs"
        return Fx(provider, driver) if provider is not None and rest else None
    provider = OPENCODE_PROVIDERS.get(name)
    return OpenCode(provider) if provider is not None and rest else None


def run_key(tool: CodingTool, settings: Settings, keys: dict[str, str]) -> str | None:
    """Only the requesting person's key for the selected provider."""
    if keys.get(tool.provider):
        return keys[tool.provider]
    return None


def coding_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    return [m for m in available_models(settings, *([settings.coding_opencode_model] if settings.coding_opencode_model else []),
                                       connected=set(providers))
            if m.partition(":")[0] in OPENCODE_PROVIDERS]


def fx_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    """The models fx can run on for these providers (OpenAI-compatible endpoints)."""
    return [m for m in available_models(settings, *([settings.coding_fx_model] if settings.coding_fx_model else []),
                                       connected=set(providers))
            if m.partition(":")[0] in FX_PROVIDERS]


def models_for(settings: Settings, agent: CodingAgent, providers: frozenset[str] | set[str]) -> list[str]:
    """The models this engine can code on with these providers."""
    if agent is CodingAgent.OPENCODE:
        return coding_models(settings, providers)
    if agent is CodingAgent.FX:
        return fx_models(settings, providers)
    if agent is CodingAgent.ANTIGRAVITY and not settings.coding_antigravity_cloud_enabled:
        return []
    native = TOOLS[agent].provider  # Claude Code: Anthropic's; Codex: OpenAI's; Antigravity: Google's
    also = [m for m in (TOOLS[agent].model(settings),) if m and ":" in m]
    return [m for m in available_models(settings, *also, connected=set(providers)) if m.partition(":")[0] == native]


# Which engine runs a model when the person hasn't set one that can: the Kai runtime's fx where it supports the
# provider, else the provider's own (Claude Code for Anthropic, Codex for OpenAI), else OpenCode.
AUTO_ENGINE = {"anthropic": CodingAgent.CLAUDE_CODE, "openai": CodingAgent.CODEX}


def kai_models(settings: Settings, providers: frozenset[str] | set[str]) -> list[str]:
    """Every model Kai can code on with these providers, whatever engine runs it: what a new session offers."""
    found: list[str] = []
    for agent in (CodingAgent.CLAUDE_CODE, CodingAgent.CODEX, CodingAgent.OPENCODE, CodingAgent.FX, CodingAgent.ANTIGRAVITY):
        found += [m for m in models_for(settings, agent, providers) if m not in found]
    return found


def engine_for(
    settings: Settings, model: str, providers: frozenset[str] | set[str], preferred: str | None = None,
) -> CodingAgent | None:
    """The engine Kai codes on for a model: the person's preferred engine (Account → Your models) when it can
    run that model, else the Kai runtime's fx (unless rolled back to legacy), else the provider's own, else OpenCode."""
    auto = AUTO_ENGINE.get(model.partition(":")[0], CodingAgent.OPENCODE)
    fallbacks = [auto, CodingAgent.OPENCODE] if settings.coding_agent == "legacy" else [CodingAgent.FX, auto, CodingAgent.OPENCODE]
    for name in dict.fromkeys([preferred, settings.coding_agent, *fallbacks]):
        if name in (None, "auto", "legacy") or name not in set(CodingAgent):
            continue
        agent = CodingAgent(name)
        if model in models_for(settings, agent, providers):
            return agent
    return None


def choose_agent(
    settings: Settings, providers: frozenset[str] | set[str] = frozenset(), *,
    preferred: str | None = None, preferred_model: str | None = None,
) -> CodingAgent | None:
    """A compatible personal/server default, otherwise fx (unless rolled back to legacy), then Codex, Claude Code, and OpenCode."""
    fallbacks = (
        [CodingAgent.CODEX, CodingAgent.CLAUDE_CODE, CodingAgent.OPENCODE]
        if settings.coding_agent == "legacy"
        else [CodingAgent.FX, CodingAgent.CODEX, CodingAgent.CLAUDE_CODE, CodingAgent.OPENCODE]
    )
    order = [preferred, settings.coding_agent, *fallbacks]
    for name in dict.fromkeys(order):
        if name in (None, "auto", "legacy") or name not in set(CodingAgent):
            continue
        agent = CodingAgent(name)
        if agent is CodingAgent.ANTIGRAVITY and not settings.coding_antigravity_cloud_enabled:
            continue
        model = model_for(settings, agent, providers, preferred_model=preferred_model)
        tool = tool_for(agent, model, settings)
        if tool and tool.provider in providers:
            return agent
    return None


def model_for(
    settings: Settings, agent: CodingAgent, providers: frozenset[str] | set[str] = frozenset(), *,
    preferred_model: str | None = None,
) -> str | None:
    if agent is CodingAgent.OPENCODE:
        models = coding_models(settings, providers)
        for model in (settings.coding_opencode_model, preferred_model):
            if model in models:
                return model
        # Other providers have no native tool; use OpenCode with their first allowed model.
        return next((m for m in models if m.partition(":")[0] not in ("openai", "anthropic")),
                    next(iter(models), None))
    if agent is CodingAgent.FX:
        models = fx_models(settings, providers)
        for model in (settings.coding_fx_model, preferred_model):
            if model in models:
                return model
        return next(iter(models), None)
    return TOOLS[agent].model(settings)
