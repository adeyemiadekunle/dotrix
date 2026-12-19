"""Kai runtime (fx ACP) headless coding engine adapter."""
from __future__ import annotations

import base64
import json
import re
import uuid
from dataclasses import dataclass
from typing import Any

from ..contracts import CodingEngineKind
from .base import (
    CODING_AGENT_NAME,
    Parsed,
    Step,
    Usage,
    _bare,
    _clip,
    _describe_browser,
    _json,
    _plan_step,
    _relative,
    output_step,
)
from .mcp import BROWSER_SERVER, coding_mcp

EFFORT_NAMES = ("none", "minimal", "low", "medium", "high", "xhigh", "max")


@dataclass(frozen=True)
class FxProvider:
    """Provider descriptor for Kai runtime (`fx`) adapters."""

    name: str
    slug: str
    label: str
    key_env: str
    api_host: str
    setting: str
    base_url: str | None = None


FX_EFFORT: dict[str, Any] = {
    "anthropic": lambda level: {"output_config": {"effort": level}},
    "openrouter": lambda level: {"reasoning": {"effort": level}},
    **{name: (lambda level: {"reasoning_effort": level}) for name in ("openai", "xai", "deepseek", "groq")},
}
FX_PROTOCOLS = {"anthropic": "anthropic-messages"}
FX_KEY_HEADERS = {"anthropic": "x-api-key"}
FX_DEFAULT_ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
}
FX_DATA = ".fx"
FX_STOPS = {
    "cancelled": "Stopped",
    "max_tokens": "The model's output limit was reached",
    "max_turn_requests": f"{CODING_AGENT_NAME} reached its step limit for one turn",
    "refusal": "The model refused",
    "refused": "The model refused",
}
STEER_STATES = frozenset({"sent", "accepted", "delivered", "cancelled", "rejected"})
BACKGROUND_STATES = frozenset({"running", "done", "failed", "stopped", "ended"})


def takes_effort(agent: CodingEngineKind | str, provider: str) -> bool:
    """Whether Kai can send an effort level to this provider's models."""
    key = CodingEngineKind(agent) if str(agent) in set(CodingEngineKind) else None
    return key is CodingEngineKind.FX and provider in FX_EFFORT


def _describe_fx_tool(name: str, title: str, args: dict[str, Any]) -> str | None:
    if name.startswith(f"mcp_{BROWSER_SERVER}_"):
        return _describe_browser(name.removeprefix(f"mcp_{BROWSER_SERVER}_"), args)
    path = _relative(str(args.get("path") or args.get("file_path") or ""))
    request = args.get("request") if isinstance(args.get("request"), dict) else {}
    match name:
        case "shell":
            command = request.get("command") or args.get("command")
            return f"Ran {_clip(str(command), 160)}" if command else None
        case "edit_file":
            return f"Edited {path}"
        case "write_file":
            return f"Wrote {path}"
        case "read_file":
            return f"Read {path}"
        case "glob_files" | "grep_files":
            return f"Searched for {_clip(str(args.get('pattern') or args.get('query') or ''), 80)}"
        case "subagent":
            sent = request or args
            if sent.get("action") not in (None, "message"):
                return None
            who = str(sent.get("agent") or "a worker")
            task = sent.get("message") or args.get("description") or args.get("prompt") or ""
            return f"Asked {_clip(who, 40)} to {_clip(str(task), 120)}"
        case "read_tool_result" | "skill" | "skill_search" | "capability_search":
            return None
        case _:
            return _clip(title, 160) if title else f"Used {name}"


