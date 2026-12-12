"""Unit tests for One-Agent ACP Default + host-enforced Plan mode."""
from __future__ import annotations

import json
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from cryptography.fernet import Fernet

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agents import acp_host
from dotrix_backend.modules.intelligence.agents.models import (
    AgentRun,
    AgentRuntimeBinding,
    ChatRuntime,
    RunKind,
    RunStatus,
    WorkMode,
)
from dotrix_backend.modules.intelligence.agents.schemas import RunCreate
from dotrix_backend.modules.intelligence.agents.service import AgentService
from dotrix_backend.modules.intelligence.agents.unattended import Unattended
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode
from dotrix_backend.modules.workspace.workspaces.models import (
    Membership,
    Role,
    Workspace,
    WorkspaceKind,
)
from dotrix_engine.builtins import builtin
from dotrix_engine.contracts import PM_HANDLE, AgentPolicy


def _write_fake_fx_plan_mode(tmp_path: Path, capture_file: Path) -> Path:
    body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request, uuid

if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write("false\\n")
    sys.exit(0)
if sys.argv[1:] != ["acp"]:
    sys.exit(2)

fx_home = pathlib.Path(os.environ["FX_HOME"])
mcp_url = None
mcp_headers = {{}}
session_id = "acp-plan-" + uuid.uuid4().hex
sessions_dir = fx_home / "sessions"
sessions_dir.mkdir(parents=True, exist_ok=True)
capture_path = pathlib.Path({str(capture_file)!r})

def send(obj):
    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", **obj}}) + "\\n")
    sys.stdout.flush()

def mcp_list_tools():
    req = urllib.request.Request(
        mcp_url,
        data=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {{}}}}).encode(),
        headers={{"Content-Type": "application/json", **mcp_headers}},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode())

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
        (sessions_dir / f"{{session_id}}.json").write_text(json.dumps({{"sessionId": session_id}}))
        send({{"id": rpc_id, "result": {{"sessionId": session_id}}}})
    elif method == "session/resume":
        sid = msg["params"]["sessionId"]
        if not (sessions_dir / f"{{sid}}.json").is_file():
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
        text = msg["params"]["prompt"][0]["text"]
        tools = [t["name"] for t in mcp_list_tools()["result"]["tools"]]
        records = json.loads(capture_path.read_text()) if capture_path.is_file() else []
        records.append({{"session_id": session_id, "method": "resume" if len(records) else "new", "tools": tools, "prompt": text}})
        capture_path.write_text(json.dumps(records))
        send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "ok"}}}}}}}})
        send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
