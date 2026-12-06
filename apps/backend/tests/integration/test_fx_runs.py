"""Integration tests for PR B2: non-interactive, specialist, pipeline, briefing, and workspace fx runs."""
from __future__ import annotations

import asyncio
import itertools
import json
import shutil
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from uuid_utils.compat import uuid7

from apps.backend.tests.integration.test_runtime_tools import (
    nova_pilot_world,  # noqa: F401  (pytest fixture)
)
from dotrix_backend.core.email import get_email_sender
from dotrix_backend.core.errors import Conflict, Forbidden
from dotrix_backend.core.jobs import InlineJobs, JobContext
from dotrix_backend.core.security import create_access_token
from dotrix_backend.core.storage import get_storage, optional_storage
from dotrix_backend.jobs import JOBS
from dotrix_backend.main import create_app
from dotrix_backend.modules.intelligence.agents import fx_pilot
from dotrix_backend.modules.intelligence.agents.models import (
    AgentApproval,
    AgentRun,
    ChatRuntime,
    RunKind,
    RunStatus,
)
from dotrix_backend.modules.intelligence.agents.runner import AgentRunner
from dotrix_backend.modules.knowledge.models import KnowledgeFile, KnowledgeVersion
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role


def _has_fx() -> bool:
    from dotrix_engine.runtimes.fx import _HOST

    return bool(shutil.which("node")) and (_HOST / "node_modules" / "libfx").is_dir()


pytestmark = pytest.mark.skipif(not _has_fx(), reason="Install the optional fx host to exercise the real libfx runtime")


@contextmanager
def chat_server(respond):
    """Multi-step OpenAI-compatible SSE server driven by `respond(request)`."""
    calls = itertools.count(1)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            outcome = respond(request)
            if outcome[0] == "call":
                _, tool_name, tool_args = outcome
                delta = {"role": "assistant", "tool_calls": [{
                    "index": 0, "id": f"call-{next(calls)}", "type": "function",
                    "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
                }]}
                finish = "tool_calls"
            else:
                _, text = outcome
                delta, finish = {"role": "assistant", "content": text}, "stop"
            base = {"id": "test", "object": "chat.completion.chunk", "created": 1, "model": request["model"]}
            chunks = [{**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                      {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                       "usage": {"prompt_tokens": 1, "completion_tokens": 1}}]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
async def fx(nova_pilot_world, db_client, outbox, storage, checkouts):  # noqa: F811
    """Inline test app with production `settings_model_factory` so service.py auto-routes to fx."""
    existing, sessions, secrets = nova_pilot_world
    settings = db_client._transport.app.state.settings.model_copy(
        update={"default_model": "openai:test-model", "models": ["openai:test-model", "google_genai:gemini-3.8-flash"]},
    )
    app = create_app(settings)
    app.state.sessionmaker, app.state.secrets, app.state.checkouts = sessions, secrets, checkouts
    app.dependency_overrides[get_email_sender] = lambda: outbox
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[optional_storage] = lambda: storage

    app.state.runner = runner = AgentRunner(
        session_factory=sessions,
        inline=True, checkouts=checkouts, secrets=secrets, settings=settings,
    )
    app.state.jobs = InlineJobs(JobContext(sessions, settings, outbox, storage, checkouts=checkouts, runner=runner), JOBS)
    runner.jobs = app.state.jobs
    token = create_access_token(existing.requested_by_id, secret=settings.jwt_secret.get_secret_value(),
                                issuer=settings.jwt_issuer, ttl=timedelta(minutes=10))
    headers = {"Authorization": f"Bearer {token}"}
    ws_base = f"/v1/workspaces/{existing.workspace_id}"
    proj_base = f"{ws_base}/projects/{existing.project_id}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield SimpleNamespace(
            client=client, ws_base=ws_base, proj_base=proj_base, base=f"{proj_base}/agent",
            headers=headers, sessions=sessions, secrets=secrets, existing=existing, runner=runner,
        )


def _sys_prompt(request: dict[str, Any]) -> str:
    return "\n".join(str(m.get("content", "")) for m in request["messages"] if m.get("role") == "system")


