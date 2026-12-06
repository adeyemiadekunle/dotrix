"""Agent runs through the API, with a scripted model (no API key needed)."""
import uuid

import pytest
from httpx import AsyncClient

from dotrix_backend.modules.workspace.workspaces.models import Role
from dotrix_engine.builtins import DEFAULT_RUN_TOKEN_BUDGET
from dotrix_engine.testing import ScriptedReply, assistant_message, tool_call


@pytest.fixture
def project(db_client: AsyncClient, create_team, signup):
    async def _make():
        ada = await signup()
        team = await create_team(ada.headers)
        created = (
            await db_client.post(
                f"/v1/workspaces/{team['id']}/projects", json={"key": "KUN", "name": "Kunemi"},
                headers=ada.headers,
            )
        ).json()
        base = f"/v1/workspaces/{team['id']}/projects/{created['id']}"
        return ada, team, base

    return _make


async def run(client: AsyncClient, base: str, headers, message: str = "hello", **extra):
    res = await client.post(f"{base}/agent/runs", json={"message": message, **extra}, headers=headers)
    assert res.status_code == 202, res.text
    return res.json()


async def budget(client: AsyncClient, base: str, headers, tokens: int | None, agent: str = "project-manager") -> None:
    """Give a built-in agent a token budget for each run it leads (its contract's `budget_tokens`)."""
    from dotrix_backend.modules.intelligence.agent_definitions.schemas import AgentFields

    url = f"{base.split('/projects/')[0]}/agents/{agent}"
    current = (await client.get(url, headers=headers)).json()
    fields = {name: current[name] for name in AgentFields.model_fields if name in current}
    saved = await client.put(url, json={"agent": {**fields, "budget_tokens": tokens}}, headers=headers)
    assert saved.status_code == 200 and saved.json()["budget_tokens"] == tokens, saved.text


async def decide(client: AsyncClient, base: str, run_: dict, headers, *choices):
    """choices: ("approve",) or ("reject", "reason") per pending approval, in order."""
    pending = [a for a in run_["approvals"] if a["status"] == "pending"]
    decisions = [
        {"approval_id": a["id"], "decision": c[0], "reason": c[1] if len(c) > 1 else None}
        for a, c in zip(pending, choices, strict=True)
    ]
    return await client.post(
        f"{base}/agent/runs/{run_['id']}/decisions", json={"decisions": decisions}, headers=headers
    )


async def read(client: AsyncClient, base: str, path: str, headers) -> str:
    return (await client.get(f"{base}/knowledge/files/{path}", headers=headers)).json()["content"]


# -- chat -----------------------------------------------------------------------------


@pytest.mark.parametrize("reason", ["max_tokens", "refusal", "cancelled", "unknown"])
async def test_acp_does_not_complete_an_unsuccessful_turn(project, db_client, monkeypatch, reason):
    from dotrix_backend.modules.intelligence.agents import acp_host
    from dotrix_engine.runtimes import TurnResult

    app = db_client._transport.app
    app.state.runner.settings.one_agent_acp = True

    async def stopped(*_args, **_kwargs):
        return TurnResult(text="An incomplete reply", stop_reason=reason)

    monkeypatch.setattr(acp_host, "run_fx_acp_turn", stopped)
    ada, _, base = await project()
    result = await run(db_client, base, ada.headers, "Review the project", chat_runtime="fx_acp")
    assert result["status"] == "failed", result


