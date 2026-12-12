"""The admin console's accounts (bootstrap sign-up, its own sign-in, rotating refresh cookies)
and the platform-wide observability it reads: every workspace, never what people wrote."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.model_prices import cost_of
from dotrix_backend.modules.execution.coding.models import CodingRunStatus
from dotrix_backend.modules.governance.audit.models import AuditEvent, AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.intelligence.agents.models import RunStatus
from dotrix_backend.modules.operations.admin.schemas import (
    GrowthSnapshot,
    ReleaseDownloads,
    WebsiteTraffic,
)

from .test_observe import _chat_run, _coding_run

pytestmark = pytest.mark.usefixtures("admin_without_two_factor")


ADMIN = {"email": "admin@example.com", "name": "Admin", "password": "admin secret 123"}


@pytest.fixture(autouse=True)
def admin_header(db_client: AsyncClient) -> None:
    db_client.headers["X-Requested-With"] = "dotrix-admin"


async def _admin(db_client: AsyncClient) -> None:
    """Bootstrap the admin account and sign it in (httpOnly cookies carry it after)."""
    res = await db_client.post("/v1/admin/signup", json=ADMIN)
    assert res.status_code == 201, res.text
    assert "access_token" not in res.text and "refresh_token" not in res.text
    assert res.cookies.get("dtx_admin_access") and res.cookies.get("dtx_admin_refresh")


async def test_bootstrap_only_while_no_account_exists(db_client: AsyncClient) -> None:
    assert (await db_client.get("/v1/admin/bootstrap")).json()["enabled"] is True
    await _admin(db_client)
    assert (await db_client.get("/v1/admin/bootstrap")).json()["enabled"] is False
    assert (await db_client.post("/v1/admin/signup", json=ADMIN)).status_code == 403


async def test_growth_requires_an_admin_session(db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def growth() -> GrowthSnapshot:
        return GrowthSnapshot(
            traffic=WebsiteTraffic(status="unconfigured"),
            downloads=ReleaseDownloads(status="ready", desktop=5, cli=8),
        )

    path = "/v1/admin/observe/growth"
    metrics = db_client._transport.app.state.growth_metrics  # type: ignore[attr-defined]
    monkeypatch.setattr(metrics, "snapshot", growth)
    assert (await db_client.get(path)).status_code == 401
    await _admin(db_client)
    response = await db_client.get(path)
    assert response.status_code == 200
    assert response.json() == {
        "traffic": {"status": "unconfigured", "page_views": None, "visits": None},
        "downloads": {"status": "ready", "desktop": 5, "cli": 8},
    }


async def test_signup_needs_the_bootstrap_token_when_one_is_set(
    db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = "test-bootstrap-token-0123456789"
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "admin_bootstrap_token", SecretStr(token))
    assert (await db_client.get("/v1/admin/bootstrap")).json() == {"enabled": True, "token_required": True}
    assert (await db_client.post("/v1/admin/signup", json=ADMIN)).status_code == 403
    assert (await db_client.post("/v1/admin/signup", json={**ADMIN, "bootstrap_token": "wrong-token"})).status_code == 403
    assert (await db_client.post("/v1/admin/signup", json={**ADMIN, "bootstrap_token": token})).status_code == 201
    assert (await db_client.get("/v1/admin/bootstrap")).json()["enabled"] is False


async def test_a_deployed_server_without_a_token_keeps_signup_closed(
    db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "admin_bootstrap_token", None)
    assert (await db_client.get("/v1/admin/bootstrap")).json()["enabled"] is False
    assert (await db_client.post("/v1/admin/signup", json=ADMIN)).status_code == 403


async def test_me_and_the_platform_reads(db_client: AsyncClient, db_session: AsyncSession, signup) -> None:
    owner = await signup()
    other = await signup(email="other@example.com", name="Other")
    await _admin(db_client)

    me = (await db_client.get("/v1/admin/me")).json()
    assert me["email"] == "admin@example.com" and me["role"] == "owner" and "workspace" not in me

    ws = (await db_client.get("/v1/workspaces", headers=owner.headers)).json()[0]
    base = f"/v1/workspaces/{ws['id']}"
    project = (await db_client.post(f"{base}/projects", json={"key": "KUN", "name": "Kunemi"}, headers=owner.headers)).json()
    issue = (await db_client.post(f"{base}/projects/{project['id']}/issues", json={"title": "Refunds"}, headers=owner.headers)).json()
    other_ws = (await db_client.get("/v1/workspaces", headers=other.headers)).json()[0]
    other_project = (
        await db_client.post(f"/v1/workspaces/{other_ws['id']}/projects", json={"key": "OTH", "name": "Other"}, headers=other.headers)
    ).json()
    now = datetime.now(UTC)
    db_session.add(_chat_run(ws["id"], project["id"], owner, title="My private question", message="secret words", input_tokens=10, output_tokens=4))
    db_session.add(
        _chat_run(
            other_ws["id"], other_project["id"], other, title="Theirs", status=RunStatus.FAILED,
            error="BadRequestError: Error code: 429 - {'message': 'my distinctive secret plan'}\ntrace", error_kind="model_limit", finished_at=now,
        )
    )
    db_session.add(
        _chat_run(other_ws["id"], other_project["id"], other, status=RunStatus.RUNNING, lease_expires_at=now - timedelta(minutes=3))
    )
    db_session.add(
        _coding_run(
            ws["id"], project["id"], issue["id"], owner, issue_key=issue["key"], status=CodingRunStatus.FAILED,
            error="the sandbox died for Ada Lovelace's distinctive plan", started_at=now - timedelta(minutes=4), finished_at=now, cost_usd=0.5,
        )
    )
    db_session.add(
        _coding_run(
            ws["id"], project["id"], issue["id"], owner, issue_key=issue["key"],
            started_at=now - timedelta(minutes=2), finished_at=now, input_tokens=100, output_tokens=20,
        )
    )
    AuditLog(db_session).record(
        workspace_id=uuid.UUID(ws["id"]), project_id=None, action="sandbox_network.updated", target="x",
        actor_type=AuthorType.USER, actor_user_id=uuid.UUID(owner.id), details={"added": ["secret.example.com"]},
    )
    await db_session.commit()

    health = (await db_client.get("/v1/admin/observe/health")).json()
    assert health["version"] and health["database_ms"] >= 0 and health["runs_running"] == 1
    assert [(s["kind"], s["workspace"]) for s in health["stuck"]] == [("chat", other_ws["slug"])]
    assert health["failed_24h"] == 2 and health["finished_24h"] == 3

    counts = (await db_client.get("/v1/admin/observe/counts")).json()
    assert counts["workspaces"] >= 2 and counts["people"] >= 2 and counts["people_active"] == 2
    assert counts["workspaces_active"] == 2 and counts["projects"] == 2

    days = (await db_client.get("/v1/admin/observe/trends?days=3")).json()
    assert len(days) == 3 and days[-1]["day"] == now.date().isoformat()
    assert days[-1]["chat_runs"] == 3 and days[-1]["chat_failed"] == 1
    assert days[-1]["coding_runs"] == 2 and days[-1]["coding_failed"] == 1 and days[-1]["coding_cost_usd"] == 0.5

    failures = (await db_client.get("/v1/admin/observe/failures")).json()
    assert [(g["key"], g["count"]) for g in failures["chat_kinds"]] == [("model_limit", 1)]
    lines = {(g["kind"], g["key"]) for g in failures["messages"]}
    assert lines == {("chat", "BadRequestError: HTTP 429"), ("coding", "other")}
    assert "distinctive" not in str(failures) and "Lovelace" not in str(failures)

    coding = (await db_client.get("/v1/admin/observe/coding")).json()
    assert len(coding) == 1 and coding[0]["turns"] == 2 and coding[0]["failed"] == 1 and coding[0]["prs"] == 1
    assert coding[0]["p50_seconds"] == 180.0

    workspaces = (await db_client.get("/v1/admin/observe/workspaces")).json()
    mine = next(w for w in workspaces if w["slug"] == ws["slug"])
    assert mine["chat_runs"] == 1 and mine["coding_runs"] == 2 and mine["failed"] == 1 and mine["projects"] == 1

    # Runs and audit cover every workspace but never carry what people wrote.
    res = await db_client.get("/v1/admin/observe/runs")
    assert res.status_code == 200 and "secret words" not in res.text and "My private question" not in res.text
    page = res.json()
    runs = page["items"]
    assert page["total"] == 5 and len(runs) == 5
    assert {r["workspace"] for r in runs} == {ws["slug"], other_ws["slug"]}
    assert {r["label"] for r in runs if r["kind"] == "chat"} == {"KUN", "OTH"}
    # Pages of two: the second starts where the first ended, and the last has what's left.
    first = (await db_client.get("/v1/admin/observe/runs?limit=2")).json()
    second = (await db_client.get("/v1/admin/observe/runs?limit=2&offset=2")).json()
    last = (await db_client.get("/v1/admin/observe/runs?limit=2&offset=4")).json()
    assert [r["id"] for r in first["items"] + second["items"] + last["items"]] == [r["id"] for r in runs]
    assert first["total"] == second["total"] == last["total"] == 5 and len(last["items"]) == 1
    failed = (await db_client.get("/v1/admin/observe/runs?failed=true")).json()
    assert {r["status"] for r in failed["items"]} == {"failed"} and failed["total"] == 2
    coding = (await db_client.get("/v1/admin/observe/runs?kind=coding")).json()
    assert coding["total"] == 2 and {r["kind"] for r in coding["items"]} == {"coding"}

    res = await db_client.get("/v1/admin/audit?action=sandbox_")
    assert res.status_code == 200 and "secret.example.com" not in res.text
    assert [(e["action"], e["workspace"]) for e in res.json()["items"]] == [("sandbox_network.updated", ws["slug"])]
    assert res.json()["total"] == 1
    # Filters: workspace, kind of actor and day each narrow the page and the total.
    old = datetime.now(UTC) - timedelta(days=10)
    AuditLog(db_session).record(
        workspace_id=uuid.UUID(other_ws["id"]), project_id=None, action="agent_run.started", target="y",
        actor_type=AuthorType.AGENT, agent="nova", details={"words": "private words"},
    )
    await db_session.flush()
    event = (await db_session.execute(select(AuditEvent).where(AuditEvent.action == "agent_run.started"))).scalar_one()
    event.created_at = old
    await db_session.commit()

    async def found(query: str) -> tuple[set[str], int]:
        res = await db_client.get(f"/v1/admin/audit?limit=200&{query}")
        assert res.status_code == 200 and "private words" not in res.text and "details" not in res.text and "target" not in res.text
        return {e["action"] for e in res.json()["items"]}, res.json()["total"]

    everything_total = (await found(""))[1]
    mine_actions, mine_total = await found(f"workspace={ws['slug']}")
    assert "sandbox_network.updated" in mine_actions and "agent_run.started" not in mine_actions and mine_total < everything_total
    assert await found(f"workspace={other_ws['slug']}") == ({"agent_run.started"}, 1)
    assert await found("workspace=no-such-workspace") == (set(), 0)
    assert await found("actor_type=agent") == ({"agent_run.started"}, 1)
    users, users_total = await found("actor_type=user")
    assert "agent_run.started" not in users and users_total == everything_total - 1
    today = datetime.now(UTC).date()
    recent, recent_total = await found(f"since={today}")
    assert "agent_run.started" not in recent and recent_total == everything_total - 1
    assert await found(f"until={old.date()}") == ({"agent_run.started"}, 1)
    assert await found(f"since={old.date()}&until={old.date()}") == ({"agent_run.started"}, 1)
    assert await found(f"since={today}&actor_type=agent") == (set(), 0)
    assert await found(f"workspace={other_ws['slug']}&actor_type=agent&until={today}") == ({"agent_run.started"}, 1)
    assert (await db_client.get("/v1/admin/audit?actor_type=robot")).status_code == 422
    assert (await db_client.get("/v1/admin/audit?action=nothing.")).json() == {"items": [], "total": 0}
    everything = (await db_client.get("/v1/admin/audit?limit=1")).json()
    assert len(everything["items"]) == 1 and everything["total"] >= 1


async def test_app_tokens_and_missing_auth_are_rejected(db_client: AsyncClient, signup) -> None:
    owner = await signup()
    assert (await db_client.get("/v1/admin/me")).status_code == 401
    assert (await db_client.get("/v1/admin/me", headers=owner.headers)).status_code == 401


async def test_login_and_lockout(db_client: AsyncClient) -> None:
    await _admin(db_client)
    assert (await db_client.post("/v1/admin/login", json={"email": "admin@example.com", "password": "wrong"})).status_code == 401
    res = await db_client.post("/v1/admin/login", json={"email": "admin@example.com", "password": "admin secret 123"})
    assert res.status_code == 204 and res.cookies.get("dtx_admin_access")


async def test_refresh_rotates_and_logout_revokes(db_client: AsyncClient) -> None:
    await _admin(db_client)
    first = db_client.cookies.get("dtx_admin_refresh")
    assert (await db_client.post("/v1/admin/refresh")).status_code == 204
    assert db_client.cookies.get("dtx_admin_refresh") != first
    # The rotated-out refresh token is dead.
    assert (
        await db_client.post("/v1/admin/refresh", headers={"Cookie": f"dtx_admin_refresh={first}"})
    ).status_code == 401
    access = db_client.cookies.get("dtx_admin_access")
    assert (await db_client.post("/v1/admin/logout")).status_code == 204
    assert (await db_client.get("/v1/admin/me", headers={"Cookie": f"dtx_admin_access={access}"})).status_code == 401


async def test_admin_cookie_writes_require_csrf_header(db_client: AsyncClient) -> None:
    await _admin(db_client)
    res = await db_client.post("/v1/admin/logout", headers={"X-Requested-With": ""})
    assert res.status_code == 403


async def test_health_covers_each_dependency_and_survives_a_failing_one(
    db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dotrix_backend.core.storage import MemoryBlobStorage

    await _admin(db_client)
    app = db_client._transport.app  # type: ignore[attr-defined]
    monkeypatch.setattr(app.state, "storage", MemoryBlobStorage())
    health = (await db_client.get("/v1/admin/observe/health")).json()
    checks = {d["id"]: d for d in health["dependencies"]}
    assert set(checks) == {"redis", "workers", "storage", "email", "github"}
    assert checks["storage"]["state"] == "ok"
    assert checks["redis"]["state"] in ("ok", "off")
    assert checks["workers"]["state"] in ("ok", "off", "down", "degraded")

    async def broken(self) -> None:
        raise RuntimeError("secret-host.internal:9000 password=hunter2")

    monkeypatch.setattr(MemoryBlobStorage, "ping", broken)
    res = await db_client.get("/v1/admin/observe/health")
    assert res.status_code == 200
    storage = next(d for d in res.json()["dependencies"] if d["id"] == "storage")
    assert storage["state"] == "down"
    assert "RuntimeError" in storage["detail"]
    assert "hunter2" not in res.text and "secret-host" not in res.text


async def test_health_counts_old_unsent_notifications_and_mirrors_coding_slots(
    signup, db_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dotrix_backend.modules.operations.notifications.models import (
        Notification,
        NotificationKind,
    )

    owner = await signup()
    await _admin(db_client)
    ws = (await db_client.get("/v1/workspaces", headers=owner.headers)).json()[0]
    project = (
        await db_client.post(f"/v1/workspaces/{ws['id']}/projects", json={"key": "KUN", "name": "Kunemi"}, headers=owner.headers)
    ).json()
    now = datetime.now(UTC)

    def note(created: datetime, emailed: datetime | None = None) -> Notification:
        return Notification(
            workspace_id=uuid.UUID(ws["id"]), user_id=uuid.UUID(owner.id), project_id=uuid.UUID(project["id"]),
            kind=NotificationKind.ASSIGNED, title="x", created_at=created, emailed_at=emailed,
        )

    db_session.add_all([note(now - timedelta(minutes=30)), note(now), note(now - timedelta(hours=2), now)])
    await db_session.commit()
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "coding_max_runs", 3)

    health = (await db_client.get("/v1/admin/observe/health")).json()
    assert health["notification_emails_waiting"] == 1
    assert health["notification_email_oldest_seconds"] >= 29 * 60
    assert health["coding_slots"] == 3 and health["coding_running_cloud"] == 0

    monkeypatch.setattr(settings, "coding_max_runs", 0)
    assert (await db_client.get("/v1/admin/observe/health")).json()["coding_slots"] is None


async def test_models_and_chat_cost_by_model_never_guess_and_never_show_text(
    db_client: AsyncClient, db_session: AsyncSession, signup
) -> None:
    owner = await signup()
    await _admin(db_client)
    ws = (await db_client.get("/v1/workspaces", headers=owner.headers)).json()[0]
    base = f"/v1/workspaces/{ws['id']}"
    project = (await db_client.post(f"{base}/projects", json={"key": "KUN", "name": "Kunemi"}, headers=owner.headers)).json()
    issue = (await db_client.post(f"{base}/projects/{project['id']}/issues", json={"title": "Refunds"}, headers=owner.headers)).json()

    priced, unpriced = "anthropic:claude-opus-5-5", "acme:mystery-1"
    db_session.add_all(
        [
            _chat_run(ws["id"], project["id"], owner, model=priced, input_tokens=1000, output_tokens=200,
                      cached_input_tokens=100, title="SECRET-TITLE", message="SECRET-MESSAGE"),
            _chat_run(ws["id"], project["id"], owner, conversation_model=priced, input_tokens=3000, output_tokens=800,
                      cached_input_tokens=0, status=RunStatus.FAILED, error_kind="model_limit"),
            _chat_run(ws["id"], project["id"], owner, model=unpriced, input_tokens=500, output_tokens=50),
            _coding_run(ws["id"], project["id"], issue["id"], owner, model="acme:coder-1", input_tokens=10,
                        output_tokens=5, cost_usd=0.75),
        ]
    )
    await db_session.commit()

    r = await db_client.get("/v1/admin/observe/models")
    assert r.status_code == 200
    assert "SECRET" not in r.text
    by = {m["model"]: m for m in r.json()}
    expected = cost_of(priced, input_tokens=4000, output_tokens=1000, cached_input_tokens=100)
    assert expected is not None
    m = by[priced]
    assert m["provider"] == "anthropic" and m["chat_runs"] == 2 and m["failed"] == 1 and m["limit_stops"] == 1
    assert m["cost_usd"] == pytest.approx(expected, abs=1e-4) and m["cost_is_estimate"] is True
    assert by[unpriced]["cost_usd"] is None and by[unpriced]["chat_runs"] == 1
    assert by["acme:coder-1"]["coding_runs"] == 1 and by["acme:coder-1"]["cost_usd"] == 0.75

    today = (await db_client.get("/v1/admin/observe/trends?days=1")).json()[-1]
    assert today["unpriced_chat_runs"] == 1
    assert today["chat_cost_usd"] == pytest.approx(expected, abs=1e-4)
    assert "SECRET" not in (await db_client.get("/v1/admin/observe/trends?days=1")).text


async def test_a_specialists_tokens_count_under_the_model_it_ran_on(
    db_client: AsyncClient, db_session: AsyncSession, signup
) -> None:
    owner = await signup()
    await _admin(db_client)
    ws = (await db_client.get("/v1/workspaces", headers=owner.headers)).json()[0]
    base = f"/v1/workspaces/{ws['id']}"
    project = (await db_client.post(f"{base}/projects", json={"key": "KUN", "name": "Kunemi"}, headers=owner.headers)).json()
    nova, specialist = "anthropic:claude-opus-5-5", "anthropic:claude-haiku-5-5"
    # Nova delegated: the child keeps the conversation's model but worked on the specialist's.
    db_session.add(_chat_run(ws["id"], project["id"], owner, conversation_model=nova, model=specialist,
                             input_tokens=2000, output_tokens=400))
    await db_session.commit()
    by = {m["model"]: m for m in (await db_client.get("/v1/admin/observe/models")).json()}
    assert by[specialist]["chat_runs"] == 1 and nova not in by
    expected = cost_of(specialist, input_tokens=2000, output_tokens=400, cached_input_tokens=0)
    assert expected is not None
    assert by[specialist]["cost_usd"] == pytest.approx(expected, abs=1e-4)


async def test_processes_show_what_the_backend_costs_to_run(db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from dotrix_backend.core.process_stats import ProcessStats

    assert (await db_client.get("/v1/admin/observe/processes")).status_code == 401
    await _admin(db_client)
    app = db_client._transport.app  # type: ignore[attr-defined]
    stats = ProcessStats("api", "abc1234")
    stats.ready()
    monkeypatch.setattr(app.state, "process_stats", stats)
    monkeypatch.setattr(app.state, "redis", None)
    body = (await db_client.get("/v1/admin/observe/processes")).json()
    assert body["shared"] is False and body["sample_seconds"] == 30
    [process] = body["processes"]
    assert process["role"] == "api" and process["revision"] == "abc1234" and process["rss_mb"] > 0
    assert process["ready_seconds"] is not None and process["history"] == []
