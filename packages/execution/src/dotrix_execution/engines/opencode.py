"""Headless OpenCode engine adapter."""
from __future__ import annotations

import json
import shlex
import uuid
from dataclasses import dataclass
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
    _clip,
    _describe_browser,
    _json,
    _plan_step,
    _relative,
    output_step,
)
from .mcp import BROWSER_SERVER

EFFORT_NAMES = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
OPENCODE_EFFORT: dict[str, Any] = {
    "anthropic": lambda level: {"effort": level},
    "google_genai": lambda level: {"thinkingConfig": {"thinkingLevel": level}},
    "openrouter": lambda level: {"reasoning": {"effort": level}},
    **{name: (lambda level: {"reasoningEffort": level}) for name in ("openai", "xai", "deepseek", "groq")},
}
OPENCODE_DENIED = ("webfetch", "websearch", "question")
OPENCODE_DATA = ".local/share/opencode"

_OPENCODE_TOTALS = (
    "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const d=JSON.parse(s);let turn=[],helpers=[];"
    "for(const m of d.messages||[]){if(m.type==='user'){turn=[];helpers=[]}"
    "else if(m.type==='assistant')turn.push({id:m.id,tokens:m.tokens});"
    "else if(m.type==='synthetic'){const f=/^<subagent sessionID=\"([^\"]+)\" state=\"([^\"]+)\"/.exec(m.text||'');"
    "if(f)helpers.push([f[1],f[2]])}}"
    "console.log(JSON.stringify({cost:(d.info||{}).cost,turn,helpers}))})"
)


@dataclass(frozen=True)
class OpenCodeProvider:
    """Provider descriptor shared by OpenCode and fx adapters."""

    name: str
    opencode: str
    label: str
    key_env: str
    api_host: str
    setting: str
    base_url: str | None = None


def opencode_session(session: uuid.UUID) -> str:
    """OpenCode's id for a dotrix session."""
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
    return (
        int(tokens.get("input") or 0) + int(cache.get("read") or 0) + int(cache.get("write") or 0),
        int(tokens.get("output") or 0) + int(tokens.get("reasoning") or 0),
    )


