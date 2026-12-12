"""fx chat changes the project through the platform's approvals, once, and recovers a cut-off turn.

These use the real libfx host, real Postgres on separate connections, and a local fake model.
"""
import asyncio
import json
import os
import shutil
import threading
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from apps.backend.tests.integration.test_runtime_tools import (
    nova_pilot_world,  # noqa: F401  (a fixture)
)
from dotrix_backend.core.email import get_email_sender
from dotrix_backend.core.jobs import InlineJobs, JobContext
from dotrix_backend.core.security import create_access_token
from dotrix_backend.core.storage import get_storage, optional_storage
from dotrix_backend.jobs import JOBS
from dotrix_backend.main import create_app
from dotrix_backend.modules.execution.service import expire_agent_leases
from dotrix_backend.modules.governance.audit.models import AuditEvent
from dotrix_backend.modules.intelligence.agents import fx_pilot
from dotrix_backend.modules.intelligence.agents.fx_tools import (
    CUT_OFF,
    approval_key,
    call_key,
    fx_change_tools,
)
from dotrix_backend.modules.intelligence.agents.models import (
    AgentApproval,
    AgentRun,
    AgentRuntimeCall,
    ConversationPlan,
    RunStatus,
)
from dotrix_backend.modules.intelligence.agents.runner import AgentRunner
from dotrix_backend.modules.intelligence.agents.runtime_tools import RuntimeRunScope
from dotrix_backend.modules.intelligence.agents.unattended import Unattended
from dotrix_backend.modules.intelligence.model_keys.models import UserModelKey
from dotrix_backend.modules.knowledge.models import KnowledgeFile
from dotrix_backend.modules.knowledge.service import KnowledgeService
from dotrix_backend.modules.workspace.workspaces.models import Workspace
from dotrix_engine.builtins import builtin
from dotrix_engine.contracts import AgentPolicy
from dotrix_engine.runtimes import FxRuntime, RuntimeHandoff, RuntimeToolContext

PLAN = {"file_path": "/dotrix/progress/plan.md", "content": "# Plan\n\nShip it.\n"}


def _has_fx() -> bool:
    from dotrix_engine.runtimes.fx import _HOST

    return bool(shutil.which("node")) and (_HOST / "node_modules" / "libfx").is_dir()


pytestmark = pytest.mark.skipif(not _has_fx(), reason="Install the optional fx host to exercise the real libfx runtime")


@contextmanager
def scripted_model(tool: str | None, args: dict, *, requests: list | None = None, hold: threading.Event | None = None,
                   reached: threading.Event | None = None, usage: dict | None = None):
    """Answers directly or calls one tool and echoes its result. `hold` blocks the answer (the
    request after the tool result) until set, with `reached` set when it arrives."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if requests is not None:
                requests.append(request)
            result = next((m for m in reversed(request["messages"]) if m["role"] == "tool"), None)
            if tool is None:
                delta, finish = {"role": "assistant", "content": "Test reply."}, "stop"
            elif result is None:
                delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call-1", "type": "function",
                         "function": {"name": tool, "arguments": json.dumps(args)}}]}
                finish = "tool_calls"
            else:
                if reached is not None:
                    reached.set()
                if hold is not None:
                    hold.wait(timeout=30)
                delta, finish = {"role": "assistant", "content": f"Result: {result['content']}"}, "stop"
            base = {"id": "test", "object": "chat.completion.chunk", "created": 1, "model": request["model"]}
            chunks = [{**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                      {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}]
            chunks[-1]["usage"] = usage if usage is not None else {"prompt_tokens": 1, "completion_tokens": 1}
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
        if hold is not None:
            hold.set()
        server.shutdown()
        server.server_close()
        thread.join()


@asynccontextmanager
async def fx_chat(world, db_client, outbox, storage, checkouts, *, model_factory=None):
    """The public API with its runner inline, and the requester's headers."""
    existing, sessions, secrets = world
    settings = db_client._transport.app.state.settings
    app = create_app(settings)
    app.state.sessionmaker, app.state.secrets, app.state.checkouts = sessions, secrets, checkouts
    app.dependency_overrides[get_email_sender] = lambda: outbox
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[optional_storage] = lambda: storage
    app.state.runner = runner = AgentRunner(
        session_factory=sessions, model_factory=model_factory,
        inline=True, checkouts=checkouts, secrets=secrets, settings=settings,
    )
    app.state.jobs = InlineJobs(JobContext(sessions, settings, outbox, storage, checkouts=checkouts, runner=runner), JOBS)
    runner.jobs = app.state.jobs
    token = create_access_token(existing.requested_by_id, secret=settings.jwt_secret.get_secret_value(),
                                issuer=settings.jwt_issuer, ttl=timedelta(minutes=10))
    base = f"/v1/workspaces/{existing.workspace_id}/projects/{existing.project_id}/agent"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield SimpleNamespace(client=client, base=base, headers={"Authorization": f"Bearer {token}"},
                              runner=runner, sessions=sessions, existing=existing)


