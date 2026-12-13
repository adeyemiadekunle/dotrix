import http.server
import json
import os
import subprocess
import threading
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.types import Role
from dotrix_backend.modules.execution.coding.models import (
    CodingRepositoryBinding,
    CodingRun,
    CodingRunStatus,
    CodingSession,
)
from dotrix_backend.modules.execution.coding.recovery import recover
from dotrix_backend.modules.execution.coding.runner import CodingWorker
from dotrix_backend.modules.execution.coding.sandbox import (
    ExecResult,
    LocalSandbox,
    OpenShellSandbox,
)
from dotrix_backend.modules.execution.coding.service import CodingService
from dotrix_backend.modules.identity.auth.models import OAuthAccount
from dotrix_backend.modules.integrations.connectors.github_app import get_github_app
from dotrix_backend.modules.workspace.workspaces.models import Membership, Workspace
from dotrix_execution.engines.fx import Fx


@pytest.fixture
async def linked_account(db_client, signup, github):
    ada = await signup()
    app = db_client._transport.app
    factory = app.state.jobs.ctx.session_factory
    [workspace] = (await db_client.get("/v1/workspaces", headers=ada.headers)).json()
    ws = f"/v1/workspaces/{workspace['id']}"
    url = f"{ws}/coding/private-sessions"
    personal = github.installations[333]
    personal["account"]["id"] = 123
    personal["repos"] = [github.installations[111]["repos"][0]]
    installation = (await db_client.post(
        f"{ws}/github/installations", json={"installation_id": 333, "code": "code-1"}, headers=ada.headers,
    )).json()
    data = {"installation_ref": installation["id"], "github_repo_id": 9001, "title": "Private work"}

    async def create():
        return await db_client.post(url, headers=ada.headers, json=data)

    assert (await create()).status_code == 404
    app.state.settings.standalone_code_enabled = True
    assert (await create()).status_code == 404
    async with factory() as db:
        db.add(OAuthAccount(user_id=uuid.UUID(ada.id), provider="github", provider_user_id="123",
                            created_at=datetime.now(UTC)))
        await db.commit()

    return ada, app, factory, ws, url, personal, data, create