def _tool_msgs(request: dict[str, Any]) -> list[dict[str, Any]]:
    return [m for m in request["messages"] if m.get("role") == "tool"]


async def test_fx_nova_answers_directly_with_layered_rules(fx, monkeypatch):
    for path, content in (
        (f"{fx.ws_base}/rules/base", "Workspace baseline."),
        (f"{fx.ws_base}/rules/project-manager", "Nova-specific rules."),
    ):
        saved = await fx.client.put(path, headers=fx.headers, json={"content": content, "base_version": 0})
        assert saved.status_code == 200, saved.text
    written = await fx.client.put(f"{fx.proj_base}/knowledge/files/agent-rules/base.md", headers=fx.headers,
                                  json={"content": "Project-specific rules.", "base_version": 0})
    assert written.status_code == 200, written.text
    requests = []

    def respond(request):
        requests.append(request)
        return ("text", "The project runs on FastAPI and Postgres.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        response = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "What stack does this project use?", "work_mode": "discuss",
        })
    assert response.status_code == 202, response.text
    run = response.json()
    assert run["chat_runtime"] == "fx" and run["status"] == "completed" and not run["approvals"], run
    assert "FastAPI and Postgres" in run["reply"]
    [request] = requests
    assert not _tool_msgs(request)
    prompt = _sys_prompt(request)
    assert prompt.index("Workspace baseline.") < prompt.index("Project-specific rules.")
    assert prompt.index("Project-specific rules.") < prompt.index("Nova-specific rules.")
    tasks = await fx.client.get(f"{fx.base}/runs/{run['id']}/tasks", headers=fx.headers)
    assert tasks.status_code == 200 and tasks.json() == [], tasks.text


async def test_fx_build_passes_trusted_call_id_to_standalone_kai_handoff(fx, monkeypatch):
    seen = []
    observed = []

    async def spawn(ctx, ask, *, call_id=None):
        seen.append((ctx.run_id, ask.objective, ask.issue_key, call_id))
        return {"said": "Private draft waiting for approval"}

    def respond(request):
        messages = _tool_msgs(request)
        if messages:
            observed.extend(m["content"] for m in messages)
            return ("text", "The handoff was handled.")
        return ("call", "spawn_coding", {"objective": "Create a private smoke-test note", "location": "cloud"})

    monkeypatch.setattr("dotrix_backend.modules.intelligence.agents.spawn.spawn_coding", spawn)
    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        response = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Build a private smoke-test note", "work_mode": "build", "coding_location": "cloud",
        })
    assert response.status_code == 202, response.text
    run = response.json()
    assert run["status"] == "completed", run
    [(run_id, objective, issue_key, call_id)] = seen
    assert str(run_id) == run["id"] and objective == "Create a private smoke-test note" and issue_key is None
    assert call_id and ":" in call_id  # durable key from the FX host, not a model argument
    assert any("Private draft waiting for approval" in msg for msg in observed)


async def test_fx_chat_can_switch_model_without_starting_another_thread(fx, monkeypatch):
    settings = fx.client._transport.app.state.settings
    settings.models = [*settings.models, "openai:second-test-model"]
    requests = []

    def respond(request):
        requests.append(request)
        return ("text", "A reply from the fake endpoint.")

    async def send(message, **extra):
        response = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={"message": message, **extra})
        assert response.status_code == 202, response.text
        run = response.json()
        assert run["status"] == "completed", run
        return run

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        first = await send("Remember project context: the launch is in April.", model="openai:test-model")
        thread = first["thread_id"]
        switched = await send("Switch model and continue.", thread_id=thread, model="openai:second-test-model")
        last = await send("Use the chosen model again.", thread_id=thread)
        unconnected = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Do not send this", "thread_id": thread, "model": "google_genai:gemini-3.8-flash",
        })
    assert unconnected.status_code == 422
    assert first["thread_id"] == switched["thread_id"] == last["thread_id"]
    assert [request["model"] for request in requests] == ["test-model", "second-test-model", "second-test-model"]
    assert "the launch is in April" in str(requests[1]["messages"])


