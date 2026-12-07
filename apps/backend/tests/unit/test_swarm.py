"""Unit tests for Swarm Slice 1: pure board rules, sleep/wake runtime, verifier isolation, ACP /swarm coordinator, and service isolation."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from cryptography.fernet import Fernet

from dotrix_backend.api.features import get_features
from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Conflict, NotFound, Unprocessable
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.automation.automations.models import Automation
from dotrix_backend.modules.automation.automations.schemas import AutomationCreate
from dotrix_backend.modules.automation.automations.service import AutomationService
from dotrix_backend.modules.intelligence.agents import acp_host
from dotrix_backend.modules.intelligence.agents.models import (
    AgentRun,
    AgentRuntimeBinding,
    ChatRuntime,
    RunKind,
    RunStatus,
    ThreadRepoWorkspace,
    WorkMode,
)
from dotrix_backend.modules.intelligence.agents.schemas import RunCreate
from dotrix_backend.modules.intelligence.agents.service import AgentService
from dotrix_backend.modules.intelligence.agents.usage import TokenUsage
from dotrix_backend.modules.intelligence.swarm import (
    SwarmMember,
    SwarmMessage,
    SwarmRuntimeCoordinator,
    SwarmService,
    SwarmSession,
    SwarmSliceWorkspaceAdapter,
    detect_stall,
    extract_swarm_goal,
    is_swarm_trigger,
    parse_mentions,
    resolve_wakeup_targets,
    validate_member_name,
)
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode
from dotrix_backend.modules.workspace.workspaces.models import (
    Membership,
    Role,
    Workspace,
    WorkspaceKind,
)
from dotrix_engine.builtins import builtin
from dotrix_engine.contracts import PM_HANDLE
from dotrix_engine.runtimes import RuntimeTool, RuntimeToolContext, RuntimeToolError, TurnResult


def _settings(*, swarm_enabled: bool = True, max_wakeups: int = 30, fx_bin: str = "fx") -> Settings:
    return Settings(
        jwt_secret="x" * 32,
        database_url="postgresql+asyncpg://localhost/unused",
        one_agent_acp=True,
        one_agent_fx_bin=fx_bin,
        swarm_enabled=swarm_enabled,
        swarm_max_wakeups=max_wakeups,
    )


def test_board_pure_rules_mentions_targets_and_stall() -> None:
    assert is_swarm_trigger("/swarm fix parser and add api tests") is True
    assert is_swarm_trigger("  /swarm\nbuild feature") is True
    assert is_swarm_trigger("regular message about /swarm") is False
    assert extract_swarm_goal("/swarm fix parser") == "fix parser"
    assert extract_swarm_goal("/swarm") == "Coordinate this task"

    assert validate_member_name("@Api-Tests ") == "api-tests"
    for bad in ("", "all", "coordinator", "coordinator-1", "Bad Name!", "-leading"):
        with pytest.raises(ValueError):
            validate_member_name(bad)

    body = "Hey @parser and @api-tests check `@decorator` and mail a@example.com — cc @parser @verifier"
    assert parse_mentions(body) == ["parser", "api-tests", "verifier"]

    now = datetime.now(UTC)
    ws_id, swarm_id = uuid.uuid4(), uuid.uuid4()
    coord = SwarmMember(workspace_id=ws_id, swarm_id=swarm_id, name="coordinator", role_kind="coordinator", model="m", brief="b", state="waiting", created_at=now, updated_at=now)
    parser = SwarmMember(workspace_id=ws_id, swarm_id=swarm_id, name="parser", role_kind="author", model="m", brief="b", state="waiting", created_at=now, updated_at=now)
    tests = SwarmMember(workspace_id=ws_id, swarm_id=swarm_id, name="api-tests", role_kind="author", model="m", brief="b", state="waiting", created_at=now, updated_at=now)
    verifier = SwarmMember(workspace_id=ws_id, swarm_id=swarm_id, name="verifier", role_kind="verifier", model="m", brief="b", state="killed", created_at=now, updated_at=now)

    assert [m.name for m in resolve_wakeup_targets("parser", ["parser", "api-tests", "verifier", "coordinator"], [coord, parser, tests, verifier])] == ["api-tests"]
    assert [m.name for m in resolve_wakeup_targets("coordinator", ["all"], [coord, parser, tests, verifier])] == ["parser", "api-tests"]

    session = SwarmSession(
        id=swarm_id, workspace_id=ws_id, project_id=uuid.uuid4(), thread_id=uuid.uuid4(),
        owner_user_id=uuid.uuid4(), title="S", goal="G", status="active",
        last_activity_at=now - timedelta(seconds=150), created_at=now, updated_at=now,
    )
    assert detect_stall(session, [coord, parser], now=now) is not None
    parser.state = "awaiting_approval"
    assert detect_stall(session, [coord, parser], now=now) is None
    parser.state = "waiting"
    session.last_activity_at = now - timedelta(seconds=20)
    assert detect_stall(session, [coord, parser], now=now) is None


def _build_swarm_harness(
    *,
    ws_id: uuid.UUID,
    proj_id: uuid.UUID,
    thread_id: uuid.UUID,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
) -> tuple[dict[str, Any], Any]:
    now = datetime.now(UTC)
    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = workspace
    project = SimpleNamespace(id=proj_id, workspace_id=ws_id, key="SWM", name="Swarm", description="", model="openai:gpt-5", unified_conversation=True)

    run = AgentRun(
        id=run_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="/swarm Fix parser and tests", chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5", requested_by_id=user_id, work_mode=WorkMode.BUILD,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5), created_at=now, updated_at=now,
    )

    state: dict[str, Any] = {
        "sessions": {},
        "members": {},
        "messages": {},
        "workspaces": [],
        "runs": {run_id: run},
        "bindings": [],
        "member": member,
        "project": project,
    }

    class FakeSession:
        def __init__(self) -> None:
            self._pending: list[object] = []

        def add(self, obj: object) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            self._pending.append(obj)

        async def get(self, model: type[Any], key: object, **_kw: Any) -> object:
            if model is SwarmSession:
                return state["sessions"].get(key)
            return None

        async def flush(self) -> None:
            for obj in list(self._pending):
                if isinstance(obj, SwarmSession):
                    state["sessions"][obj.id] = obj
                elif isinstance(obj, SwarmMember):
                    state["members"][obj.id] = obj
                elif isinstance(obj, SwarmMessage):
                    state["messages"][obj.id] = obj
                elif isinstance(obj, AgentRuntimeBinding) and obj not in state["bindings"]:
                    state["bindings"].append(obj)
                elif isinstance(obj, ThreadRepoWorkspace) and obj not in state["workspaces"]:
                    state["workspaces"].append(obj)
            self._pending.clear()

        async def commit(self) -> None:
            await self.flush()

        async def refresh(self, _obj: object) -> None:
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "max(swarm_messages.seq)" in sql:
                seqs = [m.seq for m in state["messages"].values()]
                return max(seqs) if seqs else 0
            if "FROM swarm_sessions" in sql:
                params = stmt.compile().params  # type: ignore[attr-defined]
                q_owner = next((v for k, v in params.items() if "owner_user_id" in k), None)
                q_status = next((v for k, v in params.items() if k.startswith("status")), None)
                matches = [
                    s
                    for s in state["sessions"].values()
                    if s.thread_id == thread_id
                    and (q_owner is None or s.owner_user_id == q_owner)
                    and (q_status is None or s.status == q_status)
                ]
                if not matches:
                    return None
                latest = matches[-1]
                return latest.id if "SELECT swarm_sessions.id \nFROM" in sql or sql.startswith("SELECT swarm_sessions.id ") else latest
            if "FROM swarm_members" in sql:
                # Extract name literal if compiled with literal/bound params cleanly via compile
                params = stmt.compile().params  # type: ignore[attr-defined]
                name = next((v for k, v in params.items() if "name" in k), None)
                swarm_id = next((v for k, v in params.items() if "swarm_id" in k), None)
                for m in state["members"].values():
                    if (swarm_id is None or m.swarm_id == swarm_id) and (name is None or m.name == name):
                        return m
                return None
            if "FROM swarm_messages" in sql:
                params = stmt.compile().params  # type: ignore[attr-defined]
                after_seq = next((v for k, v in params.items() if "seq" in k), 0)
                for msg in sorted(state["messages"].values(), key=lambda x: x.seq):
                    if msg.seq > after_seq:
                        return msg.id
                return None
            if "FROM agent_runtime_bindings" in sql:
                bindings = state["bindings"]
                if "JOIN agent_runs" in sql:
                    return bindings[-1] if bindings else None
                for b in bindings:
                    if b.run_id == run_id:
                        return b
                return None
            if "FROM agent_runs" in sql:
                return state["runs"].get(run_id)
            if "FROM thread_repo_workspaces" in sql:
                for ws in state["workspaces"]:
                    if ws.thread_id == thread_id and ws.owner_user_id == user_id:
                        return ws
                return None
            return None

        async def scalars(self, stmt: object) -> list[object]:
            sql = str(stmt)
            if "FROM swarm_members" in sql:
                return sorted(state["members"].values(), key=lambda m: (m.created_at, m.name))
            if "FROM swarm_messages" in sql:
                params = stmt.compile().params  # type: ignore[attr-defined]
                after_seq = next((v for k, v in params.items() if "seq" in k), None)
                rows = sorted(state["messages"].values(), key=lambda m: m.seq)
                if after_seq is not None:
                    rows = [m for m in rows if m.seq > after_seq]
                return rows
            return []

    @asynccontextmanager
    async def sessions():
        yield FakeSession()

    return state, sessions


async def test_swarm_sleep_wake_disjoint_ownership_verifier_and_wakeup_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    ws_id, proj_id, thread_id, user_id, run_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    state, sessions = _build_swarm_harness(ws_id=ws_id, proj_id=proj_id, thread_id=thread_id, user_id=user_id, run_id=run_id)
    secrets = Secrets(Fernet.generate_key().decode())
    settings = _settings(swarm_enabled=True, max_wakeups=10)

    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.admit_runtime_run", AsyncMock(return_value=state["runs"][run_id]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.MembershipRepository.get", AsyncMock(return_value=state["member"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.get", AsyncMock(return_value=state["project"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.cancel_run_workspace_commands", AsyncMock(return_value=0))

    worker_events: list[tuple[str, int, set[str], bytes | None, str]] = []

    async def fake_worker(member: SwarmMember, tools: tuple[RuntimeTool, ...], prompt: str, bundle: bytes | None):
        tool_names = {t.name for t in tools}
        worker_events.append((member.name, member.wakeup_count, tool_names, bundle, prompt))
        board_post = next(t for t in tools if t.name == "board_post")
        if member.name == "api-tests":
            assert {"repo_patch", "repo_exec", "repo_diff", "board_post", "board_read"} <= tool_names
            assert "repo_review" not in tool_names
            if member.wakeup_count == 1:
                await board_post.execute({"body": "@verifier I added tests in tests/api.py; please check.", "kind": "handoff"})  # type: ignore[misc]
                return TurnResult(text="Tests added", stop_reason="end_turn", usage={"inputTokens": 10, "outputTokens": 5}), b"bundle-api-v1"
            assert bundle == b"bundle-api-v1"
            assert "Fix status assertion" in prompt
            await board_post.execute({"body": "@verifier Fixed status assertion; re-check.", "kind": "handoff"})  # type: ignore[misc]
            return TurnResult(text="Fixed", stop_reason="end_turn", usage={"inputTokens": 8, "outputTokens": 4}), b"bundle-api-v2"
        if member.name == "verifier":
            assert {"repo_diff", "repo_exec", "repo_review", "board_post", "board_read"} <= tool_names
            assert "repo_patch" not in tool_names
            assert "scratch_patch" not in tool_names
            if member.wakeup_count == 1:
                await board_post.execute({"body": "@api-tests Fix status assertion in tests/api.py", "kind": "verification"})  # type: ignore[misc]
                return TurnResult(text="Sent back to api-tests", stop_reason="end_turn", usage={"inputTokens": 7, "outputTokens": 3}), b"bundle-ver-v1"
            await board_post.execute({"body": "@coordinator Verified tests/api.py passes.", "kind": "verification"})  # type: ignore[misc]
            return TurnResult(text="Verified", stop_reason="end_turn", usage={"inputTokens": 6, "outputTokens": 2}), b"bundle-ver-v2"
        raise AssertionError(f"Unexpected worker {member.name}")

    repo_tools = (
        RuntimeTool(name="repo_patch", description="patch", input_schema={}, execute=AsyncMock(return_value="ok"), writes=True),
        RuntimeTool(name="repo_diff", description="diff", input_schema={}, execute=AsyncMock(return_value="diff"), writes=False),
        RuntimeTool(name="repo_exec", description="exec", input_schema={}, execute=AsyncMock(return_value="ok"), writes=True),
        RuntimeTool(name="repo_review", description="review", input_schema={}, execute=AsyncMock(return_value="ok"), writes=False),
    )
    usage = TokenUsage(budget=500)
    coord = SwarmRuntimeCoordinator(
        sessions,
        secrets=secrets,
        settings=settings,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        run_id=run_id,
        token=1,
        selected_model="openai:gpt-5",
        connection=SimpleNamespace(model="gpt-5", base_url="https://api.openai.com/v1", api_key="sk"),
        repo_tools=repo_tools,
        usage=usage,
        run_worker_fn=fake_worker,
    )
    await coord.ensure_session("Add API tests and verify")
    tools = {t.name: t for t in coord.coordinator_tools()}

    # Verifier staged in waiting state (0 tokens until mentioned); author with overlapping path rejected.
    ver_res = json.loads(await tools["swarm_add"].execute({"name": "verifier", "role_kind": "verifier", "brief": "Verify diffs and tests", "wake": False}))  # type: ignore[misc]
    assert ver_res["added"] == "verifier"
    assert ver_res["woken"] == []

    res1 = json.loads(await tools["swarm_add"].execute({"name": "api-tests", "role_kind": "author", "brief": "Write API tests", "owned_paths": ["tests/api.py"]}))  # type: ignore[misc]
    assert res1["added"] == "api-tests"

    overlap_res = json.loads(await tools["swarm_add"].execute({"name": "other", "role_kind": "author", "brief": "Conflict", "owned_paths": ["tests"]}))  # type: ignore[misc]
    assert "overlap" in overlap_res["error"]

    # Wait for @api-tests <-> @verifier board ping-pong convergence.
    for _ in range(20):
        status_data = json.loads(await tools["swarm_wait"].execute({"after_seq": 0, "timeout_seconds": 0.2}))  # type: ignore[misc]
        if any(m["sender"] == "verifier" and "Verified" in m["body"] for m in status_data["messages"]):
            break
        await asyncio.sleep(0.02)

    await coord.await_workers()
    assert [(e[0], e[1]) for e in worker_events] == [("api-tests", 1), ("verifier", 1), ("api-tests", 2), ("verifier", 2)]
    assert usage.used == 45

    finish = json.loads(await tools["swarm_finish"].execute({"summary": "All API tests verified."}))  # type: ignore[misc]
    assert finish["status"] == "completed"
    final_status = json.loads(await tools["swarm_status"].execute({}))  # type: ignore[misc]
    assert final_status["status"] == "completed"
    assert all(m["state"] == "waiting" for m in final_status["members"])

    # Infinite ping-pong hits max_wakeups cleanly and stops the swarm.
    ws2, p2, t2, u2, r2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    st2, sess2 = _build_swarm_harness(ws_id=ws2, proj_id=p2, thread_id=t2, user_id=u2, run_id=r2)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.admit_runtime_run", AsyncMock(return_value=st2["runs"][r2]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.MembershipRepository.get", AsyncMock(return_value=st2["member"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.get", AsyncMock(return_value=st2["project"]))

    async def loop_worker(member: SwarmMember, tools: tuple[RuntimeTool, ...], _p: str, _b: bytes | None):
        bp = next(t for t in tools if t.name == "board_post")
        target = "b" if member.name == "a" else "a"
        await bp.execute({"body": f"@{target} ping", "kind": "message"})  # type: ignore[misc]
        return TurnResult(text="ping", stop_reason="end_turn")

    c2 = SwarmRuntimeCoordinator(
        sess2,
        secrets=secrets,
        settings=_settings(swarm_enabled=True, max_wakeups=3),
        workspace_id=ws2, project_id=p2, thread_id=t2, owner_user_id=u2, run_id=r2, token=1,
        selected_model="openai:gpt-5", connection=SimpleNamespace(model="gpt-5", base_url="x", api_key="k"),
        repo_tools=repo_tools, run_worker_fn=loop_worker,
    )
    await c2.ensure_session("Ping pong")
    t2_tools = {t.name: t for t in c2.coordinator_tools()}
    await t2_tools["swarm_add"].execute({"name": "b", "role_kind": "author", "brief": "B", "owned_paths": ["b.py"]})  # type: ignore[misc]
    await t2_tools["swarm_add"].execute({"name": "a", "role_kind": "author", "brief": "A", "owned_paths": ["a.py"]})  # type: ignore[misc]
    await asyncio.sleep(0.15)
    await c2.await_workers()
    st2_snap = json.loads(await t2_tools["swarm_status"].execute({}))  # type: ignore[misc]
    assert st2_snap["status"] == "stopped"
    assert st2_snap["wakeup_count"] == 3


async def test_acp_host_swarm_coordinator_and_service_ownership(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (await get_features(_settings(swarm_enabled=False))).swarm is False
    assert (await get_features(_settings(swarm_enabled=True))).swarm is True

    fx_body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request, uuid
if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write("false\\n")
    sys.exit(0)
if sys.argv[1:] != ["acp"]:
    sys.exit(2)
mcp_url = None
mcp_headers = {{}}
sid = "acp-swarm-" + uuid.uuid4().hex
def send(obj):
    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", **obj}}) + "\\n")
    sys.stdout.flush()
def mcp_list():
    req = urllib.request.Request(mcp_url, data=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {{}}}}).encode(), headers={{"Content-Type": "application/json", **mcp_headers}}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode())
def mcp_call(name, args):
    req = urllib.request.Request(mcp_url, data=json.dumps({{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {{"name": name, "arguments": args}}}}).encode(), headers={{"Content-Type": "application/json", **mcp_headers}}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode())
for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    m, rid = msg.get("method"), msg.get("id")
    if m == "initialize":
        send({{"id": rid, "result": {{"protocolVersion": 1}}}})
    elif m == "session/new":
        s = msg["params"]["mcpServers"][0]
        mcp_url, mcp_headers = s["url"], {{h["name"]: h["value"] for h in s["headers"]}}
        send({{"id": rid, "result": {{"sessionId": sid}}}})
    elif m == "session/set_mode":
        send({{"id": rid, "result": {{}}}})
    elif m == "session/prompt":
        names = {{t["name"] for t in mcp_list()["result"]["tools"]}}
        assert {{"swarm_add", "swarm_post", "swarm_status", "swarm_wait", "swarm_kill", "swarm_finish"}} <= names
        for forbidden in ("repo_patch", "repo_exec", "scratch_patch", "run_subagent", "update_knowledge"):
            assert forbidden not in names
        mcp_call("swarm_add", {{"name": "parser", "role_kind": "author", "brief": "Fix parser", "owned_paths": ["src/parser.py"]}})
        mcp_call("swarm_wait", {{"after_seq": 0, "timeout_seconds": 0.5}})
        mcp_call("swarm_finish", {{"summary": "Coordinator finished."}})
        send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Swarm complete"}}}}}}}})
        send({{"id": rid, "result": {{"stopReason": "end_turn"}}}})
"""
    fx_bin = tmp_path / "fx"
    fx_bin.write_text(fx_body, encoding="utf-8")
    fx_bin.chmod(0o755)

    ws_id, proj_id, thread_id, user_id, run_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    state, sessions = _build_swarm_harness(ws_id=ws_id, proj_id=proj_id, thread_id=thread_id, user_id=user_id, run_id=run_id)
    secrets = Secrets(Fernet.generate_key().decode())
    settings = _settings(swarm_enabled=True, fx_bin=str(fx_bin))

    monkeypatch.setattr(acp_host, "admit_runtime_run", AsyncMock(return_value=state["runs"][run_id]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_sessions.admit_runtime_run", AsyncMock(return_value=state["runs"][run_id]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.admit_runtime_run", AsyncMock(return_value=state["runs"][run_id]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.MembershipRepository.get", AsyncMock(return_value=state["member"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.get", AsyncMock(return_value=state["project"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr(acp_host, "connected_repo_for_project", AsyncMock(return_value=SimpleNamespace(full_name="acme/demo")))
    monkeypatch.setattr(acp_host.ProjectRepository, "get", AsyncMock(return_value=state["project"]))
    monkeypatch.setattr(acp_host.AgentDefinitionRepository, "resolve", AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE))]))
    monkeypatch.setattr(acp_host, "run_keys", AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})))
    monkeypatch.setattr(acp_host, "project_rules", AsyncMock(return_value={"base": "", PM_HANDLE: ""}))
    monkeypatch.setattr(acp_host, "build_context_pack", AsyncMock(return_value="Project context"))
    monkeypatch.setattr(acp_host, "_connection", lambda *_a, **_kw: SimpleNamespace(model="gpt-5", base_url="https://api.openai.com/v1", api_key="sk-test"))
    seen_scopes: list[str] = []

    def fake_scoped_project_tools(_sessions: Any, *, scope: Any, **_kw: Any) -> list[RuntimeTool]:
        seen_scopes.append(scope.session_id)
        return [
            RuntimeTool(
                name="project_search",
                description="read",
                input_schema={},
                execute=AsyncMock(return_value=scope.session_id),
                writes=False,
            )
        ]

    monkeypatch.setattr(acp_host, "scoped_project_tools", fake_scoped_project_tools)

    async def fake_worker(m: SwarmMember, tools: tuple[RuntimeTool, ...], _p: str, _b: bytes | None):
        read_tool = next(t for t in tools if t.name == "project_search")
        assert await read_tool.execute({}) == f"swarm-{m.id}"  # type: ignore[misc]
        return TurnResult(text="@coordinator parser fix complete", stop_reason="end_turn")

    res = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, approval_mode=ApprovalMode.MANUAL, effective=(builtin(PM_HANDLE), MagicMock(), MagicMock()),
        swarm_worker_runner=fake_worker,
    )
    assert res.text == "Swarm complete"
    assert f"acp-{run_id}" in seen_scopes
    parser_row = next(m for m in state["members"].values() if m.name == "parser")
    assert f"swarm-{parser_row.id}" in seen_scopes

    # SwarmService ownership & controls: other user gets None/404; owner sees completed swarm & can stop/kill.
    other_user = uuid.uuid4()
    async with sessions() as s:
        svc = SwarmService(s)  # type: ignore[arg-type]
        assert await svc.get_thread_swarm(ws_id, proj_id, thread_id, other_user) is None
        with pytest.raises(NotFound):
            await svc.stop_thread_swarm(ws_id, proj_id, thread_id, other_user)
        owned = await svc.get_thread_swarm(ws_id, proj_id, thread_id, user_id)
        assert owned is not None and owned.status == "completed"
        with pytest.raises(Conflict):
            await svc.kill_member(ws_id, proj_id, thread_id, user_id, "coordinator")
        killed = await svc.kill_member(ws_id, proj_id, thread_id, user_id, "parser")
        assert killed.state == "killed"

    # AgentService refuses `/swarm` when swarm_enabled=False.
    sess_disabled = AsyncMock()
    sess_disabled.scalar = AsyncMock(return_value=None)
    sess_disabled.scalars = AsyncMock(return_value=[])
    runner_disabled = MagicMock(settings=_settings(swarm_enabled=False))
    svc_agents = AgentService(sess_disabled, runner_disabled)
    access = ProjectAccess(project=state["project"], member=state["member"])
    with pytest.raises(Unprocessable, match="Swarm mode is not enabled"):
        await svc_agents.create_run(access, RunCreate(message="/swarm split work"))