class Fx:
    """Kai runtime fx ACP adapter for one OpenAI-compatible or Anthropic provider."""

    agent = CodingEngineKind.FX
    name = "fx"
    resumes = True
    browser = True
    takes_profile = True
    steers = True

    def __init__(
        self,
        provider: FxProvider,
        driver: str = "/opt/dotrix/fx-acp.mjs",
        endpoint: str | None = None,
    ) -> None:
        self.fx_provider = provider
        self.driver = driver
        self.provider = provider.name
        self.key_env, self.api_host = provider.key_env, provider.api_host
        self.provider_type = f"dotrix-fx-{provider.slug}"
        self.endpoint = endpoint

    def _base_url(self) -> str:
        return self.endpoint or self.fx_provider.base_url or FX_DEFAULT_ENDPOINTS[self.provider]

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
        name = (model or "").partition(":")[2] or (model or "")
        argv = ["node", self.driver, "--base-url", self._base_url(), "--key-env", self.key_env, "--model", name]
        if protocol := FX_PROTOCOLS.get(self.provider):
            argv += ["--protocol", protocol]
        if header := FX_KEY_HEADERS.get(self.provider):
            argv += ["--key-header", header]
        if body := FX_EFFORT.get(self.provider):
            levels = {level: body(level) for level in EFFORT_NAMES}
            argv += ["--efforts", base64.b64encode(json.dumps(levels).encode()).decode(), "--effort", effort or "auto"]
        return argv + (
            ["--mcp-config", json.dumps(coding_mcp(browser, browser_engine, research))]
            if browser or research is not None
            else []
        )

    def session_args(self, session: uuid.UUID, resumed: bool) -> list[str]:
        return ["--session", session.hex, *(["--resume"] if resumed else [])]

    def steer_args(self, run: uuid.UUID) -> list[str]:
        return ["--steer-dir", run.hex]

    def profile_args(
        self,
        contract: str,
        pinned: str | None,
        *,
        plan: bool = False,
        tuning: dict | None = None,
    ) -> list[str]:
        from kunl_engine.coding_helpers import workers

        workers_list = [
            {**w, **({"model": _bare(w["model"])} if w.get("model") else {})}
            for w in workers(commands=not plan, tuning=tuning)
        ]
        encoded = base64.b64encode(contract.encode()).decode()
        workers_b64 = base64.b64encode(json.dumps(workers_list).encode()).decode()
        return [
            "--profile", encoded,
            "--workers", workers_b64,
            *(["--profile-digest", pinned] if pinned else []),
            *(["--plan"] if plan else []),
        ]

    def save_state(self, session: uuid.UUID) -> str:
        return f'cd "$HOME" && [ -d {FX_DATA} ] && tar -cz --exclude={FX_DATA}/settings.json {FX_DATA} | base64 -w0'

    def restore_state(self, session: uuid.UUID) -> str:
        return 'cd "$HOME" && base64 -d | tar -xz'

    def usage_command(self, session: uuid.UUID) -> str | None:
        return None

    def read_usage(self, output: str, usage: Usage) -> None:
        return None

    def sandbox_env(self, model_key: str) -> dict[str, str]:
        return {self.key_env: model_key}

    def model(self, settings: Any) -> str | None:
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
            case "warning" if str(event.get("message", "")).strip():
                out.steps.append(Step("error", _clip(str(event["message"]))))
            case "background" if event.get("task") in ("command", "worker") and event.get("state") in BACKGROUND_STATES:
                key = _clip(str(event.get("id") or ""), 80)
                if key:
                    out.steps.append(Step(f"background-{event['state']}", _clip(str(event.get("label") or key), 300), f"{event['task']}:{key}"))
            case "steering" if event.get("open") is True:
                out.steering_open = True
            case "steer" if event.get("state") in STEER_STATES and re.fullmatch(r"[0-9a-f-]{36}", str(event.get("id", ""))):
                message = _clip(str(event["message"]), 200) if event.get("message") else None
                out.steering.append((str(event["id"]), str(event["state"]), message))
                if event["state"] == "accepted":
                    out.steps.append(Step("step", "Took your message"))
            case "tool":
                ref = str(event.get("id") or "") or None
                name = str(event.get("name") or "")
                args = event.get("input") if isinstance(event.get("input"), dict) else {}
                said = _describe_fx_tool(name, str(event.get("title") or ""), args)
                if said and event.get("agent"):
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
                usage.cached_input_tokens = int(totals.get("cachedReadTokens") or totals.get("cacheReadTokens") or 0)
                usage.cache_write_tokens = int(totals.get("cachedWriteTokens") or totals.get("cacheWriteTokens") or 0)
                usage.input_tokens = int(totals.get("inputTokens") or 0) + usage.cached_input_tokens + usage.cache_write_tokens
                usage.output_tokens = int(totals.get("outputTokens") or 0) + int(
                    totals.get("thoughtTokens") or totals.get("reasoningTokens") or 0
                )
                reason = str(event.get("stopReason") or "end_turn")
                if reason != "end_turn":
                    out.failed = FX_STOPS.get(reason, f"{CODING_AGENT_NAME} stopped ({reason})")
                elif event.get("final"):
                    out.summary = str(event["final"])[:20_000]
            case "error":
                out.failed = _clip(str(event.get("message") or f"{CODING_AGENT_NAME} stopped"), 500)
        return out