async def _file(sessions, project_id, path="progress/plan.md"):
    async with sessions() as session:
        return await session.scalar(select(KnowledgeFile).where(
            KnowledgeFile.project_id == project_id, KnowledgeFile.path == path))


@pytest.mark.parametrize("decision", ["approve", "reject"])
async def test_fx_change_waits_for_a_person_then_goes_through_once_or_not_at_all(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts, decision,  # noqa: F811
):
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        requests = []
        with scripted_model("write_file", PLAN, requests=requests) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Write the plan document", "chat_runtime": "fx", "work_mode": "build",
            })
            assert asked.status_code == 202, asked.text
            run = asked.json()
            assert run["status"] == "awaiting_approval", run
            [approval] = run["approvals"]
            assert approval["tool"] == "write_file" and approval["target"] == "/dotrix/progress/plan.md"
            assert "+# Plan" in approval["diff"]
            assert await _file(fx.sessions, fx.existing.project_id) is None
            exposed = {tool["function"]["name"] for tool in requests[0]["tools"]}
            assert {"write_file", "edit_file", "create_issue", "update_issue", "comment_issue", "start_coding"} <= exposed
            assert "save_plan" not in exposed  # Plan's

            decided = await fx.client.post(f"{fx.base}/runs/{run['id']}/decisions", headers=fx.headers, json={
                "decisions": [{"approval_id": approval["id"], "decision": decision, "reason": "Not now"}],
            })
            assert decided.status_code == 200, decided.text
            done = (await fx.client.get(f"{fx.base}/runs/{run['id']}", headers=fx.headers)).json()
        assert done["status"] == "completed", done
        written = await _file(fx.sessions, fx.existing.project_id)
        async with fx.sessions() as session:
            calls = list(await session.scalars(select(AgentRuntimeCall).where(AgentRuntimeCall.run_id == run["id"])))
            approvals = list(await session.scalars(select(AgentApproval).where(AgentApproval.run_id == run["id"])))
        assert len(approvals) == 1  # the resumed call didn't ask again
        if decision == "approve":
            assert written is not None and written.content == PLAN["content"] and written.version == 1
            assert len(calls) == 1 and calls[0].approval_id is not None and calls[0].encrypted_result
            assert "plan.md" in done["reply"]
        else:
            assert written is None and not calls
            assert "rejected" in done["reply"] and "Not now" in done["reply"]


async def test_fx_change_goes_through_at_once_under_accept_edits(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts,  # noqa: F811
):
    existing, sessions, _ = nova_pilot_world
    async with sessions() as session:
        await session.execute(update(Workspace).where(Workspace.id == existing.workspace_id).values(approval_mode_cap="auto"))
        await session.commit()
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        with scripted_model("write_file", PLAN) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Write the plan document", "chat_runtime": "fx", "work_mode": "build",
                "approval_mode": "accept_edits",
            })
        assert asked.status_code == 202 and asked.json()["status"] == "completed", asked.text
        assert asked.json()["approvals"] == []
        assert (await _file(sessions, existing.project_id)).content == PLAN["content"]
        async with sessions() as session:
            accepted = await session.scalar(select(AuditEvent).where(
                AuditEvent.workspace_id == existing.workspace_id, AuditEvent.action == "knowledge.write.accepted"))
        assert accepted is not None and accepted.approved_by_id == existing.requested_by_id