async def test_fx_delegation_runs_specialist_child_on_fx(fx, monkeypatch):
    def respond(request: dict[str, Any]):
        sys = _sys_prompt(request)
        tools_seen = _tool_msgs(request)
        if "submit_specialist_result" in sys:
            if len(tools_seen) == 0:
                return ("call", "read_file", {"file_path": "/dotrix/research/runtime.md"})
            if len(tools_seen) == 1:
                assert "Private project evidence" in tools_seen[0]["content"]
                return ("call", "submit_specialist_result", {
                    "summary": "Verified runtime evidence", "status": "completed",
                    "evidence": ["/dotrix/research/runtime.md"],
                })
            return ("text", "Specialist verified the runtime evidence.")
        if len(tools_seen) == 0:
            return ("call", "delegate_tasks", {"tasks": [{
                "key": "r1", "agent": "research", "brief": "Read research/runtime.md",
                "expected_result": "Evidence summary",
            }]})
        assert "Verified runtime evidence" in tools_seen[-1]["content"]
        return ("text", "Nova confirms: Verified runtime evidence.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        res = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Have research check runtime.md", "work_mode": "discuss",
        })
    assert res.status_code == 202, res.text
    root = res.json()
    assert root["chat_runtime"] == "fx" and root["status"] == "completed"
    assert "Verified runtime evidence" in root["reply"]
    tasks = (await fx.client.get(f"{fx.base}/runs/{root['id']}/tasks", headers=fx.headers)).json()
    assert len(tasks) == 1
    assert tasks[0]["agent"] == "research" and tasks[0]["status"] == "completed"
    assert tasks[0]["task_result"]["summary"] == "Verified runtime evidence"
    async with fx.sessions() as session:
        child = await session.get(AgentRun, uuid.UUID(tasks[0]["id"]))
        assert child is not None and child.chat_runtime.value == "fx"


async def test_fx_mutating_specialist_child_approvals_and_role_attribution(fx, monkeypatch):
    def respond(request: dict[str, Any]):
        sys = _sys_prompt(request)
        tools_seen = _tool_msgs(request)
        if "submit_specialist_result" in sys:
            if len(tools_seen) == 0:
                return ("call", "write_file", {
                    "file_path": "/dotrix/docs/guide.md", "content": "# Guide\n\nApproved.\n",
                })
            if len(tools_seen) == 1:
                return ("call", "submit_specialist_result", {
                    "summary": "Wrote docs/guide.md", "status": "completed",
                })
            return ("text", "Documentation updated guide.md.")
        if len(tools_seen) == 0:
            return ("call", "delegate_tasks", {"tasks": [{
                "key": "d1", "agent": "documentation", "brief": "Create docs/guide.md",
                "expected_result": "Guide created", "changes_project": True,
            }]})
        assert "Wrote docs/guide.md" in tools_seen[-1]["content"]
        return ("text", "Nova confirms guide.md was written.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        res = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Have documentation write docs/guide.md", "work_mode": "build",
        })
        assert res.status_code == 202, res.text
        root = res.json()
        assert root["status"] == "waiting_children" and root["chat_runtime"] == "fx"
        [child] = (await fx.client.get(f"{fx.base}/runs/{root['id']}/tasks", headers=fx.headers)).json()
        assert child["status"] == "awaiting_approval"
        child_detail = (await fx.client.get(f"{fx.base}/runs/{child['id']}", headers=fx.headers)).json()
        [approval] = child_detail["approvals"]
        assert approval["tool"] == "write_file" and approval["agent"] == "documentation"
        notes = (await fx.client.get(f"{fx.ws_base}/notifications", params={"kind": "approval"},
                                     headers=fx.headers)).json()
        [note] = [n for n in notes if n["run_id"] == child["id"]]
        assert note["thread_id"] == root["thread_id"] and note["actor_agent"] == "documentation"
        assert not note["resolved"], note
        counts = (await fx.client.get(f"{fx.ws_base}/notifications/counts", headers=fx.headers)).json()
        assert counts["by_kind"]["approval"] == 1
        read = await fx.client.post(f"{fx.ws_base}/notifications/read", headers=fx.headers, json={"ids": [note["id"]]})
        assert read.json()["by_kind"]["approval"] == 1

        decided = await fx.client.post(f"{fx.base}/runs/{child['id']}/decisions", headers=fx.headers, json={
            "decisions": [{"approval_id": approval["id"], "decision": "approve"}],
        })
        assert decided.status_code == 200, decided.text
        notes = (await fx.client.get(f"{fx.ws_base}/notifications", params={"kind": "approval"},
                                     headers=fx.headers)).json()
        assert next(n for n in notes if n["id"] == note["id"])["resolved"]
        counts = (await fx.client.get(f"{fx.ws_base}/notifications/counts", headers=fx.headers)).json()
        assert counts["by_kind"]["approval"] == 0

    finished_root = (await fx.client.get(f"{fx.base}/runs/{root['id']}", headers=fx.headers)).json()
    assert finished_root["status"] == "completed" and "guide.md" in finished_root["reply"]
    async with fx.sessions() as session:
        doc = await session.scalar(select(KnowledgeFile).where(
            KnowledgeFile.project_id == fx.existing.project_id, KnowledgeFile.path == "docs/guide.md",
        ))
        assert doc is not None and "# Guide" in doc.content
        version = await session.scalar(select(KnowledgeVersion).where(KnowledgeVersion.file_id == doc.id))
        assert version is not None and version.agent == "documentation"


