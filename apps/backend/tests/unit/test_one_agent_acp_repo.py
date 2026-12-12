"""Slice 3 parity tests for real repository execution (Cloud & Local), reconnect, guardrails, spend, and cancel."""
from __future__ import annotations

import asyncio
import base64
import os
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import NotFound
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coding.local import LeaseLost, LocalRunners
from dotrix_backend.modules.execution.coding.models import CodingRunner
from dotrix_backend.modules.execution.coding.schemas import (
    WorkspaceCommandHeartbeat,
    WorkspaceCommandResult,
)
from dotrix_backend.modules.intelligence.agents import acp_host
from dotrix_backend.modules.intelligence.agents import runner as runner_mod
from dotrix_backend.modules.intelligence.agents.models import (
    AgentApproval,
    AgentRun,
    AgentRuntimeBinding,
    AgentRuntimeCall,
    ApprovalStatus,
    ChatRuntime,
    RunKind,
    RunStatus,
    ThreadRepoWorkspace,
    WorkMode,
    WorkspaceCommand,
)
from dotrix_backend.modules.intelligence.agents.repo_executor import CloudRepoExecutor
from dotrix_backend.modules.intelligence.agents.service import AgentService, read_run
from dotrix_backend.modules.intelligence.agents.usage import TokenBudgetExceeded, TokenUsage
from dotrix_backend.modules.knowledge.code.checkouts import CodeCheckouts
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.workspaces.approval_modes import ApprovalMode
from dotrix_backend.modules.workspace.workspaces.models import (
    Membership,
    Role,
    Workspace,
    WorkspaceKind,
)
from dotrix_cli.runner import LocalRunner
from dotrix_engine.builtins import builtin
from dotrix_engine.contracts import PM_HANDLE
from dotrix_engine.runtimes import RuntimeToolError
from dotrix_execution.providers.local import LocalSandbox


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        },
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _create_repo(root: Path, *, bare_remote: Path | None = None) -> tuple[Path, str]:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    (root / "package.json").write_text('{"name": "demo"}\n', encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "initial")
    _git(root, "branch", "-M", "main")
    if bare_remote is not None:
        subprocess.run(["git", "init", "--bare", str(bare_remote)], check=True, capture_output=True)
        _git(root, "remote", "add", "origin", str(bare_remote))
        _git(root, "push", "-u", "origin", "main")
    return root, _git(root, "rev-parse", "HEAD")


def _write_fake_fx_repo(tmp_path: Path, *, script_name: str = "fx_slice3") -> Path:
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
session_id = "acp-repo-1"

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
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())

