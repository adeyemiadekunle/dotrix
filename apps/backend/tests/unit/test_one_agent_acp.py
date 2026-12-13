"""Unit tests for One-Agent ACP Slice 1 (opt-in flag, two-turn lazy scratch, unified IDs, stop/cancel, auth)."""
from __future__ import annotations

import asyncio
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

from dotrix_backend.api.features import get_features
from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Forbidden, NotFound, Unprocessable
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.intelligence.agents import acp_host
from dotrix_backend.modules.intelligence.agents.models import (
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
from dotrix_backend.modules.intelligence.agents.models import (
    ScratchWorkspace as ScratchWorkspaceRow,
)
from dotrix_backend.modules.intelligence.agents.runner import _notify
from dotrix_backend.modules.intelligence.agents.schemas import RunCreate
from dotrix_backend.modules.intelligence.agents.service import AgentService, read_run
from dotrix_backend.modules.operations.notifications.models import Notification, NotificationKind
from dotrix_backend.modules.operations.notifications.notify import Notifier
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


def _settings(*, one_agent_acp: bool = False, fx_bin: str = "fx") -> Settings:
    return Settings(
        jwt_secret="x" * 32,
        database_url="postgresql+asyncpg://localhost/unused",
        one_agent_acp=one_agent_acp,
        one_agent_fx_bin=fx_bin,
    )


def _write_fake_fx_for_slice1(tmp_path: Path) -> Path:
    body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request, uuid

if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write("false\\n")
    sys.exit(0)
if sys.argv[1:] != ["acp"]:
    sys.exit(2)

fx_home = pathlib.Path(os.environ["FX_HOME"])
settings = json.loads((fx_home / "settings.json").read_text())
def mcp_list_tools():
    req = urllib.request.Request(
        mcp_url,
        data=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {{}}}}).encode(),
        headers={{"Content-Type": "application/json", **mcp_headers}},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode())

assert settings["project_config"] is False
assert "max_subagents" not in settings
assert settings["permission"]["*"] == "deny"
assert settings["permission"]["subagent"] == "deny"
for banned in ("bash", "shell", "edit", "write", "read"):
    assert settings["permission"][banned] == "deny"

mcp_url = None
mcp_headers = {{}}
session_id = "acp-primary-" + uuid.uuid4().hex
sessions_dir = fx_home / "sessions"
sessions_dir.mkdir(parents=True, exist_ok=True)

def send(obj):
    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", **obj}}) + "\\n")
    sys.stdout.flush()

