import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from dotrix_backend.core.types import Role
from dotrix_backend.modules.execution.coding.models import CodingRepositoryBinding, CodingSession
from dotrix_backend.modules.identity.auth.models import OAuthAccount
from dotrix_backend.modules.workspace.workspaces.models import Membership


async def test_private_code_lifecycle(db_client, signup, github):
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

    github.branch_heads = lambda *_: None
    assert (await create()).status_code == 409
    github.branch_heads = lambda *_: "invalid"
    assert (await create()).status_code == 409
    github.branch_heads = lambda repo, branch: "a" * 40 if (repo, branch) == ("kunemi/api", "main") else None
    response = await create()
    assert response.status_code == 201, response.text
    saved = response.json()
    path = f"{url}/{saved['session_id']}"
    assert saved["initial_branch"] == "main"
    assert saved["initial_sha"] == "a" * 40
    github.branch_heads = lambda *_: "b" * 40
    assert saved["state"] == "idle"
    assert (await db_client.get(path, headers=ada.headers)).json() == saved
    assert (await db_client.get(url, headers=ada.headers)).json() == [saved]
    assert (await db_client.get(f"{ws}/projects", headers=ada.headers)).json() == []
    other = await signup("other@example.com")
    assert (await db_client.get(path, headers=other.headers)).status_code in (403, 404)
    async with factory() as db:
        db.add(Membership(workspace_id=uuid.UUID(workspace["id"]), user_id=uuid.UUID(other.id), role=Role.ADMIN))
        await db.commit()
    assert (await db_client.get(path, headers=other.headers)).status_code == 404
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