class OpenCode:
    """OpenCode 2 adapter for one provider."""

    agent = CodingEngineKind.OPENCODE
    name = "OpenCode"
    resumes = True
    browser = True

    def __init__(self, provider: OpenCodeProvider) -> None:
        self.opencode_provider = provider
        self.provider = provider.name
        self.key_env, self.api_host = provider.key_env, provider.api_host
        self.provider_type = f"dotrix-opencode-{provider.opencode}"

    def _env(
        self,
        model: str | None = None,
        *,
        browser: bool = False,
        browser_engine: str = "playwright",
        research: tuple[str, bool] | None = None,
        effort: str | None = None,
        tuning: dict | None = None,
    ) -> list[str]:
        from dotrix_engine.coding_helpers import opencode_agents, workers

        config: dict[str, Any] = {
            "enabled_providers": [self.opencode_provider.opencode],
            "permission": {tool: "deny" for tool in OPENCODE_DENIED},
            "autoupdate": False,
            "agents": opencode_agents(workers(tuning=tuning), OPENCODE_DENIED, self.opencode_provider.opencode),
        }
        if endpoint := self.opencode_provider.base_url:
            config["provider"] = {self.opencode_provider.opencode: {"options": {"baseURL": endpoint}}}
        if model:
            options = OPENCODE_EFFORT[self.provider](effort) if effort and self.provider in OPENCODE_EFFORT else None
            config.setdefault("provider", {}).setdefault(self.opencode_provider.opencode, {})["models"] = {
                model.partition(":")[2]: {"options": options} if options else {},
                **{
                    w["model"].partition(":")[2]: {}
                    for w in workers(tuning=tuning)
                    if w.get("model") and w["model"] != model
                },
            }
        if servers := _mcp.coding_mcp(browser, browser_engine, research)["mcpServers"]:
            config["mcp"] = {
                name: {"type": "local", "command": [server["command"], *server["args"]]}
                for name, server in servers.items()
            }
        return [
            f"OPENCODE_CONFIG_CONTENT={json.dumps(config, separators=(',', ':'))}",
            "OPENCODE_DISABLE_PROJECT_CONFIG=1",
            "OPENCODE_DISABLE_MODELS_FETCH=1",
            "OPENCODE_DISABLE_AUTOUPDATE=1",
        ]

    def _shell(self, args: str) -> str:
        return "env " + " ".join(shlex.quote(pair) for pair in self._env()) + f" opencode {args}"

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
        argv = [
            "env", *self._env(model, browser=browser, browser_engine=browser_engine, research=research, effort=effort, tuning=tuning),
            "opencode", "run", "--standalone", "--format", "json", "--auto",
        ]
        if model:
            argv += ["-m", f"{self.opencode_provider.opencode}/{model.partition(':')[2] or model}"]
        if not browser and research is None:
            return argv
        mcp = _mcp.coding_mcp(browser, browser_engine, research)
        return ["sh", "-c", 'node "$1" --mcp-config "$2"; shift 2; exec "$@"', "sh", _mcp.MCP_CHECK, json.dumps(mcp), *argv]

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return ["-s", opencode_session(session)]

    def save_state(self, session: uuid.UUID) -> str:
        sid = shlex.quote(opencode_session(session))
        return self._shell(f"session export --standalone {sid} </dev/null") + " | gzip | base64 -w0"

    def restore_state(self, session: uuid.UUID) -> str:
        return (
            "base64 -d | gunzip > /tmp/opencode-session.json && "
            + self._shell("session import --standalone /tmp/opencode-session.json </dev/null >/dev/null")
        )

    def usage_command(self, session: uuid.UUID) -> str | None:
        sid = shlex.quote(opencode_session(session))
        return self._shell(f"session export --standalone {sid} </dev/null") + f" | node -e {shlex.quote(_OPENCODE_TOTALS)}"

    def read_usage(self, output: str, usage: Usage) -> None:
        totals = _json(output.strip().splitlines()[-1] if output.strip() else "")
        if totals is None:
            return
        for step in totals.get("turn") or []:
            if step.get("id") and step["id"] not in usage._calls:
                usage._calls[step["id"]] = _tokens(step)
        usage.input_tokens = sum(i for i, _ in usage._calls.values())
        usage.output_tokens = sum(o for _, o in usage._calls.values())
        if totals.get("cost") is not None:
            usage.cost_usd = float(totals["cost"])
        for helper, state in totals.get("helpers") or []:
            key = _clip(str(helper), 80)
            if key in usage._helpers and key not in usage._helpers_ended:
                usage._helpers_ended.add(key)
                ended = _HELPER_ENDS.get(str(state), "ended")
                usage.late.append(Step(f"background-{ended}", usage._helpers[key], f"worker:{key}"))

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key}

    def model(self, settings: Any) -> str | None:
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
                out.summary = str(part["text"])[:20_000]
            case "tool_use":
                state = part.get("state") or {}
                nested = (state.get("metadata") or {}).get("metadata") or {}
                browser_calls = [
                    call for call in nested.get("toolCalls", [])
                    if str(call.get("tool", "")).startswith(f"{BROWSER_SERVER}.")
                ]
                if part.get("tool") == "execute" and browser_calls:
                    for call in browser_calls:
                        if call.get("status") == "error":
                            out.steps.append(Step("error", _clip(f"The browser: {state.get('output') or 'action failed'}")))
                        else:
                            out.steps.append(
                                Step(
                                    "tool",
                                    _describe_browser(
                                        call["tool"].removeprefix(f"{BROWSER_SERVER}."),
                                        call.get("input") or {},
                                    ),
                                )
                            )
                    if (nested.get("error") or state.get("status") == "error") and not any(
                        call.get("status") == "error" for call in browser_calls
                    ):
                        detail = state.get("error") or state.get("output") or "failed"
                        out.steps.append(Step("error", _clip(f"The browser script: {detail}")))
                    return out
                if part.get("tool") in ("todowrite", "TodoWrite") and isinstance(state.get("input"), dict):
                    if plan := _plan_step(state["input"].get("todos")):
                        out.steps.append(plan)
                    return out
                said = _describe_opencode_tool(str(part.get("tool")), state.get("input") or {})
                if part.get("tool") == "subagent" and state.get("status") == "completed":
                    out.steps += _opencode_helper(state, said, usage)
                    return out
                command = part.get("tool") in ("shell", "bash")
                ref = str(part.get("callID") or part.get("id") or "") or None if command else None
                script_error = part.get("tool") == "execute" and nested.get("error")
                if (state.get("status") == "error" or script_error) and not command:
                    detail = state.get("error") or (state.get("output") if script_error else None) or "failed"
                    out.steps.append(Step("error", _clip(f"{said or part.get('tool')}: {detail}")))
                elif said:
                    out.steps.append(Step("tool", said, ref))
                if command and state.get("status") in ("completed", "error") and (state.get("output") or state.get("error")):
                    metadata = state.get("metadata") or {}
                    out.steps.append(
                        output_step(
                            str(state.get("output") or state.get("error") or ""),
                            ref,
                            failed=state.get("status") == "error" or metadata.get("exit") not in (0, None),
                        )
                    )
            case "step_finish":
                if part.get("messageID"):
                    usage._calls[part["messageID"]] = _tokens(part)
                    usage.input_tokens = sum(i for i, _ in usage._calls.values())
                    usage.output_tokens = sum(o for _, o in usage._calls.values())
            case "error":
                error = event.get("error") or {}
                out.failed = _clip(str(error.get("message") or error.get("type") or f"{CODING_AGENT_NAME} stopped"), 500)
        return out