def mcp_call(name, arguments, exec_id):
    req = urllib.request.Request(
        mcp_url,
        data=json.dumps({{
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {{"name": name, "arguments": arguments, "_meta": {{"executionId": exec_id}}}},
        }}).encode(),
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
        if "bad-path" in text:
            res = mcp_call("scratch_patch", {{"path": "../secret.txt", "content": "nope"}}, "exec-bad")
            assert res["result"]["isError"] is True
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Refused unsafe path"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
        elif "Approval decisions" in text:
            assert "Second-turn project evidence" in text
            assert "Project changed while waiting" not in text
            tools_res = mcp_list_tools()
            tool_names = {{t["name"] for t in tools_res["result"]["tools"]}}
            assert "scratch_export" not in tool_names
            assert "read_skill" in tool_names
            assert {{"scratch_list", "scratch_read", "scratch_patch", "scratch_diff"}} <= tool_names
            diff_res = mcp_call("scratch_diff", {{}}, "exec-diff-1")
            assert "notes.md" in diff_res["result"]["content"][0]["text"]
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Created notes.md"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 12, "outputTokens": 6}}}}}})
        elif "Create notes.md" in text:
            assert "Second-turn project evidence" in text
            mcp_call("scratch_patch", {{"path": "notes.md", "content": "# Notes\\n\\nOne agent\\n"}}, "exec-notes-1")
            cancel_msg = json.loads(sys.stdin.readline())
            assert cancel_msg["method"] == "session/cancel"
            send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
        else:
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Ordinary reply"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 5, "outputTokens": 3}}}}}})
"""
    fx = tmp_path / "fx"
    fx.write_text(body, encoding="utf-8")
    fx.chmod(0o755)
    return fx


async def test_features_and_admission_respect_one_agent_acp_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    feat_off = await get_features(_settings(one_agent_acp=False))
    feat_on = await get_features(_settings(one_agent_acp=True))
    assert feat_off.one_agent_acp is False
    assert feat_on.one_agent_acp is True

    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)
    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now,
    )
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="PRJ", name="Proj", model="openai:gpt-5",
        unified_conversation=False, specialist_model=None,
    )
    access = ProjectAccess(project=project, member=member)

    async def run_create(*, flag: bool, runtime: ChatRuntime | None = None) -> AgentRun:
        session = AsyncMock()
        session.add = MagicMock()
        session.scalar = AsyncMock(return_value=None)
        session.scalars = AsyncMock(return_value=[])
        runner = MagicMock()
        runner.settings = _settings(one_agent_acp=flag)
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
        await svc.create_run(access, RunCreate(message="Hello", chat_runtime=runtime))
        return session.add.call_args_list[0].args[0]

    run_default = await run_create(flag=False)
    assert run_default.chat_runtime is ChatRuntime.FX
    assert run_default.orchestration is True
    with pytest.raises(Unprocessable, match="ACP is not available"):
        await run_create(flag=False, runtime=ChatRuntime.FX_ACP)

    run_acp = await run_create(flag=True)
    assert run_acp.chat_runtime is ChatRuntime.FX_ACP
    assert run_acp.orchestration is False


async def test_two_turn_acp_question_then_lazy_scratch_approval_receipt_and_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx_bin = _write_fake_fx_for_slice1(tmp_path)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now,
    )
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="ONE", name="One Agent", description="",
        model="openai:gpt-5", unified_conversation=True,
    )

    state: dict[str, object] = {
        "runs": {},
        "bindings": [],
        "approvals": [],
        "calls": [],
        "scratch": None,
        "member_active": True,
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
                if isinstance(obj, AgentRuntimeBinding) and obj not in state["bindings"]:
                    state["bindings"].append(obj)
                elif isinstance(obj, AgentApproval) and obj not in state["approvals"]:
                    state["approvals"].append(obj)
                elif isinstance(obj, AgentRuntimeCall) and obj not in state["calls"]:
                    state["calls"].append(obj)
                elif isinstance(obj, ScratchWorkspaceRow):
                    state["scratch"] = obj
            self._pending.clear()

        async def commit(self) -> None:
            await self.flush()

        async def refresh(self, _obj: object) -> None:
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "FROM scratch_workspaces" in sql:
                return state["scratch"]
            if "FROM agent_runtime_bindings" in sql:
                bindings = state["bindings"]
                if "JOIN agent_runs" in sql:
                    return bindings[-1] if bindings else None
                for b in bindings:
                    if b.run_id == state["current_run_id"]:
                        return b
                return None
            if "FROM agent_runtime_calls" in sql:
                for c in state["calls"]:
                    if c.run_id == state["current_run_id"]:
                        return c
                return None
            if "FROM agent_approvals" in sql:
                if "max(" in sql.lower():
                    return len(state["approvals"])
                for a in state["approvals"]:
                    if a.run_id == state["current_run_id"]:
                        return a
                return None
            if "FROM agent_runs" in sql:
                return state["runs"][state["current_run_id"]]
            return None

        async def scalars(self, stmt: object) -> list[object]:
            sql = str(stmt)
            if "FROM agent_approvals" in sql:
                return [a for a in state["approvals"] if a.run_id == state["current_run_id"]]
            return []

    @asynccontextmanager
    async def sessions():
        yield FakeSession()

    async def fake_admit(_session, _ws_id, run_id, token, **_kw):
        if not state["member_active"]:
            raise Forbidden("The person who asked no longer sees this project")
        run = state["runs"][run_id]
        if run.lease_token != token:
            raise AssertionError("stale lease")
        return run

    monkeypatch.setattr(acp_host, "admit_runtime_run", fake_admit)
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.runtime_sessions.admit_runtime_run",
        fake_admit,
    )
    monkeypatch.setattr(
        acp_host.ProjectRepository,
        "get",
        AsyncMock(return_value=project),
    )
    monkeypatch.setattr(
        acp_host.AgentDefinitionRepository,
        "resolve",
        AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE))]),
    )
    monkeypatch.setattr(
        acp_host,
        "run_keys",
        AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})),
    )
    monkeypatch.setattr(acp_host, "project_rules", AsyncMock(return_value={"base": "", PM_HANDLE: ""}))
    context = AsyncMock(side_effect=["First-turn project evidence", "Second-turn project evidence",
                                     "Project changed while waiting"])
    monkeypatch.setattr(acp_host, "build_context_pack", context)
    from dotrix_engine.runtimes import RuntimeTool

    async def fake_read_skill(args, _ctx):
        return f"skill:{args.get('name', '')}"

    monkeypatch.setattr(
        acp_host,
        "scoped_project_tools",
        lambda *_a, **_kw: [
            RuntimeTool(
                name="read_skill",
                description="Read a skill.",
                input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
                execute_scoped=fake_read_skill,
                writes=False,
            )
        ],
    )
    monkeypatch.setattr(
        acp_host,
        "_connection",
        lambda *_a, **_kw: SimpleNamespace(model="gpt-5", base_url="https://api.openai.com/v1", api_key="sk-test"),
    )

    recorded_tool_states: list[tuple[str, str, str, str | None, dict | None]] = []

    async def tool_activity(call_id: str, label: str, status: str, *, approval_id=None, receipt=None):
        recorded_tool_states.append((call_id, label, status, approval_id, receipt))

    settings = _settings(one_agent_acp=True, fx_bin=str(fx_bin))

    # Turn 1: ordinary question -> 0 scratch workspaces, 0 approvals
    run1_id = uuid.uuid4()
    state["current_run_id"] = run1_id
    state["runs"][run1_id] = AgentRun(
        id=run1_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="What is Dotrix?",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.DISCUSS, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
        created_at=now, updated_at=now,
    )
    res1 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run1_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, tool_activity=tool_activity, approval_mode=ApprovalMode.MANUAL,
    )
    assert res1.text == "Ordinary reply"
    assert res1.stop_reason == "end_turn"
    assert state["scratch"] is None
    assert len(state["bindings"]) == 1
    first_acp_sid = json.loads(secrets.decrypt(state["bindings"][0].encrypted_context))["acp_session_id"]
    assert first_acp_sid.startswith("acp-primary-")

    # Turn 2: create notes.md in Manual mode -> reuses same acp_session_id, pauses for approval with ONE shared ID
    run2_id = uuid.uuid4()
    state["current_run_id"] = run2_id
    state["runs"][run2_id] = AgentRun(
        id=run2_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="Create notes.md",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.BUILD, source="user", orchestration=False, continue_at_reset=False,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5),
        created_at=now, updated_at=now,
    )
    res2 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run2_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, tool_activity=tool_activity, approval_mode=ApprovalMode.MANUAL,
    )
    assert res2.stop_reason == "handoff"
    assert state["scratch"] is None  # still not allocated before approval!
    second_state = json.loads(secrets.decrypt(state["bindings"][-1].encrypted_context))
    assert second_state["acp_session_id"] == first_acp_sid
    assert second_state["context_pack"] == "Second-turn project evidence"
    assert len(state["approvals"]) == 1
    approval = state["approvals"][0]
    assert approval.tool == "scratch_patch"
    assert approval.target == "notes.md"
    assert approval.activity_id is not None
    # Timeline tool_state and approval share the exact same activity_id & approval.id
    awaiting = [ev for ev in recorded_tool_states if ev[2] == "awaiting_approval"]
    assert len(awaiting) == 1
    assert awaiting[0][0] == approval.activity_id
    assert awaiting[0][3] == str(approval.id)

    # Notification linkage carries the same approval_id & activity_id
    notif_session = MagicMock()
    added_notifs: list[Notification] = []
    notif_session.add = added_notifs.append
    notif_session.get = AsyncMock(return_value=project)
    notifier = Notifier(notif_session)
    notifier._approvers = AsyncMock(return_value=[user_id])
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runner.get_notifier", lambda _s: notifier)
    await _notify(
        notif_session,
        state["runs"][run2_id],
        [{"id": approval.id, "activity_id": approval.activity_id, "tool": "scratch_patch", "args": approval.args, "created_at": now}],
        PM_HANDLE,
        now,
    )
    assert len(added_notifs) == 1
    assert added_notifs[0].kind is NotificationKind.APPROVAL
    assert added_notifs[0].approval_id == approval.id
    assert added_notifs[0].activity_id == approval.activity_id

    # Approve and resume -> lazily creates ScratchWorkspace once, records typed ToolReceipt, exports patch
    approval.status = ApprovalStatus.APPROVED
    res2_resume = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run2_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "resume"}, tool_activity=tool_activity, approval_mode=ApprovalMode.MANUAL,
    )
    assert res2_resume.text == "Created notes.md"
    assert context.await_count == 2
    assert state["scratch"] is not None
    assert state["scratch"].revision == 1
    assert "notes.md" in state["scratch"].files_json
    assert len(state["calls"]) == 1
    call_row = state["calls"][0]
    assert call_row.receipt is not None
    assert call_row.receipt["activity_id"] == approval.activity_id
    assert call_row.receipt["status"] == "completed"
    assert call_row.receipt["check_status"] == "unrun"
    assert call_row.receipt["publication_result"] == "unpublished"
    assert call_row.receipt["artifacts"][0]["path"] == "notes.md"
    # Second ACP binding kept the exact same primary ACP session ID
    second_acp_sid = json.loads(secrets.decrypt(state["bindings"][-1].encrypted_context))["acp_session_id"]
    assert second_acp_sid == first_acp_sid

    # Idempotent replay on restart: calling _run_resumed_decisions again does NOT re-patch or bump revision
    notes_again = await acp_host._run_resumed_decisions(
        sessions, secrets=secrets, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        owner_user_id=user_id, run_id=run2_id, token=1, tool_activity=None,
    )
    assert state["scratch"].revision == 1
    assert "already applied" in notes_again[0]

    # Verify read_run exposes tool_receipts
    run_obj = state["runs"][run2_id]
    run_obj.approvals = [approval]
    run_obj.output_rows = []
    run_obj.source_rows = []
    run_obj.runtime_calls = [call_row]
    run_read = read_run(member, run_obj)
    assert len(run_read.tool_receipts) == 1
    assert run_read.tool_receipts[0].activity_id == approval.activity_id
    assert run_read.approvals[0].activity_id == approval.activity_id

    # Verify unsafe path is rejected without allocating scratch or creating approval
    run3_id = uuid.uuid4()
    state["current_run_id"] = run3_id
    state["runs"][run3_id] = AgentRun(
        id=run3_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="bad-path",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.BUILD, lease_token=1, lease_expires_at=now + timedelta(minutes=5),
        created_at=now, updated_at=now,
    )
    res3 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run3_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, tool_activity=tool_activity, approval_mode=ApprovalMode.MANUAL,
    )
    assert res3.text == "Refused unsafe path"
    assert len(state["approvals"]) == 1

    # Verify membership revocation fails closed before writing
    state["member_active"] = False
    with pytest.raises(Forbidden):
        await acp_host._apply_scratch_patch_once(
            sessions, secrets=secrets, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
            owner_user_id=user_id, run_id=run2_id, token=1, activity_id="exec-revoked",
            arguments={"path": "x.md", "content": "x"}, approval_id=None,
        )


async def test_stop_cancels_awaiting_approval_and_rejects_pending_approvals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    user_id = uuid.uuid4()
    run_id = uuid.uuid4()
    now = datetime.now(UTC)

    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now,
    )
    member.workspace = workspace
    project = SimpleNamespace(id=proj_id, workspace_id=ws_id, key="STP", name="Stop", model="openai:gpt-5")
    access = ProjectAccess(project=project, member=member)

    run = AgentRun(
        id=run_id, workspace_id=ws_id, project_id=proj_id, thread_id=uuid.uuid4(),
        kind=RunKind.CHAT, status=RunStatus.AWAITING_APPROVAL, message="Write file",
        chat_runtime=ChatRuntime.FX_ACP, orchestration=False, requested_by_id=user_id,
        lease_token=2, created_at=now, updated_at=now,
    )
    approval = AgentApproval(
        id=uuid.uuid4(), workspace_id=ws_id, run_id=run_id, project_id=proj_id,
        position=1, interrupt_id="fx:act-1", activity_id="act-1", tool="scratch_patch",
        args={"path": "notes.md", "content": "hi"}, target="notes.md",
        status=ApprovalStatus.PENDING, created_at=now,
    )

    session = AsyncMock()
    session.add = MagicMock()
    session.get = AsyncMock(return_value=SimpleNamespace(display_name="Ada"))
    session.scalar = AsyncMock(return_value=run)
    session.scalars = AsyncMock(side_effect=[[], [], [], [approval]])

    events_written: list[tuple[str, dict]] = []

    async def fake_add_event(_sess, _run, kind, data):
        events_written.append((kind.value, data))
        return len(events_written)

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.service.add_event", fake_add_event)
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.service.ProjectRepository.get",
        AsyncMock(return_value=project),
    )

    runner = MagicMock()
    runner.stop = AsyncMock()
    svc = AgentService(session, runner)
    stopped = await svc.stop(access, run_id)

    assert stopped.status is RunStatus.CANCELLED
    assert run.status is RunStatus.CANCELLED
    assert run.lease_token == 3
    assert approval.status is ApprovalStatus.REJECTED
    assert approval.reason == "Run stopped"
    assert ("activity", {
        "activity_id": "act-1",
        "tool_call_id": "act-1",
        "label": "scratch_patch notes.md",
        "status": "cancelled",
        "approval_id": str(approval.id),
    }) in events_written
    assert any(k == "status" and d.get("status") == "cancelled" for k, d in events_written)
    runner.stop.assert_not_called()  # was AWAITING_APPROVAL, not RUNNING


async def test_scratch_endpoints_enforce_thread_ownership_and_validate_paths() -> None:
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    now = datetime.now(UTC)

    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    owner_member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=owner_id, role=Role.OWNER, created_at=now,
    )
    owner_member.workspace = workspace
    other_member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=other_id, role=Role.MEMBER, created_at=now,
    )
    other_member.workspace = workspace
    project = SimpleNamespace(id=proj_id, workspace_id=ws_id, key="SCR", name="Scratch", model="openai:gpt-5")

    # Non-owner gets NotFound without touching scratch_workspaces
    non_owner_sess = AsyncMock()
    non_owner_sess.scalar = AsyncMock(return_value=None)
    svc_other = AgentService(non_owner_sess, MagicMock())
    with pytest.raises(NotFound):
        await svc_other.scratch_diff(ProjectAccess(project=project, member=other_member), thread_id)

    # Owner with no allocated scratch workspace yet gets empty tree/diff without allocating
    owner_sess = AsyncMock()
    owner_sess.scalar = AsyncMock(side_effect=[uuid.uuid4(), None])
    svc_owner = AgentService(owner_sess, MagicMock())
    tree = await svc_owner.scratch_tree(ProjectAccess(project=project, member=owner_member), thread_id)
    assert tree.allocated is False and tree.files == []

    # Invalid path fails with Unprocessable
    owner_sess_bad = AsyncMock()
    owner_sess_bad.scalar = AsyncMock(side_effect=[uuid.uuid4(), None])
    with pytest.raises(Unprocessable):
        await AgentService(owner_sess_bad, MagicMock()).scratch_file(
            ProjectAccess(project=project, member=owner_member), thread_id, "../escape.txt"
        )


def _write_fake_fx_for_slice2(tmp_path: Path) -> Path:
    body = f"""#!{sys.executable}
import json, os, pathlib, sys, urllib.request

if sys.argv[1:] == ["config", "get", "project_config"]:
    sys.stdout.write("false\\n")
    sys.exit(0)
if sys.argv[1:] != ["acp"]:
    sys.exit(2)

fx_home = pathlib.Path(os.environ["FX_HOME"])
sessions_dir = fx_home / "sessions"
sessions_dir.mkdir(parents=True, exist_ok=True)
mcp_url = None
mcp_headers = {{}}
session_id = "acp-slice2-1"

def send(obj):
    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", **obj}}) + "\\n")
    sys.stdout.flush()

def mcp_post(method, params=None):
    req = urllib.request.Request(
        mcp_url,
        data=json.dumps({{"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {{}}}}).encode(),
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
        servers = msg["params"]["mcpServers"]
        mcp_url = servers[0]["url"]
        mcp_headers = {{h["name"]: h["value"] for h in servers[0]["headers"]}}
        session_id = sid
        send({{"id": rpc_id, "result": {{"sessionId": session_id}}}})
    elif method == "session/set_mode":
        send({{"id": rpc_id, "result": {{}}}})
    elif method == "session/prompt":
        text = msg["params"]["prompt"][0]["text"]
        if "Approval decisions" in text:
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Document updated."}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 9, "outputTokens": 4}}}}}})
        elif "Write roadmap.md" in text:
            tools_res = mcp_post("tools/list")
            names = {{t["name"] for t in tools_res["result"]["tools"]}}
            assert {{"code_read", "web_search", "read_skill", "write_file", "create_issue", "scratch_patch"}} <= names
            res = mcp_post(
                "tools/call",
                {{
                    "name": "write_file",
                    "arguments": {{"file_path": "/dotrix/roadmap.md", "content": "# Roadmap\\n"}},
                    "_meta": {{"executionId": "exec-doc-1"}},
                }},
            )
            assert res["result"]["isError"] is False
            assert res["result"]["content"][0]["text"] == "Waiting for approval."
            cancel_msg = json.loads(sys.stdin.readline())
            assert cancel_msg["method"] == "session/cancel"
            send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
        elif "Wait steer" in text:
            steer_msg = json.loads(sys.stdin.readline())
            assert steer_msg["method"] == "session/prompt"
            assert steer_msg["params"]["_meta"]["fx"]["steer"] is True
            steered = steer_msg["params"]["prompt"][0]["text"]
            send({{"id": steer_msg["id"], "result": {{"stopReason": "end_turn", "_meta": {{"fx": {{"steering": "applied"}}}}}}}})
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": f"Steered: {{steered}}"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 6, "outputTokens": 3}}}}}})
        else:
            send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Done"}}}}}}}})
            send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
"""
    fx = tmp_path / "fx_slice2"
    fx.write_text(body, encoding="utf-8")
    fx.chmod(0o755)
    return fx


async def test_acp_slice2_tools_write_approval_receipt_and_steering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dotrix_backend.modules.intelligence.agents import fx_tools
    from dotrix_backend.modules.intelligence.agents.unattended import Unattended
    from dotrix_engine.contracts import AgentPolicy

    fx_bin = _write_fake_fx_for_slice2(tmp_path)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now,
    )
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="SLC", name="Slice Two", description="",
        model="openai:gpt-5", unified_conversation=True,
    )

    state: dict[str, object] = {
        "runs": {},
        "bindings": [],
        "approvals": [],
        "calls": [],
        "writes": [],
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
                if isinstance(obj, AgentRuntimeBinding) and obj not in state["bindings"]:
                    state["bindings"].append(obj)
                elif isinstance(obj, AgentApproval) and obj not in state["approvals"]:
                    state["approvals"].append(obj)
                elif isinstance(obj, AgentRuntimeCall) and obj not in state["calls"]:
                    state["calls"].append(obj)
            self._pending.clear()

        async def commit(self) -> None:
            await self.flush()

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "FROM agent_runtime_bindings" in sql:
                bindings = state["bindings"]
                if "JOIN agent_runs" in sql:
                    return bindings[-1] if bindings else None
                return next((b for b in bindings if b.run_id == state["current_run_id"]), None)
            if "FROM agent_runtime_calls" in sql:
                return next((c for c in state["calls"] if c.run_id == state["current_run_id"]), None)
            if "FROM agent_approvals" in sql:
                if "max(" in sql.lower():
                    return len(state["approvals"])
                return next((a for a in state["approvals"] if a.run_id == state["current_run_id"]), None)
            if "FROM agent_runs" in sql:
                return state["runs"][state["current_run_id"]]
            return None

        async def scalars(self, stmt: object) -> list[object]:
            sql = str(stmt)
            if "FROM agent_approvals" in sql:
                return [a for a in state["approvals"] if a.run_id == state["current_run_id"]]
            return []

    @asynccontextmanager
    async def sessions():
        yield FakeSession()

    async def fake_admit(_session, _ws_id, run_id, token, **_kw):
        return state["runs"][run_id]

    monkeypatch.setattr(acp_host, "admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_sessions.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.chat_inputs.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.fx_tools.admit_runtime_run", fake_admit)
    monkeypatch.setattr(acp_host.ProjectRepository, "get", AsyncMock(return_value=project))
    monkeypatch.setattr(
        acp_host.AgentDefinitionRepository,
        "resolve",
        AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE))]),
    )
    monkeypatch.setattr(acp_host, "run_keys", AsyncMock(return_value=SimpleNamespace(keys={"openai": "sk-test"})))
    project_rules_mock = AsyncMock(return_value={"base": "", PM_HANDLE: ""})
    monkeypatch.setattr(acp_host, "project_rules", project_rules_mock)
    monkeypatch.setattr(acp_host, "build_context_pack", AsyncMock(return_value="Project context"))
    monkeypatch.setattr(
        acp_host,
        "_connection",
        lambda *_a, **_kw: SimpleNamespace(model="gpt-5", base_url="https://api.openai.com/v1", api_key="sk-test"),
    )

    from dotrix_engine.runtimes import RuntimeTool

    async def fake_code_read(path: str) -> str:
        """Read connected repository file."""
        return path

    fake_code_read.__name__ = "code_read"

    async def fake_web_search(query: str) -> str:
        """Search the web."""
        return query

    fake_web_search.__name__ = "web_search"

    async def fake_read_skill(args, _ctx):
        return f"skill:{args}"

    # Include real write_file + fake code_read/web_search/read_skill through runtime_tools/fx_tools
    orig_scoped = acp_host.scoped_project_tools

    seen_scopes: list[object] = []

    def fake_scoped(sess, *, scope, spec, embedder, code_tools=None, web_tools=None):
        assert code_tools and web_tools
        seen_scopes.append(scope)
        return [
            RuntimeTool("read_skill", "Read skill.", {"type": "object", "properties": {}}, execute_scoped=fake_read_skill, writes=False),
            RuntimeTool("code_read", "Read code.", {"type": "object", "properties": {}}, execute_scoped=lambda a, c: fake_code_read(a.get("path", "")), writes=False),
            RuntimeTool("web_search", "Web search.", {"type": "object", "properties": {}}, execute_scoped=lambda a, c: fake_web_search(a.get("query", "")), writes=False),
        ]

    monkeypatch.setattr(acp_host, "scoped_project_tools", fake_scoped)

    # Intercept Knowledge awrite inside fx_tools
    from dataclasses import dataclass

    @dataclass
    class _WriteRes:
        path: str
        version: int = 1

    async def fake_awrite(self, file_path: str, content: str):
        state["writes"].append((file_path, content))
        return _WriteRes(path=file_path, version=1)

    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agents.storage_backend.PlatformKnowledgeBackend.awrite",
        fake_awrite,
    )

    recorded_states: list[tuple[str, str, str, str | None, dict | None]] = []

    async def tool_activity(call_id: str, label: str, status: str, *, approval_id=None, receipt=None):
        recorded_states.append((call_id, label, status, approval_id, receipt))

    pm_spec = builtin(PM_HANDLE)
    policy = AgentPolicy([pm_spec])
    unattended = Unattended(policy, {}, {}, 0, accepted={}, instructor_id=user_id, mode="manual")
    effective = (pm_spec, policy, unattended)
    settings = _settings(one_agent_acp=True, fx_bin=str(fx_bin))

    # 1. Start turn writing /dotrix/roadmap.md -> exposes code/web/skills/writes, creates canonical approval
    run1_id = uuid.uuid4()
    state["current_run_id"] = run1_id
    state["runs"][run1_id] = AgentRun(
        id=run1_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="Write roadmap.md",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.BUILD,
        skill_snapshot={
            "frontend-reusable": {
                "content": "Description: Reusable UI\nAgents: coding\n",
                "resources": {"ref.md": {"content": "Guide"}},
            }
        },
        lease_token=1,
        lease_expires_at=now + timedelta(minutes=5), created_at=now, updated_at=now,
    )
    res1 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run1_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, tool_activity=tool_activity, approval_mode=ApprovalMode.MANUAL,
        code_tools=[fake_code_read], code_context="Repo code context", web_tools=[fake_web_search],
        effective=effective,
    )
    assert project_rules_mock.await_args is not None
    assert project_rules_mock.await_args.kwargs.get("include_all_skills") is True
    assert seen_scopes and "frontend-reusable" in seen_scopes[0].skill_snapshot
    assert "frontend-reusable" in seen_scopes[0].resource_snapshot
    assert res1.stop_reason == "handoff"
    assert len(state["approvals"]) == 1
    approval = state["approvals"][0]
    assert approval.tool == "write_file"
    assert approval.target == "/dotrix/roadmap.md"
    assert approval.activity_id is not None
    awaiting = [s for s in recorded_states if s[2] == "awaiting_approval"]
    assert len(awaiting) == 1
    assert awaiting[0][0] == approval.activity_id
    assert awaiting[0][3] == str(approval.id)
    assert state["writes"] == []

    # 2. Approve & resume -> applies write_file once, persists published document ToolReceipt
    # Mutate live code_context on resume to verify pinned per-run code_context stays stable across profile_digest
    approval.status = ApprovalStatus.APPROVED
    approval.decided_by_id = user_id
    res1_resume = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run1_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "resume"}, tool_activity=tool_activity, approval_mode=ApprovalMode.MANUAL,
        code_tools=[fake_code_read], code_context="Repo code context MUTATED", web_tools=[fake_web_search],
        effective=effective,
    )
    assert res1_resume.text == "Document updated."
    resumed_state = json.loads(secrets.decrypt(state["bindings"][-1].encrypted_context))
    assert resumed_state["code_context"] == "Repo code context"
    assert state["writes"] == [("/roadmap.md", "# Roadmap\n")]
    assert len(state["calls"]) == 1
    call_row = state["calls"][0]
    assert call_row.receipt is not None
    assert call_row.receipt["activity_id"] == approval.activity_id
    assert call_row.receipt["status"] == "completed"
    assert call_row.receipt["publication_result"] == "published"
    assert call_row.receipt["artifacts"] == [{"kind": "document", "path": "/dotrix/roadmap.md", "sha256": None, "size_bytes": None, "id": None}]

    # Idempotent replay on restart does not re-write the document
    _res_again, rec_again = await fx_tools.apply_approved_fx_change(
        sessions, secrets,
        scope=acp_host.RuntimeRunScope(
            workspace_id=ws_id, project_id=proj_id, run_id=run1_id, requested_by_id=user_id,
            agent=PM_HANDLE, lease_token=1, session_id=f"acp-{run1_id}",
        ),
        spec=pm_spec, policy=policy, unattended=unattended, work_mode=WorkMode.BUILD, approval=approval,
    )
    assert len(state["writes"]) == 1
    assert rec_again["activity_id"] == approval.activity_id

    # 3. Live mid-turn steering delivery over ACP
    monkeypatch.setattr(acp_host, "scoped_project_tools", orig_scoped)
    monkeypatch.setattr(acp_host, "scoped_project_tools", lambda *_a, **_kw: [])
    steer_id = uuid.uuid4()
    delivered_steers: list[uuid.UUID] = []
    sent_once = False

    async def fake_steering(_sess, _ws, _rid, _tok):
        nonlocal sent_once
        if not sent_once:
            sent_once = True
            return [(steer_id, "Use PostgreSQL")]
        return []

    async def fake_accepted(_sess, _ws, _rid, _tok, key):
        delivered_steers.append(key)

    monkeypatch.setattr(acp_host, "steering", fake_steering)
    monkeypatch.setattr(acp_host, "accepted", fake_accepted)

    run2_id = uuid.uuid4()
    state["current_run_id"] = run2_id
    state["runs"][run2_id] = AgentRun(
        id=run2_id, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id,
        kind=RunKind.CHAT, status=RunStatus.RUNNING, message="Wait steer",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", requested_by_id=user_id,
        work_mode=WorkMode.DISCUSS, skill_snapshot={}, lease_token=1,
        lease_expires_at=now + timedelta(minutes=5), created_at=now, updated_at=now,
    )
    res2 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=run2_id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start"}, approval_mode=ApprovalMode.MANUAL,
    )
    assert res2.text == "Steered: Use PostgreSQL"
    assert delivered_steers == [steer_id]


async def test_acp_slice2_runner_enforces_token_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    from dotrix_backend.modules.intelligence.agents.runner import AgentRunner
    from dotrix_engine.runtimes import TurnResult

    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    run_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(
        id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now,
    )
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="BGT", name="Budget", description="",
        model="openai:gpt-5", specialist_model=None, unified_conversation=True,
    )
    run = AgentRun(
        id=run_id, workspace_id=ws_id, project_id=proj_id, thread_id=uuid.uuid4(),
        kind=RunKind.CHAT, status=RunStatus.QUEUED, message="Hi",
        chat_runtime=ChatRuntime.FX_ACP, model="openai:gpt-5", conversation_model="openai:gpt-5",
        requested_by_id=user_id, work_mode=WorkMode.DISCUSS, source="user",
        orchestration=False, lease_token=0, created_at=now, updated_at=now,
    )

    spec_with_budget = builtin(PM_HANDLE).model_copy(update={"budget_tokens": 10})
    resolved_def = SimpleNamespace(spec=spec_with_budget, version=1, author_id=user_id)

    class BudgetSession:
        def add(self, _o: object) -> None:
            return None

        async def commit(self) -> None:
            return None

        async def rollback(self) -> None:
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "FROM agent_runs" in sql:
                return run
            return None

        async def scalars(self, _stmt: object) -> list[object]:
            return []

        async def execute(self, _stmt: object) -> object:
            return SimpleNamespace(all=lambda: [])

    @asynccontextmanager
    async def sessions():
        yield BudgetSession()

    runner = AgentRunner(session_factory=sessions, settings=_settings(one_agent_acp=True))
    runner._hold_lease = lambda *_a, **_kw: asyncio.create_task(asyncio.sleep(0))  # type: ignore[method-assign]
    runner._release_lease = AsyncMock()  # type: ignore[method-assign]
    runner._code = AsyncMock(return_value=(None, ""))  # type: ignore[method-assign]
    runner._fail = AsyncMock()  # type: ignore[method-assign]
    fake_rec = SimpleNamespace(
        begin=AsyncMock(), activity=AsyncMock(), flush=AsyncMock(), close=AsyncMock(), tool_state=AsyncMock(),
        text=AsyncMock(), delta=AsyncMock(), thinking=AsyncMock(), thinking_delta=AsyncMock(),
    )
    runner._record = AsyncMock(return_value=fake_rec)  # type: ignore[method-assign]

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runner.accept_operation", AsyncMock(return_value=True))
    monkeypatch.setattr("dotrix_backend.modules.workspace.projects.repository.ProjectRepository.get", AsyncMock(return_value=project))
    monkeypatch.setattr("dotrix_backend.modules.workspace.workspaces.repository.MembershipRepository.get", AsyncMock(return_value=member))
    monkeypatch.setattr("dotrix_backend.modules.workspace.workspaces.permissions.can", lambda *_a: True)
    monkeypatch.setattr("dotrix_backend.modules.workspace.projects.repository.ProjectRepository.can_see", AsyncMock(return_value=True))
    monkeypatch.setattr(
        "dotrix_backend.modules.intelligence.agent_definitions.repository.AgentDefinitionRepository.resolve",
        AsyncMock(return_value=[resolved_def]),
    )
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runner.preferences_for", AsyncMock(return_value={}))
    monkeypatch.setattr(
        runner,
        "_unattended_specs",
        AsyncMock(return_value=([spec_with_budget], 0, {}, ApprovalMode.MANUAL)),
    )
    monkeypatch.setattr(
        acp_host,
        "run_fx_acp_turn",
        AsyncMock(return_value=TurnResult(text="Over budget", stop_reason="end_turn", usage={"inputTokens": 8, "outputTokens": 5})),
    )

    await runner.execute(run_id, {"kind": "start"})
    runner._fail.assert_awaited_once()
    assert "token budget" in runner._fail.call_args.args[1].lower()
    assert runner._fail.call_args.args[2].used == 13
    assert runner._fail.call_args.args[2].budget == 10


def test_one_agent_guide_requires_clarifying_questions_on_vague_requests() -> None:
    guide = acp_host._ONE_AGENT_GUIDE.lower()
    assert "vague, broad, or underspecified" in guide
    assert "if neither exists yet, skip probing and ask right away" in guide
    assert "clarifying questions" in guide
    assert "before recommending a stack, architecture, or plan" in guide
    assert "before creating board issues or making broad edits" in guide
    assert "wait for the person to agree, then create agreed issues and start work" in guide