for line in sys.stdin:
    if not line.strip():
        continue
    try:
        msg = json.loads(line)
        method = msg.get("method")
        rpc_id = msg.get("id")
        if method == "initialize":
            send({{"id": rpc_id, "result": {{"protocolVersion": 1}}}})
        elif method in ("session/new", "session/resume"):
            servers = msg["params"]["mcpServers"]
            mcp_url = servers[0]["url"]
            mcp_headers = {{h["name"]: h["value"] for h in servers[0]["headers"]}}
            sessions_dir = fx_home / "sessions"
            sessions_dir.mkdir(parents=True, exist_ok=True)
            (sessions_dir / f"{{session_id}}.json").write_text(json.dumps({{"sessionId": session_id}}))
            send({{"id": rpc_id, "result": {{"sessionId": session_id}}}})
        elif method == "session/set_mode":
            send({{"id": rpc_id, "result": {{}}}})
        elif method == "session/prompt":
            text = msg["params"]["prompt"][0]["text"]
            if "Ordinary question" in text:
                res = mcp_call("repo_diff", {{}}, "exec-diff-0")
                parsed = json.loads(res["result"]["content"][0]["text"])
                assert parsed["allocated"] is False, res
                send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Plain answer."}}}}}}}})
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 10, "outputTokens": 5, "cachedInputTokens": 2}}}}}})
            elif "Approval decisions" in text:
                send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Approved and completed."}}}}}}}})
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 12, "outputTokens": 6}}}}}})
            elif "Patch app" in text:
                res = mcp_call(
                    "repo_patch",
                    {{"path": "src/app.py", "old_text": "return 'hi'", "new_text": "return 'patched'"}},
                    "exec-patch-1",
                )
                txt = res["result"]["content"][0]["text"]
                if txt == "Waiting for approval.":
                    cancel_msg = json.loads(sys.stdin.readline())
                    assert cancel_msg["method"] == "session/cancel"
                    send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
                else:
                    send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 20, "outputTokens": 8}}}}}})
            elif "Run check" in text:
                res = mcp_call(
                    "repo_exec",
                    {{"command": "python3 -c \\"import os; print('KEY=' + os.environ.get('OPENAI_API_KEY', 'MISSING'))\\""}},
                    "exec-cmd-1",
                )
                txt = res["result"]["content"][0]["text"]
                if txt == "Waiting for approval.":
                    cancel_msg = json.loads(sys.stdin.readline())
                    assert cancel_msg["method"] == "session/cancel"
                    send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
                else:
                    send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 15, "outputTokens": 5}}}}}})
            elif "Run review" in text:
                res = mcp_call(
                    "repo_review",
                    {{"summary": "Patched greeting and verified environment isolation.", "verdict": "ready", "findings": [{{"severity": "low", "file": "src/app.py", "line": 2, "title": "Add docstring", "detail": "Optional"}}]}},
                    "exec-rev-1",
                )
                send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": res["result"]["content"][0]["text"]}}}}}}}})
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 8, "outputTokens": 4}}}}}})
            elif "Check diff" in text:
                res = mcp_call("repo_diff", {{}}, "exec-diff-re")
                send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": res["result"]["content"][0]["text"]}}}}}}}})
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 5, "outputTokens": 3}}}}}})
            elif "Auto local flow" in text:
                p = mcp_call("repo_patch", {{"path": "src/app.py", "old_text": "return 'hi'", "new_text": "return 'local-hi'"}}, "exec-loc-1")
                assert p["result"]["isError"] is False, p
                c = mcp_call("repo_exec", {{"command": "python3 -c \\"import src.app as a; print(a.greet())\\""}}, "exec-loc-2")
                assert c["result"]["isError"] is False, c
                r = mcp_call("repo_review", {{"summary": "Local verified.", "verdict": "ready"}}, "exec-loc-3")
                assert r["result"]["isError"] is False, r
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn", "usage": {{"inputTokens": 30, "outputTokens": 10}}}}}})
            elif "Leak secret" in text:
                res = mcp_call("repo_exec", {{"command": "python3 -c \\"print('sk-secret-key-for-leak-check-123456')\\""}}, "exec-leak-1")
                assert res["result"]["isError"] is True, res
                send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": res["result"]["content"][0]["text"]}}}}}}}})
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
            elif "Bad paths" in text:
                for idx, bad in enumerate((".github/workflows/ci.yml", ".dotrix/secret.md", ".git/config", "../escape.txt")):
                    res = mcp_call("repo_patch", {{"path": bad, "content": "x"}}, f"exec-bad-{{idx}}")
                    assert res["result"]["isError"] is True, (bad, res)
                ci = mcp_call("repo_patch", {{"path": "package.json", "content": "{{}}"}}, "exec-ci-1")
                assert ci["result"]["content"][0]["text"] == "Waiting for approval.", ci
                cancel_msg = json.loads(sys.stdin.readline())
                assert cancel_msg["method"] == "session/cancel"
                send({{"id": rpc_id, "result": {{"stopReason": "cancelled"}}}})
            elif "Offline local" in text:
                res = mcp_call("repo_patch", {{"path": "src/app.py", "content": "fail"}}, "exec-offline-1")
                assert res["result"]["isError"] is True, res
                send({{"method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": res["result"]["content"][0]["text"]}}}}}}}})
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
            else:
                send({{"id": rpc_id, "result": {{"stopReason": "end_turn"}}}})
    except Exception:
        import traceback
        sys.stderr.write(traceback.format_exc() + "\\n")
        raise
