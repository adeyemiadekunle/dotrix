"""Slice 4 tests: default switchover, rollback separation, specialist retirement, and bounded ACP subagents."""
from __future__ import annotations

import asyncio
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
from dotrix_backend.core.errors import Conflict, Unprocessable
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agent_definitions.router import (
    delete_agent,
    delete_project_agent,
    get_agent,
    restore_agent_version,
    save_agent,
)
from dotrix_backend.modules.intelligence.agent_definitions.schemas import (
    AgentFields,
    AgentSave,
)
from dotrix_backend.modules.intelligence.agents import acp_host
from dotrix_backend.modules.intelligence.agents.acp_subagents import (
    ACTIVE_SUBAGENT_STATUSES,
    MAX_ACP_SUBAGENTS,
    AcpSubagentCoordinator,
    SubagentRefused,
    bind_child_tool,
    reconcile_subagent_approvals,
)
from dotrix_backend.modules.intelligence.agents.delegation import (
    DelegationRefused,
    DelegationService,
)
from dotrix_backend.modules.intelligence.agents.models import (
    AcpSubagent,
    AgentApproval,
    AgentRun,
    AgentRuntimeBinding,
    AgentRuntimeCall,
    ApprovalStatus,
    ChatRuntime,
    RunKind,
    RunStatus,
    WorkMode,
)
from dotrix_backend.modules.intelligence.agents.schemas import RunCreate
from dotrix_backend.modules.intelligence.agents.service import AgentService
from dotrix_backend.modules.intelligence.agents.usage import TokenBudgetExceeded, TokenUsage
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
from dotrix_engine.delegation import SpecialistBatch, SpecialistTask
from dotrix_engine.runtimes import RuntimeTool, RuntimeToolContext, RuntimeToolError, TurnResult


def _write_fake_fx_subagents(tmp_path: Path) -> Path:
    """Fake fx ACP CLI checking native bypass disabled on parent and real child tool execution."""
    body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request

if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write("false\\n")
    sys.exit(0)
if sys.argv[1:] != ["acp"]:
    sys.exit(2)

fx_home = pathlib.Path(os.environ["FX_HOME"])
settings = json.loads((fx_home / "settings.json").read_text())
assert settings["project_config"] is False
assert settings["permission"]["*"] == "deny"

mcp_url = None
mcp_headers = {{}}
session_id = "acp-slice4"

def send(obj):
    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", **obj}}) + "\\n")
    sys.stdout.flush()

def mcp_req(method, params=None):
    req = urllib.request.Request(
        mcp_url,
        data=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {{}}}}).encode(),
        headers={{"Content-Type": "application/json", **mcp_headers}},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())

