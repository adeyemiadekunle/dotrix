import json
import subprocess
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
    CodingSession,
)
from dotrix_backend.modules.execution.coding.runner import CodingWorker
from dotrix_backend.modules.execution.coding.sandbox import ExecResult, LocalSandbox
from dotrix_backend.modules.execution.coding.service import CodingService
from dotrix_backend.modules.identity.auth.models import OAuthAccount
from dotrix_backend.modules.integrations.connectors.github_app import get_github_app
from dotrix_backend.modules.workspace.workspaces.models import Membership, Workspace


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


async def test_private_patch(db_client, linked_account, github, monkeypatch, tmp_path, storage):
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
        (box.root / "repo" / "README.md").write_text("Private change\n")
        await kwargs["on_line"](json.dumps({"type": "done", "final": "Added README", "stopReason": "end_turn"}))
        return ExecResult(code=0, stdout="", stderr="")

    monkeypatch.setattr("dotrix_backend.modules.execution.coding.upstream.run_upstream", scripted_turn)
    worker = CodingWorker(
        factory, settings, ScriptedSandbox(), app.dependency_overrides[get_github_app](),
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
    assert git("branch", "--format=%(refname:short)") == "main"
    assert git("rev-parse", "HEAD") == sha
