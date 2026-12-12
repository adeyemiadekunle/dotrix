import json
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import select

from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo, GitHubInstallation
from dotrix_backend.modules.intelligence.agents.context import _memory_sections
from dotrix_backend.modules.intelligence.agents.models import ChatRuntime, RunKind, WorkMode
from dotrix_backend.modules.knowledge.repo_knowledge.models import (
    PathStatus,
    RepoPath,
    RepoSnapshot,
)
from dotrix_backend.modules.knowledge.repo_knowledge.package_managers import repository_fact
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.workspaces.models import Role
from dotrix_engine.inventory import classify


async def _project(db_client, team, headers, key):
    path = f"/v1/workspaces/{team['id']}/projects"
    response = await db_client.post(path, json={"key": key, "name": key}, headers=headers)
    assert response.status_code == 201, response.text
    return UUID(response.json()["id"]), path + "/" + response.json()["id"] + "/memory"


async def test_private_memory_is_scoped_and_can_be_forgotten(
    signup, create_team, add_member, db_client, db_session,
):
    ada = await signup()
    bob = await signup(email="bob@example.com", name="Bob")
    outsider = await signup(email="eve@example.com", name="Eve")
    team = await create_team(ada.headers)
    await add_member(team["id"], bob.id, Role.MEMBER)
    project_id, url = await _project(db_client, team, ada.headers, "MEM")
    _, other_url = await _project(db_client, team, ada.headers, "OTHER")

    response = await db_client.put(url, headers=ada.headers, json={"note": " Avoid optional Knowledge edits. "})
    assert response.status_code == 204, response.text
    response = await db_client.get(url, headers=ada.headers)
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {"note": "Avoid optional Knowledge edits.", "repository_fact": None}
    assert (await db_client.get(url, headers=bob.headers)).json()["note"] == ""
    assert (await db_client.get(other_url, headers=ada.headers)).json()["note"] == ""
    assert (await db_client.get(url, headers=outsider.headers)).status_code == 404
    assert (await db_client.put(url, headers=outsider.headers, json={"note": "no"})).status_code == 404
    assert (await db_client.put(url, headers=ada.headers, json={"note": "x" * 1201})).status_code == 422

    project = await db_session.get(Project, project_id)
    run = SimpleNamespace(
        kind=RunKind.CHAT, source="user", parent_run_id=None, automation_id=None, mode=None,
        requested_by_id=UUID(ada.id), work_mode=WorkMode.DISCUSS,
    )
    assert "Avoid optional Knowledge edits." in (await _memory_sections(db_session, project, run))[0]
    run.requested_by_id = UUID(bob.id)
    assert await _memory_sections(db_session, project, run) == []
    run.requested_by_id, run.source = UUID(ada.id), "coding_outcome"
    assert await _memory_sections(db_session, project, run) == []
    run.source = "user"

    assert (await db_client.put(url, headers=ada.headers, json={"note": "New note."})).status_code == 204
    assert "New note." in (await _memory_sections(db_session, project, run))[0]
    assert (await db_client.put(url, headers=ada.headers, json={"note": ""})).status_code == 204
    assert await _memory_sections(db_session, project, run) == []