"""
    fx = tmp_path / "fx"
    fx.write_text(body, encoding="utf-8")
    fx.chmod(0o755)
    return fx


async def test_create_run_defaults_interactive_work_mode_by_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)
    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="PRJ", name="Proj", model="openai:gpt-5",
        unified_conversation=False, specialist_model=None,
    )
    access = ProjectAccess(project=project, member=member)

    async def create(*, one_agent_acp: bool, work_mode: WorkMode | None = None) -> AgentRun:
        session = AsyncMock()
        session.add = MagicMock()
        session.scalar = AsyncMock(return_value=None)
        session.scalars = AsyncMock(return_value=[])
        runner = MagicMock()
        runner.settings = Settings(
            jwt_secret="x" * 32,
            database_url="postgresql+asyncpg://localhost/unused",
            one_agent_acp=one_agent_acp,
        )
        runner.secrets = Secrets(Fernet.generate_key().decode())
        runner.model_factory = MagicMock()
        runner.prepare_dispatch = MagicMock(return_value=SimpleNamespace(id=uuid.uuid4()))
        runner.start = AsyncMock()
        svc = AgentService(session, runner)
        monkeypatch.setattr(
            "dotrix_backend.modules.intelligence.agents.service.run_keys",
            AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})),
        )
        monkeypatch.setattr(
            "dotrix_backend.modules.intelligence.agents.service.default_model",
            AsyncMock(return_value=SimpleNamespace(value="openai:gpt-5")),
        )
        monkeypatch.setattr(svc, "get", AsyncMock(return_value=MagicMock()))
        await svc.create_run(access, RunCreate(message="Help me", work_mode=work_mode))
        return session.add.call_args_list[0].args[0]

    legacy_default = await create(one_agent_acp=False)
    assert legacy_default.chat_runtime is ChatRuntime.FX
    assert legacy_default.work_mode is WorkMode.DISCUSS

    acp_default = await create(one_agent_acp=True)
    assert acp_default.chat_runtime is ChatRuntime.FX_ACP
    assert acp_default.work_mode is WorkMode.BUILD

    acp_plan = await create(one_agent_acp=True, work_mode=WorkMode.PLAN)
    assert acp_plan.chat_runtime is ChatRuntime.FX_ACP
    assert acp_plan.work_mode is WorkMode.PLAN


async def test_acp_plan_mode_strips_writes_and_preserves_session_continuity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture_file = tmp_path / "capture.json"
    fx_bin = _write_fake_fx_plan_mode(tmp_path, capture_file)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id, proj_id, thread_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)

    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="PLN", name="PlanMode", description="",
        model="openai:gpt-5", unified_conversation=True,
    )
    pm_spec = builtin(PM_HANDLE)
    policy = AgentPolicy([pm_spec])
    unattended = Unattended(policy, {}, {}, 0, accepted={}, instructor_id=user_id, mode="manual")
    effective = (pm_spec, policy, unattended)

    state: dict[str, object] = {"runs": {}, "bindings": [], "current_run_id": None}

    class FakeSession:
        def __init__(self) -> None:
            self._pending: list[object] = []

        def add(self, obj: object) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            self._pending.append(obj)

        async def flush(self) -> None:
            for obj in list(self._pending):
                if isinstance(obj, AgentRuntimeBinding) and obj not in state["bindings"]:
                    state["bindings"].append(obj)
            self._pending.clear()

        async def commit(self) -> None:
            await self.flush()

        async def refresh(self, _obj: object) -> None:
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "FROM agent_runtime_bindings" in sql:
                bindings = state["bindings"]
                if "JOIN agent_runs" in sql:
                    return bindings[-1] if bindings else None
                for b in bindings:
                    if b.run_id == state["current_run_id"]:
                        return b
                return None
            if "FROM agent_runs" in sql:
                return state["runs"][state["current_run_id"]]
            return None

        async def scalars(self, _stmt: object) -> list[object]:
            return []

    @asynccontextmanager
    async def sessions():
        yield FakeSession()

    async def fake_admit(_session, _ws_id, run_id, token, **_kw):
        run = state["runs"][run_id]
        assert run.lease_token == token
        return run

    monkeypatch.setattr(acp_host, "admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_sessions.admit_runtime_run", fake_admit)
    monkeypatch.setattr(acp_host, "connected_repo_for_project", AsyncMock(return_value=SimpleNamespace(full_name="acme/demo")))
    monkeypatch.setattr(acp_host.ProjectRepository, "get", AsyncMock(return_value=project))
    monkeypatch.setattr(acp_host.AgentDefinitionRepository, "resolve", AsyncMock(return_value=[SimpleNamespace(spec=pm_spec)]))
    monkeypatch.setattr(acp_host, "run_keys", AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})))
    monkeypatch.setattr(acp_host, "project_rules", AsyncMock(return_value={"base": "", PM_HANDLE: ""}))
    monkeypatch.setattr(acp_host, "build_context_pack", AsyncMock(return_value="Project context"))
    monkeypatch.setattr(
        acp_host,
        "_connection",
        lambda *_a, **_kw: SimpleNamespace(model="gpt-5", base_url="https://api.openai.com/v1", api_key="sk-test"),
    )

    from dotrix_engine.runtimes import RuntimeTool

    monkeypatch.setattr(
        acp_host,
        "scoped_project_tools",
        lambda *_a, **_kw: [
            RuntimeTool(
                name="read_skill",
                description="Read a skill.",
                input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
                execute_scoped=AsyncMock(return_value="ok"),
                writes=False,
            )
        ],
    )

    coordinators: list[object] = []
    settings = Settings(
        jwt_secret="x" * 32,
        database_url="postgresql+asyncpg://localhost/unused",
        one_agent_acp=True,
        one_agent_subagents_enabled=True,
        one_agent_max_subagents=5,
        one_agent_fx_bin=str(fx_bin),
    )

    # Turn 1: Plan mode -> read-only tools only, host Plan directive in prompt, child tools stripped of writes.
    run1_id = uuid.uuid4()
    state["current_run_id"] = run1_id
    state["runs"][run1_id] = AgentRun(
        id=run1_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="Plan the refactor",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.PLAN, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
        created_at=now, updated_at=now,
    )
    await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run1_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, approval_mode=ApprovalMode.MANUAL, effective=effective,
        on_coordinator=coordinators.append,
    )

    # Turn 2: Default mode (WorkMode.BUILD) on the same thread -> reuses session_id and unlocks mutating tools.
    run2_id = uuid.uuid4()
    state["current_run_id"] = run2_id
    state["runs"][run2_id] = AgentRun(
        id=run2_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="Now implement step 1",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.BUILD, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
        created_at=now, updated_at=now,
    )
    await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run2_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, approval_mode=ApprovalMode.MANUAL, effective=effective,
        on_coordinator=coordinators.append,
    )

    records = json.loads(capture_file.read_text())
    assert len(records) == 2
    plan_tools = set(records[0]["tools"])
    build_tools = set(records[1]["tools"])

    # Primary tools in Plan mode omit all mutating tools & repo_review, keeping read-only inspection + subagents.
    assert {"read_skill", "repo_diff", "scratch_list", "scratch_read", "scratch_diff", "run_subagent"} <= plan_tools
    for blocked in ("repo_patch", "repo_exec", "repo_review", "scratch_patch", "update_knowledge", "create_issue"):
        assert blocked not in plan_tools
    assert "Mode: Plan (read-only)." in records[0]["prompt"]

    # Subagent child_tools in Plan mode also have zero write tools and no repo_patch/repo_exec/scratch_patch.
    plan_coord = coordinators[0]
    child_reads, child_writes = plan_coord.child_tools_factory(SimpleNamespace(id=uuid.uuid4()))  # type: ignore[attr-defined]
    assert child_writes == ()
    child_read_names = {t.name for t in child_reads}
    assert {"read_skill", "repo_diff", "scratch_list", "scratch_read", "scratch_diff"} <= child_read_names
    assert "repo_review" not in child_read_names

    # Switching from Plan -> Default preserves exact ACP session ID / digest and exposes build/review/write tools.
    assert records[1]["session_id"] == records[0]["session_id"]
    assert "Mode: Plan (read-only)." not in records[1]["prompt"]
    assert {"repo_patch", "repo_diff", "repo_exec", "repo_review", "scratch_patch"} <= build_tools