async def test_fx_plan_mode_saves_the_conversations_plan(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts,  # noqa: F811
):
    plan = {"title": "Ship", "summary": "Ship it.", "acceptance_criteria": ["It ships"],
            "tasks": [{"title": "Build", "detail": "Do it"}]}
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        with scripted_model("save_plan", plan) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Plan it", "chat_runtime": "fx", "work_mode": "plan",
            })
        assert asked.status_code == 202 and asked.json()["status"] == "completed", asked.text
        async with fx.sessions() as session:
            saved = list(await session.scalars(select(ConversationPlan).where(
                ConversationPlan.thread_id == asked.json()["thread_id"])))
        assert [p.title for p in saved] == ["Ship"]


@pytest.mark.parametrize("recovery", ["sweep", "queue-retry", "continue"])
async def test_a_cut_off_fx_turn_recovers_from_its_journal_without_changing_the_project_twice(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts, recovery,  # noqa: F811
):
    """The worker dies while a change it made is unrecorded: the recovered attempt is told so, never redoes it."""
    existing, sessions, _ = nova_pilot_world
    async with sessions() as session:
        await session.execute(update(Workspace).where(Workspace.id == existing.workspace_id).values(approval_mode_cap="auto"))
        await session.commit()
    written, dies = asyncio.Event(), asyncio.Event()
    original = KnowledgeService.write

    async def write_then_die(self, project, path, *args, **kwargs):
        result = await original(self, project, path, *args, **kwargs)
        if path != "progress/plan.md":
            return result
        written.set()
        await dies.wait()  # the worker is cut off before the call's result is saved
        return result

    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        fx.runner.inline = False

        class Worker:  # in the worker, a cut-off attempt leaves the run working for the sweep
            async def stop_reason(self, run_id):
                return None

        fx.runner.stop_reasons = Worker()
        queued = []

        async def start(*args, **kwargs):  # the worker picks it up below
            queued.append(args)

        monkeypatch.setattr(fx.runner, "start", start)
        requests = []
        with scripted_model("write_file", PLAN, requests=requests,
                            usage={"prompt_tokens": 180, "completion_tokens": 20}) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            monkeypatch.setattr(KnowledgeService, "write", write_then_die)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Write the plan document", "chat_runtime": "fx", "work_mode": "build",
                "approval_mode": "accept_edits",
            })
            assert asked.status_code == 202, asked.text
            run_id = uuid.UUID(asked.json()["id"])
            payload = {"kind": "start", "message": "Write the plan document"}
            hosts = []
            create = FxRuntime.create

            async def remember(*args, **kwargs):
                hosts.append(await create(*args, **kwargs))
                return hosts[-1]

            monkeypatch.setattr(FxRuntime, "create", remember)
            attempt = asyncio.create_task(fx.runner.execute(run_id, payload))
            try:
                await asyncio.wait_for(written.wait(), 30)
                from dotrix_backend.modules.intelligence.agents.models import AgentRuntimeBinding

                async with sessions() as session:
                    binding = await session.scalar(select(AgentRuntimeBinding).where(
                        AgentRuntimeBinding.workspace_id == existing.workspace_id, AgentRuntimeBinding.run_id == run_id,
                    ))
                    snapshot = json.loads(nova_pilot_world[2].decrypt(binding.encrypted_context))
                    assert "Lyra → product" in snapshot["specialist_directory"]
                # Killing the native host models the process ending, unlike a synthetic exception
                # raised in a background tool callback; its unanswered tool call stays journaled.
                hosts[0].process.kill()
            finally:
                attempt.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(attempt, 10)
            monkeypatch.setattr(KnowledgeService, "write", original)
            async with sessions() as session:
                cut = await session.get(AgentRun, run_id)
                assert cut.status is RunStatus.RUNNING
                assert (cut.input_tokens, cut.output_tokens, cut.model_calls) == (180, 20, 1)
                cut.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
                if recovery == "sweep":
                    # What a lapsed lease sweep does for a run with a dispatch: queue a recovery.
                    cut.status, cut.lease_expires_at = RunStatus.QUEUED, None
                await session.commit()
            if recovery == "continue":
                await expire_agent_leases(sessions, queue_name="q")
                stopped = (await fx.client.get(f"{fx.base}/runs/{run_id}", headers=fx.headers)).json()
                assert stopped["error_kind"] == "interrupted"
                fx.runner.inline = True
                resumed = await asyncio.wait_for(
                    fx.client.post(f"{fx.base}/runs/{run_id}/continue", headers=fx.headers, json={}), 60
                )
                assert resumed.status_code == 200, resumed.text
            elif recovery == "queue-retry":
                await asyncio.wait_for(fx.runner.execute(run_id, payload, retry_operation=True), 60)
            else:
                await asyncio.wait_for(fx.runner.execute(run_id, {**payload, "recovered": True, "attempt": 2}), 60)
        done = (await fx.client.get(f"{fx.base}/runs/{run_id}", headers=fx.headers)).json()
        assert done["status"] == "completed", done
        assert "Cut off" in done["reply"]
        assert (done["input_tokens"], done["output_tokens"], done["model_calls"]) == (360, 40, 2)
        assert done["usage_complete"] is True
        file = await _file(sessions, existing.project_id)
        assert file.content == PLAN["content"] and file.version == 1  # written once
        async with sessions() as session:
            calls = list(await session.scalars(select(AgentRuntimeCall).where(AgentRuntimeCall.run_id == run_id)))
        assert len(calls) == 1 and calls[0].encrypted_result is None
        # The model was asked for the change once; the recovered turn continued from the tool's result.
        assert sum(1 for r in requests if not any(m["role"] == "tool" for m in r["messages"])) == 1