async def test_repository_evidence_is_current_and_unambiguous(signup, create_team, db_client, db_session):
    from datetime import UTC, datetime

    ada = await signup()
    team = await create_team(ada.headers)
    project_id, url = await _project(db_client, team, ada.headers, "REPO")
    project = await db_session.get(Project, project_id)
    workspace_id = UUID(team["id"])
    sha = "a" * 40
    now = datetime.now(UTC)
    installation = GitHubInstallation(
        workspace_id=workspace_id, installation_id=20, account_login="example", account_type="Organization",
        created_at=now,
    )
    db_session.add(installation)
    await db_session.flush()
    repo = ConnectedRepo(
        workspace_id=workspace_id, project_id=project_id, installation_ref=installation.id, github_repo_id=21,
        full_name="example/repo", default_branch="main", private=True, html_url="https://github.com/example/repo",
        connected_at=now, checkout_sha=sha, last_push_sha=sha,
    )
    snap = RepoSnapshot(
        workspace_id=workspace_id, project_id=project_id, repo_full_name=repo.full_name, commit_sha=sha,
        policy_version="test", path_count=2, created_at=now,
    )
    db_session.add_all([repo, snap])
    await db_session.flush()

    def path(name, *, mode="100644", head=None):
        facts = classify(name, size=5, mode=mode, head=head)
        return RepoPath(
            workspace_id=workspace_id, snapshot_id=snap.id, path=name, size=5, blob="b" * 40,
            kinds=list(facts.kinds), domains=list(facts.domains), status=PathStatus(facts.status),
        )

    db_session.add_all([path("pnpm-lock.yaml"), path("nested/package-lock.json")])
    await db_session.commit()
    assert (await db_client.get(url, headers=ada.headers)).json()["repository_fact"] == {
        "package_manager": "pnpm", "commit_sha": sha, "lockfiles": ["pnpm-lock.yaml"],
    }

    def run(mode, *, chat_runtime=None):
        return SimpleNamespace(
            kind=RunKind.CHAT, source="user", parent_run_id=None, automation_id=None, mode=None,
            requested_by_id=UUID(ada.id), work_mode=mode, chat_runtime=chat_runtime,
        )

    assert await _memory_sections(db_session, project, run(WorkMode.DISCUSS)) == []
    assert "pnpm-lock.yaml" in (await _memory_sections(db_session, project, run(WorkMode.DISCUSS, chat_runtime=ChatRuntime.FX_ACP)))[0]
    assert "pnpm-lock.yaml" in (await _memory_sections(db_session, project, run(WorkMode.BUILD)))[0]

    # An excluded symlink or inaccessible gitlink is not package-manager evidence.
    link = path("yarn.lock", mode="120000")
    unavailable = path("bun.lock", mode="160000")
    db_session.add_all([link, unavailable])
    await db_session.flush()
    assert (await repository_fact(db_session, project)).package_manager == "pnpm"
    await db_session.delete(link)
    await db_session.delete(unavailable)
    root_pnpm = await db_session.scalar(select(RepoPath).where(
        RepoPath.snapshot_id == snap.id, RepoPath.path == "pnpm-lock.yaml",
    ))
    await db_session.delete(root_pnpm)
    await db_session.flush()

    yarn = path("yarn.lock", head=b"# THIS IS AN AUTOGENERATED FILE. DO NOT EDIT THIS FILE DIRECTLY.")
    assert yarn.status == PathStatus.EXCLUDED
    db_session.add(yarn)
    await db_session.flush()
    assert (await repository_fact(db_session, project)).package_manager == "Yarn"

    root_npm = path("package-lock.json")
    db_session.add(root_npm)
    await db_session.flush()
    assert await repository_fact(db_session, project) is None
    await db_session.delete(root_npm)
    await db_session.delete(yarn)
    bun = path("bun.lockb", head=b"!bun\x00")
    assert bun.status == PathStatus.EXCLUDED
    db_session.add(bun)
    await db_session.flush()
    assert (await repository_fact(db_session, project)).package_manager == "Bun"
    repo.last_push_sha = "c" * 40
    await db_session.commit()
    assert (await db_client.get(url, headers=ada.headers)).json()["repository_fact"] is None
    repo = await db_session.scalar(select(ConnectedRepo).where(ConnectedRepo.project_id == project_id))
    repo.last_push_sha = sha
    installation.suspended_at = now
    await db_session.commit()
    assert (await db_client.get(url, headers=ada.headers)).json()["repository_fact"] is None


async def test_project_move_keeps_private_memory_in_its_original_workspace(signup, create_team, db_client):
    ada = await signup()
    [personal] = (await db_client.get("/v1/workspaces", headers=ada.headers)).json()
    team = await create_team(ada.headers)
    _, original = await _project(db_client, personal, ada.headers, "MOVE")
    moved = original.replace(personal["id"], team["id"])
    assert (await db_client.put(original, headers=ada.headers, json={"note": "Personal only"})).status_code == 204
    result = await db_client.post(
        original.removesuffix("memory") + "move", headers=ada.headers, json={"workspace_id": team["id"]},
    )
    assert result.status_code == 200, result.text
    assert (await db_client.get(original, headers=ada.headers)).status_code == 404
    assert (await db_client.get(moved, headers=ada.headers)).json()["note"] == ""
    assert (await db_client.put(moved, headers=ada.headers, json={"note": "Team project note"})).status_code == 204
    assert (await db_client.get(moved, headers=ada.headers)).json()["note"] == "Team project note"


async def test_new_project_chat_reads_saved_memory_then_stops_after_forget(
    signup, create_team, db_client, agent_script,
):
    ada = await signup()
    team = await create_team(ada.headers)
    _, memory = await _project(db_client, team, ada.headers, "CHAT")
    marker = "Preference-Memory-Example-1549"
    assert (await db_client.put(memory, headers=ada.headers, json={"note": marker})).status_code == 204

    async def ask():
        model = agent_script.say("Here's what I found.", "Project question")
        response = await db_client.post(
            memory.removesuffix("memory") + "agent/runs",
            headers=ada.headers,
            json={"message": "What should I work on?", "work_mode": "discuss", "chat_runtime": "fx"},
        )
        assert response.status_code == 202, response.text
        assert response.json()["status"] == "completed", response.text
        assert model.requests
        return json.dumps(model.requests)

    assert marker in await ask()
    assert (await db_client.put(memory, headers=ada.headers, json={"note": ""})).status_code == 204
    assert marker not in await ask()