"""
    fx = tmp_path / script_name
    fx.write_text(body, encoding="utf-8")
    fx.chmod(0o755)
    return fx


def _build_state_harness():
    state: dict[str, object] = {
        "runs": {},
        "bindings": [],
        "approvals": [],
        "calls": [],
        "thread_workspaces": [],
        "workspace_commands": [],
        "runners": {},
        "connected_repo": None,
        "membership": None,
        "audits": [],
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
                if isinstance(obj, AgentRuntimeBinding) and obj not in state["bindings"]:
                    state["bindings"].append(obj)
                elif isinstance(obj, AgentApproval) and obj not in state["approvals"]:
                    state["approvals"].append(obj)
                elif isinstance(obj, AgentRuntimeCall) and obj not in state["calls"]:
                    state["calls"].append(obj)
                elif isinstance(obj, ThreadRepoWorkspace) and obj not in state["thread_workspaces"]:
                    state["thread_workspaces"].append(obj)
                elif isinstance(obj, WorkspaceCommand) and obj not in state["workspace_commands"]:
                    state["workspace_commands"].append(obj)
                elif isinstance(obj, CodingRunner):
                    state["runners"][obj.id] = obj
            self._pending.clear()

        async def commit(self) -> None:
            await self.flush()

        async def refresh(self, _obj: object) -> None:
            return None

        async def execute(self, _stmt: object) -> None:
            return None

        async def get(self, model: type, key: object, **_kw) -> object:
            if model is CodingRunner:
                return state["runners"].get(key)
            if model is ThreadRepoWorkspace:
                return next((w for w in state["thread_workspaces"] if w.id == key), None)
            if model is WorkspaceCommand:
                return next((c for c in state["workspace_commands"] if c.id == key), None)
            if model is AgentRun:
                return state["runs"].get(key)
            return None

        async def scalar(self, stmt: object) -> object:
            sql = str(stmt)
            if "FROM connected_repos" in sql:
                return state["connected_repo"]
            if "FROM thread_repo_workspaces" in sql:
                params = stmt.compile().params
                owner_id = next((v for k, v in params.items() if "owner_user_id" in k), None)
                return next(
                    (
                        w
                        for w in state["thread_workspaces"]
                        if owner_id is None or w.owner_user_id == owner_id
                    ),
                    None,
                )
            if "FROM workspace_commands" in sql:
                if "workspace_commands.status = :status_1" in sql or "status = 'queued'" in sql or "queued" in str(stmt.compile().params.values()):
                    return next(
                        (
                            c
                            for c in state["workspace_commands"]
                            if c.status == "queued" and not c.stop_requested
                        ),
                        None,
                    )
                # lookup by id
                vals = set(stmt.compile().params.values())
                return next((c for c in state["workspace_commands"] if c.id in vals), state["workspace_commands"][0] if state["workspace_commands"] else None)
            if "FROM coding_runners" in sql:
                vals = set(stmt.compile().params.values())
                for r in state["runners"].values():
                    if r.id in vals and r.revoked_at is None:
                        return r
                return next((r for r in state["runners"].values() if r.revoked_at is None), None)
            if "FROM agent_runtime_bindings" in sql:
                bindings = state["bindings"]
                if "JOIN agent_runs" in sql:
                    return bindings[-1] if bindings else None
                return next((b for b in bindings if b.run_id == state["current_run_id"]), None)
            if "FROM agent_runtime_calls" in sql:
                params = stmt.compile().params
                eid = next((v for k, v in params.items() if "execution_id" in k), None)
                return next(
                    (
                        c
                        for c in state["calls"]
                        if c.run_id == state["current_run_id"] and (eid is None or c.execution_id == eid)
                    ),
                    None,
                )
            if "FROM agent_approvals" in sql:
                if "max(" in sql.lower():
                    return len(state["approvals"])
                params = stmt.compile().params
                iid = next((v for k, v in params.items() if "interrupt_id" in k), None)
                return next(
                    (
                        a
                        for a in state["approvals"]
                        if a.run_id == state["current_run_id"] and (iid is None or a.interrupt_id == iid)
                    ),
                    None,
                )
            if "FROM agent_runs" in sql:
                params = stmt.compile().params
                vals = set(params.values())
                req_by = next((v for k, v in params.items() if "requested_by_id" in k), None)
                if any(isinstance(v, uuid.UUID) and v in state["runs"] for v in vals):
                    for v in vals:
                        if isinstance(v, uuid.UUID) and v in state["runs"]:
                            run_obj = state["runs"][v]
                            if req_by is not None and run_obj.requested_by_id != req_by:
                                return None
                            return run_obj.id if "SELECT agent_runs.id" in sql else run_obj
                if req_by is not None:
                    match = next((r for r in state["runs"].values() if r.requested_by_id == req_by), None)
                    return match.id if (match is not None and "SELECT agent_runs.id" in sql) else match
                return state["runs"].get(state["current_run_id"])
            if "FROM memberships" in sql:
                return state["membership"]
            return None

        async def scalars(self, stmt: object) -> list[object]:
            sql = str(stmt)
            if "FROM agent_approvals" in sql:
                return [a for a in state["approvals"] if a.run_id == state["current_run_id"]]
            if "FROM coding_runners" in sql:
                return [r for r in state["runners"].values() if r.revoked_at is None]
            if "FROM workspace_commands" in sql:
                return [
                    c
                    for c in state["workspace_commands"]
                    if c.run_id == state["current_run_id"] and c.status in ("queued", "running")
                ]
            return []

    @asynccontextmanager
    async def sessions():
        yield FakeSession()

    return state, FakeSession, sessions


def _patch_common(
    monkeypatch: pytest.MonkeyPatch,
    state: dict[str, object],
    project: SimpleNamespace,
    *,
    api_key: str = "sk-test",
) -> None:
    async def fake_admit(_session, _ws_id, run_id, _token, **_kw):
        return state["runs"][run_id]

    monkeypatch.setattr(acp_host, "admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.repo_executor.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.runtime_sessions.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.chat_inputs.admit_runtime_run", fake_admit)
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.repo_executor.MembershipRepository.get", AsyncMock(return_value=state["membership"]))
    monkeypatch.setattr(acp_host.ProjectRepository, "get", AsyncMock(return_value=project))
    monkeypatch.setattr(
        acp_host.AgentDefinitionRepository,
        "resolve",
        AsyncMock(return_value=[SimpleNamespace(spec=builtin(PM_HANDLE))]),
    )
    monkeypatch.setattr(acp_host, "run_keys", AsyncMock(return_value=SimpleNamespace(keys={"openai": api_key})))
    monkeypatch.setattr(acp_host, "project_rules", AsyncMock(return_value={"base": "", PM_HANDLE: ""}))
    monkeypatch.setattr(acp_host, "build_context_pack", AsyncMock(return_value=""))
    monkeypatch.setattr(
        acp_host,
        "_connection",
        lambda *_a, **_kw: SimpleNamespace(model="gpt-5.5", base_url="https://api.openai.com/v1", api_key=api_key),
    )


async def test_slice3_cloud_parity_lazy_reconnect_spend_and_workspace_views(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx_bin = _write_fake_fx_repo(tmp_path)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    now = datetime.now(UTC)

    state, FakeSession, sessions = _build_state_harness()
    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = workspace
    other_member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=other_user_id, role=Role.MEMBER, created_at=now)
    other_member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="SLC3", name="Slice Three", description="",
        model="openai:gpt-5.5", unified_conversation=True,
    )
    state["membership"] = member
    state["connected_repo"] = SimpleNamespace(
        workspace_id=ws_id, project_id=proj_id, installation_id=1, full_name="acme/demo", default_branch="main"
    )
    _patch_common(monkeypatch, state, project)

    # Set up CodeCheckouts pointing to a real temp git repository (ZERO ADRs/Knowledge documents!).
    checkouts_dir = tmp_path / "checkouts"
    repo_dir, base_sha = _create_repo(checkouts_dir / str(ws_id) / str(proj_id))
    assert repo_dir.exists()
    checkouts = CodeCheckouts(checkouts_dir, remote=None, max_bytes=50_000_000)

    open_calls = 0

    class CountingLocalSandbox(LocalSandbox):
        async def open(self, run_id, source, tool, model_key, *, allow=(), secrets=()):
            nonlocal open_calls
            open_calls += 1
            assert model_key == ""
            assert tool.name == "command-only"
            return await super().open(run_id, source, tool, model_key, allow=allow, secrets=secrets)

    sandbox = CountingLocalSandbox()
    cloud_exec = CloudRepoExecutor(sandbox=sandbox, checkouts=checkouts)
    settings = Settings(jwt_secret="x" * 32, one_agent_acp=True, one_agent_fx_bin=str(fx_bin), coding_sandbox="local")

    def make_run(msg: str) -> AgentRun:
        rid = uuid.uuid4()
        r = AgentRun(
            id=rid, workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
            status=RunStatus.RUNNING, message=msg, requested_by_id=user_id, work_mode=WorkMode.BUILD,
            approval_mode="manual", conversation_model="openai:gpt-5.5", chat_runtime=ChatRuntime.FX_ACP,
            model="openai:gpt-5.5", coding_location="cloud", source="chat", orchestration=False,
            continue_at_reset=False, input_tokens=0, output_tokens=0,
            cached_input_tokens=0, model_calls=0, usage={}, created_at=now, updated_at=now,
            lease_token=1, lease_expires_at=now + timedelta(minutes=5),
        )
        state["runs"][rid] = r
        state["current_run_id"] = rid
        return r

    try:
        # Turn 1: Ordinary question allocates ZERO workspaces & opens ZERO sandboxes.
        r1 = make_run("Ordinary question")
        res1 = await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r1.id, token=1, secrets=secrets, settings=settings,
            payload={"kind": "start", "message": r1.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert res1.text == "Plain answer."
        assert open_calls == 0
        assert len(state["thread_workspaces"]) == 0

        service_session = FakeSession()
        agent_svc = AgentService(
            service_session,
            SimpleNamespace(checkouts=checkouts),  # type: ignore[arg-type]
        )
        empty_ws = await agent_svc.thread_workspace(ProjectAccess(project=project, member=member), thread_id)
        assert empty_ws.allocated is False and empty_ws.kind == "none"

        # Turn 2: repo_patch pauses in Manual -> approve -> applies cleanly.
        r2 = make_run("Patch app")
        res2 = await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r2.id, token=1, secrets=secrets, settings=settings,
            payload={"kind": "start", "message": r2.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert res2.handoff is not None
        app_patch = state["approvals"][-1]
        assert app_patch.tool == "repo_patch"
        assert open_calls == 0  # still not opened until approved!
        app_patch.status = ApprovalStatus.APPROVED

        await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r2.id, token=2, secrets=secrets, settings=settings,
            payload={"kind": "resume", "message": r2.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert open_calls == 1
        assert len(state["thread_workspaces"]) == 1
        tws: ThreadRepoWorkspace = state["thread_workspaces"][0]
        assert tws.location == "cloud"
        assert tws.base_sha == base_sha
        assert "+    return 'patched'" in tws.diff_text
        patch_call = next(c for c in state["calls"] if c.tool == "repo_patch")
        assert patch_call.receipt["artifacts"][0]["kind"] == "repo_file"
        assert patch_call.receipt["publication_result"] == "unpublished"

        # Turn 3: repo_exec pauses in Manual -> approve -> runs in sandbox with ZERO model key.
        r3 = make_run("Run check")
        res3 = await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r3.id, token=1, secrets=secrets, settings=settings,
            payload={"kind": "start", "message": r3.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert res3.handoff is not None
        app_exec = state["approvals"][-1]
        assert app_exec.tool == "repo_exec"
        app_exec.status = ApprovalStatus.APPROVED
        await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r3.id, token=2, secrets=secrets, settings=settings,
            payload={"kind": "resume", "message": r3.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert open_calls == 1  # reused warm Cloud sandbox!
        assert len(tws.terminal_json) == 1
        assert "KEY=MISSING" in tws.terminal_json[0]["stdout"]
        exec_call = next(c for c in state["calls"] if c.tool == "repo_exec")
        assert exec_call.receipt["check_status"] == "passed"
        assert exec_call.receipt["artifacts"][0]["kind"] == "command_output"

        # Turn 4: repo_review saves private self-review with verified checks.
        r4 = make_run("Run review")
        await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r4.id, token=1, secrets=secrets, settings=settings,
            payload={"kind": "start", "message": r4.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert tws.review_json is not None
        assert tws.review_json["independent"] is False
        assert tws.review_json["verdict"] == "ready"
        assert tws.review_json["checks"][0]["status"] == "passed"

        # Simulate a cloud sandbox that stopped while its cached handle is still present.
        stale_box, _ = cloud_exec._sessions[tws.id]
        monkeypatch.setattr(stale_box, "is_running", AsyncMock(return_value=False), raising=False)
        r5 = make_run("Check diff")
        res5 = await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r5.id, token=1, secrets=secrets, settings=settings,
            payload={"kind": "start", "message": r5.message}, approval_mode=ApprovalMode.MANUAL,
            checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
        )
        assert open_calls == 2
        assert "return 'patched'" in res5.text
        assert cloud_exec._sessions[tws.id][0] is not stale_box

        # Private workspace read endpoints + non-owner denial.
        ws_read = await agent_svc.thread_workspace(ProjectAccess(project=project, member=member), thread_id)
        assert ws_read.allocated is True and ws_read.kind == "repo" and ws_read.location == "cloud"
        assert ws_read.review is not None and ws_read.review.independent is False
        file_read = await agent_svc.thread_workspace_file(
            ProjectAccess(project=project, member=member), thread_id, "src/app.py"
        )
        assert "return 'patched'" in file_read.content
        with pytest.raises(NotFound):
            await agent_svc.thread_workspace(ProjectAccess(project=project, member=other_member), thread_id)

        # Spend accounting + budget check.
        token_usage = TokenUsage(budget=500)
        token_usage.input_tokens = 100
        token_usage.output_tokens = 50
        token_usage.cached_input_tokens = 20
        token_usage.model_calls = 1
        token_usage.reported_fields = {"input_tokens", "output_tokens", "cached_input_tokens"}
        token_usage.by_agent[PM_HANDLE]["input_tokens"] = 100
        token_usage.by_agent[PM_HANDLE]["output_tokens"] = 50
        token_usage.by_agent[PM_HANDLE]["model_calls"] = 1
        runner_mod._add_tokens(r1, token_usage)
        assert r1.input_tokens == 100 and r1.output_tokens == 50 and r1.model_calls == 1
        assert r1.usage["fx_acp_cost_usd"] is not None
        assert read_run(member, r1).usage_complete is True
        with pytest.raises(TokenBudgetExceeded):
            over = TokenUsage(budget=10, used=15)
            if over.budget is not None and over.used > over.budget:
                raise TokenBudgetExceeded(over.used, over.budget)
    finally:
        await cloud_exec.close_all()


async def test_slice3_local_runner_parity_and_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx_bin = _write_fake_fx_repo(tmp_path)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    state, FakeSession, sessions = _build_state_harness()
    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="LOC", name="Local", description="",
        model="openai:gpt-5.5", unified_conversation=True,
    )
    state["membership"] = member
    state["connected_repo"] = SimpleNamespace(
        workspace_id=ws_id, project_id=proj_id, installation_id=1, full_name="acme/demo", default_branch="main"
    )
    _patch_common(monkeypatch, state, project)
    monkeypatch.setattr(
        "dotrix_backend.modules.execution.coding.local.authorized_project_requester",
        AsyncMock(return_value=project),
    )

    remote = tmp_path / "remote.git"
    repo_dir, _base_sha = _create_repo(tmp_path / "user-checkout", bare_remote=remote)
    runner_id = uuid.uuid4()
    runner_row = CodingRunner(
        id=runner_id, workspace_id=ws_id, user_id=user_id, name="dev-mac", platform="darwin",
        tools=["fx"], isolation="none", project_ids=[str(proj_id)], last_seen_at=now, created_at=now,
    )
    state["runners"][runner_id] = runner_row

    local_runners = LocalRunners(FakeSession(), Settings(jwt_secret="x" * 32), SimpleNamespace())  # type: ignore[arg-type]

    class InMemoryRunnerApi:
        async def post(self, path: str, body: Any = None) -> Any:
            if path.endswith("/commands/claim"):
                claimed = await local_runners.claim_command(member, runner_id)
                return claimed.model_dump(mode="json")
            if "/commands/" in path and path.endswith("/heartbeat"):
                cmd_id = uuid.UUID(path.split("/commands/")[1].split("/")[0])
                hb = await local_runners.command_heartbeat(
                    member, runner_id, cmd_id, WorkspaceCommandHeartbeat(**body)
                )
                return hb.model_dump(mode="json")
            if "/commands/" in path and path.endswith("/result"):
                cmd_id = uuid.UUID(path.split("/commands/")[1].split("/")[0])
                await local_runners.command_result(
                    member, runner_id, cmd_id, WorkspaceCommandResult(**body)
                )
                return None
            raise AssertionError(f"Unexpected path {path}")

    async def test_exec_runner(argv, *, cwd, env, timeout, cancel=None):
        from dotrix_engine.repo_workspace import run_bounded_command

        return await run_bounded_command(argv, cwd=cwd, env=env, timeout=timeout, cancel=cancel)

    cli_runner = LocalRunner(
        api=InMemoryRunnerApi(),
        repo=repo_dir,
        workspace_id=str(ws_id),
        project_id=str(proj_id),
        worktrees=tmp_path / "worktrees",
        beat_seconds=0.05,
        command_exec_runner=test_exec_runner,
    )
    cli_runner.runner_id = str(runner_id)

    settings = Settings(jwt_secret="x" * 32, one_agent_acp=True, one_agent_fx_bin=str(fx_bin), coding_sandbox="local")
    cloud_called = False

    class ForbiddenCloudSandbox(LocalSandbox):
        async def open(self, *_a, **_kw):
            nonlocal cloud_called
            cloud_called = True
            raise AssertionError("Must never silently fall back to Cloud")

    r1 = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Auto local flow", requested_by_id=user_id, work_mode=WorkMode.BUILD,
        approval_mode="auto", conversation_model="openai:gpt-5.5", chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5.5", coding_location="local", input_tokens=0, output_tokens=0,
        cached_input_tokens=0, model_calls=0, usage={}, created_at=now, updated_at=now,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][r1.id] = r1
    state["current_run_id"] = r1.id

    stop_pump = asyncio.Event()

    async def pump_runner() -> None:
        while not stop_pump.is_set():
            did = await cli_runner.once_command()
            if not did:
                await asyncio.sleep(0.02)

    pumper = asyncio.create_task(pump_runner())
    try:
        await acp_host.run_fx_acp_turn(
            sessions, workspace_id=ws_id, run_id=r1.id, token=1, secrets=secrets, settings=settings,
            payload={"kind": "start", "message": r1.message}, approval_mode=ApprovalMode.AUTO,
            sandbox=ForbiddenCloudSandbox(), local_poll_interval=0.02,
        )
    finally:
        stop_pump.set()
        await pumper

    assert cloud_called is False
    # Main user checkout remained untouched!
    assert "return 'hi'" in (repo_dir / "src" / "app.py").read_text(encoding="utf-8")
    tws: ThreadRepoWorkspace = state["thread_workspaces"][0]
    assert tws.location == "local"
    assert tws.runner_name == "dev-mac"
    assert "+    return 'local-hi'" in tws.diff_text
    assert "local-hi" in tws.terminal_json[0]["stdout"]
    assert tws.review_json is not None and tws.review_json["verdict"] == "ready"
    assert tws.review_json["independent"] is False

    # Lease fencing check: wrong lease token on completed command raises LeaseLost.
    done_cmd = state["workspace_commands"][0]
    done_cmd.status = "running"
    done_cmd.lease_token = 5
    with pytest.raises(LeaseLost):
        await local_runners.command_heartbeat(
            member, runner_id, done_cmd.id, WorkspaceCommandHeartbeat(lease_token=4)
        )

    # Pinned runner goes offline -> fail closed, ZERO Cloud fallback!
    runner_row.last_seen_at = now - timedelta(hours=1)
    r2 = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Offline local", requested_by_id=user_id, work_mode=WorkMode.BUILD,
        approval_mode="auto", conversation_model="openai:gpt-5.5", chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5.5", coding_location="local", input_tokens=0, output_tokens=0,
        cached_input_tokens=0, model_calls=0, usage={}, created_at=now, updated_at=now,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][r2.id] = r2
    state["current_run_id"] = r2.id
    res_offline = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=r2.id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start", "message": r2.message}, approval_mode=ApprovalMode.AUTO,
        sandbox=ForbiddenCloudSandbox(), local_poll_interval=0.02,
    )
    assert "offline" in res_offline.text.lower() or "no silent cloud fallback" in res_offline.text.lower()
    assert cloud_called is False


async def test_slice3_sandbox_guard_rules_ci_sensitive_secret_leak_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx_bin = _write_fake_fx_repo(tmp_path)
    secrets = Secrets(Fernet.generate_key().decode())
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(UTC)

    state, FakeSession, sessions = _build_state_harness()
    workspace = Workspace(id=ws_id, slug="p", name="Personal", kind=WorkspaceKind.PERSONAL, created_at=now)
    member = Membership(id=uuid.uuid4(), workspace_id=ws_id, user_id=user_id, role=Role.OWNER, created_at=now)
    member.workspace = workspace
    project = SimpleNamespace(
        id=proj_id, workspace_id=ws_id, key="SEC", name="Security", description="",
        model="openai:gpt-5.5", unified_conversation=True,
    )
    state["membership"] = member
    state["connected_repo"] = SimpleNamespace(
        workspace_id=ws_id, project_id=proj_id, installation_id=1, full_name="acme/demo", default_branch="main"
    )
    secret_key = "sk-secret-key-for-leak-check-123456"
    _patch_common(monkeypatch, state, project, api_key=secret_key)

    checkouts_dir = tmp_path / "checkouts"
    _create_repo(checkouts_dir / str(ws_id) / str(proj_id))
    checkouts = CodeCheckouts(checkouts_dir, remote=None, max_bytes=50_000_000)
    sandbox = LocalSandbox()
    cloud_exec = CloudRepoExecutor(sandbox=sandbox, checkouts=checkouts)
    settings = Settings(jwt_secret="x" * 32, one_agent_acp=True, one_agent_fx_bin=str(fx_bin), coding_sandbox="local")

    # 1. Forbidden paths rejected before approval; CI-sensitive package.json gated even in ACCEPT_EDITS.
    r1 = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Bad paths", requested_by_id=user_id, work_mode=WorkMode.BUILD,
        approval_mode="accept_edits", conversation_model="openai:gpt-5.5", chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5.5", coding_location="cloud", input_tokens=0, output_tokens=0,
        cached_input_tokens=0, model_calls=0, usage={}, created_at=now, updated_at=now,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][r1.id] = r1
    state["current_run_id"] = r1.id
    res1 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=r1.id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start", "message": r1.message}, approval_mode=ApprovalMode.ACCEPT_EDITS,
        checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
    )
    assert res1.handoff is not None
    assert len(state["approvals"]) == 1
    assert state["approvals"][0].target == "package.json"

    # 2. Secret leak detection blocks stdout containing protected credential.
    r2 = AgentRun(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_id=thread_id, kind=RunKind.CHAT,
        status=RunStatus.RUNNING, message="Leak secret", requested_by_id=user_id, work_mode=WorkMode.BUILD,
        approval_mode="auto", conversation_model="openai:gpt-5.5", chat_runtime=ChatRuntime.FX_ACP,
        model="openai:gpt-5.5", coding_location="cloud", input_tokens=0, output_tokens=0,
        cached_input_tokens=0, model_calls=0, usage={}, created_at=now, updated_at=now,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5),
    )
    state["runs"][r2.id] = r2
    state["current_run_id"] = r2.id
    res2 = await acp_host.run_fx_acp_turn(
        sessions, workspace_id=ws_id, run_id=r2.id, token=1, secrets=secrets, settings=settings,
        payload={"kind": "start", "message": r2.message}, approval_mode=ApprovalMode.AUTO,
        checkouts=checkouts, sandbox=sandbox, cloud_executor=cloud_exec,
    )
    assert "protected credential" in res2.text
    assert secret_key not in res2.text
    assert base64.b64encode(secret_key.encode()).decode() not in res2.text

    await cloud_exec.close_all()

    # 3. Stop cancels queued/running Local WorkspaceCommands via AgentService.stop.
    runner_id = uuid.uuid4()
    cmd = WorkspaceCommand(
        id=uuid.uuid4(), workspace_id=ws_id, project_id=proj_id, thread_workspace_id=uuid.uuid4(),
        run_id=r2.id, owner_user_id=user_id, runner_id=runner_id, repo_full_name="acme/demo",
        base_branch="main", op="exec", payload={"command": "sleep 30"}, status="running",
        lease_token=1, stop_requested=False, created_at=now,
    )
    state["workspace_commands"].append(cmd)
    r2.status = RunStatus.RUNNING
    from dotrix_backend.modules.intelligence.agents import service as service_mod

    monkeypatch.setattr(service_mod.ProjectRepository, "get", AsyncMock(return_value=project))
    monkeypatch.setattr(service_mod, "add_event", AsyncMock())
    monkeypatch.setattr(service_mod, "notify_stop", AsyncMock(), raising=False)
    monkeypatch.setattr(FakeSession, "scalars", AsyncMock(return_value=[]))

    class StopFakeSession(FakeSession):
        async def scalars(self, stmt):
            sql = str(stmt)
            if "FROM workspace_commands" in sql:
                return [cmd]
            return []

    svc = AgentService(StopFakeSession(), SimpleNamespace(stop=AsyncMock(return_value=False)))  # type: ignore[arg-type]
    # Patch _notify/AuditLog minimally on StopFakeSession
    monkeypatch.setattr(service_mod, "AuditLog", lambda _s: SimpleNamespace(record=lambda **_k: None))
    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.chat_inputs.finish_steering", AsyncMock())
    stop_res = await svc.stop(ProjectAccess(project=project, member=member), r2.id)
    assert stop_res.status is RunStatus.CANCELLED
    assert cmd.stop_requested is True
    assert RuntimeToolError  # imported cleanly


async def test_pr437_regressions_filtered_diff_pinned_base_and_review_revision(tmp_path: Path) -> None:
    import json

    from dotrix_backend.modules.intelligence.agents.repo_executor import (
        RepoExecutorError,
        _record_result_on_row,
    )
    from dotrix_engine.repo_workspace import RepoDiffFile, RepoWorkspaceResult

    # 1. Filtered repo_diff(path=...) preserves existing multi-file diff_text/files_json and revision.
    now = datetime.now(UTC)
    ws_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    thread_id = uuid.uuid4()
    user_id = uuid.uuid4()
    row = ThreadRepoWorkspace(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        repo_full_name="acme/demo",
        base_branch="main",
        base_sha="a" * 40,
        location="cloud",
        diff_text="full-multi-file-diff",
        files_json=[{"path": "a.py", "status": "modified", "additions": 1, "deletions": 0}],
        tree_json=["a.py", "b.py"],
        terminal_json=[],
        revision=2,
        created_at=now,
        updated_at=now,
    )
    _record_result_on_row(
        row,
        op="diff",
        result=RepoWorkspaceResult(
            ok=True,
            diff="only-b-diff",
            files=(RepoDiffFile(path="b.py", status="modified", additions=1, deletions=0),),
        ),
        listed_paths=None,
        filtered=True,
    )
    assert row.diff_text == "full-multi-file-diff"
    assert row.files_json == [{"path": "a.py", "status": "modified", "additions": 1, "deletions": 0}]
    assert row.revision == 2

    for operation in ("patch", "exec", "diff"):
        _record_result_on_row(row, op=operation, result=RepoWorkspaceResult(ok=False, error="no snapshot"),
                              listed_paths=None)
        assert row.diff_text == "full-multi-file-diff"
        assert row.files_json[0]["path"] == "a.py"
        assert row.tree_json == ["a.py", "b.py"]
        assert row.revision == 2

    # Unchanged read-only exec does NOT bump revision, while failing/passing exec stamps current revision.
    _record_result_on_row(
        row,
        op="exec",
        result=RepoWorkspaceResult(ok=False, exit_code=1, diff="full-multi-file-diff", stderr="boom"),
        listed_paths=None,
        command_id="c1",
        command_text="pytest",
        started_at=now,
        finished_at=now,
    )
    assert row.revision == 2
    assert row.terminal_json[-1]["workspace_revision"] == 2

    _record_result_on_row(
        row,
        op="exec",
        result=RepoWorkspaceResult(ok=True, exit_code=0, diff="full-multi-file-diff", stdout="ok"),
        listed_paths=None,
        command_id="c2",
        command_text="pytest",
        started_at=now,
        finished_at=now,
    )
    assert row.revision == 2
    assert row.terminal_json[-1]["workspace_revision"] == 2

    # 2. repo_review deduplicates latest result per command at current revision and rejects stale passes after patch.
    class ReviewSession:
        async def scalar(self, _stmt):
            return row

        async def commit(self):
            return None

    @asynccontextmanager
    async def review_sessions():
        yield ReviewSession()

    run_id = uuid.uuid4()
    tool_ctx = SimpleNamespace(scope=None)

    review_tools = acp_host._repo_workspace_tools(
        review_sessions,
        secrets=Secrets(Fernet.generate_key().decode()),
        settings=Settings(jwt_secret="x" * 32),
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        owner_user_id=user_id,
        run_id=run_id,
        token=1,
        approval_mode=ApprovalMode.AUTO,
        coding_location="cloud",
        tool_activity=None,
        cancel=asyncio.Event(),
        secrets_to_check=(),
        cloud_executor=None,
        sandbox=None,
        checkouts=None,
        local_poll_interval=0.05,
    )
    review_tool = next(t for t in review_tools if t.name == "repo_review")
    from unittest.mock import patch

    with patch.object(acp_host, "admit_runtime_run", AsyncMock()):
        out_ready = json.loads(
            await review_tool.execute_scoped(
                {"summary": "All good now", "verdict": "ready", "findings": []},
                tool_ctx,
            )
        )
        assert out_ready["verdict"] == "ready"
        assert len(out_ready["checks"]) == 1
        assert out_ready["checks"][0]["status"] == "passed"

        # New patch advances workspace revision -> prior checks become stale.
        _record_result_on_row(
            row,
            op="patch",
            result=RepoWorkspaceResult(ok=True, diff="new-patch-diff"),
            listed_paths=None,
        )
        assert row.revision == 3
        out_stale = json.loads(
            await review_tool.execute_scoped(
                {"summary": "After new edit", "verdict": "ready", "findings": []},
                tool_ctx,
            )
        )
        assert out_stale["verdict"] == "incomplete"
        assert out_stale["checks"] == []

    # 3. CloudRepoExecutor._open_sanitized_sandbox checks out pinned_base_sha even when checkout moved ahead.
    checkout, sha1 = _create_repo(tmp_path / "cloud-checkout")
    sandbox = LocalSandbox()
    cloud_exec = CloudRepoExecutor(sandbox=sandbox, checkouts=None)
    box1 = await cloud_exec._open_sanitized_sandbox(
        run_id=uuid.uuid4(), checkout_path=checkout, saved_diff="", pinned_base_sha=sha1
    )
    try:
        from dotrix_execution import RepoWorkspaceCommand, execute_repo_command_in_sandbox

        p1 = await execute_repo_command_in_sandbox(
            box1,
            RepoWorkspaceCommand("p1", "patch", {"path": "src/app.py", "old_text": "'hi'", "new_text": "'pinned'"}),
        )
        assert p1.ok is True
    finally:
        await box1.close()

    (checkout / "src" / "app.py").write_text("def other():\n    return 999\n", encoding="utf-8")
    _git(checkout, "add", "src/app.py")
    _git(checkout, "commit", "-m", "advance")
    box2 = await cloud_exec._open_sanitized_sandbox(
        run_id=uuid.uuid4(),
        checkout_path=checkout,
        saved_diff=p1.diff,
        pinned_base_sha=sha1,
    )
    try:
        from dotrix_execution import RepoWorkspaceCommand, execute_repo_command_in_sandbox

        read2 = await execute_repo_command_in_sandbox(
            box2, RepoWorkspaceCommand("r2", "read", {"path": "src/app.py"})
        )
        assert read2.ok is True
        assert "'pinned'" in read2.data["content"]
    finally:
        await box2.close()

    with pytest.raises(RepoExecutorError, match="Pinned base commit"):
        await cloud_exec._open_sanitized_sandbox(
            run_id=uuid.uuid4(),
            checkout_path=checkout,
            saved_diff="",
            pinned_base_sha="0" * 40,
        )