async def test_a_change_is_claimed_once_and_its_saved_result_replayed(nova_pilot_world):  # noqa: F811
    run, sessions, secrets = nova_pilot_world
    scope = RuntimeRunScope(run.workspace_id, run.project_id, run.id, run.requested_by_id, "project-manager", 1, "fx-s")
    nova = builtin("project-manager").allowing(frozenset({"knowledge.write"}))
    policy = AgentPolicy([nova])
    unattended = Unattended(policy, {}, {}, 0, accepted={"project-manager": frozenset({"knowledge.write"})},
                            instructor_id=run.requested_by_id, mode="accept_edits")

    async def nothing():
        return None

    [write] = [t for t in fx_change_tools(sessions, secrets, scope=scope, spec=nova, policy=policy, unattended=unattended,
                                          work_mode=None, mode_context=None, authorize=nothing) if t.name == "write_file"]
    assert write.hands_off and not write.idempotent
    first = await write.execute_scoped(PLAN, RuntimeToolContext("fx-s", "exec-1"))
    again = await write.execute_scoped(PLAN, RuntimeToolContext("fx-s", "exec-1"))
    assert first == again and not first.get("error")
    assert (await _file(sessions, run.project_id)).version == 1
    async with sessions() as session:
        await session.execute(update(AgentRuntimeCall).where(AgentRuntimeCall.run_id == run.id).values(encrypted_result=None))
        await session.commit()
    assert await write.execute_scoped(PLAN, RuntimeToolContext("fx-s", "exec-1")) == {"error": CUT_OFF}
    with pytest.raises(Exception, match="bound runtime call"):
        await write.execute_scoped(PLAN, RuntimeToolContext("another-session", "exec-2"))

    # Without an allowance, the same change asks a person and hands the turn off.
    asking = builtin("project-manager")
    [gated] = [t for t in fx_change_tools(sessions, secrets, scope=scope, spec=asking, policy=AgentPolicy([asking]),
                                          unattended=Unattended(AgentPolicy([asking]), {}, {}, 0), work_mode=None,
                                          mode_context=None, authorize=nothing) if t.name == "write_file"]
    assert isinstance(await gated.execute_scoped(PLAN, RuntimeToolContext("fx-s", "exec-3")), RuntimeHandoff)
    assert isinstance(await gated.execute_scoped(PLAN, RuntimeToolContext("fx-s", "exec-3")), RuntimeHandoff)
    async with sessions() as session:
        pending = list(await session.scalars(select(AgentApproval).where(AgentApproval.run_id == run.id)))
    assert [(a.tool, a.interrupt_id) for a in pending] == [("write_file", approval_key(call_key("exec-3", "write_file", PLAN)))]