for line in sys.stdin:
    if not line.strip():
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rpc_id = msg.get("id")
    if method == "initialize":
        send({{"id": rpc_id, "result": {{"protocolVersion": 1}}}})
    elif method in ("session/new", "session/resume"):
        servers = msg["params"]["mcpServers"]
        mcp_url = servers[0]["url"]
        mcp_headers = {{h["name"]: h["value"] for h in servers[0]["headers"]}}
        sid = msg["params"].get("sessionId") or session_id
        session_id = sid
        sessions_dir = fx_home / "sessions"
        sessions_dir.mkdir(parents=True, exist_ok=True)
        (sessions_dir / f"{{sid}}.json").write_text(json.dumps({{"sessionId": sid}}))
        send({{"id": rpc_id, "result": {{"sessionId": sid}}}})
    elif method == "session/set_mode":
        send({{"id": rpc_id, "result": {{}}}})
    elif method == "session/prompt":
        text = msg["params"]["prompt"][0]["text"]
        tool_list = mcp_req("tools/list")["result"]["tools"]
        names = {{t["name"] for t in tool_list}}
        if "Child probe:" in text:
            # Child session MUST have subagent='deny', and no delegation tools!
            assert "max_subagents" not in settings, settings
            assert settings["permission"]["subagent"] == "deny", settings
            assert "run_subagent" not in names
            read_res = mcp_req(
                "tools/call",
                {{
                    "name": "read_file",
                    "arguments": {{"file_path": "/dotrix/README.md"}},
                    "_meta": {{"executionId": "exec-child-read"}},
                }},
            )
            assert read_res["result"]["isError"] is False, read_res
            assert "# Subagent read ok" in read_res["result"]["content"][0]["text"], read_res
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Child clean report"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 40, "outputTokens": 15}}}}}})
        elif "Primary disabled gate" in text:
            assert "max_subagents" not in settings
            assert settings["permission"]["subagent"] == "deny"
            assert "run_subagent" not in names
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Subagents disabled"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
        elif "Primary real child" in text:
            # Native FX `subagent` tool MUST be denied on parent so only Dotrix MCP `run_subagent` works.
            assert "max_subagents" not in settings
            assert settings["permission"]["subagent"] == "deny"
            assert {{"run_subagent", "subagent_status", "cancel_subagent"}} <= names
            sub = mcp_req(
                "tools/call",
                {{
                    "name": "run_subagent",
                    "arguments": {{"label": "Probe child", "brief": "Child probe: summarize scope"}},
                    "_meta": {{"executionId": "exec-sub-real"}},
                }},
            )
            assert sub["result"]["isError"] is False, sub
            payload = json.loads(sub["result"]["content"][0]["text"])
            assert payload["summary"] == "Child clean report"
            assert payload["mode"] == "read_only"
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": f"Delegated: {{payload['summary']}}"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 20, "outputTokens": 10}}}}}})
        else:
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
"""
    fx = tmp_path / "fx_slice4"
    fx.write_text(body, encoding="utf-8")
    fx.chmod(0o755)
    return fx


def _build_subagent_harness():
    state: dict[str, Any] = {
        "runs": {},
        "bindings": [],
        "approvals": [],
        "calls": [],
        "subagents": {},
        "membership": None,
        "current_run_id": None,
    }

    class FakeSession:
        def __init__(self) -> None:
            self._pending: list[object] = []

        def add(self, obj: object) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            self._pending.append(obj)

        async def flush(self) -> None:
            for obj in list(self._pending):
                if isinstance(obj, AcpSubagent):
                    state["subagents"][obj.id] = obj
                elif isinstance(obj, AgentApproval) and obj not in state["approvals"]:
                    state["approvals"].append(obj)
                elif isinstance(obj, AgentRuntimeBinding) and obj not in state["bindings"]:
                    state["bindings"].append(obj)
                elif isinstance(obj, AgentRuntimeCall) and obj not in state["calls"]:
                    state["calls"].append(obj)
            self._pending.clear()

        async def commit(self) -> None:
            await self.flush()

        async def refresh(self, _obj: object) -> None:
            return None

        async def execute(self, _stmt: object) -> None:
            return None

        async def get(self, model: type, key: object, **_kw) -> object:
            if model is AcpSubagent:
                return state["subagents"].get(key)
            if model is AgentRun:
                return state["runs"].get(key)
            if model is AgentApproval:
                return next((a for a in state["approvals"] if a.id == key), None)
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "count(acp_subagents.id)" in sql.lower():
                params = stmt.compile().params
                statuses = next(
                    (tuple(v) for v in params.values() if isinstance(v, (list, tuple))),
                    ACTIVE_SUBAGENT_STATUSES,
                )
                thread_id = next((v for k, v in params.items() if "thread_id" in k), None)
                parent_id = next((v for k, v in params.items() if "parent_run_id" in k), None)
                return sum(
                    1
                    for s in state["subagents"].values()
                    if s.status in statuses
                    and (thread_id is None or s.thread_id == thread_id)
                    and (parent_id is None or s.parent_run_id == parent_id)
                )
            if "FROM acp_subagents" in sql:
                params = stmt.compile().params
                for v in params.values():
                    if isinstance(v, uuid.UUID) and v in state["subagents"]:
                        return state["subagents"][v]
                return None
            if "FROM agent_approvals" in sql:
                return next(
                    (a for a in reversed(state["approvals"]) if a.status is ApprovalStatus.PENDING),
                    None,
                )
            if "FROM agent_runtime_bindings" in sql:
                bindings = state["bindings"]
                if "JOIN agent_runs" in sql:
                    return bindings[-1] if bindings else None
                params = stmt.compile().params
                sid = next((v for k, v in params.items() if "session_id" in k), None)
                rid = next((v for k, v in params.items() if "run_id" in k), None) or state["current_run_id"]
                return next(
                    (
                        b
                        for b in bindings
                        if (rid is None or b.run_id == rid) and (sid is None or b.session_id == sid)
                    ),
                    None,
                )
            if "FROM agent_runtime_calls" in sql:
                return next((c for c in state["calls"] if c.run_id == state["current_run_id"]), None)
            if "FROM agent_runs" in sql:
                vals = set(stmt.compile().params.values())
                for v in vals:
                    if isinstance(v, uuid.UUID) and v in state["runs"]:
                        return state["runs"][v]
                return state["runs"].get(state["current_run_id"])
            if "FROM memberships" in sql:
                return state["membership"]
            return None

        async def scalars(self, stmt: object) -> list[object]:
            sql = str(stmt)
            if "FROM acp_subagents" in sql:
                params = stmt.compile().params
                statuses = next((tuple(v) for v in params.values() if isinstance(v, (list, tuple))), None)
                if statuses is None:
                    single_status = next(
                        (v for k, v in params.items() if "status" in k and isinstance(v, str)),
                        None,
                    )
                    if single_status is not None:
                        statuses = (single_status,)
                parent_id = next((v for k, v in params.items() if "parent_run_id" in k), None)
                rows = [
                    s
                    for s in state["subagents"].values()
                    if (statuses is None or s.status in statuses)
                    and (parent_id is None or s.parent_run_id == parent_id)
                ]
                rows.sort(key=lambda r: r.created_at)
                return rows
            if "FROM workspace_commands" in sql:
                return []
            if "FROM agent_approvals" in sql:
                return [a for a in state["approvals"] if a.run_id == state["current_run_id"]]
            return []

    @asynccontextmanager
    async def sessions():
        yield FakeSession()

    return state, FakeSession, sessions


async def test_slice4_switchover_rollback_and_retirement(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Settings defaults: deployed/dev default to unified FX_ACP on; env="test" stays conservative unless opted in.
    assert Settings(env="staging", jwt_secret="x" * 32, email_backend="sendly", sendly_api_key="k",
                    rate_limits="redis", coding_sandbox="off").one_agent_acp_enabled is True
    assert Settings(env="development", jwt_secret="x" * 32).one_agent_acp_enabled is True
    assert Settings(env="development", jwt_secret="x" * 32).effective_one_agent_max_subagents == 5
    assert Settings(env="development", jwt_secret="x" * 32, one_agent_subagents_enabled=False).effective_one_agent_max_subagents == 0
    assert Settings(env="test", jwt_secret="x" * 32).effective_one_agent_max_subagents == 0
    assert Settings(env="development", jwt_secret="x" * 32, one_agent_subagents_enabled=True).effective_one_agent_max_subagents == 5
    assert Settings(env="test", jwt_secret="x" * 32).one_agent_acp_enabled is False

    # 2. Features endpoint reports one_agent_acp, one_agent_subagents, and one_agent_max_subagents.
    f_on = await get_features(Settings(env="development", jwt_secret="x" * 32, one_agent_subagents_enabled=True))
    assert f_on.one_agent_acp is True and f_on.one_agent_subagents is True and f_on.one_agent_max_subagents == 5
    f_rb = await get_features(Settings(env="development", jwt_secret="x" * 32, one_agent_acp=False, one_agent_subagents_enabled=True))
    assert f_rb.one_agent_acp is False and f_rb.one_agent_subagents is False and f_rb.one_agent_max_subagents == 0

    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)
    ws = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = ws
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="S4", name="Slice4", model="openai:gpt-5.5",
        unified_conversation=False, specialist_model=None,
    )
    access = ProjectAccess(project=project, member=member)

    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.service.run_keys",
        AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})),
    )
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.service.default_model",
        AsyncMock(return_value=SimpleNamespace(value="openai:gpt-5.5")),
    )

    def make_service(*, acp_flag: bool | None, thread_runtime: ChatRuntime | None = None):
        session = AsyncMock()
        session.add = MagicMock()
        session.scalar = AsyncMock(return_value=None)
        session.scalars = AsyncMock(return_value=[])
        runner = MagicMock()
        runner.settings = Settings(env="development", jwt_secret="x" * 32, one_agent_acp=acp_flag)
        runner.secrets = Secrets(Fernet.generate_key().decode())
        runner.model_factory = MagicMock()
        runner.prepare_dispatch = MagicMock(return_value=SimpleNamespace(id=uuid.uuid4()))
        runner.start = AsyncMock()
        svc = AgentService(session, runner)
        monkeypatch.setattr(svc, "_check_thread", AsyncMock(return_value=None))
        monkeypatch.setattr(svc, "_thread_runtime", AsyncMock(return_value=thread_runtime))
        monkeypatch.setattr(svc, "_thread_model", AsyncMock(return_value="openai:gpt-5.5"))
        monkeypatch.setattr(svc, "get", AsyncMock(return_value=MagicMock()))
        return svc, session

    # 3. Default unified session admits ChatRuntime.FX_ACP; standalone specialist selection is rejected with 422.
    svc_on, sess_on = make_service(acp_flag=None)
    await svc_on.create_run(access, RunCreate(message="Help me code"))
    assert sess_on.add.call_args_list[0].args[0].chat_runtime is ChatRuntime.FX_ACP
    with pytest.raises(Unprocessable, match="retired"):
        await svc_on.create_run(access, RunCreate(message="Ask researcher", agent="research"))

    # Existing legacy ChatRuntime.FX thread drains on FX even when one_agent_acp=True.
    svc_drain, sess_drain = make_service(acp_flag=True, thread_runtime=ChatRuntime.FX)
    await svc_drain.create_run(access, RunCreate(message="Continue old thread", thread_id=uuid.uuid4()))
    assert sess_drain.add.call_args_list[0].args[0].chat_runtime is ChatRuntime.FX

    # Rollback (one_agent_acp=False): new threads use FX, while existing FX_ACP threads stay on FX_ACP!
    svc_rb_new, sess_rb_new = make_service(acp_flag=False, thread_runtime=None)
    await svc_rb_new.create_run(access, RunCreate(message="New under rollback"))
    assert sess_rb_new.add.call_args_list[0].args[0].chat_runtime is ChatRuntime.FX

    svc_rb_keep, sess_rb_keep = make_service(acp_flag=False, thread_runtime=ChatRuntime.FX_ACP)
    await svc_rb_keep.create_run(access, RunCreate(message="Resume recorded ACP", thread_id=uuid.uuid4()))
    assert sess_rb_keep.add.call_args_list[0].args[0].chat_runtime is ChatRuntime.FX_ACP

    # 4. DelegationService refuses standalone specialist batches on ChatRuntime.FX_ACP parents.
    _, FakeSession, sessions = _build_subagent_harness()
    parent_acp = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=uuid.uuid4(), kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="hi", requested_by_id=user_id, work_mode=WorkMode.BUILD,
        approval_mode="manual", conversation_model="openai:gpt-5.5", chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5.5", source="chat", orchestration=False, continue_at_reset=False,
        input_tokens=0, output_tokens=0, cached_input_tokens=0, model_calls=0, usage={},
        created_at=now, updated_at=now, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    del_svc = DelegationService(SimpleNamespace(session_factory=sessions, secrets=Secrets(Fernet.generate_key().decode())))
    # Populate the harness with parent_acp so select(...).with_for_update() sees it
    # (use a dedicated tiny harness returning parent_acp for DelegationService)
    class _ParentOnlySession:
        async def scalar(self, _stmt):
            return parent_acp

    @asynccontextmanager
    async def _parent_sessions():
        yield _ParentOnlySession()

    del_svc.sessions = _parent_sessions
    batch = SpecialistBatch(
        tasks=[SpecialistTask(key="t1", agent="research", brief="Read", expected_result="Summary")]
    )
    with pytest.raises(DelegationRefused, match="retired"):
        await del_svc.submit(ws_id, parent_acp.id, 1, "k1", batch)

    # 5. Retired role profile edits return 409 Conflict when one_agent_acp=True, while reads stay open; unlocked on rollback.
    def_sess = AsyncMock()
    dummy_settings_on = Settings(env="development", jwt_secret="x" * 32)
    dummy_settings_off = Settings(env="development", jwt_secret="x" * 32, one_agent_acp=False)
    connected: set[str] = set()
    payload = AgentSave(
        agent=AgentFields(
            name="Vega",
            instructions="Research carefully.",
            tools=["knowledge"],
            autonomy={},
            additional_instructions="",
        ),
        base_version=0,
    )
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agent_definitions.router.AgentDefinitionService.get",
        AsyncMock(return_value=MagicMock()),
    )
    assert await get_agent("research", member, def_sess) is not None
    with pytest.raises(Conflict, match="paused"):
        await save_agent("research", payload, member, def_sess, dummy_settings_on, connected)
    with pytest.raises(Conflict, match="paused"):
        await delete_agent("coding-agent", member, def_sess, dummy_settings_on)
    with pytest.raises(Conflict, match="paused"):
        await restore_agent_version("product", 1, member, def_sess, dummy_settings_on, connected)
    with pytest.raises(Conflict, match="paused"):
        await delete_project_agent("docs", access, def_sess, dummy_settings_on)

    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agent_definitions.router.AgentDefinitionService.save",
        AsyncMock(return_value=MagicMock()),
    )
    assert await save_agent("research", payload, member, def_sess, dummy_settings_off, connected) is not None


async def test_slice4_fx_acp_subagent_flag_gate_and_real_child_no_nesting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx_bin = _write_fake_fx_subagents(tmp_path)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id, proj_id, thread_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)

    state, _, sessions = _build_subagent_harness()
    ws = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = ws
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="SUB", name="Subagents", description="", model="openai:gpt-5.5"
    )
    state["membership"] = member

    async def fake_admit(_s, _w, rid, _t, **_kw):
        return state["runs"][rid]

    monkeypatch.setattr(acp_host, "admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_sessions.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.repo_executor.connected_repo_for_project", AsyncMock(return_value=None))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.MembershipRepository.get", AsyncMock(return_value=member))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_tools.MembershipRepository.get", AsyncMock(return_value=member))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.ProjectRepository.get", AsyncMock(return_value=project))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr(acp_host.ProjectRepository, "get", AsyncMock(return_value=project))
    monkeypatch.setattr(acp_host.AgentDefinitionRepository, "resolve", AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE))]))
    monkeypatch.setattr(acp_host, "run_keys", AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})))
    monkeypatch.setattr(acp_host, "project_rules", AsyncMock(return_value={"base": "", PM_HANDLE: ""}))
    monkeypatch.setattr(acp_host, "build_context_pack", AsyncMock(return_value=""))
    monkeypatch.setattr(acp_host, "_connection", lambda *_a, **_kw: SimpleNamespace(model="gpt-5.5", base_url="https://api.openai.com/v1", api_key="sk-test"))

    from dataclasses import dataclass

    @dataclass
    class _FakeDocRead:
        content: str | None = "# Subagent read ok"
        error: str | None = None

    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.storage_backend.PlatformKnowledgeBackend.aread",
        AsyncMock(return_value=_FakeDocRead()),
    )

    # 1. Subagent flag OFF -> run_subagent omitted, subagent='deny'.
    r_off = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Primary disabled gate", requested_by_id=user_id,
        work_mode=WorkMode.DISCUSS, approval_mode="manual", conversation_model="openai:gpt-5.5",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5.5", source="chat", orchestration=False,
        continue_at_reset=False, input_tokens=0, output_tokens=0, cached_input_tokens=0, model_calls=0,
        usage={}, created_at=now, updated_at=now, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][r_off.id] = r_off
    state["current_run_id"] = r_off.id
    res_off = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=r_off.id, token=1, secrets=secrets,
        settings=Settings(jwt_secret="x" * 32, one_agent_acp=True, one_agent_subagents_enabled=False, one_agent_fx_bin=str(fx_bin)),
        payload={"kind": "start"}, approval_mode=ApprovalMode.MANUAL,
    )
    assert res_off.text == "Subagents disabled"

    # 2. Subagent flag ON -> real FxAcpRuntime parent launches real FxAcpRuntime child (native delegation denied) & shares TokenUsage.
    r_on = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Primary real child", requested_by_id=user_id,
        work_mode=WorkMode.DISCUSS, approval_mode="manual", conversation_model="openai:gpt-5.5",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5.5", source="chat", orchestration=False,
        continue_at_reset=False, input_tokens=0, output_tokens=0, cached_input_tokens=0, model_calls=0,
        usage={}, created_at=now, updated_at=now, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][r_on.id] = r_on
    state["current_run_id"] = r_on.id
    usage = TokenUsage(budget=10_000)
    res_on = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=r_on.id, token=1, secrets=secrets,
        settings=Settings(jwt_secret="x" * 32, one_agent_acp=True, one_agent_subagents_enabled=True, one_agent_max_subagents=5, one_agent_fx_bin=str(fx_bin)),
        payload={"kind": "start"}, approval_mode=ApprovalMode.MANUAL, usage=usage,
    )
    assert res_on.text == "Delegated: Child clean report"
    assert usage.input_tokens == 40 and usage.output_tokens == 15 and usage.model_calls == 1
    assert len(state["subagents"]) == 1
    row = next(iter(state["subagents"].values()))
    assert row.status == "completed" and row.mode == "read_only" and row.input_tokens == 40


async def test_slice4_cap_queue_reconnect_writes_budget_and_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    ws_id, proj_id, thread_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)

    state, _, sessions = _build_subagent_harness()
    ws = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = ws
    project = SimpleNamespace(id=proj_id, workspace_id=ws_id, key="CAP", name="Cap", model="openai:gpt-5.5")
    state["membership"] = member

    run_id = uuid.uuid4()
    parent = AgentRun(
        id=run_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Parallel checks", requested_by_id=user_id,
        work_mode=WorkMode.BUILD, approval_mode="manual", conversation_model="openai:gpt-5.5",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5.5", source="chat", orchestration=False,
        continue_at_reset=False, input_tokens=0, output_tokens=0, cached_input_tokens=0, model_calls=0,
        usage={}, created_at=now, updated_at=now, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][run_id] = parent
    state["current_run_id"] = run_id

    async def fake_admit(_s, _w, rid, _t, **_kw):
        return state["runs"][rid]

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.MembershipRepository.get", AsyncMock(return_value=state["membership"]))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.ProjectRepository.get", AsyncMock(return_value=project))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.ProjectRepository.can_see", AsyncMock(return_value=True))

    settings = Settings(env="development", jwt_secret="x" * 32, one_agent_subagents_enabled=True, one_agent_max_subagents=5)
    conn = SimpleNamespace(model="gpt-5.5", base_url="https://api.openai.com/v1", api_key="sk-test")

    # 1. Simultaneous 6-helper burst: max active concurrency <= 5; 6th queues and runs once a slot frees.
    release_first = asyncio.Event()
    started_order: list[str] = []
    active_now = 0
    peak_active = 0

    async def burst_child(sub: AcpSubagent, _tools, _handle) -> TurnResult:
        nonlocal active_now, peak_active
        active_now += 1
        peak_active = max(peak_active, active_now)
        started_order.append(sub.label)
        try:
            await release_first.wait()
            return TurnResult(text=f"done:{sub.label}", stop_reason="end_turn", usage={"inputTokens": 10, "outputTokens": 5})
        finally:
            active_now -= 1

    coord = AcpSubagentCoordinator(
        sessions, settings=settings, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        owner_user_id=user_id, run_id=run_id, token=1, selected_model="openai:gpt-5.5", connection=conn,
        work_mode=WorkMode.BUILD, max_subagents=MAX_ACP_SUBAGENTS, usage=TokenUsage(budget=5000),
        poll_interval=0.01, run_child_fn=burst_child,
    )
    tasks = [
        asyncio.create_task(coord.run_helper(label=f"h-{i}", brief=f"work {i}"))
        for i in range(6)
    ]
    await asyncio.sleep(0.08)
    assert peak_active == 5
    assert sum(1 for r in state["subagents"].values() if r.status == "running") == 5
    assert sum(1 for r in state["subagents"].values() if r.status == "queued") == 1
    assert len(started_order) == 5

    release_first.set()
    results = await asyncio.gather(*tasks)
    assert len(results) == 6
    assert peak_active == 5
    assert all(r["status"] == "completed" for r in results)

    # 2. Nesting blocked + read-only/guest/Discuss write denial + write_paths scope-expansion denial.
    with pytest.raises(SubagentRefused, match="Nested"):
        await coord.admit(label="nested", brief="x", depth=1)
    with pytest.raises(SubagentRefused, match="Nested"):
        await coord.admit(label="nested2", brief="x", caller_subagent_id=uuid.uuid4())
    with pytest.raises(SubagentRefused, match="forbidden"):
        await coord.admit(label="bad", brief="write git", mode="write", write_paths=[".git/config"])

    coord_discuss = AcpSubagentCoordinator(
        sessions, settings=settings, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        owner_user_id=user_id, run_id=run_id, token=1, selected_model="openai:gpt-5.5", connection=conn,
        work_mode=WorkMode.DISCUSS, max_subagents=5,
    )
    with pytest.raises(SubagentRefused, match="Build mode"):
        await coord_discuss.admit(label="w", brief="write in discuss", mode="write", write_paths=["src/a.py"])

    # Disjoint write helpers run concurrently; overlapping ones serialize strictly; outside-path writes fail.
    in_write: set[str] = set()
    max_disjoint = 0
    max_overlap = 0

    async def write_probe_child(sub: AcpSubagent, tools: tuple[RuntimeTool, ...], _handle) -> TurnResult:
        nonlocal max_disjoint, max_overlap
        key = sub.label
        in_write.add(key)
        disjoint_cnt = sum(1 for x in in_write if x.startswith("disj-"))
        overlap_cnt = sum(1 for x in in_write if x.startswith("ovlp-"))
        max_disjoint = max(max_disjoint, disjoint_cnt)
        max_overlap = max(max_overlap, overlap_cnt)
        try:
            await asyncio.sleep(0.04)
            writer = next(t for t in tools if t.name == "fake_patch")
            if sub.label == "disj-a":
                with pytest.raises(RuntimeToolError, match="outside admitted write_paths"):
                    await writer.execute_scoped({"path": "src/other.py"}, RuntimeToolContext(session_id="s", execution_id="e1"))
            return TurnResult(text="ok", stop_reason="end_turn")
        finally:
            in_write.discard(key)

    async def noop_read(_a, _c):
        return "r"

    async def noop_write(_a, _c):
        return "w"

    coord_w = AcpSubagentCoordinator(
        sessions, settings=settings, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        owner_user_id=user_id, run_id=run_id, token=1, selected_model="openai:gpt-5.5", connection=conn,
        read_tools=(RuntimeTool(name="fake_read", description="r", input_schema={"type": "object"}, execute_scoped=noop_read, writes=False),),
        write_tools=(RuntimeTool(name="fake_patch", description="w", input_schema={"type": "object"}, execute_scoped=noop_write, writes=True),),
        work_mode=WorkMode.BUILD, max_subagents=5, poll_interval=0.01, run_child_fn=write_probe_child,
    )
    await asyncio.gather(
        coord_w.run_helper(label="disj-a", brief="edit a", mode="write", write_paths=["src/a.py"]),
        coord_w.run_helper(label="disj-b", brief="edit b", mode="write", write_paths=["src/b.py"]),
    )
    assert max_disjoint == 2

    await asyncio.gather(
        coord_w.run_helper(label="ovlp-1", brief="edit a1", mode="write", write_paths=["src/a.py"]),
        coord_w.run_helper(label="ovlp-2", brief="edit a2", mode="write", write_paths=["src/a.py"]),
    )
    assert max_overlap == 1

    # 3. Budget sharing + over-budget rejection.
    coord_budget = AcpSubagentCoordinator(
        sessions, settings=settings, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        owner_user_id=user_id, run_id=run_id, token=1, selected_model="openai:gpt-5.5", connection=conn,
        work_mode=WorkMode.DISCUSS, max_subagents=5, usage=TokenUsage(budget=25),
        run_child_fn=lambda *_a: asyncio.sleep(0, result=TurnResult(text="hi", stop_reason="end_turn", usage={"inputTokens": 20, "outputTokens": 10})),
    )
    with pytest.raises(TokenBudgetExceeded):
        await coord_budget.run_helper(label="b1", brief="burn budget")
    with pytest.raises(SubagentRefused, match="budget exhausted"):
        await coord_budget.admit(label="b2", brief="should reject")

    # 4. Reconnect with 4 running + 1 awaiting_approval active -> 6th queues; Stop cancels running, waiting_approval, and queued!
    state["subagents"].clear()
    app = AgentApproval(
        id=uuid.uuid4(), workspace_id=ws_id, run_id=run_id, project_id=proj_id, position=1,
        interrupt_id="fx:sub-wait", activity_id="sub-wait", tool="repo_patch", args={"path": "x.py"},
        target="x.py", status=ApprovalStatus.PENDING, created_at=now,
    )
    state["approvals"].append(app)
    wait_row = AcpSubagent(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, parent_run_id=run_id,
        owner_user_id=user_id, label="waiting-approval", brief="patch x", mode="write",
        write_paths=["x.py"], status="awaiting_approval", stop_requested=False, approval_id=app.id,
        created_at=now, started_at=now,
    )
    state["subagents"][wait_row.id] = wait_row
    for i in range(3):
        ghost = AcpSubagent(
            id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, parent_run_id=run_id,
            owner_user_id=user_id, label=f"kept-{i}", brief="kept", mode="read_only",
            status="running", stop_requested=False, created_at=now, started_at=now,
        )
        state["subagents"][ghost.id] = ghost

    running_blocker = asyncio.Event()
    queued_started = False

    async def stop_child(sub: AcpSubagent, _tools, _handle) -> TurnResult:
        nonlocal queued_started
        if sub.label == "q-6th":
            queued_started = True
        await running_blocker.wait()
        return TurnResult(text="never", stop_reason="end_turn")

    coord_reconnect = AcpSubagentCoordinator(
        sessions, settings=settings, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        owner_user_id=user_id, run_id=run_id, token=1, selected_model="openai:gpt-5.5", connection=conn,
        work_mode=WorkMode.BUILD, max_subagents=5, poll_interval=0.01, run_child_fn=stop_child,
    )
    # 5th active helper starts and waits; 6th helper MUST queue (awaiting_approval counted in active=5!).
    t_5th = asyncio.create_task(coord_reconnect.run_helper(label="active-5th", brief="run forever"))
    t_6th = asyncio.create_task(coord_reconnect.run_helper(label="q-6th", brief="queued 6th"))
    await asyncio.sleep(0.08)

    statuses = {r.label: r.status for r in state["subagents"].values()}
    assert statuses["waiting-approval"] == "awaiting_approval"
    assert statuses["active-5th"] == "running"
    assert statuses["q-6th"] == "queued"

    # Cancel parent: confirms running stops, approval is rejected, queued never starts, 0 pending remain!
    cancel_summary = await coord_reconnect.cancel_all(reason="Stopped by user")
    await asyncio.gather(t_5th, t_6th, return_exceptions=True)

    assert cancel_summary["remaining_pending"] == 0
    assert queued_started is False
    assert app.status is ApprovalStatus.REJECTED
    assert wait_row.status == "cancelled"
    assert all(r.status == "cancelled" for r in state["subagents"].values())


async def test_slice4_pr438_child_auth_native_gate_and_approval_slot_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dotrix_backend.core.errors import Forbidden
    from dotrix_backend.modules.intelligence.agents.runtime_tools import (
        RuntimeRunScope,
        _authorize_read,
    )
    from dotrix_engine.runtimes import RuntimeHandoff

    ws_id, proj_id, thread_id, user_id, run_id = (
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
    )
    now = datetime.now(UTC)
    state, _, sessions = _build_subagent_harness()
    ws = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = ws
    project = SimpleNamespace(id=proj_id, workspace_id=ws_id, key="REL", name="Release", model="openai:gpt-5.5")
    state["membership"] = member

    parent = AgentRun(
        id=run_id,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        kind=RunKind.CHAT,
        status=RunStatus.RUNNING,
        message="Write files",
        requested_by_id=user_id,
        work_mode=WorkMode.BUILD,
        approval_mode="manual",
        conversation_model="openai:gpt-5.5",
        chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5.5",
        source="chat",
        orchestration=False,
        continue_at_reset=False,
        input_tokens=0,
        output_tokens=0,
        cached_input_tokens=0,
        model_calls=0,
        usage={},
        created_at=now,
        updated_at=now,
        lease_token=1,
        lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][run_id] = parent
    state["current_run_id"] = run_id
    state["bindings"].append(
        AgentRuntimeBinding(
            id=uuid.uuid4(),
            workspace_id=ws_id,
            run_id=run_id,
            runtime="fx_acp",
            runtime_version="1",
            config_digest="0" * 64,
            session_id=f"acp-{run_id}",
            created_at=now,
        )
    )

    async def fake_admit(_s, _w, rid, _t, **_kw):
        return state["runs"][rid]

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.MembershipRepository.get", AsyncMock(return_value=member))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.ProjectRepository.get", AsyncMock(return_value=project))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.acp_subagents.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_tools.ProjectRepository.get", AsyncMock(return_value=project))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_tools.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_tools.MembershipRepository.get", AsyncMock(return_value=member))
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.runtime_tools.AgentDefinitionRepository.resolve",
        AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE))]),
    )

    # 1. Native subagent gate always fails closed so unmanaged FX helpers cannot bypass coordinator.
    settings = Settings(env="development", jwt_secret="x" * 32, one_agent_subagents_enabled=True, one_agent_max_subagents=1)
    conn = SimpleNamespace(model="gpt-5.5", base_url="https://api.openai.com/v1", api_key="sk-test")

    sub_row = AcpSubagent(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        parent_run_id=run_id,
        owner_user_id=user_id,
        label="reader",
        brief="read",
        mode="read_only",
        status="running",
        stop_requested=False,
        created_at=now,
        started_at=now,
    )
    state["subagents"][sub_row.id] = sub_row
    child_scope = RuntimeRunScope(
        workspace_id=ws_id,
        project_id=proj_id,
        run_id=run_id,
        requested_by_id=user_id,
        agent=PM_HANDLE,
        lease_token=1,
        session_id=f"acp-sub-{sub_row.id}",
        subagent_id=sub_row.id,
    )
    await _authorize_read(
        sessions,
        child_scope,
        RuntimeToolContext(session_id=f"acp-sub-{sub_row.id}", execution_id="e1"),
        "knowledge.read",
    )
    with pytest.raises(Forbidden):
        await _authorize_read(
            sessions,
            child_scope,
            RuntimeToolContext(session_id=f"acp-{run_id}", execution_id="e1"),
            "knowledge.read",
        )
    sub_row.stop_requested = True
    with pytest.raises(Forbidden, match="no longer active"):
        await _authorize_read(
            sessions,
            child_scope,
            RuntimeToolContext(session_id=f"acp-sub-{sub_row.id}", execution_id="e1"),
            "knowledge.read",
        )

    # bind_child_tool enforces child session ID and namespaces execution_id per subagent.
    seen_exec_ids: list[str | None] = []

    async def raw_tool(_args: dict[str, Any], ctx: RuntimeToolContext) -> str:
        seen_exec_ids.append(ctx.execution_id)
        return "ok"

    bound = bind_child_tool(
        RuntimeTool(name="scratch_patch", description="p", input_schema={"type": "object"}, execute_scoped=raw_tool, writes=True),
        expected_session_id=f"acp-sub-{sub_row.id}",
        subagent_id=sub_row.id,
        authorize_child=AsyncMock(),
    )
    assert await bound.execute_scoped({}, RuntimeToolContext(session_id=f"acp-sub-{sub_row.id}", execution_id="exec-7")) == "ok"
    assert seen_exec_ids == [f"sub:{sub_row.id}:exec-7"]
    with pytest.raises(Forbidden, match="not bound to the subagent"):
        await bound.execute_scoped({}, RuntimeToolContext(session_id=f"acp-{run_id}", execution_id="exec-7"))

    # 2. Approval slot release: awaiting_approval occupies cap=1 until linked approval is decided, then unblocks queued helpers.
    state["subagents"].clear()
    approval_row = AgentApproval(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        run_id=run_id,
        project_id=proj_id,
        position=1,
        interrupt_id="fx:sub-patch-1",
        activity_id="sub-patch-1",
        tool="repo_patch",
        args={"path": "a.py"},
        target="a.py",
        status=ApprovalStatus.PENDING,
        created_at=now,
    )
    state["approvals"].append(approval_row)

    async def approval_child(sub: AcpSubagent, _tools: tuple[RuntimeTool, ...], _handle: Any) -> TurnResult:
        if sub.label == "first-write":
            return TurnResult(text="Waiting for approval", stop_reason="handoff", handoff=RuntimeHandoff())
        return TurnResult(text="Second completed", stop_reason="end_turn")

    coord = AcpSubagentCoordinator(
        sessions,
        settings=settings,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        run_id=run_id,
        token=1,
        selected_model="openai:gpt-5.5",
        connection=conn,
        work_mode=WorkMode.BUILD,
        max_subagents=1,
        poll_interval=0.01,
        run_child_fn=approval_child,
    )
    assert await coord.gate_native_subagent({"rawInput": {"action": "spawn"}}) is False

    res1 = await coord.run_helper(label="first-write", brief="edit a", mode="write", write_paths=["a.py"])
    assert res1["status"] == "awaiting_approval"
    assert res1["approval_id"] == str(approval_row.id)

    t2 = asyncio.create_task(coord.run_helper(label="second-after-decision", brief="edit b", mode="write", write_paths=["b.py"]))
    await asyncio.sleep(0.06)
    second_row = next(r for r in state["subagents"].values() if r.label == "second-after-decision")
    assert second_row.status == "queued"

    # Decide approval -> reconcile_subagent_approvals (called directly & in _wait_for_slot) releases slot -> 2nd helper runs!
    approval_row.status = ApprovalStatus.REJECTED
    approval_row.reason = "No thanks"
    async with sessions() as s:
        assert await reconcile_subagent_approvals(
            s,
            ws_id,
            run_id=run_id,
            approval_outcomes={approval_row.id: ("rejected", "No thanks")},
        ) == 1
        await s.commit()

    res2 = await asyncio.wait_for(t2, timeout=2.0)
    assert res2["status"] == "completed"
    first_row = state["subagents"][uuid.UUID(res1["subagent_id"])]
    assert first_row.status == "rejected"
    assert first_row.finished_at is not None

    # Reconciling APPROVED approval via DB lookup also frees awaiting_approval slot cleanly.
    app2 = AgentApproval(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        run_id=run_id,
        project_id=proj_id,
        position=2,
        interrupt_id="fx:sub-patch-2",
        activity_id="sub-patch-2",
        tool="repo_patch",
        args={"path": "c.py"},
        target="c.py",
        status=ApprovalStatus.APPROVED,
        created_at=now,
    )
    state["approvals"].append(app2)
    third_waiting = AcpSubagent(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        parent_run_id=run_id,
        owner_user_id=user_id,
        label="third-approved",
        brief="edit c",
        mode="write",
        write_paths=["c.py"],
        status="awaiting_approval",
        stop_requested=False,
        approval_id=app2.id,
        created_at=now,
        started_at=now,
    )
    state["subagents"][third_waiting.id] = third_waiting
    async with sessions() as s:
        assert await reconcile_subagent_approvals(s, ws_id, thread_id=thread_id, owner_user_id=user_id) == 1
    assert third_waiting.status == "completed"
    assert third_waiting.finished_at is not None
