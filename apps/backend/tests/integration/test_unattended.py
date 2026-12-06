"""Agents acting without approval: an owner's standing rule in the agent's contract, and every
guard around it (the workspace pause, briefings, automations' own switch, the instructing
person's rights, closing issues, folder access, the caps)."""
import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from dotrix_backend.modules.intelligence.agents import fx_pilot
from dotrix_backend.modules.intelligence.agents.models import AgentRuntimeBinding
from dotrix_backend.modules.intelligence.agents.unattended import Unattended, effective_specs
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role
from dotrix_engine.contracts import AgentPolicy, AgentSpec
from dotrix_engine.testing import tool_call

WRITER = {
    "name": "Writer",
    "description": "Keeps the reviews and the board current.",
    "instructions": "Write reviews and keep the board current.",
    "tools": ["knowledge.read", "knowledge.write", "board.read", "issues.create", "issues.update"],
    "access": {"reviews/*": "write"},
    "issue_types": ["bug"],
    "autonomy": {"knowledge.write": "allow", "issues.create": "allow", "issues.update": "allow"},
}
# Custom identities are retired: Nova (the project manager) carries the same contract here — it's
# the one built-in whose core role covers writing documents and working the board.
NOVA = "project-manager"
NOVA_FIELDS = ("name", "description", "instructions", "tools", "access", "issue_types", "can_call")


@pytest.fixture
def world(db_client: AsyncClient, create_team, signup, add_member):
    """Ada owns a team with project KUN and Nova allowed to act unasked; Bob is an
    admin, Cat is a member."""

    async def _make(autonomy=None):
        ada = await signup()
        bob = await signup(email="bob@example.com", name="Bob")
        cat = await signup(email="cat@example.com", name="Cat")
        team = await create_team(ada.headers)
        await add_member(team["id"], bob.id, Role.ADMIN)
        await add_member(team["id"], cat.id, Role.MEMBER)
        ws = f"/v1/workspaces/{team['id']}"
        project = (await db_client.post(f"{ws}/projects", json={"key": "KUN", "name": "Kunemi"},
                                        headers=ada.headers)).json()
        nova = (await db_client.get(f"{ws}/agents/{NOVA}", headers=ada.headers)).json()
        fields = {k: nova[k] for k in NOVA_FIELDS}
        saved = await db_client.put(f"{ws}/agents/{NOVA}", json={"agent": fields | {"autonomy": WRITER["autonomy"] if autonomy is None else autonomy}},
                                    headers=ada.headers)
        assert saved.status_code == 200, saved.text
        return ada, bob, cat, ws, f"{ws}/projects/{project['id']}"

    return _make


async def _ask(client: AsyncClient, base: str, headers, message: str = "do it") -> dict:
    return (await client.post(f"{base}/agent/runs", json={"message": message, "agent": NOVA},
                              headers=headers)).json()


async def _child(client: AsyncClient, base: str, run: dict, headers) -> dict:
    """The specialist run Nova delegated to."""
    tasks = (await client.get(f"{base}/agent/runs/{run['id']}/tasks", headers=headers)).json()
    assert len(tasks) == 1, tasks
    return (await client.get(f"{base}/agent/runs/{tasks[0]['id']}", headers=headers)).json()


