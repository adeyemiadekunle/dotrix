"""Connecting GitHub through the app: installations proven by a GitHub sign-in, each project's
repo, and the webhook keeping them current. GitHub is faked (conftest.FakeGitHub)."""
from httpx import AsyncClient


async def test_not_set_up(db_client: AsyncClient, github_world) -> None:
    ada, _, ws, _, _ = await github_world()
    assert (await db_client.get(f"{ws}/github", headers=ada.headers)).json() == {
        "configured": False, "install_url": None, "installations": []
    }


async def test_install_then_connect_a_repo(db_client: AsyncClient, github_world, github) -> None:
    ada, cat, ws, kun, mob = await github_world()
    status = (await db_client.get(f"{ws}/github", headers=ada.headers)).json()
    assert status["configured"] and status["install_url"] == "https://github.com/apps/dotrix-test/installations/new"
    # Members don't set up projects' code.
    assert (await db_client.get(f"{ws}/github", headers=cat.headers)).status_code == 403

    # Only an installation GitHub says you manage.
    theirs = await db_client.post(f"{ws}/github/installations", json={"installation_id": 222, "code": "code-1"},
                                  headers=ada.headers)
    assert theirs.status_code == 403
    added = await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-2"},
                                 headers=ada.headers)
    assert added.status_code == 200, added.text
    installation = added.json()
    assert installation["account_login"] == "kunemi" and installation["account_type"] == "Organization"

    repos = (await db_client.get(f"{ws}/github/repos", headers=ada.headers)).json()
    assert [(r["full_name"], r["private"], r["project_key"]) for r in repos] == [
        ("kunemi/api", True, None), ("kunemi/web", False, None)
    ]

    base = f"{ws}/projects/{kun['id']}/repository"
    connect = {"installation_ref": installation["id"], "github_repo_id": 9001}
    res = await db_client.put(base, json=connect, headers=ada.headers)
    assert res.status_code == 200, res.text
    assert res.json()["full_name"] == "kunemi/api" and res.json()["account_login"] == "kunemi"
    project = (await db_client.get(f"{ws}/projects/{kun['id']}", headers=ada.headers)).json()
    assert project["repo_url"] == "https://github.com/kunemi/api"
    # Anyone who sees the project sees its repo; another project can't take it.
    assert (await db_client.get(base, headers=cat.headers)).json()["full_name"] == "kunemi/api"
    taken = await db_client.put(f"{ws}/projects/{mob['id']}/repository", json=connect, headers=ada.headers)
    assert taken.status_code == 409 and "KUN already uses kunemi/api" in taken.json()["detail"]
    # A repo the installation can't see isn't there.
    hidden = await db_client.put(f"{ws}/projects/{mob['id']}/repository",
                                 json={**connect, "github_repo_id": 9100}, headers=ada.headers)
    assert hidden.status_code == 404
    assert [r["project_key"] for r in (await db_client.get(f"{ws}/github/repos", headers=ada.headers)).json()] == [
        "KUN", None
    ]

    # Disconnecting keeps the repo's address (for the CLI).
    assert (await db_client.delete(base, headers=ada.headers)).status_code == 204
    assert (await db_client.get(base, headers=ada.headers)).json() is None
    assert (await db_client.delete(base, headers=ada.headers)).status_code == 404