@pytest.mark.parametrize("mode", ["auto", "standing"])
async def test_setup_document_requires_approval_despite_unattended_rule(nova_pilot_world, mode):  # noqa: F811
    run, sessions, secrets = nova_pilot_world
    scope = RuntimeRunScope(run.workspace_id, run.project_id, run.id, run.requested_by_id, "architecture", 1, "fx-s")
    arch = builtin("architecture").allowing(frozenset({"knowledge.write"}))
    policy = AgentPolicy([arch])
    unattended = Unattended(
        policy, {"architecture": run.requested_by_id} if mode == "standing" else {}, {}, 1,
        accepted={"architecture": frozenset({"knowledge.write"})} if mode == "auto" else {},
        instructor_id=run.requested_by_id, mode=mode if mode == "auto" else None,
    )

    async def nothing():
        return None

    tools = fx_change_tools(
        sessions, secrets, scope=scope, spec=arch, policy=policy, unattended=unattended, work_mode=None,
        mode_context=None, authorize=nothing, required_approved_document="architecture/overview.md",
    )
    assert {tool.name for tool in tools} == {"write_file", "edit_file"}
    write = next(tool for tool in tools if tool.name == "write_file")
    args = {"file_path": "/dotrix/architecture/overview.md", "content": "# Draft needs approval"}
    assert isinstance(await write.execute_scoped(args, RuntimeToolContext("fx-s", "exec-1")), RuntimeHandoff)
    assert unattended.made == 0
    async with sessions() as session:
        pending = list(await session.scalars(select(AgentApproval).where(AgentApproval.run_id == run.id)))
    assert [(a.tool, a.interrupt_id) for a in pending] == [
        ("write_file", approval_key(call_key("exec-1", "write_file", args))),
    ]


@pytest.mark.skipif(not os.environ.get("DOTRIX_LIVE_ANTHROPIC_API_KEY"),
                    reason="Live model test: set DOTRIX_LIVE_ANTHROPIC_API_KEY (it makes a few paid Claude Haiku calls)")
async def test_live_fx_build_change_on_anthropic_waits_for_approval(
    nova_pilot_world, db_client, outbox, storage, checkouts,  # noqa: F811
):
    """On a real model, a Build turn's document change waits for a person, then goes through once."""
    existing, sessions, secrets = nova_pilot_world
    async with sessions() as session:
        session.add(UserModelKey(user_id=existing.requested_by_id, provider="anthropic",
                                 encrypted=secrets.encrypt(os.environ["DOTRIX_LIVE_ANTHROPIC_API_KEY"]), last4="live"))
        await session.commit()
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        fx.client.timeout = 180
        asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Write /dotrix/progress/status.md containing exactly the line: Runtime check passed.",
            "chat_runtime": "fx", "work_mode": "build", "model": "anthropic:claude-haiku-5-5",
        })
        assert asked.status_code == 202, asked.text
        run = asked.json()
        assert run["status"] == "awaiting_approval", run
        [approval] = run["approvals"]
        assert approval["tool"] in ("write_file", "edit_file") and approval["target"] == "/dotrix/progress/status.md"
        decided = await fx.client.post(f"{fx.base}/runs/{run['id']}/decisions", headers=fx.headers, json={
            "decisions": [{"approval_id": approval["id"], "decision": "approve"}],
        })
        assert decided.status_code == 200, decided.text
        done = (await fx.client.get(f"{fx.base}/runs/{run['id']}", headers=fx.headers)).json()
        assert done["status"] == "completed", done
        written = await _file(sessions, existing.project_id, "progress/status.md")
        assert written is not None and "Runtime check passed." in written.content and written.version == 1
        print("LIVE REPLY:", done["reply"])