async def test_private_code_lifecycle(db_client, signup, linked_account, github, monkeypatch):
    ada, app, factory, ws, url, personal, data, create = linked_account
    workspace = {"id": ws.split("/")[-1]}
    github.branch_heads = lambda *_: None
    assert (await create()).status_code == 409
    github.branch_heads = lambda *_: "invalid"
    assert (await create()).status_code == 409
    github.branch_heads = lambda repo, branch: "a" * 40 if (repo, branch) == ("kunemi/api", "main") else None
    app.state.settings.coding_fx_model = "openai:gpt-5.5"
    data.update(model="openai:gpt-5.5", approval_mode="auto")
    assert (await create()).status_code in (409, 422)
    key = "test-private-openai-key-123456789"
    assert (await db_client.put("/v1/me/model-keys/openai", headers=ada.headers, json={"api_key": key})).status_code == 200
    response = await create()
    assert response.status_code == 201, response.text
    saved = response.json()
    path = f"{url}/{saved['session_id']}"
    assert saved["initial_branch"] == "main"
    assert saved["initial_sha"] == "a" * 40
    readiness = f"{path}/cloud-readiness"
    check = await db_client.get(readiness, headers=ada.headers)
    assert check.status_code == 200, check.text
    assert key not in response.text and key not in check.text
    assert check.json() == {
        "repository": "kunemi/api", "model": "openai:gpt-5.5", "approval_mode": "auto", "base_branch": "main", "base_sha": "a" * 40,
    }
    async with factory() as db:
        current = await db.get(Workspace, uuid.UUID(workspace["id"]))
        current.unattended_paused = True
        await db.commit()
    assert (await db_client.get(readiness, headers=ada.headers)).json()["approval_mode"] == "manual"
    turn = f"{path}/first-turn"
    message = {"message": "Check the README"}
    send = AsyncMock()
    monkeypatch.setattr(CodingService, "_send", send)
    assert (await db_client.post(turn, headers=ada.headers, json=message)).status_code == 409
    app.state.settings.coding_fx_upstream_for_new = True
    app.state.settings.coding_sandbox = "docker-cloud"
    pending = await db_client.post(turn, headers=ada.headers, json=message)
    assert pending.status_code == 200, pending.text
    assert pending.json()["status"] == "awaiting_approval"
    assert (await db_client.post(turn, headers=ada.headers, json=message)).json() == pending.json()
    send.assert_not_awaited()
    decision = f"{turn}/decision"
    approve = {"decision": "approve"}
    github.branch_heads = lambda *_: "b" * 40
    assert (await db_client.post(decision, headers=ada.headers, json=approve)).status_code == 409
    github.branch_heads = lambda *_: "a" * 40
    approved = await db_client.post(decision, headers=ada.headers, json=approve)
    assert approved.json()["status"] == "queued", approved.text
    send.assert_awaited_once()
    assert (await db_client.post(decision, headers=ada.headers, json=approve)).status_code == 409
    second = (await create()).json()
    second_turn = f"{url}/{second['session_id']}/first-turn"
    assert (await db_client.post(second_turn, headers=ada.headers, json=message)).status_code == 200
    assert (await db_client.post(f"{second_turn}/decision", headers=ada.headers, json=approve)).status_code == 200
    worker = CodingWorker(factory, app.state.settings, SimpleNamespace(kind="docker-cloud"),
                          app.dependency_overrides[get_github_app]())
    saved_repos = personal["repos"]
    personal["repos"] = []
    assert (await db_client.post(f"{second_turn}/stop", headers=ada.headers)).status_code == 204
    await worker.execute(uuid.UUID(second["session_id"]))
    await worker.execute(uuid.UUID(saved["session_id"]))
    personal["repos"] = saved_repos
    assert (await db_client.get(second_turn, headers=ada.headers)).json()["status"] == "stopped"
    assert (await db_client.get(turn, headers=ada.headers)).json()["status"] == "failed"
    saved = (await db_client.get(path, headers=ada.headers)).json()
    github.branch_heads = lambda *_: "b" * 40
    assert (await db_client.get(readiness, headers=ada.headers)).status_code == 409
    github.branch_heads = lambda *_: "a" * 40
    assert (await db_client.delete("/v1/me/model-keys/openai", headers=ada.headers)).status_code == 200
    assert (await db_client.get(readiness, headers=ada.headers)).status_code == 409
    data.pop("model")
    assert saved["state"] == "idle"
    assert (await db_client.get(path, headers=ada.headers)).json() == saved
    latest = (await db_client.get(f"{url}/{second['session_id']}", headers=ada.headers)).json()
    assert (await db_client.get(url, headers=ada.headers)).json() == [latest, saved]
    assert (await db_client.get(f"{ws}/projects", headers=ada.headers)).json() == []
    other = await signup("other@example.com")
    assert (await db_client.get(path, headers=other.headers)).status_code in (403, 404)
    async with factory() as db:
        db.add(Membership(workspace_id=uuid.UUID(workspace["id"]), user_id=uuid.UUID(other.id), role=Role.ADMIN))
        await db.commit()
    assert (await db_client.get(path, headers=other.headers)).status_code == 404
    assert (await db_client.get(readiness, headers=other.headers)).status_code == 404
    assert (await db_client.get(turn, headers=other.headers)).status_code == 404
    assert (await db_client.post(f"{turn}/stop", headers=other.headers)).status_code == 404
    assert (await db_client.post(decision, headers=other.headers, json=approve)).status_code == 404
    assert (await db_client.get(url, headers=other.headers)).json() == []
    assert (await db_client.post(url, headers=other.headers, json=data)).status_code == 404
    app.state.settings.standalone_code_enabled = False
    assert (await db_client.get(path, headers=ada.headers)).status_code == 404
    assert (await db_client.get(url, headers=ada.headers)).status_code == 404
    app.state.settings.standalone_code_enabled = True
    personal["account"]["id"] = 456
    assert (await db_client.get(path, headers=ada.headers)).status_code == 404
    personal["account"]["id"] = 123
    repos = personal["repos"]
    personal["repos"] = []
    assert (await db_client.get(url, headers=ada.headers)).json() == []
    assert (await db_client.get(path, headers=ada.headers)).status_code == 404
    assert (await create()).status_code == 404
    personal["repos"] = repos
    async with factory() as db:
        row = await db.get(CodingSession, uuid.UUID(saved["session_id"]))
        assert row.project_id is None and row.issue_id is None
        binding = await db.scalar(select(CodingRepositoryBinding).where(CodingRepositoryBinding.id == row.binding_id))
        binding.revoked_at = datetime.now(UTC)
        await db.commit()
    assert (await db_client.get(path, headers=ada.headers)).status_code == 404
    assert (await create()).status_code == 404