async def test_the_webhook_keeps_it_current(db_client: AsyncClient, github_world, deliver, github) -> None:
    ada, _, ws, kun, mob = await github_world()
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    for project, repo_id in ((kun, 9001), (mob, 9002)):
        await db_client.put(f"{ws}/projects/{project['id']}/repository",
                            json={"installation_ref": installation["id"], "github_repo_id": repo_id}, headers=ada.headers)

    push = {"ref": "refs/heads/main", "after": "a" * 40,
            "repository": {"id": 9001, "full_name": "kunemi/api-renamed", "default_branch": "main"}}
    assert (await deliver("push", push, secret="wrong")).status_code == 401
    assert (await deliver("push", push)).status_code == 202
    repo = (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json()
    assert repo["last_push_sha"] == "a" * 40 and repo["full_name"] == "kunemi/api-renamed"
    # Pushes to other branches don't count.
    await deliver("push", {**push, "ref": "refs/heads/feature", "after": "b" * 40})
    assert (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json()["last_push_sha"] == "a" * 40

    # A repo taken away from the app: its project is disconnected.
    removed = {"action": "removed", "installation": {"id": 111}, "repositories_removed": [{"id": 9002}]}
    await deliver("installation_repositories", removed)
    assert (await db_client.get(f"{ws}/projects/{mob['id']}/repository", headers=ada.headers)).json() is None
    # Uninstalled: forgotten, and its projects disconnected.
    await deliver("installation", {"action": "deleted", "installation": {"id": 111}})
    assert (await db_client.get(f"{ws}/github", headers=ada.headers)).json()["installations"] == []
    assert (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json() is None


async def test_a_push_with_a_blank_commit_message(db_client: AsyncClient, github_world, deliver, github) -> None:
    ada, _, ws, kun, _ = await github_world()
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    await db_client.put(f"{ws}/projects/{kun['id']}/repository",
                        json={"installation_ref": installation["id"], "github_repo_id": 9001}, headers=ada.headers)
    push = {"ref": "refs/heads/main", "after": "c" * 40, "head_commit": {"message": "  \n \n"},
            "repository": {"id": 9001, "full_name": "kunemi/api", "default_branch": "main"}}
    assert (await deliver("push", push)).status_code == 202
    repo = (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json()
    assert repo["last_push_sha"] == "c" * 40


async def test_a_delivery_is_applied_once(db_client: AsyncClient, github_world, deliver, github) -> None:
    ada, _, ws, kun, _ = await github_world()
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    await db_client.put(f"{ws}/projects/{kun['id']}/repository",
                        json={"installation_ref": installation["id"], "github_repo_id": 9001}, headers=ada.headers)
    push = {"ref": "refs/heads/main", "after": "a" * 40,
            "repository": {"id": 9001, "full_name": "kunemi/api", "default_branch": "main"}}
    first = await deliver("push", push, delivery="d-1")
    assert first.status_code == 202 and first.json()["result"] != "duplicate"
    # The same delivery again (redelivered or replayed) changes nothing, even with another body.
    again = await deliver("push", {**push, "after": "b" * 40}, delivery="d-1")
    assert again.status_code == 202 and again.json()["result"] == "duplicate"
    repo = (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json()
    assert repo["last_push_sha"] == "a" * 40
    # A delivery that changes nothing is recorded too.
    assert (await deliver("ping", {}, delivery="d-2")).json()["result"] == "ignored"
    assert (await deliver("ping", {}, delivery="d-2")).json()["result"] == "duplicate"
    # Another delivery is applied.
    assert (await deliver("push", {**push, "after": "b" * 40}, delivery="d-3")).json()["result"] != "duplicate"
    repo = (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json()
    assert repo["last_push_sha"] == "b" * 40


class Down:
    async def enqueue(self, name: str, **kwargs: object) -> None:
        raise ConnectionError("redis is down")


class Recording:
    def __init__(self) -> None:
        self.queued: list[tuple[str, dict]] = []

    async def enqueue(self, name: str, **kwargs: object) -> None:
        self.queued.append((name, dict(kwargs)))


def _jobs(db_client: AsyncClient, jobs: object | None):
    from dotrix_backend.core.jobs import get_jobs

    overrides = db_client._transport.app.dependency_overrides  # type: ignore[attr-defined]
    if jobs is None:
        overrides.pop(get_jobs, None)
    else:
        overrides[get_jobs] = lambda: jobs


async def _connected_push(db_client: AsyncClient, github_world) -> tuple[dict, str]:
    ada, _, ws, kun, _ = await github_world()
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    await db_client.put(f"{ws}/projects/{kun['id']}/repository",
                        json={"installation_ref": installation["id"], "github_repo_id": 9001}, headers=ada.headers)
    push = {"ref": "refs/heads/main", "after": "a" * 40,
            "repository": {"id": 9001, "full_name": "kunemi/api", "default_branch": "main"}}
    return push, kun["id"]


async def test_a_delivery_whose_syncs_fail_to_queue_is_still_followed_up_on_redelivery(
    db_client: AsyncClient, github_world, deliver, github
) -> None:
    push, project_id = await _connected_push(db_client, github_world)
    _jobs(db_client, Down())
    try:
        assert (await deliver("push", push, delivery="d-1")).status_code == 503
    finally:
        _jobs(db_client, None)
    recording = Recording()
    _jobs(db_client, recording)
    try:
        resumed = await deliver("push", push, delivery="d-1")
        assert resumed.status_code == 202 and resumed.json()["result"] == "resumed"
        assert recording.queued == [("sync_repository", {"project_id": project_id})]
        # Queued now, so a third delivery is a plain duplicate and queues nothing more.
        assert (await deliver("push", push, delivery="d-1")).json()["result"] == "duplicate"
        assert len(recording.queued) == 1
    finally:
        _jobs(db_client, None)


async def test_the_sweep_queues_follow_ups_github_never_redelivers(
    db_client: AsyncClient, github_world, deliver, github, db_session, outbox
) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select, text

    from dotrix_backend.jobs import JobContext, cleanup_expired
    from dotrix_backend.modules.integrations.connectors.models import GitHubDelivery

    push, project_id = await _connected_push(db_client, github_world)
    _jobs(db_client, Down())
    try:
        assert (await deliver("push", push, delivery="d-1")).status_code == 503
    finally:
        _jobs(db_client, None)
    app = db_client._transport.app  # type: ignore[attr-defined]
    recording = Recording()
    ctx = JobContext(app.state.runner.session_factory, app.state.settings, outbox, jobs=recording)
    await cleanup_expired(ctx)  # too soon: the delivery may still be retried by GitHub
    assert recording.queued == []
    later = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    await cleanup_expired(ctx, now=later)
    await cleanup_expired(ctx, now=later)
    assert recording.queued == [("sync_repository", {"project_id": project_id})]
    row = await db_session.scalar(select(GitHubDelivery).where(GitHubDelivery.delivery_id == "d-1"))
    await db_session.refresh(row)
    assert row.pending is None
    # Cleared as SQL NULL, not JSON null: otherwise every later sweep would select it again.
    stored = await db_session.scalar(text("select pending is null from github_deliveries where delivery_id = 'd-1'"))
    assert stored is True
    still = await db_session.scalar(select(GitHubDelivery.delivery_id).where(GitHubDelivery.pending.is_not(None)))
    assert still is None


async def test_a_malformed_delivery_id_is_refused(db_client: AsyncClient, github_world, deliver, github) -> None:
    await github_world()
    assert (await deliver("ping", {}, delivery="d-1 forged log line")).status_code == 422
    assert (await deliver("ping", {}, delivery="x" * 101)).status_code == 422


async def test_forget_an_installation(db_client: AsyncClient, github_world, github) -> None:
    ada, _, ws, kun, _ = await github_world()
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    await db_client.put(f"{ws}/projects/{kun['id']}/repository",
                        json={"installation_ref": installation["id"], "github_repo_id": 9001}, headers=ada.headers)
    gone = await db_client.delete(f"{ws}/github/installations/{installation['id']}", headers=ada.headers)
    assert gone.status_code == 204
    assert (await db_client.get(f"{ws}/projects/{kun['id']}/repository", headers=ada.headers)).json() is None
    audit = (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()
    actions = {e["action"] for e in (audit["items"] if isinstance(audit, dict) else audit)}
    assert {"github.installation_added", "project.repo_connected", "github.installation_removed"} <= actions


async def test_moving_a_project_drops_its_connection(db_client: AsyncClient, github_world, create_team, github) -> None:
    ada, _, ws, kun, _ = await github_world()
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    await db_client.put(f"{ws}/projects/{kun['id']}/repository",
                        json={"installation_ref": installation["id"], "github_repo_id": 9001}, headers=ada.headers)
    other = await create_team(ada.headers, "Other")
    moved = await db_client.post(f"{ws}/projects/{kun['id']}/move", json={"workspace_id": other["id"]}, headers=ada.headers)
    assert moved.status_code == 200, moved.text
    # The installation belongs to the old workspace: the project keeps its address, not the connection.
    there = f"/v1/workspaces/{other['id']}/projects/{kun['id']}"
    assert (await db_client.get(f"{there}/repository", headers=ada.headers)).json() is None
    assert (await db_client.get(there, headers=ada.headers)).json()["repo_url"] == "https://github.com/kunemi/api"
    assert [r["project_key"] for r in (await db_client.get(f"{ws}/github/repos", headers=ada.headers)).json()] == [None, None]


async def test_create_a_repo_in_an_organisation(db_client: AsyncClient, github_world, github) -> None:
    ada, cat, ws, kun, _ = await github_world()
    org = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                 headers=ada.headers)).json()
    personal = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 333, "code": "code-2"},
                                      headers=ada.headers)).json()
    body = {"installation_ref": org["id"], "name": "kun-app", "private": True, "description": "Kunemi"}
    assert (await db_client.post(f"{ws}/github/repos", json=body, headers=cat.headers)).status_code == 403
    res = await db_client.post(f"{ws}/github/repos", json=body, headers=ada.headers)
    assert res.status_code == 201, res.text
    repo = res.json()
    assert (repo["full_name"], repo["private"], repo["project_key"]) == ("kunemi/kun-app", True, None)
    # Ready to connect like any other.
    connect = {"installation_ref": org["id"], "github_repo_id": repo["github_repo_id"]}
    assert (await db_client.put(f"{ws}/projects/{kun['id']}/repository", json=connect, headers=ada.headers)).status_code == 200

    assert (await db_client.post(f"{ws}/github/repos", json=body, headers=ada.headers)).status_code == 409
    # GitHub doesn't let apps create repos in a person's own account.
    mine = await db_client.post(f"{ws}/github/repos", json={**body, "installation_ref": personal["id"]}, headers=ada.headers)
    assert mine.status_code == 403 and "only in organisations" in mine.json()["detail"]
    assert (await db_client.post(f"{ws}/github/repos", json={**body, "name": "bad name!"}, headers=ada.headers)).status_code == 422
    audit = (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()
    assert "github.repo_created" in {e["action"] for e in (audit["items"] if isinstance(audit, dict) else audit)}


async def test_an_idea_can_connect_code_without_losing_its_project_work(
    db_client: AsyncClient, github_world, github, agent_script
) -> None:
    ada, _, ws, _, _ = await github_world()
    made = await db_client.post(f"{ws}/projects", headers=ada.headers,
                               json={"key": "IDEA", "name": "Booking idea", "source": "docs_only", "description": "Explore booking needs"})
    assert made.status_code == 201
    project = made.json()
    base = f"{ws}/projects/{project['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "Interview first users"})).json()
    saved = await db_client.put(f"{base}/knowledge/files/requirements/users.md", headers=ada.headers,
                                json={"content": "# Users\nIndependent consultants."})
    assert saved.status_code == 200
    agent_script.say("Let's clarify the first booking workflow.")
    run_response = await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Help me explore booking needs."})
    assert run_response.status_code == 202
    run = run_response.json()
    installation = (await db_client.post(f"{ws}/github/installations", headers=ada.headers,
                                        json={"installation_id": 111, "code": "code-1"})).json()
    connected = await db_client.put(f"{base}/repository", headers=ada.headers,
                                    json={"installation_ref": installation["id"], "github_repo_id": 9001})
    assert connected.status_code == 200, connected.text
    updated = (await db_client.get(base, headers=ada.headers)).json()
    assert updated["id"] == project["id"] and updated["source"] == "docs_only"
    assert updated["description"] == "Explore booking needs" and updated["repo_url"] == "https://github.com/kunemi/api"
    assert (await db_client.get(f"{base}/issues/{issue['key']}", headers=ada.headers)).json()["id"] == issue["id"]
    assert (await db_client.get(f"{base}/knowledge/files/requirements/users.md", headers=ada.headers)).json()["content"] == "# Users\nIndependent consultants."
    assert (await db_client.get(f"{base}/agent/runs/{run['id']}", headers=ada.headers)).json()["thread_id"] == run["thread_id"]


async def test_creation_rechecks_the_confirmed_installation_before_writing(
    db_client: AsyncClient, github_world, github
) -> None:
    ada, _, ws, _, _ = await github_world()
    org = (await db_client.post(f"{ws}/github/installations", headers=ada.headers,
                                json={"installation_id": 111, "code": "code-1"})).json()
    body = {"installation_ref": org["id"], "name": "must-not-create", "private": True}
    installation = github.installations[111]
    installation["suspended_at"] = "2026-11-02T00:00:00Z"
    suspended = await db_client.post(f"{ws}/github/repos", headers=ada.headers, json=body)
    assert suspended.status_code == 403 and "suspended" in suspended.json()["detail"]
    installation.pop("suspended_at")
    installation["account"]["login"] = "transferred-owner"
    changed = await db_client.post(f"{ws}/github/repos", headers=ada.headers, json=body)
    assert changed.status_code == 403 and "owner changed" in changed.json()["detail"]
    del github.installations[111]
    removed = await db_client.post(f"{ws}/github/repos", headers=ada.headers, json=body)
    assert removed.status_code in {403, 404}
    assert len(installation["repos"]) == 2


async def test_readiness_checks_the_current_default_branch_without_initialising_the_repository(
    db_client: AsyncClient, github_world, github
) -> None:
    ada, cat, ws, kun, _ = await github_world()
    base = f"{ws}/projects/{kun['id']}/repository"
    assert (await db_client.get(f"{base}/readiness", headers=ada.headers)).json()["ready"] is False
    org = (await db_client.post(f"{ws}/github/installations", headers=ada.headers,
                                json={"installation_id": 111, "code": "code-1"})).json()
    assert (await db_client.put(base, headers=ada.headers,
                               json={"installation_ref": org["id"], "github_repo_id": 9001})).status_code == 200
    empty = (await db_client.get(f"{base}/readiness", headers=cat.headers)).json()
    assert empty["ready"] is False and "initial commit" in empty["reason"] and empty["commit_sha"] is None
    github.installations[111]["repos"][0]["default_branch"] = "trunk"
    github.branch_heads = lambda repo, branch: "a" * 40 if (repo, branch) == ("kunemi/api", "trunk") else None
    ready = (await db_client.get(f"{base}/readiness", headers=ada.headers)).json()
    assert ready == {
        "ready": True, "empty": False, "full_name": "kunemi/api", "default_branch": "trunk",
        "commit_sha": "a" * 40, "reason": None,
    }
    assert github.token_requests[-1] == {"repository_ids": [9001], "permissions": {"metadata": "read", "contents": "read"}}
    # Checking is read-only; it neither changes the saved branch nor creates a commit.
    assert (await db_client.get(base, headers=ada.headers)).json()["default_branch"] == "main"
    github.installations[111]["suspended_at"] = "2026-11-02T00:00:00Z"
    blocked = (await db_client.get(f"{base}/readiness", headers=ada.headers)).json()
    assert blocked["ready"] is False and "suspended" in blocked["reason"]