async def test_fx_runs_with_a_token_budget_and_stops_at_its_next_step_once_used(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts,  # noqa: F811
):
    """Nova's budget per run (its contract's `budget_tokens`) doesn't keep fx out; once a run has used it, its
    next step (here, after a decision) stops before asking the model again, and the decided change doesn't
    go through."""
    from dotrix_backend.modules.intelligence.agent_definitions.schemas import AgentFields

    existing, sessions, _ = nova_pilot_world
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        nova = f"/v1/workspaces/{existing.workspace_id}/agents/project-manager"
        current = (await fx.client.get(nova, headers=fx.headers)).json()
        fields = {name: current[name] for name in AgentFields.model_fields if name in current}
        saved = await fx.client.put(nova, json={"agent": {**fields, "budget_tokens": 10_000}}, headers=fx.headers)
        assert saved.status_code == 200, saved.text
        requests = []
        with scripted_model("write_file", PLAN, requests=requests,
                            usage={"prompt_tokens": 9_000, "completion_tokens": 2_000}) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Write the plan document", "chat_runtime": "fx", "work_mode": "build",
            })
            assert asked.status_code == 202 and asked.json()["status"] == "awaiting_approval", asked.text
            run = asked.json()
            assert (run["input_tokens"], run["output_tokens"], run["model_calls"]) == (9_000, 2_000, 1)
            asked_model = len(requests)
            decided = await fx.client.post(f"{fx.base}/runs/{run['id']}/decisions", headers=fx.headers, json={
                "decisions": [{"approval_id": run["approvals"][0]["id"], "decision": "approve"}],
            })
            assert decided.status_code == 200, decided.text
        done = (await fx.client.get(f"{fx.base}/runs/{run['id']}", headers=fx.headers)).json()
        assert done["status"] == "failed" and "budget" in done["error"].lower(), done
        assert len(requests) == asked_model
        assert await _file(sessions, existing.project_id) is None


@pytest.mark.parametrize("version", ["libfx-0.0.16-pilot-2", "libfx-0.0.15-delegation-1", "libfx-9.9-unknown"])
async def test_a_run_bound_by_an_earlier_fx_version_runs_on_this_one(nova_pilot_world, monkeypatch, version):  # noqa: F811
    """A run an earlier pilot bound (no pinned context; 0.0.15's journal unreadable by 0.0.16) is moved to this
    version and answers; a version this one doesn't know still fails closed."""
    from datetime import UTC, datetime

    from apps.backend.tests.integration.test_runtime_tools import model_server
    from dotrix_backend.modules.intelligence.agents.models import (
        AgentRuntimeBinding,
        AgentRuntimeJournal,
    )

    run, sessions, secrets = nova_pilot_world
    async with sessions() as session:
        binding = AgentRuntimeBinding(workspace_id=run.workspace_id, run_id=run.id, runtime="fx", runtime_version=version,
                                      config_digest="0" * 64, session_id="fx-pilot-earlier", created_at=datetime.now(UTC))
        session.add(binding)
        await session.flush()
        session.add(AgentRuntimeJournal(workspace_id=run.workspace_id, binding_id=binding.id, sequence=1, expected_sequence=0,
                                        idempotency_key="old", encrypted=secrets.encrypt("not a libfx 0.0.16 record"),
                                        byte_count=26, created_at=datetime.now(UTC)))
        await session.commit()
    with model_server() as url:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
        if version.startswith("libfx-9"):
            with pytest.raises(Exception, match="another runtime session or configuration"):
                await fx_pilot.run_fx_nova_pilot(sessions, workspace_id=run.workspace_id, run_id=run.id, token=1, secrets=secrets)
            return
        if version.startswith("libfx-0.0.16"):  # its journal is kept: here it has none an engine could read
            async with sessions() as session:
                await session.execute(AgentRuntimeJournal.__table__.delete().where(AgentRuntimeJournal.binding_id == binding.id))
                await session.commit()
        turn = await asyncio.wait_for(fx_pilot.run_fx_nova_pilot(
            sessions, workspace_id=run.workspace_id, run_id=run.id, token=1, secrets=secrets), 60)
    assert turn.stop_reason == "end_turn" and "Private project evidence" in turn.text
    async with sessions() as session:
        upgraded = await session.get(AgentRuntimeBinding, binding.id)
        assert upgraded.runtime_version == fx_pilot._VERSION and upgraded.session_id == "fx-pilot-earlier"
        assert upgraded.encrypted_context is not None
        assert "specialist_directory" not in json.loads(secrets.decrypt(upgraded.encrypted_context))