@pytest.fixture
def private_provider(monkeypatch):
    """Use the real pinned executable with a loopback Chat Completions provider when configured."""
    binary = os.environ.get("DOTRIX_TEST_UPSTREAM_FX")
    if not binary:
        yield None
        return
    requests = []

    class Provider(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            index = len(requests)
            if index in (1, 3):
                name = next(tool["function"]["name"] for tool in body["tools"]
                            if tool["function"]["name"].endswith("repo_exec"))
                command = ("echo 'Private change' > README.md" if index == 1 else
                           "grep -q 'Private change' README.md && echo 'Follow-up' >> README.md")
                delta = {"role": "assistant", "tool_calls": [{
                    "index": 0, "id": f"private-{index}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps({"command": command})},
                }]}
                finish = "tool_calls"
            else:
                delta = {"role": "assistant", "content": "README updated"}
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

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setattr(Fx, "_base_url", lambda self: f"http://127.0.0.1:{server.server_port}/v1")
        try:
            yield binary, requests
        finally:
            server.shutdown()
            thread.join()


async def test_private_patch(db_client, linked_account, github, monkeypatch, tmp_path, storage, private_provider):
    ada, app, factory, _, url, _, data, create = linked_account
    settings = app.state.settings
    settings.coding_fx_upstream_for_new = True
    settings.coding_sandbox = "docker-cloud"
    settings.coding_fx_model = "openai:gpt-5.5"
    data.update(model=settings.coding_fx_model)
    key = "test-private-openai-key-123456789"
    assert (await db_client.put("/v1/me/model-keys/openai", headers=ada.headers, json={"api_key": key})).status_code == 200

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "file.txt").write_text("initial")
    git("add", "file.txt")
    git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", "initial")
    sha = git("rev-parse", "HEAD")
    github.branch_heads = lambda *_: sha
    saved = (await create()).json()
    turn = f"{url}/{saved['session_id']}/first-turn"
    assert (await db_client.post(turn, headers=ada.headers, json={"message": "Add README"})).status_code == 200
    monkeypatch.setattr(CodingService, "_send", AsyncMock())
    decision = await db_client.post(f"{turn}/decision", headers=ada.headers, json={"decision": "approve"})
    assert decision.json()["status"] == "queued"

    class ScriptedSandbox(LocalSandbox):
        kind = "docker-cloud"

        async def open(self, run_id, source, tool, model_key, **kwargs):
            assert not model_key and not kwargs.get("allow") and not kwargs.get("secrets")
            return await super().open(run_id, source, tool, model_key, **kwargs)

    async def scripted_turn(box, tool, **kwargs):
        await kwargs["authorize"]()
        assert kwargs["key"] == key
        if kwargs["bundle"] is None:
            command = "echo 'Private change' > README.md"
            bundle = b"session-one"
        else:
            assert kwargs["bundle"] == b"session-one"
            command = "grep -q 'Private change' README.md && echo 'Follow-up' >> README.md"
            bundle = b"session-two"
        result = await box.exec(["sh", "-c", command], timeout=30)
        assert result.code == 0, result.stderr
        await kwargs["save"](bundle)
        await kwargs["on_line"](json.dumps({"type": "done", "final": "Added README", "stopReason": "end_turn"}))
        return ExecResult(code=0, stdout="", stderr="")

    if private_provider:
        settings.one_agent_fx_upstream_bin = private_provider[0]
    else:
        monkeypatch.setattr("dotrix_backend.modules.execution.coding.upstream.run_upstream", scripted_turn)
    sandbox = ScriptedSandbox()
    if image := os.environ.get("KUNL_TEST_PRIVATE_OPENSHELL_IMAGE"):
        settings.coding_image = image
        settings.coding_sandbox = "openshell"
        sandbox = OpenShellSandbox(settings)
    worker = CodingWorker(
        factory, settings, sandbox, app.dependency_overrides[get_github_app](),
        repo_url=AsyncMock(return_value=str(tmp_path)), storage=storage, secrets=Secrets.from_settings(settings),
    )
    run_id = uuid.UUID(saved["session_id"])
    github.token_requests.clear()
    await worker.execute(run_id)
    scoped = [token for token in github.token_requests if token.get("repository_ids")]
    assert scoped
    for token in scoped:
        assert token["repository_ids"] == [9001]
        assert token["permissions"]["contents"] == "read"
        assert "write" not in token["permissions"].values()
    async with factory() as db:
        run = await db.get(CodingRun, run_id)
        assert run.status.value == "draft_ready", run.error
    receipt = (await db_client.get(turn, headers=ada.headers)).json()
    assert "Private change" in receipt["diff"]
    turns = f"{url}/{run_id}/turns"

    async def follow(parent, message):
        data = {"message": message, "after_run_id": str(parent)}
        pending = await db_client.post(turns, headers=ada.headers, json=data)
        assert pending.status_code == 200, pending.text
        assert (await db_client.post(turns, headers=ada.headers, json=data)).json() == pending.json()
        path = f"{turns}/{pending.json()['run_id']}"
        approved = await db_client.post(f"{path}/decision", headers=ada.headers, json={"decision": "approve"})
        assert approved.json()["status"] == "queued", approved.text
        return uuid.UUID(pending.json()["run_id"])

    interrupted = await follow(run_id, "Interrupted turn")
    blocked = await db_client.post(turns, headers=ada.headers, json={"after_run_id": str(interrupted), "message": "New"})
    assert blocked.status_code == 409
    async with factory() as db:
        lost = await db.get(CodingRun, interrupted, with_for_update=True)
        lost.status = CodingRunStatus.RECOVERY_REQUIRED
        lost.lease_token = 1
        requeue = AsyncMock()
        await recover(db, worker.app, settings, lost, requeue, by=None)
        requeue.assert_not_awaited()
        assert lost.status == CodingRunStatus.FAILED
    next_run = await follow(interrupted, "Continue the README")
    await worker.execute(next_run)
    async with factory() as db:
        result = await db.get(CodingRun, next_run)
        assert result.status == CodingRunStatus.DRAFT_READY, result.error
    final = (await db_client.get(f"{turns}/{next_run}", headers=ada.headers)).json()
    assert final["turn"] == 3
    assert "Private change" in final["diff"] and "Follow-up" in final["diff"]
    assert (await db_client.get(turn, headers=ada.headers)).json() == receipt
    history = (await db_client.get(turns, headers=ada.headers)).json()
    assert [item["turn"] for item in history] == [3, 2, 1]
    assert all("diff" not in item for item in history)
    assert (await db_client.get(f"{turns}?before=2", headers=ada.headers)).json() == history[-1:]
    async with factory() as db:
        session = await db.get(CodingSession, run_id)
        assert "session-two" not in str(storage.objects[session.transcript_key])
        storage.objects[session.transcript_key] = b"corrupted"
    corrupt_run = await follow(next_run, "Must fail closed")
    await worker.execute(corrupt_run)
    async with factory() as db:
        failed = await db.get(CodingRun, corrupt_run)
        assert failed.status == CodingRunStatus.FAILED
        assert "restore the coding conversation" in failed.error
    if private_provider:
        requests = private_provider[1]
        assert len(requests) == 4
        assert "Add README" in json.dumps(requests[2]["messages"])
    assert git("branch", "--format=%(refname:short)") == "main"
    assert git("rev-parse", "HEAD") == sha