async def test_chat_run_completes(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    model = agent_script.say("We're in the discovery phase.")
    done = await run(db_client, base, ada.headers, "Where are we?")
    assert done["status"] == "completed" and done["kind"] == "chat"
    assert done["reply"] == "We're in the discovery phase."
    assert done["requested_by_id"] == ada.id and done["approvals"] == []
    # The project's agent rules reach the model.
    system = str(model.received[0][0].content)
    assert "You are working on the Kunemi project." in system

    again = (await db_client.get(f"{base}/agent/runs/{done['id']}", headers=ada.headers)).json()
    assert again["reply"] == done["reply"]


async def test_conversation_threads(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say("First answer.", "Second answer.")
    first = await run(db_client, base, ada.headers, "one")
    second = await run(db_client, base, ada.headers, "two", thread_id=first["thread_id"])
    assert second["thread_id"] == first["thread_id"] and second["reply"] == "Second answer."
    thread = (
        await db_client.get(f"{base}/agent/runs", params={"thread_id": first["thread_id"]}, headers=ada.headers)
    ).json()
    assert [r["message"] for r in thread] == ["two", "one"]


async def test_workspace_conversations(project, db_client: AsyncClient, agent_script, signup, add_member) -> None:
    ada, team, base = await project()
    ws = f"/v1/workspaces/{team['id']}"
    other = (await db_client.post(f"{ws}/projects", json={"key": "MOB", "name": "Mobile"}, headers=ada.headers)).json()
    other_base = f"{ws}/projects/{other['id']}"
    agent_script.say("One.", "Two.", "Three.")
    first = await run(db_client, base, ada.headers, "What's blocking the release?")
    await run(db_client, other_base, ada.headers, "Plan offline sync")
    await run(db_client, base, ada.headers, "And after that?", thread_id=first["thread_id"])

    threads = (await db_client.get(f"{ws}/threads", headers=ada.headers)).json()
    # Most recently active first, each named by its first message, with its project.
    assert [(t["project_key"], t["title"]) for t in threads] == [
        ("KUN", "What's blocking the release"),
        ("MOB", "Plan offline sync"),
    ]
    assert threads[0]["thread_id"] == first["thread_id"] and threads[0]["waiting"] is False

    # Conversations are private: a colleague sees only their own, and none in a restricted
    # project they aren't on.
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    assert (await db_client.get(f"{ws}/threads", headers=bob.headers)).json() == []
    await db_client.patch(other_base, json={"access": "restricted"}, headers=ada.headers)
    agent_script.say("Two things block it.", "Mine.")
    await run(db_client, base, bob.headers, "What's mine to do?")
    seen = (await db_client.get(f"{ws}/threads", headers=bob.headers)).json()
    assert [(t["project_key"], t["title"]) for t in seen] == [("KUN", "What's mine to do")]
    assert len((await db_client.get(f"{ws}/threads", headers=ada.headers)).json()) == 2  # not Bob's


async def test_project_home_is_private_resumable_and_stable(
    project, db_client: AsyncClient, db_session, agent_script, signup, add_member,
) -> None:
    from sqlalchemy import update

    from dotrix_backend.modules.intelligence.agents.models import AgentRun, ChatRuntime

    ada, team, base = await project()
    ws = f"/v1/workspaces/{team['id']}"
    project_id = base.rsplit("/", 1)[1]
    bob = await signup(email="home-bob@example.com")
    await add_member(team["id"], bob.id, Role.MEMBER)
    agent_script.say("Legacy.", "Home.", "Recent.", "Bob's.", "Another.", "Out of scope.")
    legacy = await run(db_client, base, ada.headers, "Historical DeepAgents")
    home = await run(db_client, base, ada.headers, "Ada's home")
    recent = await run(db_client, base, ada.headers, "Ada's newer brief")
    bob_home = await run(db_client, base, bob.headers, "Bob's home")
    other = (await db_client.post(
        f"{ws}/projects", json={"key": "OTH", "name": "Other"}, headers=ada.headers,
    )).json()
    cross_project = await run(db_client, f"{ws}/projects/{other['id']}", ada.headers, "Other home")
    # Simulate an old thread without admitting a new run on the retired runtime.
    await db_session.execute(update(AgentRun).where(AgentRun.id == uuid.UUID(legacy["id"])).values(
        chat_runtime=ChatRuntime.DEEPAGENTS,
    ))
    await db_session.commit()

    response = await db_client.get(f"{ws}/threads", params={"project_id": project_id}, headers=ada.headers)
    assert response.status_code == 200, response.text
    assert [(t["thread_id"], t["is_primary"]) for t in response.json()] == [
        (home["thread_id"], True), (recent["thread_id"], False), (legacy["thread_id"], False),
    ]
    assert [t["can_resume"] for t in response.json()] == [True, True, False]
    await db_client.patch(base, json={"unified_conversation": True}, headers=ada.headers)
    cross_user = await db_client.post(
        f"{base}/agent/runs", json={"message": "Not mine", "thread_id": bob_home["thread_id"]}, headers=ada.headers,
    )
    assert cross_user.status_code == 404
    archived = await db_client.post(
        f"{base}/agent/runs", json={"message": "Old runtime", "thread_id": legacy["thread_id"]}, headers=ada.headers,
    )
    assert archived.status_code == 409
    conflicting = await db_client.post(
        f"{base}/agent/runs",
        json={"message": "Ambiguous start", "thread_id": home["thread_id"], "new_thread": True}, headers=ada.headers,
    )
    assert conflicting.status_code == 422

    # A tight history cap must not push the home out of the response.
    limited = (await db_client.get(
        f"{ws}/threads", params={"project_id": project_id, "limit": 1}, headers=ada.headers,
    )).json()
    assert [t["thread_id"] for t in limited] == [home["thread_id"]]
    owned = (await db_client.get(f"{ws}/threads", params={"project_id": project_id}, headers=bob.headers)).json()
    assert [(t["thread_id"], t["is_primary"]) for t in owned] == [(bob_home["thread_id"], True)]
    assert (await db_client.get(
        f"{base}/agent/runs", params={"thread_id": legacy["thread_id"]}, headers=ada.headers,
    )).json()[0]["id"] == legacy["id"]
    workspace = (await db_client.get(f"{ws}/threads", headers=ada.headers)).json()
    assert workspace[0]["thread_id"] == cross_project["thread_id"]
    assert not any(t["is_primary"] for t in workspace)
    await db_client.patch(base, json={"access": "restricted"}, headers=ada.headers)
    assert (await db_client.get(f"{ws}/threads", params={"project_id": project_id}, headers=bob.headers)).json() == []


async def test_workspace_agent_usage(project, db_client: AsyncClient, agent_script, signup, add_member) -> None:
    ada, team, base = await project()
    ws = f"/v1/workspaces/{team['id']}"
    agent_script.say("One.", "Two.")
    await run(db_client, base, ada.headers, "hello")
    await run(db_client, base, ada.headers, "again", agent="research")

    usage = (await db_client.get(f"{ws}/agent-usage", params={"days": 7}, headers=ada.headers)).json()
    assert usage["days"] == 7 and usage["runs"] == 2
    assert usage["input_tokens"] >= 0 and usage["approved"] == 0 and usage["rejected"] == 0
    assert sorted((a["agent"], a["runs"]) for a in usage["by_agent"]) == [("auto", 2)]

    # Spend is for owners and admins.
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    assert (await db_client.get(f"{ws}/agent-usage", headers=bob.headers)).status_code == 403


async def test_new_threads_get_titles(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    model = agent_script.say("Here's the board.", "And more.")
    first = await run(db_client, base, ada.headers, "Hi, can you tell me what's open on the board right now, and what's blocked?")
    # Made from the message by rules (titles.py): no model call for it.
    assert first["title"] == "What's open on the board right now…"
    assert len(model.received) == 1
    follow_up = await run(db_client, base, ada.headers, "Thanks", thread_id=first["thread_id"])
    assert follow_up["title"] is None  # only a thread's first run carries its title
    assert len(model.received) == 2


async def test_built_in_requests_have_fixed_titles(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say("All quiet.")
    brief = (await db_client.post(f"{base}/agent/briefing", headers=ada.headers)).json()
    assert brief["title"] == "Daily briefing"


def empty_turn() -> ScriptedReply:
    """How Gemini sometimes ends a turn after tool calls: no text, no tool calls."""
    return assistant_message(content=[], response_metadata={"finish_reason": "STOP"})


@pytest.mark.parametrize("reply", [empty_turn(), assistant_message(reasoning="Let me summarise.")])
async def test_fx_never_records_empty_or_thinking_output_as_a_reply(project, db_client, agent_script, reply):
    ada, _, base = await project()
    model = agent_script.say(reply)
    done = await run(db_client, base, ada.headers, "Summarise")
    assert done["chat_runtime"] == "fx"
    assert "Let me summarise." not in (done["reply"] or "")
    assert len(model.received) >= 1
    [shown] = (await db_client.get(f"{base}/agent/runs", headers=ada.headers)).json()
    assert shown["message"] == "Summarise"


async def test_thread_trace_present_only_for_kept_steps(project, db_client, db_session, agent_script) -> None:
    from dotrix_backend.modules.intelligence.agents.events import add_event
    from dotrix_backend.modules.intelligence.agents.models import AgentRun, RunEventKind

    ada, _, base = await project()
    agent_script.say("A plain answer.")
    done = await run(db_client, base, ada.headers, "A plain question")
    run_url = f"{base}/agent/runs/{done['id']}"
    thread_url = f"{base}/agent/runs?thread_id={done['thread_id']}"
    assert not (await db_client.get(run_url, headers=ada.headers)).json()["has_trace"]
    assert not (await db_client.get(thread_url, headers=ada.headers)).json()[0]["has_trace"]
    row = await db_session.get(AgentRun, uuid.UUID(done["id"]))
    assert row is not None
    await add_event(db_session, row, RunEventKind.ACTIVITY, {"label": "Read project overview"})
    await db_session.commit()
    assert (await db_client.get(run_url, headers=ada.headers)).json()["has_trace"]
    assert (await db_client.get(thread_url, headers=ada.headers)).json()[0]["has_trace"]
    saved = await db_client.get(f"{run_url}/events?trace_only=true", headers=ada.headers)
    assert saved.status_code == 200, saved.text
    assert [(event["kind"], event["data"]) for event in saved.json()["events"]] == [
        ("activity", {"label": "Read project overview"}),
    ]


async def test_text_before_an_empty_final_turn_is_the_reply(
    project, db_client: AsyncClient, agent_script
) -> None:
    ada, _, base = await project()
    answered = tool_call("read_file", file_path="/dotrix/project.md")
    answered.content = "It's a logistics platform. Checking the details."
    model = agent_script.say(answered, empty_turn(), "unused")
    done = await run(db_client, base, ada.headers, "What is this?")
    assert done["reply"] == "It's a logistics platform. Checking the details."
    assert len(model.received) == 2  # not asked again


async def test_no_reply_even_when_asked_again_fails(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    model = agent_script.say(empty_turn(), assistant_message(content=""))
    done = await run(db_client, base, ada.headers, "Hello?")
    assert done["status"] == "failed" and not done["reply"]
    assert "did not complete a reply" in done["error"]
    assert len(model.received) == 2


async def test_fx_keeps_a_real_done_reply(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    model = agent_script.say("Done.")
    done = await run(db_client, base, ada.headers, "Reply with Done.")
    assert done["status"] == "completed" and done["reply"] == "Done."
    assert len(model.received) == 1


async def test_fx_empty_reply_retry_cannot_apply_changes(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    original = await read(db_client, base, "roadmap.md", ada.headers)
    model = agent_script.say(
        empty_turn(),
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="Not authorised"),
        "Must not send another request",
    )
    done = await run(db_client, base, ada.headers, "Summarise the project")
    assert done["status"] == "failed" and not done["approvals"]
    assert len(model.received) == 2
    assert await read(db_client, base, "roadmap.md", ada.headers) == original


# -- approvals --------------------------------------------------------------------------


async def test_write_waits_for_approval_then_applies(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say(
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="# Roadmap\n\nPhase 1: core.\n"),
        "Action complete: updated roadmap.md.",
    )
    paused = await run(db_client, base, ada.headers, "Update the roadmap with phase 1")
    assert paused["status"] == "awaiting_approval"
    [approval] = paused["approvals"]
    assert approval["tool"] == "write_file" and approval["target"] == "/dotrix/roadmap.md"
    assert "+Phase 1: core." in approval["diff"] and "-_Phases, milestones" in approval["diff"]
    # Nothing is written before approval.
    assert "Phase 1" not in await read(db_client, base, "roadmap.md", ada.headers)
    queue = (await db_client.get(f"{base}/agent/approvals", headers=ada.headers)).json()
    assert [a["id"] for a in queue] == [approval["id"]]

    res = await decide(db_client, base, paused, ada.headers, ("approve",))
    assert res.status_code == 200, res.text
    done = res.json()
    assert done["status"] == "completed" and done["reply"] == "Action complete: updated roadmap.md."
    assert done["approvals"][0]["status"] == "approved" and done["approvals"][0]["decided_by_id"] == ada.id
    assert "Phase 1: core." in await read(db_client, base, "roadmap.md", ada.headers)

    [latest, *_] = (await db_client.get(f"{base}/knowledge/files/roadmap.md/versions", headers=ada.headers)).json()
    assert (latest["author_type"], latest["agent"]) == ("agent", "project-manager")
    assert latest["instructed_by_id"] == ada.id and latest["approved_by_id"] == ada.id
    assert (await db_client.get(f"{base}/agent/approvals", headers=ada.headers)).json() == []


async def test_workspace_approvals_queue(
    project, db_client: AsyncClient, agent_script, add_member, signup, create_team
) -> None:
    ada, team, base = await project()
    agent_script.say(
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="# Roadmap\n\nPhase 1.\n"),
        "Done.",
    )
    paused = await run(db_client, base, ada.headers, "Update the roadmap")
    queue_url = f"/v1/workspaces/{team['id']}/approvals"

    [item] = (await db_client.get(queue_url, headers=ada.headers)).json()
    assert item["id"] == paused["approvals"][0]["id"] and item["run_id"] == paused["id"]
    assert (item["project_key"], item["project_name"]) == ("KUN", "Kunemi")
    assert item["run_message"] == "Update the roadmap" and item["requested_by_id"] == ada.id
    assert "+Phase 1." in item["diff"]

    guest = await signup(email="guest@example.com", name="Guest")
    await add_member(team["id"], guest.id, Role.GUEST)
    assert (await db_client.get(queue_url, headers=guest.headers)).status_code == 403
    eve = await signup(email="eve@example.com", name="Eve")
    await create_team(eve.headers)
    assert (await db_client.get(queue_url, headers=eve.headers)).status_code == 404  # not her workspace

    assert (await decide(db_client, base, paused, ada.headers, ("approve",))).status_code == 200
    assert (await db_client.get(queue_url, headers=ada.headers)).json() == []


async def test_rejected_write_is_not_applied(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    model = agent_script.say(
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="Something else"),
        "Understood, I left the vision as it is.",
    )
    paused = await run(db_client, base, ada.headers, "rewrite the vision")
    before = await read(db_client, base, "roadmap.md", ada.headers)
    done = (await decide(db_client, base, paused, ada.headers, ("reject", "Keep the current roadmap"))).json()
    assert done["status"] == "completed" and done["approvals"][0]["reason"] == "Keep the current roadmap"
    assert await read(db_client, base, "roadmap.md", ada.headers) == before
    # The reason goes back to the agent.
    assert "Keep the current roadmap" in str(model.received[-1])


async def test_folder_permissions_apply_even_after_approval(
    project, db_client: AsyncClient, agent_script
) -> None:
    ada, _, base = await project()
    model = agent_script.say(
        # The Project Manager may only read requirements/ (Product owns it).
        tool_call("write_file", file_path="/dotrix/requirements/product.md", content="PM edit"),
        "I'll ask the Product agent instead.",
    )
    done = await run(db_client, base, ada.headers, "change the requirements")
    assert done["status"] == "completed" and not done["approvals"]
    assert await read(db_client, base, "requirements/product.md", ada.headers) == "# Product requirements\n"
    assert any("Permission denied" in str(m.content) and "requirements/product.md" in str(m.content)
               for m in model.received[-1] if m.type == "tool")


async def test_subagent_writes_are_attributed_to_its_role(
    project, db_client: AsyncClient, agent_script
) -> None:
    ada, _, base = await project()
    agent_script.say(
        # PM delegates to the Product agent...
        tool_call("delegate_tasks", tasks=[{"key": "story", "agent": "product", "brief": "Add a scheduled-delivery story",
                                          "expected_result": "Story", "changes_project": True}]),
        # ...which writes its own folder...
        tool_call("write_file", file_path="/dotrix/requirements/product.md", content="# Scheduled delivery"),
        "Story written.",
        # ...and the PM reports back.
        "Product added the story.",
    )
    paused = await run(db_client, base, ada.headers, "add a scheduled delivery story")
    assert paused["status"] == "waiting_children"
    children = (await db_client.get(f"{base}/agent/runs/{paused['id']}/tasks", headers=ada.headers)).json()
    child = (await db_client.get(f"{base}/agent/runs/{children[0]['id']}", headers=ada.headers)).json()
    await decide(db_client, base, child, ada.headers, ("approve",))
    done = (await db_client.get(f"{base}/agent/runs/{paused['id']}", headers=ada.headers)).json()
    assert done["status"] == "completed", done
    assert await read(db_client, base, "requirements/product.md", ada.headers) == "# Scheduled delivery"
    [latest, *_] = (
        await db_client.get(f"{base}/knowledge/files/requirements/product.md/versions", headers=ada.headers)
    ).json()
    assert latest["agent"] == "product"


async def test_a_briefing_is_one_model_call_without_tools(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    model = agent_script.say("Briefing: discovery phase, nothing blocked.", "Nothing is blocked.")
    brief = (await db_client.post(f"{base}/agent/briefing", headers=ada.headers)).json()
    assert brief["status"] == "completed" and brief["reply"] == "Briefing: discovery phase, nothing blocked."
    assert len(model.received) == 1 and not model.tools_received[0]
    system = str(model.received[0][0].content)
    assert "You have no tools in this step" in system and "# Project context: Kunemi (KUN)" in system
    # A follow-up in the same conversation goes to the team, with the briefing in its history.
    follow = await run(db_client, base, ada.headers, "Any blockers?", thread_id=brief["thread_id"])
    assert follow["reply"] == "Nothing is blocked."
    assert follow["thread_id"] == brief["thread_id"]


async def test_briefing_is_read_only(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say(
        tool_call("write_file", file_path="/dotrix/progress/blocked.md", content="changed"),  # provider asks for an unoffered tool
        "Briefing: discovery phase, nothing blocked.",
    )
    res = await db_client.post(f"{base}/agent/briefing", headers=ada.headers)
    assert res.status_code == 202
    brief = res.json()
    assert brief["kind"] == "briefing" and brief["status"] == "completed"
    assert brief["reply"] == "Briefing: discovery phase, nothing blocked."
    assert brief["approvals"] == []
    assert await read(db_client, base, "progress/blocked.md", ada.headers) == "# Blocked\n"


# -- rules and errors -----------------------------------------------------------------------


async def test_decisions_must_cover_every_pending_approval(
    project, db_client: AsyncClient, agent_script
) -> None:
    ada, _, base = await project()
    agent_script.say(tool_call("write_file", file_path="/dotrix/roadmap.md", content="x"), "ok")
    paused = await run(db_client, base, ada.headers)
    url = f"{base}/agent/runs/{paused['id']}/decisions"
    bogus = {"decisions": [{"approval_id": "00000000-0000-0000-0000-000000000000", "decision": "approve"}]}
    assert (await db_client.post(url, json=bogus, headers=ada.headers)).status_code == 422
    assert (await decide(db_client, base, paused, ada.headers, ("approve",))).status_code == 200
    # Already decided: the run isn't waiting any more.
    assert (await decide(db_client, base, paused, ada.headers, ("approve",))).status_code == 409


async def test_thread_rules(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say(tool_call("write_file", file_path="/dotrix/roadmap.md", content="x"), "ok")
    paused = await run(db_client, base, ada.headers)
    busy = await db_client.post(
        f"{base}/agent/runs", json={"message": "and?", "thread_id": paused["thread_id"]}, headers=ada.headers
    )
    assert busy.status_code == 409 and busy.json()["type"].endswith("/thread_busy")
    unknown = await db_client.post(
        f"{base}/agent/runs",
        json={"message": "hi", "thread_id": "00000000-0000-0000-0000-000000000000"},
        headers=ada.headers,
    )
    assert unknown.status_code == 404


async def test_no_model_key_is_503(project, db_client: AsyncClient) -> None:
    ada, _, base = await project()
    db_client._transport.app.state.runner.model_factory = None
    res = await db_client.post(f"{base}/agent/runs", json={"message": "hi"}, headers=ada.headers)
    assert res.status_code == 503 and res.json()["type"].endswith("/model_unavailable")


async def test_agent_permissions(project, db_client: AsyncClient, agent_script, add_member, signup) -> None:
    ada, team, base = await project()
    guest = await signup(email="guest@example.com", name="Guest")
    eve = await signup(email="eve@example.com", name="Eve")
    await add_member(team["id"], guest.id, Role.GUEST)
    agent_script.say(tool_call("write_file", file_path="/dotrix/roadmap.md", content="x"), "ok")
    paused = await run(db_client, base, ada.headers)

    body = {"message": "hi"}
    # Guests are workspace members without chat permission; outsiders can't see the project.
    assert (await db_client.post(f"{base}/agent/runs", json=body, headers=guest.headers)).status_code == 403
    assert (await db_client.post(f"{base}/agent/runs", json=body, headers=eve.headers)).status_code == 404
    assert (await decide(db_client, base, paused, eve.headers, ("approve",))).status_code == 404


async def test_audit_log(project, db_client: AsyncClient, agent_script, add_member, signup) -> None:
    ada, team, base = await project()
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    # roadmap.md belongs to the Project Manager, so the approved write goes through.
    agent_script.say(tool_call("write_file", file_path="/dotrix/roadmap.md", content="New"), "done")
    paused = await run(db_client, base, ada.headers)
    await decide(db_client, base, paused, ada.headers, ("approve",))

    audit_url = f"/v1/workspaces/{team['id']}/audit"
    events = (await db_client.get(audit_url, headers=ada.headers)).json()
    actions = [e["action"] for e in events]
    for expected in ("agent_run.started", "agent_run.awaiting_approval", "approval.approved",
                     "knowledge.write", "agent_run.completed"):
        assert expected in actions, expected
    write = next(e for e in events if e["action"] == "knowledge.write" and e["agent"])
    assert write["target"] == "roadmap.md" and write["agent"] == "project-manager"
    assert write["instructed_by_id"] == ada.id and write["approved_by_id"] == ada.id
    # Only owners and admins read the audit log.
    assert (await db_client.get(audit_url, headers=bob.headers)).status_code == 403



# -- project setup: the architecture overview ---------------------------------------------


async def test_architecture_draft_is_setup_work(
    project, db_client: AsyncClient, agent_script, add_member, signup
) -> None:
    ada, team, base = await project()
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    url = f"{base}/agent/architecture-draft"
    body = {"repo_summary": "apps/web (Next.js), apps/api (FastAPI), Postgres"}

    assert (await db_client.post(url, json=body, headers=bob.headers)).status_code == 403
    model = agent_script.say(
        tool_call("write_file", call_id="unrelated", file_path="/dotrix/architecture/unrelated.md", content="# Extra"),
        tool_call("write_file", call_id="overview", file_path="/dotrix/architecture/overview.md", content="# Overview\nNext.js + FastAPI"),
        "Drafted the overview.",
    )
    paused = (await db_client.post(url, json=body, headers=ada.headers)).json()
    assert paused["status"] == "awaiting_approval", paused
    assert paused["agent"] == "architecture" and paused["mode"] == "architecture.draft"
    [approval] = paused["approvals"]
    assert approval["target"] == "/dotrix/architecture/overview.md"
    first_prompt = str(model.received[0])
    assert "draft the architecture overview" in first_prompt and "apps/api (FastAPI)" in first_prompt
    assert all("create_issue" not in tools for tools in model.tools_received)
    assert any("may only propose changes to /dotrix/architecture/overview.md" in str(m.content)
               for prompt in model.received for m in prompt if m.type == "tool")
    before = await db_client.get(f"{base}/knowledge/files/architecture/overview.md", headers=ada.headers)
    assert "Next.js + FastAPI" not in before.json()["content"]
    assert (await decide(db_client, base, paused, bob.headers, ("approve",))).status_code == 403
    approved = await decide(db_client, base, paused, ada.headers, ("approve",))
    assert approved.status_code == 200 and approved.json()["status"] == "completed", approved.text
    after = await db_client.get(f"{base}/knowledge/files/architecture/overview.md", headers=ada.headers)
    assert "Next.js + FastAPI" in after.json()["content"]
    assert (await db_client.get(f"{base}/knowledge/files/architecture/unrelated.md", headers=ada.headers)).status_code == 404
    events = (await db_client.get(f"/v1/workspaces/{team['id']}/audit", params={"action": "project.architecture_draft"},
                                  headers=ada.headers)).json()
    assert events and events[0]["details"] == {"with_repo_summary": True}

async def test_only_owners_and_admins_approve_architecture_changes(
    project, db_client: AsyncClient, agent_script, add_member, signup
) -> None:
    ada, team, base = await project()
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    agent_script.say(
        tool_call("delegate_tasks", tasks=[{
            "key": "overview", "agent": "architecture", "brief": "Rewrite the architecture overview",
            "expected_result": "Draft awaiting approval", "changes_project": True,
        }]),
        tool_call("write_file", file_path="/dotrix/architecture/overview.md", content="# Rewritten by a chat"),
        "Done.",
        "Architecture work finished.",
    )
    # A member asks Nova; only Orion's existing architecture contract may propose the write.
    parent = await run(db_client, base, bob.headers, "rewrite the architecture overview")
    tasks = (await db_client.get(f"{base}/agent/runs/{parent['id']}/tasks", headers=bob.headers)).json()
    [task] = tasks
    paused = (await db_client.get(f"{base}/agent/runs/{task['id']}", headers=bob.headers)).json()
    assert paused["status"] == "awaiting_approval", paused
    # ...which the member can't approve; the run keeps waiting.
    denied = await decide(db_client, base, paused, bob.headers, ("approve",))
    assert denied.status_code == 403
    # Delegating approval for teammates' runs still leaves Knowledge with Owners and Admins.
    grant = await db_client.patch(f"/v1/workspaces/{team['id']}", json={"member_permissions": ["agents:approve"]}, headers=ada.headers)
    assert grant.status_code == 200
    denied = await decide(db_client, base, paused, bob.headers, ("approve",))
    assert denied.status_code == 403
    assert denied.json()["detail"] == "Only Team Owners and Admins can approve changes to Knowledge"
    still = (await db_client.get(f"{base}/agent/runs/{paused['id']}", headers=ada.headers)).json()
    assert still["status"] == "awaiting_approval"
    # An owner decides it.
    assert (await decide(db_client, base, paused, ada.headers, ("reject", "Keep ours"))).status_code == 200


# -- token usage ------------------------------------------------------------------------------


def used(message: ScriptedReply | str, input_tokens: int, output_tokens: int) -> ScriptedReply:
    """A scripted reply that reports its token usage, as providers do."""
    reply = message if isinstance(message, ScriptedReply) else assistant_message(content=message)
    reply.usage_metadata = {
        "input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": input_tokens + output_tokens,
    }
    return reply


async def test_a_run_records_its_model_and_tokens(project, db_client: AsyncClient, agent_script) -> None:
    ada, team, base = await project()
    agent_script.say(
        used(tool_call("read_file", file_path="/dotrix/project.md"), 100, 10),
        used("It's a logistics platform.", 150, 20),
    )
    done = await run(db_client, base, ada.headers, "What is this?")
    assert done["status"] == "completed"
    assert (done["input_tokens"], done["output_tokens"]) == (250, 30)
    project_ = (await db_client.get(base, headers=ada.headers)).json()
    assert done["model"] == project_["model"]

    events = (await db_client.get(f"/v1/workspaces/{team['id']}/audit", headers=ada.headers)).json()
    completed = next(e for e in events if e["action"] == "agent_run.completed")
    assert completed["details"]["model_calls"] == done["model_calls"] == 2
    assert done["usage_complete"] is True


async def test_tokens_add_up_across_an_approval(project, db_client: AsyncClient, agent_script) -> None:
    ada, team, base = await project()
    agent_script.say(
        used(tool_call("write_file", file_path="/dotrix/roadmap.md", content="New"), 100, 10),
        used("Updated the roadmap.", 120, 5),
    )
    paused = await run(db_client, base, ada.headers, "Update the roadmap")
    assert paused["status"] == "awaiting_approval"
    assert (paused["input_tokens"], paused["output_tokens"]) == (100, 10)
    await budget(db_client, base, ada.headers, 10_000)
    done = (await decide(db_client, base, paused, ada.headers, ("approve",))).json()
    assert done["status"] == "completed"
    assert (done["input_tokens"], done["output_tokens"]) == (220, 15)
    assert done["breakdown"]["token_budget"] == DEFAULT_RUN_TOKEN_BUDGET

    events = (await db_client.get(f"/v1/workspaces/{team['id']}/audit", headers=ada.headers)).json()
    waiting = next(e for e in events if e["action"] == "agent_run.awaiting_approval")
    assert waiting["details"] == {
        "pending_actions": 1, "input_tokens": 100, "output_tokens": 10, "cached_input_tokens": 0, "model_calls": 1,
    }
    completed = next(e for e in events if e["action"] == "agent_run.completed")
    assert completed["details"] == {  # this step's tokens
        "input_tokens": 120, "output_tokens": 5, "cached_input_tokens": 0, "model_calls": 1,
    }


async def test_subagent_calls_are_counted(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say(
        used(tool_call("delegate_tasks", tasks=[{"key": "vision", "agent": "research", "brief": "Summarise the vision",
                                                 "expected_result": "Summary"}]), 100, 10),
        used("The vision is a logistics platform.", 40, 8),  # the subagent
        used("Research says: logistics.", 130, 6),  # the PM again
    )
    done = await run(db_client, base, ada.headers, "Ask research about the vision")
    assert done["status"] == "completed", done
    children = (await db_client.get(f"{base}/agent/runs/{done['id']}/tasks", headers=ada.headers)).json()
    child = (await db_client.get(f"{base}/agent/runs/{children[0]['id']}", headers=ada.headers)).json()
    assert (done["input_tokens"], done["output_tokens"]) == (230, 16)
    assert (child["input_tokens"], child["output_tokens"]) == (40, 8)


async def test_a_failed_run_keeps_its_tokens(project, db_client: AsyncClient, agent_script) -> None:
    ada, team, base = await project()
    agent_script.say(used(empty_turn(), 80, 0), used(assistant_message(content=""), 90, 0))
    done = await run(db_client, base, ada.headers, "Hello?")
    assert done["status"] == "failed"
    assert (done["input_tokens"], done["output_tokens"]) == (170, 0)
    events = (await db_client.get(f"/v1/workspaces/{team['id']}/audit", headers=ada.headers)).json()
    failed = next(e for e in events if e["action"] == "agent_run.failed")
    assert failed["details"]["input_tokens"] == 170 and failed["details"]["output_tokens"] == 0


async def test_fx_keeps_reported_usage_when_a_later_provider_request_fails(project, db_client, agent_script) -> None:
    ada, team, base = await project()
    agent_script.say(
        used(tool_call("read_file", file_path="/dotrix/project.md"), 140, 12),
        ScriptedReply(status_code=400),
    )
    failed = await run(db_client, base, ada.headers, "Read the project")
    assert failed["status"] == "failed"
    assert (failed["input_tokens"], failed["output_tokens"]) == (140, 12)
    assert failed["model_calls"] >= 2 and failed["usage_complete"] is False
    events = (await db_client.get(f"/v1/workspaces/{team['id']}/audit", headers=ada.headers)).json()
    event = next(e for e in events if e["action"] == "agent_run.failed")
    assert (event["details"]["input_tokens"], event["details"]["output_tokens"]) == (140, 12)


async def test_owners_see_where_the_tokens_went(
    project, db_client: AsyncClient, agent_script, signup, add_member
) -> None:
    ada, team, base = await project()
    agent_script.say(
        used(tool_call("read_file", file_path="/dotrix/project.md"), 100, 10),
        used(tool_call("delegate_tasks", tasks=[{"key": "vision", "agent": "research", "brief": "Check the vision",
                                                 "expected_result": "Findings"}]), 120, 10),
        used(tool_call("read_file", file_path="/dotrix/vision.md"), 40, 5),  # the research agent
        used("Vision checked.", 50, 5),  # the research agent's answer
        used("All good.", 150, 5),
    )
    done = await run(db_client, base, ada.headers, "Check the vision")
    assert done["status"] == "completed", done
    breakdown = done["breakdown"]
    assert breakdown["by_agent"] == [{"agent": "project-manager", "input_tokens": 370, "output_tokens": 25, "model_calls": 3}]
    children = (await db_client.get(f"{base}/agent/runs/{done['id']}/tasks", headers=ada.headers)).json()
    child = (await db_client.get(f"{base}/agent/runs/{children[0]['id']}", headers=ada.headers)).json()
    assert child["breakdown"]["by_agent"] == [{"agent": "research", "input_tokens": 90, "output_tokens": 10, "model_calls": 2}]
    tools = {t["tool"]: t for t in breakdown["tools"]}
    assert tools["read_file"]["calls"] == 1 and tools["read_file"]["result_tokens"] > 0
    assert tools["delegate_tasks"]["calls"] == 1
    assert {f["path"] for f in breakdown["files_read"]} == {"/dotrix/project.md"}
    assert {f["path"] for f in child["breakdown"]["files_read"]} == {"/dotrix/vision.md"}
    assert breakdown["token_budget"] == DEFAULT_RUN_TOKEN_BUDGET

    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    # Someone else's conversation isn't theirs to open, details or not.
    assert (await db_client.get(f"{base}/agent/runs/{done['id']}", headers=bob.headers)).status_code == 404


async def test_builtin_budget_applies_by_default_and_can_be_disabled(project, db_client, agent_script) -> None:
    ada, _, base = await project()
    read_context = tool_call("read_file", file_path="/dotrix/project.md")
    model = agent_script.say(used(read_context, DEFAULT_RUN_TOKEN_BUDGET, 1), "No second request")
    stopped = await run(db_client, base, ada.headers, "Read the brief")
    assert stopped["breakdown"]["token_budget"] == DEFAULT_RUN_TOKEN_BUDGET
    assert stopped["status"] == "failed" and "token budget" in stopped["error"]
    assert len(model.received) == 1

    await budget(db_client, base, ada.headers, None)
    model = agent_script.say(used(read_context, DEFAULT_RUN_TOKEN_BUDGET, 1), "Read it.")
    uncapped = await run(db_client, base, ada.headers, "Read the brief again")
    assert uncapped["breakdown"]["token_budget"] is None
    assert uncapped["status"] == "completed" and len(model.received) >= 2
    assert uncapped["input_tokens"] >= DEFAULT_RUN_TOKEN_BUDGET


async def test_a_run_stops_at_its_token_budget(project, db_client: AsyncClient, agent_script) -> None:
    ada, team, base = await project()
    await budget(db_client, base, ada.headers, 10_000)
    model = agent_script.say(
        used(tool_call("read_file", file_path="/dotrix/project.md"), 8_000, 100),
        used(tool_call("read_file", file_path="/dotrix/roadmap.md"), 3_000, 0),
        "never reached",
    )
    done = await run(db_client, base, ada.headers, "Read everything")
    assert done["status"] == "failed"
    assert "reached its token budget (11,100 of 10,000 tokens)" in done["error"]
    assert (done["input_tokens"], done["output_tokens"]) == (11_000, 100)
    assert done["breakdown"]["token_budget"] == 10_000
    assert len(model.received) == 2  # the third call never went out
    events = (await db_client.get(f"/v1/workspaces/{team['id']}/audit", headers=ada.headers)).json()
    assert next(e for e in events if e["action"] == "agent_run.failed")["details"]["input_tokens"] == 11_000


async def test_budgeted_fx_run_does_not_retry_when_usage_is_missing(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    await budget(db_client, base, ada.headers, 10_000)
    unmetered = tool_call("read_file", file_path="/dotrix/project.md")
    unmetered.usage_metadata = {}
    model = agent_script.say(unmetered, "never reached")
    done = await run(db_client, base, ada.headers, "Read everything")
    assert done["status"] == "failed"
    assert "unconfirmed usage" in done["error"]
    assert done["model_calls"] == len(model.received) == 1
    assert done["input_tokens"] is None and done["usage_complete"] is False


async def test_a_specialists_own_budget_stops_its_task(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    await budget(db_client, base, ada.headers, 10_000, agent="research")
    agent_script.say(
        used(tool_call("delegate_tasks", tasks=[{"key": "research", "agent": "research", "brief": "Research it",
                                                 "expected_result": "Evidence"}]), 6_000, 0),
        used(tool_call("read_file", file_path="/dotrix/vision.md"), 11_000, 0),
        "The research task exceeded its budget.",
    )
    done = await run(db_client, base, ada.headers, "Research it")
    children = (await db_client.get(f"{base}/agent/runs/{done['id']}/tasks", headers=ada.headers)).json()
    assert children[0]["status"] == "failed" and "token budget" in children[0]["error"]
    assert done["status"] == "completed"


async def test_the_budget_counts_every_step_of_a_run(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    await budget(db_client, base, ada.headers, 10_000)
    original = await read(db_client, base, "roadmap.md", ada.headers)
    model = agent_script.say(
        used(tool_call("write_file", file_path="/dotrix/roadmap.md", content="New"), 10_500, 0),
        "never reached",
    )
    paused = await run(db_client, base, ada.headers, "Update the roadmap")
    assert paused["status"] == "awaiting_approval"
    assert (paused["input_tokens"], paused["output_tokens"]) == (10_500, 0)
    done = (await decide(db_client, base, paused, ada.headers, ("approve",))).json()
    assert done["status"] == "failed" and "token budget" in done["error"]
    assert len(model.received) == done["model_calls"] == 1
    assert (done["input_tokens"], done["output_tokens"]) == (10_500, 0)
    # FX resumes the approval's pending tool from the journal. Its exhausted
    # run stops before resuming, so a decided but unapplied change stays unapplied.
    assert await read(db_client, base, "roadmap.md", ada.headers) == original


async def test_specialists_can_run_on_a_cheaper_model(project, db_client: AsyncClient, agent_script, db_session, monkeypatch) -> None:
    from dotrix_backend.modules.workspace.projects.models import Project

    ada, _, base = await project()
    saved_project = await db_session.get(Project, uuid.UUID(base.rsplit("/", 1)[-1]))
    saved_project.specialist_model = "test:cheap"
    await db_session.commit()
    pm = agent_script.say(
        tool_call("delegate_tasks", tasks=[{"key": "vision", "agent": "product", "brief": "Summarise the vision",
                                          "expected_result": "Summary"}]),
        "Product says: logistics.",
    )
    specialist = agent_script.specialists_say("The vision is logistics.")
    done = await run(db_client, base, ada.headers, "Ask product")
    assert done["status"] == "completed" and done["reply"] == "Product says: logistics."
    assert len(pm.received) == 2 and len(specialist.received) == 1
    assert "test:cheap" in agent_script.models_used
    assert "You are Lyra, the product agent" in str(specialist.received[0][0].content)


async def test_read_only_specialist_reads_project_code(project, db_client, agent_script, db_session, monkeypatch):
    """A delegated read-only child gets its contract's code tool through the real scheduler."""
    from dotrix_backend.modules.workspace.projects.models import Project
    from dotrix_engine.tools import tool

    ada, _, base = await project()
    runner = db_client._transport.app.state.runner
    saved_project = await db_session.get(Project, uuid.UUID(base.rsplit("/", 1)[-1]))
    saved_project.specialist_model = "test:cheap"
    await db_session.commit()

    @tool
    async def code_read(path: str) -> str:
        """Read a permitted repository file."""
        return "README evidence" if path == "README.md" else "Not found"

    async def project_code(_workspace_id, _project_id, context):
        return [code_read], context

    monkeypatch.setattr(runner, "_code", project_code)
    agent_script.say(
        tool_call("delegate_tasks", tasks=[{"key": "readme", "agent": "product", "brief": "Read README.md",
                                            "expected_result": "Repository evidence"}]),
        "Lyra read the README.",
    )
    specialist = agent_script.specialists_say(
        tool_call("code_read", path="README.md"),
        tool_call("submit_specialist_result", summary="README evidence", evidence=["README.md"]),
        "README evidence",
    )
    done = await run(db_client, base, ada.headers, "Ask Lyra to read README.md")
    assert done["status"] == "completed", done
    assert "code_read" in specialist.tools_received[0]
    messages = [message for turn in specialist.received for message in turn if message.type == "tool"]
    assert any(message.name == "code_read" and "README evidence" in str(message.content) for message in messages)


async def test_project_model_settings(project, db_client: AsyncClient, signup, add_member) -> None:
    ada, team, base = await project()
    res = await db_client.patch(
        base,
        json={"specialist_model": "google_genai:gemini-3.8-flash-lite"},
        headers=ada.headers,
    )
    assert res.status_code == 200
    assert res.json()["specialist_model"] == "google_genai:gemini-3.8-flash-lite"
    assert "token_budget" not in res.json()  # a run's budget is its leading agent's, not the project's
    kept = (await db_client.patch(base, json={"name": "Kunemi 2"}, headers=ada.headers)).json()
    assert kept["specialist_model"]  # left out: unchanged
    reset = (await db_client.patch(base, json={"specialist_model": None}, headers=ada.headers)).json()
    assert reset["specialist_model"] is None
    assert (await db_client.patch(base, json={"specialist_model": "nope"}, headers=ada.headers)).status_code == 422
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    assert (await db_client.patch(base, json={"specialist_model": None}, headers=bob.headers)).status_code == 403


async def test_only_owners_and_admins_see_token_usage(
    project, db_client: AsyncClient, agent_script, signup, add_member
) -> None:
    ada, team, base = await project()
    bob = await signup(email="bob@example.com", name="Bob")
    await add_member(team["id"], bob.id, Role.MEMBER)
    agent_script.say(used("It's a logistics platform.", 150, 20), used("Still logistics.", 160, 4))
    done = await run(db_client, base, bob.headers, "What is this?")  # Bob started it himself
    assert done["status"] == "completed"
    assert (done["model"], done["input_tokens"], done["output_tokens"]) == (None, None, None)
    listed = (await db_client.get(f"{base}/agent/runs", headers=bob.headers)).json()
    assert all(r["input_tokens"] is None and r["model"] is None for r in listed)

    # Owners and admins don't open Bob's conversation, but his tokens count in the workspace's usage.
    assert (await db_client.get(f"{base}/agent/runs/{done['id']}", headers=ada.headers)).status_code == 404
    usage = (await db_client.get(f"/v1/workspaces/{team['id']}/agent-usage", headers=ada.headers)).json()
    assert (usage["runs"], usage["input_tokens"], usage["output_tokens"]) == (1, 150, 20)


async def test_past_briefings_are_listed_by_kind(project, db_client: AsyncClient, agent_script) -> None:
    ada, _, base = await project()
    agent_script.say("Chat answer.", "Briefing one.", "Briefing two.")
    await run(db_client, base, ada.headers, "What's open?")
    first = (await db_client.post(f"{base}/agent/briefing", headers=ada.headers)).json()
    second = (await db_client.post(f"{base}/agent/briefing", headers=ada.headers)).json()
    briefings = (await db_client.get(f"{base}/agent/runs", params={"kind": "briefing"}, headers=ada.headers)).json()
    assert [b["id"] for b in briefings] == [second["id"], first["id"]]  # newest first, chats left out
    assert [b["reply"] for b in briefings] == ["Briefing two.", "Briefing one."]
    bad = await db_client.get(f"{base}/agent/runs", params={"kind": "nonsense"}, headers=ada.headers)
    assert bad.status_code == 422


async def test_an_approved_overwrite_never_loses_a_persons_edit_made_while_it_waited(
    project, db_client: AsyncClient, agent_script
) -> None:
    ada, _, base = await project()
    model = agent_script.say(
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="# Roadmap\n\nPhase 1: core.\n"),
        "I'll read it again.",
    )
    paused = await run(db_client, base, ada.headers, "Rewrite the roadmap")
    assert paused["status"] == "awaiting_approval"
    # While the write waits, a person edits the page.
    edited = await db_client.put(f"{base}/knowledge/files/roadmap.md", json={"content": "# Roadmap\n\nAda's plan.\n"},
                                 headers=ada.headers)
    assert edited.status_code == 200, edited.text

    done = (await decide(db_client, base, paused, ada.headers, ("approve",))).json()
    assert done["status"] == "completed"
    assert await read(db_client, base, "roadmap.md", ada.headers) == "# Roadmap\n\nAda's plan.\n"
    told = [m.content for m in model.received[-1] if m.type == "tool"]
    assert told and "changed since this conversation's turn started" in told[-1]


async def test_after_rereading_a_changed_page_the_agents_approved_write_goes_through(
    project, db_client: AsyncClient, agent_script
) -> None:
    """The reread survives the approval wait: the resumed run checks against what the agent saw."""
    ada, _, base = await project()
    model = agent_script.say(
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="# Roadmap\n\nPhase 1: core.\n"),
        tool_call("read_file", file_path="/dotrix/roadmap.md"),
        tool_call("write_file", file_path="/dotrix/roadmap.md", content="# Roadmap\n\nAda's plan, phase 1 first.\n"),
        "Updated.",
    )
    paused = await run(db_client, base, ada.headers, "Rewrite the roadmap")
    await db_client.put(f"{base}/knowledge/files/roadmap.md", json={"content": "# Roadmap\n\nAda's plan.\n"},
                        headers=ada.headers)
    # Refused (she changed it), reread, and a new write that waits for her again.
    again = (await decide(db_client, base, paused, ada.headers, ("approve",))).json()
    assert again["status"] == "awaiting_approval", again
    done = (await decide(db_client, base, again, ada.headers, ("approve",))).json()
    assert done["status"] == "completed" and done["reply"] == "Updated.", done
    assert await read(db_client, base, "roadmap.md", ada.headers) == "# Roadmap\n\nAda's plan, phase 1 first.\n"
    told = [m.content for m in model.received[-1] if m.type == "tool"]
    assert "changed since" not in told[-1]


async def test_a_write_or_edit_fails_when_the_page_changed_after_the_agent_read_it(
    project, db_client: AsyncClient
) -> None:
    from dotrix_backend.modules.intelligence.agents.storage_backend import PlatformKnowledgeBackend

    ada, team, base = await project()
    project_id = uuid.UUID(base.rsplit("/", 1)[1])
    sessions = db_client._transport.app.state.jobs.ctx.session_factory  # type: ignore[attr-defined]
    agent = PlatformKnowledgeBackend(sessions, workspace_id=uuid.UUID(team["id"]), project_id=project_id,
                                     instructed_by_id=uuid.UUID(ada.id), approved_by_id=uuid.UUID(ada.id))

    assert (await agent.aread("/roadmap.md")).error is None
    await db_client.put(f"{base}/knowledge/files/roadmap.md", json={"content": "Ada's plan.\n"}, headers=ada.headers)
    written = await agent.awrite("/roadmap.md", "The agent's plan.\n")
    assert written.error and "Reload it" in written.error
    assert await read(db_client, base, "roadmap.md", ada.headers) == "Ada's plan.\n"

    # Read again, it writes; and its own write counts as read, so a second write needs no reread.
    assert (await agent.aread("/roadmap.md")).error is None
    assert (await agent.awrite("/roadmap.md", "The agent's plan.\n")).error is None
    assert (await agent.aedit("/roadmap.md", "agent's", "team's")).error is None
    assert await read(db_client, base, "roadmap.md", ada.headers) == "The team's plan.\n"
    # A brand new page needs no read.
    assert (await agent.awrite("/progress/new.md", "New.\n")).error is None
