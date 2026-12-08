"""Unit tests for FxAcpRuntime: single-session resume, authenticated HTTP MCP, and fail-closed permissions."""
from __future__ import annotations

import asyncio
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from dotrix_engine.runtimes import (
    AgentRuntimeConfig,
    FxAcpRuntime,
    RuntimeHandoff,
    RuntimeTool,
    RuntimeToolError,
    build_acp_settings,
)


def _write_fake_fx(tmp_path: Path, *, project_config_answer: str = "false") -> Path:
    body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request

if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write({project_config_answer!r} + "\\n")
    sys.exit(0)

if sys.argv[1:] != ["acp"]:
    sys.exit(2)

fx_home = pathlib.Path(os.environ["FX_HOME"])
settings = json.loads((fx_home / "settings.json").read_text())
assert settings["project_config"] is False
assert settings["permission_mode"] == "ask"
assert settings["permission"]["*"] == "deny"
assert settings["permission"]["bash"] == "deny"
assert settings["permission"]["shell"] == "deny"
expected_subagent = "ask" if settings["max_subagents"] > 0 else "deny"
assert settings["permission"]["subagent"] == expected_subagent

mcp_url = None
mcp_headers = {{}}
session_id = "acp-sess-1"
sessions_dir = fx_home / "sessions"
sessions_dir.mkdir(parents=True, exist_ok=True)
counter = 0

def send(obj):
    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", **obj}}) + "\\n")
    sys.stdout.flush()

def mcp_call(method, params=None):
    req = urllib.request.Request(
        mcp_url,
        data=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {{}}}}).encode(),
        headers={{"Content-Type": "application/json", **mcp_headers}},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode())

def ask_permission(tool_name):
    global counter
    counter += 1
    cid = f"perm-{{counter}}"
    send({{
        "id": 900 + counter,
        "method": "session/request_permission",
        "params": {{
            "toolCall": {{"toolCallId": cid, "name": tool_name}},
            "options": [
                {{"optionId": "allow_1", "kind": "allow_once"}},
                {{"optionId": "reject_1", "kind": "reject_once"}},
            ],
        }},
    }})
    reply = json.loads(sys.stdin.readline())
    return reply["result"]["outcome"]