async def test_allowed_changes_go_through_recorded_as_the_owner_s_rule(
    world, db_client: AsyncClient, agent_script
) -> None:
    ada, bob, _, ws, base = await world()
    issue = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Rotate keys"},
                                  headers=ada.headers)).json()
    model = agent_script.say(
        tool_call("write_file", file_path="/dotrix/progress/auth.md", content="# Auth review\n"),
        tool_call("write_file", file_path="/dotrix/requirements/auth.md", content="# Not mine\n"),
        tool_call("create_issue", type="bug", title="Token in logs", description="auth.py logs it"),
        tool_call("update_issue", key=issue["key"], status="in_progress"),
        tool_call("update_issue", key=issue["key"], status="done"),
        "Done.",
    )
    run = await _ask(db_client, base, bob.headers)
    assert run["status"] == "completed", run  # nothing waited for a person
    assert not run["approvals"]
    # Told what it may change unasked.
    assert "What you may change without asking" in str(model.received[0][0].content)

    history = (await db_client.get(f"{base}/knowledge/files/progress/auth.md/versions", headers=ada.headers)).json()
    assert history[0]["agent"] == NOVA and history[0]["approved_by_id"] == ada.id
    assert history[0]["instructed_by_id"] == bob.id
    # Folder access still applies.
    assert (await db_client.get(f"{base}/knowledge/files/requirements/auth.md", headers=ada.headers)).status_code == 404
    titles = [i["title"] for i in (await db_client.get(f"{base}/issues", headers=ada.headers)).json()]
    assert "Token in logs" in titles
    # Moved along, but closing it is a person's call.
    assert (await db_client.get(f"{base}/issues/{issue['key']}", headers=ada.headers)).json()["status"] == "in_progress"

    audit = (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()
    allowed = {e["action"] for e in audit if e["action"].endswith(".allowed")}
    assert allowed == {"knowledge.write.allowed", "issues.create.allowed", "issues.update.allowed"}
    write = next(e for e in audit if e["action"] == "knowledge.write.allowed")
    assert write["approved_by_id"] == ada.id and write["details"]["rule"] == {
        "agent": NOVA, "action": "knowledge.write", "version": 1,
    }


@pytest.mark.parametrize("legacy_binding", [False, True])
async def test_unattended_guidance_does_not_change_an_approval_waits_binding(
    world, db_client: AsyncClient, db_session, agent_script, monkeypatch, legacy_binding,
):
    # Nova can create issues without asking, but this document write still needs approval.
    ada, _, _, _, base = await world({"issues.create": "allow"})
    model = agent_script.say(
        tool_call("write_file", file_path="/dotrix/progress/review.md", content="# Review\n"), "Done.",
    )
    marker = "What you may change without asking"
    context = db_client._transport.app.state
    run_query = select(AgentRuntimeBinding)
    with monkeypatch.context() as before:
        if legacy_binding:
            before.setattr(fx_pilot, "_unattended_guidance", lambda _spec: "")
        run = await _ask(db_client, base, ada.headers, "Write the review")
        assert run["status"] == "awaiting_approval", run
    [approval] = run["approvals"]
    assert (marker in str(model.received[0][0].content)) is not legacy_binding
    run_query = run_query.where(AgentRuntimeBinding.run_id == uuid.UUID(run["id"]))
    binding = (await db_session.execute(run_query)).scalar_one()
    before_digest = binding.config_digest
    snapshot = json.loads(context.secrets.decrypt(binding.encrypted_context))
    assert ("unattended_guidance" in snapshot) is not legacy_binding
    await db_session.rollback()

    res = await db_client.post(f"{base}/agent/runs/{run['id']}/decisions", headers=ada.headers,
                               json={"decisions": [{"approval_id": approval["id"], "decision": "approve"}]})
    assert res.status_code == 200 and res.json()["status"] == "completed", res.text
    binding = (await db_session.execute(run_query)).scalar_one()
    assert binding.config_digest == before_digest
    history = await db_client.get(f"{base}/knowledge/files/progress/review.md/versions", headers=ada.headers)
    assert history.status_code == 200 and len(history.json()) == 1, history.text


async def test_paused_workspace_and_a_member_s_request_wait_for_approval(
    world, db_client: AsyncClient, agent_script
) -> None:
    ada, bob, cat, ws, base = await world()
    write = tool_call("write_file", file_path="/dotrix/progress/a.md", content="# A\n")

    # Cat can't edit documents herself, so the agent doesn't do it unasked for her.
    agent_script.say(write, "Done.")
    assert (await _ask(db_client, base, cat.headers))["status"] == "awaiting_approval"

    # Admins pause; only owners resume.
    assert (await db_client.patch(ws, json={"unattended_paused": True}, headers=cat.headers)).status_code == 403
    paused = await db_client.patch(ws, json={"unattended_paused": True}, headers=bob.headers)
    assert paused.status_code == 200 and paused.json()["unattended_paused"] is True
    agent_script.say(write, "Done.")
    assert (await _ask(db_client, base, ada.headers))["status"] == "awaiting_approval"
    assert (await db_client.patch(ws, json={"unattended_paused": False}, headers=bob.headers)).status_code == 403
    assert (await db_client.patch(ws, json={"unattended_paused": False}, headers=ada.headers)).status_code == 200

    actions = [e["action"] for e in (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()]
    assert {"workspace.unattended_paused", "workspace.unattended_resumed"} <= set(actions)


async def test_an_automation_acts_unasked_only_with_its_own_switch(
    world, db_client: AsyncClient, agent_script
) -> None:
    ada, bob, _, _, base = await world()
    made = (await db_client.post(f"{base}/automations", json={
        "name": "Reviews", "agent": NOVA, "instructions": "Write the review.", "schedule_hour": 6,
    }, headers=ada.headers)).json()
    assert made["unattended"] is False
    url = f"{base}/automations/{made['id']}"

    agent_script.say(tool_call("write_file", file_path="/dotrix/progress/a.md", content="# A\n"), "Done.")
    await db_client.post(f"{url}/run", headers=ada.headers)
    runs = (await db_client.get(f"{base}/agent/runs", headers=ada.headers)).json()
    assert runs[0]["status"] == "awaiting_approval"
    pending = [a for a in (await db_client.get(f"{base}/agent/runs/{runs[0]['id']}", headers=ada.headers)).json()["approvals"]]
    await db_client.post(f"{base}/agent/runs/{runs[0]['id']}/decisions", headers=ada.headers,
                         json={"decisions": [{"approval_id": a["id"], "decision": "reject"} for a in pending]})

    # Admins can't switch it on; owners can.
    assert (await db_client.patch(url, json={"unattended": True}, headers=bob.headers)).status_code == 403
    assert (await db_client.patch(url, json={"unattended": True}, headers=ada.headers)).json()["unattended"] is True
    agent_script.say(tool_call("write_file", file_path="/dotrix/progress/b.md", content="# B\n"), "Done.")
    await db_client.post(f"{url}/run", headers=ada.headers)
    runs = (await db_client.get(f"{base}/agent/runs", headers=ada.headers)).json()
    assert runs[0]["status"] == "completed", runs[0]
    assert (await db_client.get(f"{base}/knowledge/files/progress/b.md", headers=ada.headers)).status_code == 200


def _member(role: Role, permissions: list[str] | None = None) -> Membership:
    from dotrix_backend.modules.workspace.workspaces.models import Workspace

    member = Membership(user_id=uuid.uuid4(), role=role)
    member.workspace = Workspace(member_permissions=permissions or [])
    return member


def test_what_a_run_may_use_and_the_cap() -> None:
    spec = AgentSpec.model_validate(WRITER | {"handle": "writer"} | {
        "tools": [*WRITER["tools"], "issues.comment"],
        "autonomy": WRITER["autonomy"] | {"issues.comment": "allow"},
    })
    owner, admin = _member(Role.OWNER), _member(Role.ADMIN)

    def allows(**kw) -> list[str]:
        args = {"authors": {"writer": owner}, "instructor": owner, "paused": False, "briefing": False,
                "automation": None} | kw
        return effective_specs([spec], **args)[0].allows()

    everything = ["knowledge.write", "issues.create", "issues.update", "issues.comment"]
    assert allows() == everything
    assert allows(paused=True) == [] and allows(briefing=True) == []
    assert allows(automation=False) == ["issues.comment"]  # the low-risk ones only
    assert allows(automation=True) == everything
    # The version's author is no longer an owner: only the low-risk ones stand.
    assert allows(authors={"writer": admin}) == ["issues.comment"]
    assert allows(authors={}) == []
    # A member who can't edit documents doesn't get documents written unasked.
    assert allows(instructor=_member(Role.MEMBER)) == ["issues.create", "issues.update", "issues.comment"]

    approver = uuid.uuid4()
    unattended = Unattended(AgentPolicy([spec]), {"writer": approver}, {"writer": 3}, left=2)
    assert unattended.grant("writer", "issues.create") == (approver, {"agent": "writer", "action": "issues.create", "version": 3})
    assert isinstance(unattended.grant("writer", "issues.update"), tuple)
    assert "limit of 2" in unattended.grant("writer", "issues.update")  # type: ignore[operator]
    assert "approval" in Unattended(AgentPolicy([spec]), {}, {}, left=5).grant("writer", "issues.create")  # type: ignore[operator]


async def test_always_allow_from_a_waiting_change(world, db_client: AsyncClient, agent_script) -> None:
    ada, bob, _, ws, base = await world()
    # Lyra (product) asks before writing; owners can turn that into a standing rule from the change.
    agent_script.say(
        tool_call("delegate_tasks", tasks=[{"key": "product", "agent": "product", "brief": "write it",
                                          "expected_result": "Done", "changes_project": True}]),
        tool_call("write_file", file_path="/dotrix/requirements/a.md", content="# A\n"), "Done.", "Nova sums up.",
    )
    parent = (await db_client.post(f"{base}/agent/runs", json={"message": "write it", "agent": "product"},
                                   headers=ada.headers)).json()
    run = await _child(db_client, base, parent, ada.headers)
    change = run["approvals"][0]
    assert run["status"] == "awaiting_approval"
    assert change["agent"] == "product" and change["action"] == "knowledge.write"
    url = f"{base}/agent/runs/{run['id']}/approvals/{change['id']}/always-allow"

    assert (await db_client.post(url, headers=bob.headers)).status_code == 403  # admins can't
    allowed = await db_client.post(url, headers=ada.headers)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["autonomy"] == {"knowledge.write": "allow"} and allowed.json()["source"] == "customised"
    history = (await db_client.get(f"{ws}/agents/product/versions", headers=ada.headers)).json()
    assert history[0]["note"].startswith("Always allow knowledge.write")
    # The change itself still waits; once it's settled the next one goes straight through.
    assert (await db_client.get(f"{base}/agent/runs/{run['id']}", headers=ada.headers)).json()["status"] == "awaiting_approval"
    await db_client.post(f"{base}/agent/runs/{run['id']}/decisions", headers=ada.headers,
                         json={"decisions": [{"approval_id": change["id"], "decision": "approve"}]})
    agent_script.say(
        tool_call("delegate_tasks", tasks=[{"key": "product", "agent": "product", "brief": "and b",
                                          "expected_result": "Done", "changes_project": True}]),
        tool_call("write_file", file_path="/dotrix/requirements/b.md", content="# B\n"),
        tool_call("submit_specialist_result", summary="Done", evidence=["requirements/b.md"]),
        "Done.", "Nova sums up.",
    )
    second = (await db_client.post(f"{base}/agent/runs", json={"message": "and b", "agent": "product"},
                                   headers=ada.headers)).json()
    second_child = await _child(db_client, base, second, ada.headers)
    assert second_child["status"] == "completed", second_child
    assert not [a for a in second_child["approvals"] if a["status"] == "pending"]

    # An id that isn't one of this run's changes is 404.
    assert (await db_client.post(f"{base}/agent/runs/{run['id']}/approvals/{uuid.uuid4()}/always-allow",
                                 headers=ada.headers)).status_code == 404


async def test_a_project_override_gets_the_rule_not_the_workspace(world, db_client: AsyncClient, agent_script) -> None:
    ada, _, _, ws, base = await world()
    product = (await db_client.get(f"{ws}/agents/product", headers=ada.headers)).json()
    fields = {k: product[k] for k in ("name", "description", "instructions", "tools", "access", "issue_types", "can_call")}
    assert (await db_client.put(f"{base}/agents/product", json={"agent": fields | {"description": "Ours."}},
                                headers=ada.headers)).status_code == 200
    agent_script.say(
        tool_call("delegate_tasks", tasks=[{"key": "product", "agent": "product", "brief": "write it",
                                          "expected_result": "Done", "changes_project": True}]),
        tool_call("write_file", file_path="/dotrix/requirements/a.md", content="# A\n"), "Done.", "Nova sums up.",
    )
    parent = (await db_client.post(f"{base}/agent/runs", json={"message": "write it", "agent": "product"},
                                   headers=ada.headers)).json()
    run = await _child(db_client, base, parent, ada.headers)
    url = f"{base}/agent/runs/{run['id']}/approvals/{run['approvals'][0]['id']}/always-allow"
    saved = (await db_client.post(url, headers=ada.headers)).json()
    assert saved["scope"] == "project" and saved["autonomy"] == {"knowledge.write": "allow"}
    assert (await db_client.get(f"{ws}/agents/product", headers=ada.headers)).json()["autonomy"] == {}