@pytest.mark.parametrize("args, said", [
    # The platform refuses it: the model reads why, and the run goes on.
    ({"tasks": [{"key": "draft", "agent": "product", "brief": "Write the requirements",
                 "expected_result": "requirements/product.md", "changes_project": True}]},
     "read-only specialist tasks"),
    # Arguments that don't fit the schema: the model reads what's wrong.
    ({"tasks": [{"key": "Not A Key", "agent": "product", "brief": "x", "expected_result": "y"}]},
     "Invalid arguments: tasks.0.key"),
])
async def test_an_fx_tool_refusal_reaches_the_model_with_its_reason(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts, args, said,  # noqa: F811
):
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        requests: list = []
        with scripted_model("delegate_tasks", args, requests=requests) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Have Lyra draft the requirements", "chat_runtime": "fx", "work_mode": "plan",
            })
        assert asked.status_code == 202 and asked.json()["status"] == "completed", asked.text
        [result] = [m for m in requests[-1]["messages"] if m["role"] == "tool"]
        assert said in json.dumps(result["content"]) and "Tool failed." not in json.dumps(result["content"]), result
        async with fx.sessions() as session:
            children = list(await session.scalars(select(AgentRun).where(AgentRun.parent_run_id == uuid.UUID(asked.json()["id"]))))
        assert children == []  # nothing was delegated


async def test_fx_nova_reads_several_things_at_once_in_one_scripted_step(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts,  # noqa: F811
):
    """run_script on the real libfx host (agents/scripts.py): reads run together, through the turn's own tools."""
    code = (
        "import asyncio\n"
        "doc, found, issues = await asyncio.gather(read_file(file_path='/dotrix/research/runtime.md'),"
        " grep(pattern='evidence'), list_issues())\n"
        "refunds = [issue['title'] for issue in issues if 'Refund' in issue['title']]\n"
        "[doc['file_data']['content'].splitlines()[2], refunds]"
    )
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        for title in ("Refund flow", "Invoice footer"):
            created = await fx.client.post(f"{fx.base.removesuffix('/agent')}/issues", headers=fx.headers,
                                           json={"title": title})
            assert created.status_code == 201, created.text
        requests = []
        with scripted_model("run_script", {"code": code}, requests=requests) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "What does the evidence say?", "chat_runtime": "fx", "work_mode": "discuss",
            })
        assert asked.status_code == 202, asked.text
        done = asked.json()
        assert done["status"] == "completed", done
        exposed = {tool["function"]["name"] for tool in requests[0]["tools"]}
        assert "run_script" in exposed and "## Scripts" in requests[0]["messages"][0]["content"]
        assert "Private project evidence." in done["reply"] and "(3 tool calls)" in done["reply"]
        assert "Refund flow" in done["reply"] and "Invoice footer" not in done["reply"]
        events = (await fx.client.get(f"{fx.base}/runs/{done['id']}/events", headers=fx.headers)).json()["events"]
        labels = [e["data"].get("label") for e in events if e["kind"] == "activity"]
        assert "Working through the project in one step" in labels
        assert "Reading research/runtime.md" in labels and "Checking the board" in labels


@pytest.mark.parametrize(("server_enabled", "personal_enabled"), [
    (False, False), (False, True), (True, False), (True, True),
])
async def test_fx_scripts_require_server_and_personal_code_mode(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts,  # noqa: F811
    server_enabled, personal_enabled,
):
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        fx.runner.settings = fx.runner.settings.model_copy(update={"agent_scripts": server_enabled})
        saved = await fx.client.put("/v1/me/code-mode", headers=fx.headers, json={"enabled": personal_enabled})
        assert saved.status_code == 200, saved.text
        requests = []
        with scripted_model(None, {}, requests=requests) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            response = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Hello", "chat_runtime": "fx", "work_mode": "discuss",
            })
        assert response.status_code == 202 and response.json()["status"] == "completed", response.text
        [request] = requests
        exposed = {tool["function"]["name"] for tool in request.get("tools", [])}
        system = request["messages"][0]["content"]
        expected = server_enabled and personal_enabled
        assert ("run_script" in exposed) is expected
        assert ("## Scripts" in system) is expected


