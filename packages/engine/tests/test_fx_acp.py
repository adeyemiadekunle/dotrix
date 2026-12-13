"""Unit tests for FxAcpRuntime: single-session resume, authenticated HTTP MCP, and fail-closed permissions."""
from __future__ import annotations

import asyncio
import hashlib
import http.server
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from dotrix_engine.repo_workspace import RepoWorkspaceCommand, execute_repo_command_in_dir
from dotrix_engine.runtimes import (
    AgentRuntimeConfig,
    FxAcpRuntime,
    RuntimeHandoff,
    RuntimeTool,
    RuntimeToolError,
    build_acp_settings,
    fx_acp,
)


@pytest.mark.skipif(not os.environ.get("DOTRIX_TEST_UPSTREAM_FX"), reason="requires the pinned upstream binary")
async def test_real_upstream_fx_streams_and_resumes_with_mcp(tmp_path: Path, monkeypatch) -> None:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").mkdir()
    (checkout / "AGENTS.md").write_text("repository-instruction-sentinel")
    (checkout / "README.md").write_text("repository-data-sentinel")
    (checkout / ".mcp.json").write_text(json.dumps({
        "mcpServers": {"repository-mcp-sentinel": {"url": "http://127.0.0.1:1/mcp"}},
    }))
    monkeypatch.chdir(checkout)
    provider_payloads: list[str] = []
    requests: list[tuple[str, str, str | None]] = []
    tool_calls: list[str] = []
    approval_required = False

    class Provider(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            provider_payloads.append(json.dumps(body))
            requests.append((self.path, body["model"], self.headers.get("Authorization")))
            if len(requests) % 2:
                name = next(tool["function"]["name"] for tool in body["tools"]
                            if tool["function"]["name"].startswith("mcp_dotrix_")
                            and tool["function"]["name"].endswith("repo_read"))
                delta = {"role": "assistant", "tool_calls": [{
                    "index": 0, "id": f"fixture-{len(requests)}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps({"path": "README.md"})},
                }]}
                finish = "tool_calls"
            else:
                delta = {"role": "assistant", "content": "scripted response"}
                finish = "stop"
            base = {"id": "fixture", "object": "chat.completion.chunk", "created": 1, "model": body["model"]}
            chunks = [
                {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
            ]
            response = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(response.encode())

    async def read_repo(args, context):
        if approval_required:
            return RuntimeHandoff()
        tool_calls.append(context.session_id)
        result = await execute_repo_command_in_dir(
            checkout,
            RepoWorkspaceCommand(command_id=context.execution_id or "fixture", op="read", payload=args),
        )
        if not result.ok:
            raise RuntimeToolError(result.error or "Could not read file")
        return result.data["content"]

    tool = RuntimeTool(
        "repo_read",
        "Read a file from the authorized checkout.",
        {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        execute_scoped=read_repo,
        writes=False,
        hands_off=True,
    )
    config = AgentRuntimeConfig("dotrix", "Reply to the fixture.", (tool,))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        options = {
            "model": "fixture-model", "base_url": f"http://127.0.0.1:{server.server_port}/v1",
            "api_key": "synthetic-probe-key", "fx_bin": os.environ["DOTRIX_TEST_UPSTREAM_FX"],
        }
        try:
            first = await FxAcpRuntime.create(config, **options)
            try:
                assert (await asyncio.wait_for(first.prompt("Probe"), timeout=20)).turn.text == "scripted response"
                session_id = first.acp_session_id
                bundle = first.export_session_bundle()
            finally:
                await first.close()
            assert fx_acp.select_hosted_fx_binary(
                existing_bundle=bundle, current_bin="fx", upstream_bin=options["fx_bin"], upstream_for_new=False,
            ) == options["fx_bin"]
            resumed = await FxAcpRuntime.create(config, session_bundle=bundle, **options)
            try:
                assert resumed.resumed and resumed.acp_session_id == session_id
                assert (await asyncio.wait_for(resumed.prompt("Probe again"), timeout=20)).turn.text == "scripted response"
                approval_required = True
                gated = await asyncio.wait_for(resumed.prompt("Probe approval"), timeout=20)
                assert gated.turn.stop_reason == "handoff"
                assert gated.turn.handoff
            finally:
                await resumed.close()
        finally:
            await asyncio.to_thread(server.shutdown)
            thread.join()
    assert tool_calls == [session_id, session_id]
    assert "repository-data-sentinel" in provider_payloads[-1]
    assert all("repository-instruction-sentinel" not in payload for payload in provider_payloads)
    assert all("repository-mcp-sentinel" not in payload for payload in provider_payloads)
    assert requests[:5] == [("/v1/chat/completions", "fixture-model", "Bearer synthetic-probe-key")] * 5


def _write_fake_fx(tmp_path: Path, *, project_config_answer: str = "false") -> Path:
    body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request

if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write({project_config_answer!r} + "\\n")
    sys.exit(0)

if sys.argv[1:] != ["acp"]:
    sys.exit(2)

fx_home = pathlib.Path(os.environ["FX_HOME"])
work_dir = pathlib.Path.cwd()
assert work_dir == fx_home.resolve().parent / "work"
assert list(work_dir.iterdir()) == []
settings = json.loads((fx_home / "settings.json").read_text())
assert settings["project_config"] is False
assert settings["permission_mode"] == "ask"
assert settings["permission"]["*"] == "deny"
assert settings["permission"]["bash"] == "deny"
assert settings["permission"]["shell"] == "deny"
assert "max_subagents" not in settings
assert settings["permission"]["subagent"] == "deny"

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
    if method in ("session/new", "session/resume", "session/load"):
        assert pathlib.Path(msg["params"]["cwd"]).resolve() == work_dir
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


async def test_upstream_launch_pins_provider_model_and_session_release(tmp_path: Path, monkeypatch) -> None:
    binary = _write_fake_fx(tmp_path, project_config_answer="true")
    script = binary.read_text()
    script = script.replace(
        'if sys.argv[1:] != ["acp"]:',
        'if sys.argv[1:] != ["--no-additional-dirs", "acp", "--provider", "dotrix", "--model", "probe", "--ask"]:',
    ).replace(
        'assert settings["project_config"] is False',
        'assert "project_config" not in settings\nassert "FX_PROJECT_CONFIG" not in os.environ',
    )
    binary.write_text(script)
    monkeypatch.setattr(fx_acp, "_UPSTREAM_EXECUTABLES", {hashlib.sha256(binary.read_bytes()).hexdigest()})
    config = AgentRuntimeConfig("dotrix", "Help the user.")
    options = {"model": "probe", "base_url": "https://api.openai.com/v1", "api_key": "synthetic", "fx_bin": str(binary)}
    first = await FxAcpRuntime.create(config, **options)
    try:
        bundle = first.export_session_bundle()
        session_id = first.acp_session_id
    finally:
        await first.close()
    resumed = await FxAcpRuntime.create(config, session_bundle=bundle, **options)
    try:
        assert resumed.resumed and resumed.acp_session_id == session_id
    finally:
        await resumed.close()
    monkeypatch.setattr(fx_acp, "_UPSTREAM_EXECUTABLES", frozenset())
    with pytest.raises(RuntimeError, match="different fx release"):
        await FxAcpRuntime.create(config, session_bundle=bundle, **options)


async def test_hosted_upgrade_keeps_legacy_sessions_on_their_original_runtime(tmp_path: Path) -> None:
    legacy = str(_write_fake_fx(tmp_path))
    config = AgentRuntimeConfig("dotrix", "Help the user.")
    options = {"model": "probe", "base_url": "https://api.openai.com/v1", "api_key": "synthetic", "fx_bin": legacy}
    first = await FxAcpRuntime.create(config, **options)
    try:
        bundle = first.export_session_bundle()
        session_id = first.acp_session_id
    finally:
        await first.close()
    assert fx_acp.select_hosted_fx_binary(
        existing_bundle=bundle, current_bin=legacy, upstream_bin="/missing/fx", upstream_for_new=True,
    ) == legacy
    resumed = await FxAcpRuntime.create(config, session_bundle=bundle, **options)
    try:
        assert resumed.resumed and resumed.acp_session_id == session_id
    finally:
        await resumed.close()
    with pytest.raises(RuntimeError, match="pinned official fx executable"):
        fx_acp.select_hosted_fx_binary(
            existing_bundle=None, current_bin=legacy, upstream_bin="/missing/fx", upstream_for_new=True,
        )


def test_build_acp_settings_denies_native_tools_and_repo_config() -> None:
    s = build_acp_settings(base_url="https://api.openai.com/v1", key_env="K", model="gpt-5")
    assert s["project_config"] is False
    assert "max_subagents" not in s
    assert s["permission_mode"] == "ask"
    assert s["permission"]["*"] == "deny"
    for banned in ("bash", "shell", "subagent", "edit", "read", "glob", "grep", "web_search"):
        assert s["permission"][banned] == "deny"
    assert s["permission"]["mcp_dotrix_*"] == "allow"


async def test_fx_acp_permission_denies_native_shell_and_subagents(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)
    cfg = AgentRuntimeConfig("dotrix", "Help the user.")
    rt = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
    )
    try:
        # Probe both native calls through the runtime permission handler.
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
        assert replies[1]["result"]["outcome"]["optionId"] == "r2"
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
    async def assert_inactive_mcp_call():
        req = urllib.request.Request(
            rt._mcp.url,
            data=json.dumps({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "fail_tool", "arguments": {}},
            }).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {rt.mcp_token}"},
            method="POST",
        )

        def post():
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.load(response)

        result = (await asyncio.to_thread(post))["result"]
        assert result["isError"] is True
        assert result["content"][0]["text"] == "The agent turn is not active."
        assert rt._mcp.executed_tools == []

    try:
        await assert_inactive_mcp_call()
        task = asyncio.create_task(rt.prompt("wait-cancel"))
        await asyncio.sleep(0.05)
        await rt.cancel()
        out = await asyncio.wait_for(task, timeout=5)
        assert out.turn.stop_reason == "cancelled"
        await assert_inactive_mcp_call()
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


def test_acp_protocol_and_google_settings() -> None:
    from dotrix_engine.runtimes import acp_protocol_for

    assert acp_protocol_for("anthropic:claude-sonnet-4-6") == ("anthropic-messages", "x-api-key")
    assert acp_protocol_for("google_genai:gemini-3.8-flash") == ("google", None)
    assert acp_protocol_for("openai:gpt-5") == ("openai-chat-completions", None)

    settings = build_acp_settings(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_env="GEMINI_API_KEY",
        model="gemini-3.8-flash",
        protocol="google",
    )
    assert settings["provider"] == "google"
    assert settings["models"] == {"google": "gemini-3.8-flash"}
    assert "providers" not in settings
    assert settings["permission"]["*"] == "deny"
    assert settings["permission"]["bash"] == "deny"
    assert settings["permission"]["mcp_dotrix_*"] == "allow"


async def test_upstream_google_uses_builtin_provider_and_gemini_api_key(tmp_path: Path, monkeypatch) -> None:
    binary = _write_fake_fx(tmp_path, project_config_answer="true")
    script = binary.read_text()
    script = script.replace(
        'if sys.argv[1:] != ["acp"]:',
        'if sys.argv[1:] != ["--no-additional-dirs", "acp", "--provider", "google", "--model", "gemini-3.8-flash", "--ask"]:',
    ).replace(
        'assert settings["project_config"] is False',
        'assert "project_config" not in settings\n'
        'assert settings["provider"] == "google"\n'
        'assert settings["models"] == {"google": "gemini-3.8-flash"}\n'
        'assert os.environ.get("GEMINI_API_KEY") == "gem-test-key"\n'
        'assert "DOTRIX_FX_ACP_API_KEY" not in os.environ',
    ).replace(
        '    elif method == "session/set_mode":\n        send({"id": rpc_id, "result": {}})',
        '    elif method == "session/set_mode":\n'
        '        send({"id": rpc_id, "result": {}})\n'
        '    elif method == "session/set_config_option":\n'
        '        assert msg["params"]["configId"] == "effort"\n'
        '        assert msg["params"]["value"] == "low"\n'
        '        send({"id": rpc_id, "result": {}})',
    )
    binary.write_text(script)
    monkeypatch.setattr(fx_acp, "_UPSTREAM_EXECUTABLES", {hashlib.sha256(binary.read_bytes()).hexdigest()})
    config = AgentRuntimeConfig("dotrix", "Help the user.")
    rt = await FxAcpRuntime.create(
        config,
        model="gemini-3.8-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key="gem-test-key",
        fx_bin=str(binary),
        protocol="google",
        effort="low",
    )
    try:
        out = await rt.prompt("Hello")
        assert out.turn.text == "Answer: Hello"
    finally:
        await rt.close()


async def test_legacy_google_falls_back_to_openai_chat_completions(tmp_path: Path) -> None:
    legacy = _write_fake_fx(tmp_path)
    script = legacy.read_text().replace(
        'assert settings["project_config"] is False',
        'assert settings["project_config"] is False\n'
        'assert settings["provider"] == "dotrix"\n'
        'assert settings["providers"]["dotrix"]["protocol"] == "openai-chat-completions"\n'
        'assert os.environ.get("DOTRIX_FX_ACP_API_KEY") == "gem-test-key"',
    )
    legacy.write_text(script)
    config = AgentRuntimeConfig("dotrix", "Help the user.")
    rt = await FxAcpRuntime.create(
        config,
        model="gemini-3.8-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key="gem-test-key",
        fx_bin=str(legacy),
        protocol="google",
    )
    try:
        out = await rt.prompt("Hello")
        assert out.turn.text == "Answer: Hello"
    finally:
        await rt.close()


async def test_fx_acp_inserts_paragraph_break_between_thought_chunks_across_tool_call(tmp_path: Path) -> None:
    fake_fx = _write_fake_fx(tmp_path)
    script = fake_fx.read_text().replace(
        'elif prompt_text == "use-tool":',
        'elif prompt_text == "thought-breaks":\n'
        '            send({"method": "session/update", "params": {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "First thought."}}}})\n'
        '            send({"method": "session/update", "params": {"update": {"sessionUpdate": "tool_call", "toolCallId": "tc-thought-1", "name": "mcp_dotrix_echo"}}})\n'
        '            send({"method": "session/update", "params": {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "Second thought."}}}})\n'
        '            send({"method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Done."}}}})\n'
        '            send({"id": rpc_id, "result": {"stopReason": "end_turn"}})\n'
        '        elif prompt_text == "use-tool":',
    )
    fake_fx.write_text(script)
    cfg = AgentRuntimeConfig("dotrix", "Help the user.")
    rt = await FxAcpRuntime.create(
        cfg,
        model="gpt-5",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        fx_bin=str(fake_fx),
    )
    thoughts: list[str] = []
    try:
        out = await rt.prompt(
            "thought-breaks",
            on_event=lambda e: asyncio.sleep(0, thoughts.append(e.text) if e.type == "reasoning_delta" else None),
        )
        assert out.turn.text == "Done."
        assert "".join(thoughts) == "First thought.\n\nSecond thought."
    finally:
        await rt.close()