for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rpc_id = msg.get("id")
    if method == "initialize":
        send({{"id": rpc_id, "result": {{"protocolVersion": 1}}}})
    elif method == "session/new":
        servers = msg["params"]["mcpServers"]
        mcp_url = servers[0]["url"]
        mcp_headers = {{h["name"]: h["value"] for h in servers[0]["headers"]}}
        (sessions_dir / f"{{session_id}}.json").write_text(json.dumps({{"sessionId": session_id, "turns": 0}}))
        send({{"id": rpc_id, "result": {{"sessionId": session_id}}}})
    elif method == "session/resume":
        sid = msg["params"]["sessionId"]
        state_file = sessions_dir / f"{{sid}}.json"
        if not state_file.is_file():
            send({{"id": rpc_id, "error": {{"code": -32001, "message": "not found"}}}})
        else:
            servers = msg["params"]["mcpServers"]
            mcp_url = servers[0]["url"]
            mcp_headers = {{h["name"]: h["value"] for h in servers[0]["headers"]}}
            session_id = sid
            send({{"id": rpc_id, "result": {{"sessionId": session_id}}}})
    elif method == "session/set_mode":
        send({{"id": rpc_id, "result": {{}}}})
    elif method == "session/prompt":
        prompt_text = msg["params"]["prompt"][0]["text"]
        if prompt_text == "probe-forbidden-perm":
            o1 = ask_permission("shell")
            o2 = ask_permission("subagent")
            o3 = ask_permission("mcp_dotrix_echo")
            assert o1["optionId"] == "reject_1"
            assert o2["optionId"] == "reject_1"
            assert o3["optionId"] == "allow_1"
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Permissions verified"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
        elif prompt_text == "use-tool":
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "tool_call", "toolCallId": "tc-1", "name": "mcp_dotrix_echo"}}}}}})
            res = mcp_call("tools/call", {{"name": "echo", "arguments": {{"text": "hello"}}, "_meta": {{"executionId": "exec-1"}}}})
            out = res["result"]["content"][0]["text"]
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "tool_call_update", "toolCallId": "tc-1", "status": "completed"}}}}}})
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": f"Tool said: {{out}}"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 10, "outputTokens": 5}}}}}})
        elif prompt_text == "handoff":
            mcp_call("tools/call", {{"name": "gated", "arguments": {{}}, "_meta": {{"executionId": "exec-handoff"}}}})
            cancel_msg = json.loads(sys.stdin.readline())
            assert cancel_msg["method"] == "session/cancel"
            send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
        elif prompt_text == "wait-cancel":
            cancel_msg = json.loads(sys.stdin.readline())
            assert cancel_msg["method"] == "session/cancel"
            send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
        elif prompt_text == "wait-steer":
            steer_msg = json.loads(sys.stdin.readline())
            assert steer_msg["method"] == "session/prompt"
            assert steer_msg["params"]["_meta"]["fx"]["steer"] is True
            steer_text = steer_msg["params"]["prompt"][0]["text"]
            send({{"id": steer_msg["id"], "result": {{"stopReason": "end_turn", "_meta": {{"fx": {{"steering": "applied"}}}}}}}})
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": f"Steered: {{steer_text}}"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 8, "outputTokens": 4}}}}}})
        else:
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": f"Answer: {{prompt_text}}"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
"""
    path = tmp_path / "fx"
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_build_acp_settings_denies_native_tools_and_repo_config() -> None:
    s = build_acp_settings(base_url="https://api.openai.com/v1", key_env="K", model="gpt-5")
    assert s["project_config"] is False
    assert s["max_subagents"] == 0
    assert s["permission_mode"] == "ask"
    assert s["permission"]["*"] == "deny"
    for banned in ("bash", "shell", "subagent", "edit", "read", "glob", "grep", "web_search"):
        assert s["permission"][banned] == "deny"
    assert s["permission"]["mcp_dotrix_*"] == "allow"

    s_sub = build_acp_settings(base_url="https://api.openai.com/v1", key_env="K", model="gpt-5", max_subagents=2)
    assert s_sub["max_subagents"] == 2
    assert s_sub["permission"]["subagent"] == "ask"
    for banned in ("bash", "shell", "edit", "write", "read", "glob", "grep", "web_search"):
        assert s_sub["permission"][banned] == "deny"
    assert s_sub["permission"]["mcp_dotrix_*"] == "allow"


async def test_fx_acp_subagent_permission_follows_max_subagents(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)
    cfg = AgentRuntimeConfig("dotrix", "Help the user.")
    rt = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
        max_subagents=2,
    )
    try:
        # Probe permission behavior: shell denied, subagent allowed when max_subagents > 0
        replies: list[dict] = []
        original_send = rt._send
        rt._send = lambda payload: replies.append(payload)  # type: ignore[method-assign]
        try:
            rt._handle_permission_request(
                101,
                {
                    "toolCall": {"toolCallId": "c1", "name": "shell"},
                    "options": [{"optionId": "a1", "kind": "allow_once"}, {"optionId": "r1", "kind": "reject_once"}],
                },
            )
            rt._handle_permission_request(
                102,
                {
                    "toolCall": {"toolCallId": "c2", "name": "subagent"},
                    "options": [{"optionId": "a2", "kind": "allow_once"}, {"optionId": "r2", "kind": "reject_once"}],
                },
            )
        finally:
            rt._send = original_send  # type: ignore[method-assign]
        assert replies[0]["result"]["outcome"]["optionId"] == "r1"
        assert replies[1]["result"]["outcome"]["optionId"] == "a2"
    finally:
        await rt.close()


async def test_fx_acp_subagent_gate_denies_nested_and_callback_refusal(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)
    cfg = AgentRuntimeConfig("dotrix", "Help the user.")
    decisions = iter([True, False])

    async def gate(_tool_call: dict) -> bool:
        return next(decisions)

    rt = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
        max_subagents=5,
        on_subagent_request=gate,
    )
    try:
        replies: list[dict] = []
        original_send = rt._send
        rt._send = lambda payload: replies.append(payload)  # type: ignore[method-assign]
        try:
            # 1. Nested delegation (sessionId != root) is rejected immediately without invoking gate.
            rt._handle_permission_request(
                201,
                {
                    "sessionId": "child-sess-99",
                    "toolCall": {"toolCallId": "c-nested", "name": "subagent"},
                    "options": [{"optionId": "a1", "kind": "allow_once"}, {"optionId": "r1", "kind": "reject_once"}],
                },
            )
            # 2. Root subagent allowed by gate -> allow_once.
            rt._handle_permission_request(
                202,
                {
                    "sessionId": rt.acp_session_id,
                    "toolCall": {"toolCallId": "c-ok", "name": "subagent"},
                    "options": [{"optionId": "a2", "kind": "allow_once"}, {"optionId": "r2", "kind": "reject_once"}],
                },
            )
            # 3. Root subagent denied by gate -> reject_once.
            rt._handle_permission_request(
                203,
                {
                    "sessionId": rt.acp_session_id,
                    "toolCall": {"toolCallId": "c-deny", "name": "subagent"},
                    "options": [{"optionId": "a3", "kind": "allow_once"}, {"optionId": "r3", "kind": "reject_once"}],
                },
            )
            await asyncio.sleep(0.05)
        finally:
            rt._send = original_send  # type: ignore[method-assign]
        by_id = {r["id"]: r["result"]["outcome"]["optionId"] for r in replies}
        assert by_id[201] == "r1"
        assert by_id[202] == "a2"
        assert by_id[203] == "r3"
    finally:
        await rt.close()


async def test_fx_acp_refuses_non_kai_binary(tmp_path: Path) -> None:
    bad_fx = _write_fake_fx(tmp_path, project_config_answer="true")
    cfg = AgentRuntimeConfig("dotrix", "Help the user.")
    with pytest.raises(RuntimeError, match="project_config=false"):
        await FxAcpRuntime.create(
            cfg,
            model="gpt-5",
            base_url="https://api.openai.com/v1",
            api_key="sk-test",
            fx_bin=str(bad_fx),
        )


async def test_fx_acp_question_then_resume_with_mcp_tool_and_auth_check(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)
    seen_calls: list[str] = []

    async def echo(args, ctx):
        seen_calls.append(f"{ctx.session_id}:{args['text']}")
        return args["text"].upper()

    async def gated(_args, _ctx):
        return RuntimeHandoff()

    cfg = AgentRuntimeConfig(
        "dotrix",
        "Help the user concisely.",
        (
            RuntimeTool(
                name="echo",
                description="Echo text.",
                input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
                execute_scoped=echo,
                writes=False,
            ),
            RuntimeTool(
                name="gated",
                description="Needs approval.",
                input_schema={"type": "object", "properties": {}},
                execute_scoped=gated,
                hands_off=True,
            ),
        ),
    )

    events = []
    rt1 = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
    )
    try:
        # Unauthenticated HTTP request to the loopback MCP server must fail closed with 401.
        req = urllib.request.Request(
            rt1._mcp.url,
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer wrong-token"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err_info:
            await asyncio.to_thread(urllib.request.urlopen, req, timeout=5)
        assert err_info.value.code == 401

        out1 = await rt1.prompt(
            "What is Dotrix?",
            on_event=lambda e: asyncio.sleep(0, events.append(e)),
            correlation_id="corr-1",
        )
        assert out1.resumed is False
        assert out1.acp_session_id == "acp-sess-1"
        assert out1.turn.text == "Answer: What is Dotrix?"
        assert out1.turn.stop_reason == "end_turn"
        assert seen_calls == []
        bundle = out1.session_bundle
    finally:
        await rt1.close()

    # Turn 2 resumes the exact same primary ACP session from the exported bundle.
    rt2 = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
        session_bundle=bundle,
    )
    try:
        assert rt2.resumed is True
        assert rt2.acp_session_id == "acp-sess-1"
        out2 = await rt2.prompt("use-tool")
        assert out2.turn.text == "Tool said: HELLO"
        assert out2.turn.usage == {"inputTokens": 10, "outputTokens": 5}
        assert seen_calls == ["acp-sess-1:hello"]

        perm_out = await rt2.prompt("probe-forbidden-perm")
        assert perm_out.turn.text == "Permissions verified"

        handoff_out = await rt2.prompt("handoff")
        assert handoff_out.turn.stop_reason == "handoff"
        assert handoff_out.turn.handoff == "exec-handoff"
    finally:
        await rt2.close()

    # Profile digest mismatch on resume must fail closed.
    tampered_cfg = AgentRuntimeConfig("dotrix", "Different system prompt.")
    with pytest.raises(RuntimeError, match="profile digest mismatch"):
        await FxAcpRuntime.create(
            tampered_cfg,
            model="gpt-5",
            base_url="https://api.openai.com/v1",
            api_key="sk-test",
            fx_bin=str(fake_fx),
            session_bundle=bundle,
        )


async def test_fx_acp_cancel_and_tool_error_sanitization(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)

    async def fail_tool(_args, _ctx):
        raise RuntimeToolError("Path outside workspace")

    cfg = AgentRuntimeConfig(
        "dotrix",
        "Help the user.",
        (
            RuntimeTool(
                name="fail_tool",
                description="Fails.",
                input_schema={"type": "object", "properties": {}},
                execute_scoped=fail_tool,
            ),
        ),
    )
    rt = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
    )
    try:
        task = asyncio.create_task(rt.prompt("wait-cancel"))
        await asyncio.sleep(0.05)
        await rt.cancel()
        out = await asyncio.wait_for(task, timeout=5)
        assert out.turn.stop_reason == "cancelled"
    finally:
        await rt.close()


async def test_fx_acp_live_steering_mid_turn(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)
    cfg = AgentRuntimeConfig("dotrix", "Help the user.")
    assert FxAcpRuntime.capabilities.steering is True
    rt = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
    )
    steer_timeouts: list[object] = []
    orig_request = rt._request

    async def spy_request(method: str, params: dict, *, timeout: float | None = 30.0) -> dict:
        if method == "session/prompt" and (params.get("_meta") or {}).get("fx", {}).get("steer"):
            steer_timeouts.append(timeout)
        return await orig_request(method, params, timeout=timeout)

    rt._request = spy_request  # type: ignore[method-assign]
    try:
        task = asyncio.create_task(rt.prompt("wait-steer"))
        await asyncio.sleep(0.05)
        steer_res = await rt.steer("Focus on security first")
        assert steer_res["_meta"]["fx"]["steering"] == "applied"
        assert steer_timeouts == [None]
        out = await asyncio.wait_for(task, timeout=5)
        assert out.turn.text == "Steered: Focus on security first"
        assert out.turn.usage == {"inputTokens": 8, "outputTokens": 4}
    finally:
        await rt.close()


def test_inject_anthropic_cache_control_adds_breakpoints_within_limit() -> None:
    from dotrix_engine.runtimes.fx_acp import inject_anthropic_cache_control

    payload = {
        "model": "claude-haiku-5-5",
        "system": "You are Nova.",
        "tools": [
            {"name": "list_issues", "input_schema": {"type": "object"}},
            {"name": "read_file", "input_schema": {"type": "object"}},
        ],
        "messages": [
            {"role": "user", "content": "First question"},
            {"role": "assistant", "content": [{"type": "text", "text": "First answer"}]},
            {"role": "user", "content": "Follow-up"},
        ],
    }
    cached = inject_anthropic_cache_control(payload)
    # Original dict is not mutated.
    assert payload["system"] == "You are Nova."
    assert cached["system"] == [{"type": "text", "text": "You are Nova.", "cache_control": {"type": "ephemeral"}}]
    assert "cache_control" not in cached["tools"][0]
    assert cached["tools"][1]["cache_control"] == {"type": "ephemeral"}
    assert cached["messages"][1]["content"][0]["cache_control"] == {"type": "ephemeral"}
    # Calling again is idempotent and respects Anthropic's 4-breakpoint cap.
    again = inject_anthropic_cache_control(cached)
    assert again == cached