async def test_fx_briefing_runs_without_tools_on_fx(fx, monkeypatch):
    seen_requests: list[dict[str, Any]] = []

    def respond(request: dict[str, Any]):
        seen_requests.append(request)
        return ("text", "Briefing: everything is green.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        res = await fx.client.post(f"{fx.base}/briefing", headers=fx.headers)
    assert res.status_code == 202, res.text
    run = res.json()
    assert run["chat_runtime"] == "fx" and run["kind"] == "briefing" and run["status"] == "completed"
    assert "Briefing: everything is green." in run["reply"]
    assert seen_requests and not seen_requests[0].get("tools")


async def test_fx_reviewer_pipeline_reports_stages_and_findings(fx, monkeypatch):
    issue = await fx.client.post(f"{fx.proj_base}/issues", headers=fx.headers, json={
        "title": "Verify fx pipeline", "type": "task", "priority": "medium",
    })
    assert issue.status_code == 201, issue.text
    key = issue.json()["key"]

    def respond(request: dict[str, Any]):
        tools_seen = _tool_msgs(request)
        if len(tools_seen) == 0:
            return ("call", "stage", {"current": "issue"})
        if len(tools_seen) == 1:
            return ("call", "submit_result", {"items": [{
                "severity": "high", "title": "Missing verification",
                "detail": "No tests added.", "refs": [key], "suggested_fix": "Add integration test",
            }]})
        return ("text", f"Reviewed {key}: Missing verification.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        res = await fx.client.post(f"{fx.base}/issues/{key}/review", headers=fx.headers)
    assert res.status_code == 202, res.text
    run = res.json()
    assert run["chat_runtime"] == "fx" and run["status"] == "completed" and run["agent"] == "reviewer"
    assert run["outputs"] and run["outputs"][0]["kind"] == "finding"
    assert run["outputs"][0]["items"][0]["data"]["title"] == "Missing verification"


async def test_fx_direct_specialist_and_checkpoint_steer(fx, monkeypatch):
    def respond(request: dict[str, Any]):
        tools_seen = _tool_msgs(request)
        if len(tools_seen) == 0:
            return ("call", "checkpoint", {
                "summary": "Initial plan ready", "plan": ["Check cache", "Write summary"],
            })
        return ("text", f"Followed steer: {tools_seen[-1]['content']}")

    created = await fx.client.post(f"{fx.proj_base}/automations", headers=fx.headers, json={
        "name": "Research check", "agent": "research",
        "instructions": "Research caching options", "schedule_hour": 0,
    })
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        ran = await fx.client.post(f"{fx.proj_base}/automations/{auto_id}/run", headers=fx.headers)
        assert ran.status_code == 200, ran.text
        run = (await fx.client.get(f"{fx.base}/runs/{ran.json()['last_run_id']}", headers=fx.headers)).json()
        assert run["chat_runtime"] == "fx" and run["agent"] == "research" and run["status"] == "awaiting_approval"
        [approval] = run["approvals"]
        assert approval["tool"] == "checkpoint" and approval["agent"] == "research"

        decided = await fx.client.post(f"{fx.base}/runs/{run['id']}/decisions", headers=fx.headers, json={
            "decisions": [{"approval_id": approval["id"], "decision": "steer", "reason": "Focus on Redis only"}],
        })
        assert decided.status_code == 200, decided.text

    done = (await fx.client.get(f"{fx.base}/runs/{run['id']}", headers=fx.headers)).json()
    assert done["status"] == "completed" and "Focus on Redis only" in done["reply"]
    async with fx.sessions() as session:
        saved_approval = await session.get(AgentApproval, uuid.UUID(approval["id"]))
        assert saved_approval is not None

    # Direct specialist run with no work mode (`agent="product"`, `work_mode=None`).
    prod_created = await fx.client.post(f"{fx.proj_base}/automations", headers=fx.headers, json={
        "name": "Product summary", "agent": "product",
        "instructions": "Draft spec summary", "schedule_hour": 0,
    })
    assert prod_created.status_code == 201, prod_created.text
    prod_auto_id = prod_created.json()["id"]
    with chat_server(lambda _req: ("text", "Product overview ready.")) as prod_url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", prod_url)
        prod_ran = await fx.client.post(f"{fx.proj_base}/automations/{prod_auto_id}/run", headers=fx.headers)
    assert prod_ran.status_code == 200, prod_ran.text
    prod = (await fx.client.get(f"{fx.base}/runs/{prod_ran.json()['last_run_id']}", headers=fx.headers)).json()
    assert prod["chat_runtime"] == "fx" and prod["agent"] == "product" and prod["status"] == "completed"
    assert "Product overview ready." in prod["reply"]


async def test_fx_pipeline_persists_outputs_before_approval_handoff(fx, monkeypatch):
    def respond(request: dict[str, Any]):
        tools_seen = _tool_msgs(request)
        if len(tools_seen) == 0:
            return ("call", "submit_result", {"items": [{
                "path": "requirements/feature.md", "summary": "Feature spec ready", "stories": [],
            }]})
        if len(tools_seen) == 1:
            return ("call", "write_file", {
                "file_path": "/dotrix/requirements/feature.md", "content": "# Feature\n\nSpec body.\n",
            })
        return ("text", "Spec recorded and written.")

    created = await fx.client.post(f"{fx.proj_base}/automations", headers=fx.headers, json={
        "name": "Spec writer", "agent": "product",
        "instructions": "Spec and write requirements/feature.md", "schedule_hour": 0, "unattended": False,
    })
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        ran = await fx.client.post(f"{fx.proj_base}/automations/{auto_id}/run", headers=fx.headers)
        assert ran.status_code == 200, ran.text
        paused = (await fx.client.get(f"{fx.base}/runs/{ran.json()['last_run_id']}", headers=fx.headers)).json()
        assert paused["chat_runtime"] == "fx" and paused["agent"] == "product" and paused["status"] == "awaiting_approval"
        assert len(paused["outputs"]) == 1 and paused["outputs"][0]["kind"] == "spec"
        [approval] = paused["approvals"]
        assert approval["tool"] == "write_file" and approval["agent"] == "product"

        decided = await fx.client.post(f"{fx.base}/runs/{paused['id']}/decisions", headers=fx.headers, json={
            "decisions": [{"approval_id": approval["id"], "decision": "approve"}],
        })
        assert decided.status_code == 200, decided.text

    done = (await fx.client.get(f"{fx.base}/runs/{paused['id']}", headers=fx.headers)).json()
    assert done["status"] == "completed"
    assert len(done["outputs"]) == 1 and done["outputs"][0]["items"][0]["data"]["summary"] == "Feature spec ready"


async def test_fx_automation_runs_on_fx_and_excludes_personal_preferences(fx, monkeypatch):
    created = await fx.client.post(f"{fx.proj_base}/automations", headers=fx.headers, json={
        "name": "Daily doc check", "agent": "auto",
        "instructions": "Summarize recent docs", "schedule_hour": 0,
    })
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]
    seen_prompts: list[str] = []

    def respond(request: dict[str, Any]):
        seen_prompts.append(_sys_prompt(request))
        return ("text", "Automation complete.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        ran = await fx.client.post(f"{fx.proj_base}/automations/{auto_id}/run", headers=fx.headers)
    assert ran.status_code == 200, ran.text
    run_id = ran.json()["last_run_id"]
    run = (await fx.client.get(f"{fx.base}/runs/{run_id}", headers=fx.headers)).json()
    assert run["chat_runtime"] == "fx" and run["status"] == "completed"
    assert seen_prompts and "Use concise numbered answers." not in seen_prompts[0]


async def test_fx_workspace_cross_project_chat_reads_only_and_fails_closed_on_revocation(fx, monkeypatch):
    second_project = (await fx.client.post(
        f"{fx.ws_base}/projects", headers=fx.headers, json={"key": "FXS", "name": "Second"},
    )).json()
    put_res = await fx.client.put(
        f"{fx.ws_base}/projects/{second_project['id']}/knowledge/files/requirements/spec.md",
        headers=fx.headers, json={"content": "# Spec\n\nCross-project note.\n", "base_version": 0},
    )
    assert put_res.status_code == 200, put_res.text

    exposed_names: set[str] = set()

    def respond(request: dict[str, Any]):
        nonlocal exposed_names
        exposed_names = {t["function"]["name"] for t in request.get("tools", [])}
        tools_seen = _tool_msgs(request)
        if len(tools_seen) == 0:
            return ("call", "read_file", {"file_path": "/dotrix/FXS/requirements/spec.md"})
        if len(tools_seen) == 1:
            assert "Cross-project note." in tools_seen[0]["content"]
            return ("call", "list_issues", {"project": "FXT"})
        return ("text", "Cross-project summary complete.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        res = await fx.client.post(f"{fx.ws_base}/conversations/runs", headers=fx.headers, json={
            "message": "Summarize both projects",
            "project_ids": [str(fx.existing.project_id), second_project["id"]],
        })
    assert res.status_code == 202, res.text
    run = res.json()
    assert run["chat_runtime"] == "fx" and run["status"] == "completed"
    assert "Cross-project summary complete." in run["reply"]
    assert {"read_file", "ls", "glob", "grep", "list_issues", "get_issue", "search_knowledge"} <= exposed_names
    assert not (exposed_names & {"write_file", "edit_file", "create_issue", "update_issue", "delegate_tasks"})

    # Revoke membership mid-turn on run_fx_workspace_turn and confirm it fails closed.
    now = datetime.now(UTC)
    ws_run = AgentRun(
        id=uuid7(), workspace_id=fx.existing.workspace_id, project_id=None,
        project_ids=[fx.existing.project_id], thread_id=uuid7(), kind=RunKind.CHAT,
        status=RunStatus.RUNNING, source="user", message="Check projects",
        conversation_model="openai:test-model", model="openai:test-model",
        chat_runtime=ChatRuntime.FX, requested_by_id=fx.existing.requested_by_id,
        lease_token=1, lease_expires_at=now + timedelta(minutes=5), created_at=now, updated_at=now,
    )
    async with fx.sessions() as session:
        session.add(ws_run)
        await session.commit()

    started, gate = threading.Event(), threading.Event()

    def gated_respond(request: dict[str, Any]):
        started.set()
        gate.wait(timeout=15)
        return ("text", "Should not leak")

    with chat_server(gated_respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        task = asyncio.create_task(fx_pilot.run_fx_workspace_turn(
            fx.sessions, workspace_id=fx.existing.workspace_id,
            run_id=ws_run.id, token=1, secrets=fx.secrets,
        ))
        try:
            # Cancelling to_thread alone does not release the waiting executor thread.
            if not await asyncio.to_thread(started.wait, 15):
                if task.done():
                    await task  # preserve the runtime's original startup error
                pytest.fail("The FX model request did not start")
            async with fx.sessions() as session:
                await session.execute(
                    update(Membership)
                    .where(Membership.workspace_id == fx.existing.workspace_id,
                           Membership.user_id == fx.existing.requested_by_id)
                    .values(role=Role.GUEST)
                )
                await session.commit()
            gate.set()
            with pytest.raises((Forbidden, Conflict)):
                await asyncio.wait_for(task, 30)
        finally:
            gate.set()
            if not task.done():
                task.cancel()


async def test_google_genai_routes_to_fx_and_handles_tool_calls(fx, monkeypatch):
    from dotrix_backend.modules.intelligence.model_keys.models import UserModelKey

    async with fx.sessions() as session:
        session.add(UserModelKey(
            user_id=fx.existing.requested_by_id,
            provider="google_genai",
            encrypted=fx.secrets.encrypt("google-test-key"),
            last4="-key",
        ))
        await session.commit()

    def respond(request: dict[str, Any]):
        tools_seen = _tool_msgs(request)
        if len(tools_seen) == 0:
            return ("call", "read_file", {"file_path": "/dotrix/research/runtime.md"})
        return ("text", "Gemini on fx read the project file.")

    with chat_server(respond) as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "google_genai", url)
        res = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Read research/runtime.md via Gemini",
            "model": "google_genai:gemini-3.8-flash",
            "work_mode": "discuss",
        })
    assert res.status_code == 202, res.text
    run = res.json()
    assert run["chat_runtime"] == "fx" and run["model"] == "google_genai:gemini-3.8-flash"
    assert run["status"] == "completed" and "Gemini on fx read the project file." in run["reply"]