@pytest.mark.parametrize(("code", "target"), [
    ("await write_file(file_path='/dotrix/requirements/x.md', content='x')", "write_file"),
    ("await create_issue(type='task', title='Sneaky')", "create_issue"),
])
async def test_fx_scripts_cannot_call_change_tools_in_build_mode(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts, code, target,  # noqa: F811
):
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        requests = []
        with scripted_model("run_script", {"code": code}, requests=requests) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            response = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Tidy up", "chat_runtime": "fx", "work_mode": "build",
            })
        assert response.status_code == 202, response.text
        run = response.json()
        assert run["status"] == "completed" and not run.get("approvals"), run
        exposed = {tool["function"]["name"] for tool in requests[0]["tools"]}
        assert {"run_script", target} <= exposed
        assert "NameError" in run["reply"] and target in run["reply"]
        assert await _file(fx.sessions, fx.existing.project_id, "requirements/x.md") is None
        board = await fx.client.get(f"{fx.base.removesuffix('/agent')}/issues", headers=fx.headers)
        assert board.status_code == 200 and "Sneaky" not in board.text


@pytest.mark.parametrize("at_start", [False, True])
@pytest.mark.parametrize("control", ["server", "personal"])
async def test_fx_run_keeps_its_scripts_choice_when_the_setting_changes_before_it_resumes(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts, at_start, control,  # noqa: F811
):
    """Whether a turn has run_script is pinned when it first binds (its snapshot), like its context: a run waiting
    for a person resumes with the tools it was bound with, whatever the setting says by then."""
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        settings = fx.runner.settings
        fx.runner.settings = settings.model_copy(update={"agent_scripts": at_start if control == "server" else True})
        if control == "personal":
            assert (await fx.client.put("/v1/me/code-mode", headers=fx.headers, json={"enabled": at_start})).status_code == 200
        requests = []
        with scripted_model("write_file", PLAN, requests=requests) as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Write the plan document", "chat_runtime": "fx", "work_mode": "build",
            })
            run = asked.json()
            assert run["status"] == "awaiting_approval", run
            [approval] = run["approvals"]
            if control == "server":
                fx.runner.settings = settings.model_copy(update={"agent_scripts": not at_start})
            else:
                assert (await fx.client.put("/v1/me/code-mode", headers=fx.headers, json={"enabled": not at_start})).status_code == 200
            decided = await fx.client.post(f"{fx.base}/runs/{run['id']}/decisions", headers=fx.headers, json={
                "decisions": [{"approval_id": approval["id"], "decision": "approve"}],
            })
            assert decided.status_code == 200, decided.text
            done = (await fx.client.get(f"{fx.base}/runs/{run['id']}", headers=fx.headers)).json()
        assert done["status"] == "completed", done
        offered = [{tool["function"]["name"] for tool in request["tools"]} for request in requests]
        assert all(("run_script" in names) is at_start for names in offered), offered


async def test_explicit_deepagents_chat_runtime_is_rejected_for_new_interactive_conversations(
    nova_pilot_world, db_client, monkeypatch, outbox, storage, checkouts,  # noqa: F811
):
    """Explicit `chat_runtime='deepagents'` is rejected for new interactive project conversations while
    auto-routed supported personal-key runs start and continue on `fx`."""
    from apps.backend.tests.integration.test_runtime_tools import model_server


    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        monkeypatch.setattr(fx.runner, "model_factory", None)
        with model_server() as url:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "openai", url)
            started = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Start fx thread", "work_mode": "build",
            })
            assert started.status_code == 202, started.text
            assert started.json()["chat_runtime"] == "fx"
            fx_thread = started.json()["thread_id"]

            continued = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
                "message": "Continue existing fx thread", "thread_id": fx_thread, "work_mode": "build",
            })
            assert continued.status_code == 202, continued.text
            assert continued.json()["chat_runtime"] == "fx"

        rejected = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Try retired deepagents runtime", "work_mode": "build", "chat_runtime": "deepagents",
        })
        assert rejected.status_code == 422, rejected.text
        assert "retired" in rejected.text.lower()