@pytest.mark.parametrize("same_process", [True, False])
async def test_swarm_worker_tools_repo_exec_and_live_stop_kill_cancellation(
    monkeypatch: pytest.MonkeyPatch, same_process: bool
) -> None:
    ws_id, proj_id, thread_id, user_id, run_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    state, sessions = _build_swarm_harness(ws_id=ws_id, proj_id=proj_id, thread_id=thread_id, user_id=user_id, run_id=run_id)
    secrets = Secrets(Fernet.generate_key().decode())
    settings = _settings(swarm_enabled=True)

    cancel_cmds_runtime = AsyncMock(return_value=1)
    cancel_cmds_service = AsyncMock(return_value=1)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.admit_runtime_run", AsyncMock(return_value=state["runs"][run_id]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.MembershipRepository.get", AsyncMock(return_value=state["member"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.get", AsyncMock(return_value=state["project"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.cancel_run_workspace_commands", cancel_cmds_runtime)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.service.cancel_run_workspace_commands", cancel_cmds_service)

    repo_exec_mock = AsyncMock(return_value="passed")
    repo_patch_mock = AsyncMock(return_value="patched")
    repo_tools = (
        RuntimeTool(name="repo_patch", description="patch", input_schema={}, execute=repo_patch_mock, writes=True),
        RuntimeTool(name="repo_exec", description="exec", input_schema={}, execute=repo_exec_mock, writes=True),
        RuntimeTool(name="repo_diff", description="diff", input_schema={}, execute=AsyncMock(return_value="diff"), writes=False),
    )

    captured_tools: dict[str, dict[str, RuntimeTool]] = {}
    worker_started: dict[str, asyncio.Event] = {
        "api": asyncio.Event(),
        "ui": asyncio.Event(),
    }

    async def blocking_worker(member: SwarmMember, tools: tuple[RuntimeTool, ...], _p: str, _b: bytes | None):
        by_name = {t.name: t for t in tools}
        captured_tools[member.name] = by_name
        if member.name == "api":
            # Command execution (writes=True) must NOT require a target path, while repo_patch enforces owned_paths.
            assert await by_name["repo_exec"].execute({"command": "pytest"}) == "passed"  # type: ignore[misc]
            with pytest.raises(RuntimeToolError, match="outside admitted write_paths"):
                await by_name["repo_patch"].execute({"path": "apps/web/foo.ts"})  # type: ignore[misc]
            assert await by_name["repo_patch"].execute({"path": "apps/api/routes.py"}) == "patched"  # type: ignore[misc]
        worker_started[member.name].set()
        await asyncio.sleep(5)
        return TurnResult(text="never reached", stop_reason="end_turn")

    coord = SwarmRuntimeCoordinator(
        sessions,
        secrets=secrets,
        settings=settings,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        run_id=run_id,
        token=1,
        selected_model="openai:gpt-5",
        connection=SimpleNamespace(model="gpt-5", base_url="https://api.openai.com/v1", api_key="sk"),
        repo_tools=repo_tools,
        run_worker_fn=blocking_worker,
    )
    await coord.ensure_session("Parallel test")
    try:
        ctools = {t.name: t for t in coord.coordinator_tools()}
        await ctools["swarm_add"].execute({"name": "api", "role_kind": "author", "brief": "API", "owned_paths": ["apps/api"]})  # type: ignore[misc]
        await ctools["swarm_add"].execute({"name": "ui", "role_kind": "author", "brief": "UI", "owned_paths": ["apps/web"]})  # type: ignore[misc]
        await asyncio.wait_for(asyncio.gather(worker_started["api"].wait(), worker_started["ui"].wait()), timeout=2)

        if not same_process:
            coord.unregister()

        # Killing @api cancels its live task and blocks subsequent tool calls from its held handles.
        async with sessions() as s:
            svc = SwarmService(s)  # type: ignore[arg-type]
            killed = await svc.kill_member(ws_id, proj_id, thread_id, user_id, "api")
            assert killed.state == "killed"
        await coord.reconcile_controls()
        assert "api" not in coord._member_tasks

        with pytest.raises(RuntimeToolError, match="no longer active"):
            await captured_tools["api"]["board_post"].execute({"body": "late post"})  # type: ignore[misc]

        # Stopping the active swarm cancels workspace commands + remaining live worker @ui and refuses tool calls.
        async with sessions() as s:
            svc = SwarmService(s)  # type: ignore[arg-type]
            stopped = await svc.stop_thread_swarm(ws_id, proj_id, thread_id, user_id)
            assert stopped.status == "stopped"

        assert cancel_cmds_service.await_count >= 1
        with pytest.raises(RuntimeToolError, match="no longer active"):
            await captured_tools["ui"]["repo_exec"].execute({"command": "npm test"})  # type: ignore[misc]
        await asyncio.wait_for(coord.await_workers(), timeout=2)
        assert coord.cancel_event.is_set()
    finally:
        await coord.cancel_all(reason="cleanup")
        coord.unregister()


async def test_swarm_isolated_worktrees_merge_conflict_and_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    worktrees_root = tmp_path / "worktrees"
    repo.mkdir()
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@e.com", "init", "-q", "-b", "main"], cwd=repo, check=True)
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "parser.py").write_text("def parse():\n    return 1\n", encoding="utf-8")
    (repo / "tests" / "test_api.py").write_text("assert True\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@e.com", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    base_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, check=True).stdout.decode().strip()

    ws_id, proj_id, thread_id, user_id, run_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    state, sessions = _build_swarm_harness(ws_id=ws_id, proj_id=proj_id, thread_id=thread_id, user_id=user_id, run_id=run_id)
    secrets = Secrets(Fernet.generate_key().decode())
    settings = _settings(swarm_enabled=True)

    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.admit_runtime_run", AsyncMock(return_value=state["runs"][run_id]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.MembershipRepository.get", AsyncMock(return_value=state["member"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.get", AsyncMock(return_value=state["project"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.swarm.runtime.cancel_run_workspace_commands", AsyncMock(return_value=0))

    synced_diffs: list[str] = []

    async def on_merged(diff: str) -> None:
        synced_diffs.append(diff)

    adapter = SwarmSliceWorkspaceAdapter(
        sessions,
        base_repo=repo,
        repo_full_name="acme/demo",
        base_branch="main",
        base_commit=base_sha,
        worktrees_root=worktrees_root,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        secrets_to_check=("sk-super-secret-value-123456",),
        on_merged_diff=on_merged,
    )

    async def slice_worker(member: SwarmMember, tools: tuple[RuntimeTool, ...], _p: str, _b: bytes | None):
        by_name = {t.name: t for t in tools}
        ctx = RuntimeToolContext(session_id=f"swarm-{member.id}")
        patch_tool = by_name["repo_patch"]
        exec_tool = by_name["repo_exec"]
        if member.name == "parser":
            with pytest.raises(RuntimeToolError, match="outside owned_paths"):
                await patch_tool.execute_scoped({"path": "tests/test_api.py", "content": "nope"}, ctx)  # type: ignore[misc]
            out = json.loads(
                await patch_tool.execute_scoped({"path": "src/parser.py", "content": "def parse():\n    return 42\n"}, ctx)  # type: ignore[misc]
            )
            assert out["isolated"] is True
        elif member.name == "api-tests":
            out = json.loads(
                await patch_tool.execute_scoped({"path": "tests/test_api.py", "content": "assert 42 == 42\n"}, ctx)  # type: ignore[misc]
            )
            assert out["isolated"] is True
            # Side-effect write from repo_exec outside owned_paths is rejected.
            with pytest.raises(RuntimeToolError, match="outside owned_paths"):
                await exec_tool.execute_scoped({"command": "echo bad >> src/parser.py"}, ctx)  # type: ignore[misc]
        await by_name["board_post"].execute({"body": f"@coordinator @{member.name} slice ready.", "kind": "handoff"})  # type: ignore[misc]
        return TurnResult(text=f"{member.name} done", stop_reason="end_turn")

    coord = SwarmRuntimeCoordinator(
        sessions,
        secrets=secrets,
        settings=settings,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        run_id=run_id,
        token=1,
        selected_model="openai:gpt-5",
        connection=SimpleNamespace(model="gpt-5", base_url="x", api_key="k"),
        run_worker_fn=slice_worker,
        slice_workspaces=adapter,
    )
    swarm = await coord.ensure_session("Parallel isolated slices")
    try:
        ctools = {t.name: t for t in coord.coordinator_tools()}
        await ctools["swarm_add"].execute({"name": "parser", "role_kind": "author", "brief": "Parser", "owned_paths": ["src"]})  # type: ignore[misc]
        await ctools["swarm_add"].execute({"name": "api-tests", "role_kind": "author", "brief": "Tests", "owned_paths": ["tests"]})  # type: ignore[misc]
        await coord.await_workers()

        parser_row = next(m for m in state["members"].values() if m.name == "parser")
        assert parser_row.workspace_status == "isolated"
        assert parser_row.slice_branch == f"swarm/{str(swarm.id)[:8]}/parser"
        parser_slice_dir = worktrees_root / f"swarm-{str(swarm.id)[:8]}" / "parser"
        assert parser_slice_dir.exists()

        merge_res = json.loads(await ctools["swarm_merge"].execute({}))  # type: ignore[misc]
        assert merge_res["ok"] is True
        assert set(merge_res["merged"]) == {"parser", "api-tests"}
        assert len(synced_diffs) == 1
        assert "return 42" in state["workspaces"][0].diff_text
        assert "assert 42 == 42" in state["workspaces"][0].diff_text
        assert parser_row.workspace_status == "merged"
        assert parser_row.slice_diff_sha is not None

        # Conflict check: re-merging when ThreadRepoWorkspace already has incompatible edits triggers conflict status.
        state["workspaces"][0].diff_text = "diff --git a/src/parser.py b/src/parser.py\n--- a/src/parser.py\n+++ b/src/parser.py\n@@ -1,2 +1,2 @@\n-def parse():\n-    return 1\n+def other():\n+    return 99\n"
        conflict_res = json.loads(await ctools["swarm_merge"].execute({"members": ["parser"]}))  # type: ignore[misc]
        assert conflict_res["ok"] is False
        assert conflict_res["conflicts"][0]["member"] == "parser"
        assert parser_row.workspace_status == "conflict"

        await ctools["swarm_finish"].execute({"summary": "Done and cleaned up"})  # type: ignore[misc]
        assert parser_row.workspace_status == "cleaned"
        assert not parser_slice_dir.exists()
    finally:
        await coord.cancel_all(reason="cleanup")
        coord.unregister()


async def test_automation_swarm_playbook_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    ws_id, proj_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="SWM", name="Swarm", description="", model="openai:gpt-5", unified_conversation=True
    )
    access = ProjectAccess(project=project, member=member)

    class AutoSession:
        def __init__(self) -> None:
            self.added: list[object] = []

        def add(self, obj: object) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            self.added.append(obj)

        async def commit(self) -> None:
            return None

        async def refresh(self, _obj: object) -> None:
            return None

        async def rollback(self) -> None:
            return None

        async def get(self, _model: object, _id: object) -> None:
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "count(*)" in sql:
                return 0
            return None

        async def execute(self, _stmt: object) -> SimpleNamespace:
            return SimpleNamespace(one=lambda: (0, 0))

    db = AutoSession()
    monkeypatch.setattr("dotrix_backend.modules.automation.automations.service.AuditLog.record", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        "dotrix_backend.modules.automation.automations.service.AgentDefinitionRepository.resolve",
        AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE)), SimpleNamespace(spec=SimpleNamespace(handle="research"))]),
    )

    # Disabled server refuses Swarm playbook creation.
    svc_off = AutomationService(db, MagicMock(settings=_settings(swarm_enabled=False)))  # type: ignore[arg-type]
    with pytest.raises(Unprocessable, match="DOTRIX_SWARM_ENABLED"):
        await svc_off.create(
            access,
            AutomationCreate(name="Swarm sweep", agent="auto", mode="swarm", instructions="Check tests", schedule_hour=8),
        )

    # Non-Auto agent cannot use Swarm mode.
    svc_on = AutomationService(db, MagicMock(settings=_settings(swarm_enabled=True)))  # type: ignore[arg-type]
    with pytest.raises(Unprocessable, match="Auto"):
        await svc_on.create(
            access,
            AutomationCreate(name="Bad swarm", agent="research", mode="swarm", instructions="Check tests", schedule_hour=8),
        )

    created = await svc_on.create(
        access,
        AutomationCreate(name="Nightly sweep", agent="auto", mode="swarm", instructions="Run checks and fix lint", schedule_hour=8),
    )
    assert created.mode == "swarm"
    assert created.agent == "auto"

    # Firing a Swarm automation prepends `/swarm ` and targets WorkMode.BUILD + ChatRuntime.FX_ACP admission.
    captured_runs: list[tuple[RunCreate, uuid.UUID | None]] = []

    class FakeAgentSvc:
        def __init__(self, *_a: object, **_kw: object) -> None:
            pass

        async def create_run(self, _acc: object, data: RunCreate, *, title: str | None = None, automation_id: uuid.UUID | None = None):
            captured_runs.append((data, automation_id))
            return SimpleNamespace(id=uuid.uuid4(), thread_id=uuid.uuid4())

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.service.AgentService", FakeAgentSvc)
    monkeypatch.setattr("dotrix_backend.modules.automation.automations.service.MembershipRepository.get", AsyncMock(return_value=member))
    monkeypatch.setattr("dotrix_backend.modules.automation.automations.service.ProjectRepository.visible", AsyncMock(return_value=project))

    row = Automation(
        id=created.id, workspace_id=ws_id, project_id=proj_id, name="Nightly sweep",
        agent=None, mode="swarm", instructions="Run checks", events=[], schedule_hour=8,
        schedule_weekday=None, enabled=True, max_runs_per_day=None, unattended=False,
        created_by_id=user_id, thread_id=None, last_run_id=None,
    )
    ok = await svc_on._fire(row, "on its schedule", [])
    assert ok is True
    assert captured_runs[0][0].message.startswith("/swarm Run checks")
    assert captured_runs[0][0].work_mode is WorkMode.BUILD
    assert captured_runs[0][1] == created.id

    # AgentService refuses `/swarm` automation runs when swarm_enabled=False.
    sess_check = AsyncMock()
    sess_check.scalar = AsyncMock(return_value=None)
    sess_check.scalars = AsyncMock(return_value=[])
    with pytest.raises(Unprocessable, match="Swarm mode is not enabled"):
        await AgentService(sess_check, MagicMock(settings=_settings(swarm_enabled=False))).create_run(
            access,
            RunCreate(message="/swarm Run checks", work_mode=WorkMode.BUILD),
            automation_id=created.id,
        )