async def test_historical_deepagents_threads_remain_readable_and_refuse_continuation(fx):
    now = datetime.now(UTC)
    project_thread, ws_thread = uuid7(), uuid7()
    async with fx.sessions() as session:
        session.add_all([
            AgentRun(
                id=uuid7(), workspace_id=fx.existing.workspace_id, project_id=fx.existing.project_id,
                thread_id=project_thread, kind=RunKind.CHAT, status=RunStatus.COMPLETED,
                source="user", message="Legacy project turn", reply="Legacy project answer.",
                work_mode="discuss", conversation_model="openai:test-model", model="openai:test-model",
                chat_runtime=ChatRuntime.DEEPAGENTS, requested_by_id=fx.existing.requested_by_id,
                created_at=now, updated_at=now, finished_at=now,
            ),
            AgentRun(
                id=uuid7(), workspace_id=fx.existing.workspace_id, project_id=None,
                project_ids=[fx.existing.project_id], thread_id=ws_thread, kind=RunKind.CHAT,
                status=RunStatus.COMPLETED, source="user", message="Legacy workspace turn",
                reply="Legacy workspace answer.", conversation_model="openai:test-model",
                model="openai:test-model", chat_runtime=ChatRuntime.DEEPAGENTS,
                requested_by_id=fx.existing.requested_by_id,
                created_at=now, updated_at=now, finished_at=now,
            ),
        ])
        await session.commit()

    listed = await fx.client.get(f"{fx.base}/runs?thread_id={project_thread}", headers=fx.headers)
    assert listed.status_code == 200 and listed.json()[0]["reply"] == "Legacy project answer."

    blocked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
        "message": "Continue legacy thread", "thread_id": str(project_thread),
    })
    assert blocked.status_code == 422 and "start a new conversation" in blocked.text.lower()

    ws_listed = await fx.client.get(f"{fx.ws_base}/conversations/runs?thread_id={ws_thread}", headers=fx.headers)
    assert ws_listed.status_code == 200 and ws_listed.json()[0]["reply"] == "Legacy workspace answer."

    ws_blocked = await fx.client.post(f"{fx.ws_base}/conversations/runs", headers=fx.headers, json={
        "message": "Continue legacy ws thread", "thread_id": str(ws_thread),
    })
    assert ws_blocked.status_code == 422 and "start a new conversation" in ws_blocked.text.lower()
