"""Durable delegation exercises real database transitions and checkpoint resumption."""
import asyncio
import hashlib
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from uuid_utils.compat import uuid7

from dotrix_backend.core.errors import Conflict
from dotrix_backend.modules.execution.coding.models import CodingAgent, CodingRun, CodingRunStatus
from dotrix_backend.modules.intelligence.agents.delegation import DelegationService
from dotrix_backend.modules.intelligence.agents.models import AgentRun, RunKind, RunStatus, WorkMode
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role
from dotrix_engine.delegation import SpecialistBatch, SpecialistResult
from dotrix_engine.testing import tool_call


@pytest.fixture
async def nova_world(signup, create_team, db_client):
    person = await signup()
    workspace = await create_team(person.headers)
    url = f"/v1/workspaces/{workspace['id']}"
    project = (await db_client.post(f"{url}/projects", json={"key": "NVA", "name": "Nova"}, headers=person.headers)).json()
    return person, workspace, project, url, f"{url}/projects/{project['id']}"


def batch(*keys):
    return SpecialistBatch(tasks=[{"key": key, "agent": "research", "brief": f"Investigate {key}",
                                  "expected_result": "Evidence", "depends_on": ["a"] if key == "d" else []}
                                 for key in keys])


async def parent_run(db_session, world):
    person, workspace, project, _, _ = world
    now = datetime.now(UTC)
    root = AgentRun(id=uuid7(), workspace_id=uuid.UUID(workspace["id"]), project_id=uuid.UUID(project["id"]),
                    thread_id=uuid7(), kind=RunKind.CHAT, status=RunStatus.RUNNING,
                    requested_by_id=uuid.UUID(person.id), message="Research this", work_mode=WorkMode.DISCUSS,
                    orchestration=True, lease_token=1, created_at=now, updated_at=now)
    db_session.add(root)
    await db_session.commit()
    return root


async def test_fixed_roster_and_nova_handles_specialist_mentions(nova_world, db_client, agent_script):
    person, _, _, url, base = nova_world
    roster = (await db_client.get(f"{url}/agent-team", headers=person.headers)).json()
    assert [agent["name"] for agent in roster] == ["Nova", "Lyra", "Orion", "Vega", "Juno", "Echo", "Kai"]
    model = agent_script.say("I can advise on that.")
    response = await db_client.post(f"{base}/agent/runs", headers=person.headers,
                                    json={"message": "What should we consider?", "agent": "research"})
    assert response.status_code == 202, response.text
    assert response.json()["agent"] == "auto" and response.json()["work_mode"] == "discuss"
    assert "You are Nova" in str(model.received[0][0].content)
    assert "involve research" in str(model.received[0][-1].content)


async def test_kai_guidance_is_protected_layered_and_versioned(nova_world, db_client, db_session, signup, add_member):
    from dotrix_backend.modules.execution.coding.brief import build_brief
    from dotrix_backend.modules.planning.issues.service import IssueService
    from dotrix_backend.modules.workspace.projects.models import Project

    person, workspace, project_data, url, base = nova_world
    workspace_kai = (await db_client.get(f"{url}/agents/coding-agent", headers=person.headers)).json()
    workspace_kai["additional_instructions"] = "Workspace: use small patches."
    saved = await db_client.put(f"{url}/agents/coding-agent", headers=person.headers, json={"agent": workspace_kai})
    assert saved.status_code == 200, saved.text
    project_kai = (await db_client.get(f"{base}/agents/coding-agent", headers=person.headers)).json()
    project_kai["additional_instructions"] = "Project: add regression coverage."
    saved = await db_client.put(f"{base}/agents/coding-agent", headers=person.headers, json={"agent": project_kai})
    assert saved.status_code == 200, saved.text
    preference = f"{url}/my-agents/coding-agent"
    response = await db_client.put(preference, headers=person.headers, json={"instructions": "Personal: explain tradeoffs."})
    assert response.status_code == 200 and response.json()["version"] == 1
    roster = (await db_client.get(f"{url}/agent-team", headers=person.headers)).json()
    assert next(agent for agent in roster if agent["name"] == "Kai")["customised"]
    issue = (await db_client.post(f"{base}/issues", headers=person.headers, json={"type": "task", "title": "Improve UI"})).json()
    project = await db_session.get(Project, uuid.UUID(project_data["id"]))
    brief = await build_brief(db_session, project, await IssueService(db_session).get(project, issue["key"]),
                              "Implement this", user_id=uuid.UUID(person.id))
    assert brief.index("You are Kai") < brief.index("Workspace: use small patches.")
    assert brief.index("Workspace: use small patches.") < brief.index("Project: add regression coverage.")
    assert brief.index("Project: add regression coverage.") < brief.index("Personal: explain tradeoffs.")
    assert "Don't commit, push, or open a pull request" in brief
    changed = dict(workspace_kai, instructions="Replace protected instructions")
    assert (await db_client.put(f"{url}/agents/coding-agent", headers=person.headers,
                                json={"agent": changed, "base_version": 1})).status_code == 422
    assert (await db_client.delete(preference, headers=person.headers)).status_code == 204
    response = await db_client.put(preference, headers=person.headers, json={"instructions": "Revised preference."})
    assert response.json()["version"] == 3
    history = (await db_client.get(f"{preference}/versions", headers=person.headers)).json()
    assert [(row["version"], row["instructions"]) for row in history] == [
        (3, "Revised preference."), (2, ""), (1, "Personal: explain tradeoffs.")]
    colleague = await signup(email="colleague@example.com")
    await add_member(workspace["id"], colleague.id, Role.MEMBER)
    assert (await db_client.get(f"{preference}/versions", headers=colleague.headers)).json() == []
    audit = (await db_client.get(f"{url}/audit", headers=person.headers, params={"action": "agent_preference.updated"})).json()
    assert len(audit) == 3 and "Personal: explain tradeoffs." not in str(audit)


async def test_permission_revocation_fails_child_and_wakes_parent(nova_world, db_client, db_session, monkeypatch):
    from dotrix_backend.modules.intelligence.agents.runner import _LEASE

    root = await parent_run(db_session, nova_world)
    runner = db_client._transport.app.state.runner
    service = DelegationService(runner)
    await service.submit(root.workspace_id, root.id, 1, "batch", batch("a"))
    task = await db_session.scalar(select(AgentRun).where(AgentRun.parent_run_id == root.id))
    root.status, root.waiting_interrupts, task.status = RunStatus.WAITING_CHILDREN, {"interrupt": "batch"}, RunStatus.QUEUED
    member = await db_session.scalar(select(Membership).where(Membership.workspace_id == root.workspace_id,
                                                               Membership.user_id == root.requested_by_id))
    member.role = Role.GUEST
    await db_session.commit()
    dispatches = []

    async def dispatch(run_id, payload):
        dispatches.append((run_id, payload))

    monkeypatch.setattr(runner, "_dispatch", dispatch)
    _LEASE.set(999)  # An inline child inherits its parent's context, not its fencing token.
    await runner.execute(task.id, {"kind": "start", "message": task.message})
    await db_session.refresh(task)
    await db_session.refresh(root)
    assert task.status is RunStatus.FAILED and "no longer sees" in task.error
    assert root.status is RunStatus.QUEUED and dispatches[0][0] == root.id


async def test_checkpointed_child_result_returns_to_nova(nova_world, db_client, agent_script, db_session):
    person, _, _, _, base = nova_world
    model = agent_script.say(
        tool_call("delegate_tasks", tasks=batch("a").model_dump()["tasks"]),
        tool_call("submit_specialist_result", summary="Evidence from the project", evidence=["project.md:1"]),
        "Research complete.", "Here is the combined answer.",
    )
    response = await db_client.post(f"{base}/agent/runs", headers=person.headers,
                                    json={"message": "Research the project", "work_mode": "discuss"})
    assert response.status_code == 202, response.text
    root = response.json()
    assert root["status"] == "completed", root
    assert root["reply"] == "Here is the combined answer."
    tasks = (await db_client.get(f"{base}/agent/runs/{root['id']}/tasks", headers=person.headers)).json()
    assert len(tasks) == 1 and tasks[0]["task_result"]["evidence"] == ["project.md:1"]
    child = await db_session.get(AgentRun, uuid.UUID(tasks[0]["id"]))
    assert str(child.thread_id) != root["thread_id"]
    listed = (await db_client.get(f"{base}/agent/runs", headers=person.headers)).json()
    assert [run["id"] for run in listed] == [root["id"]]
    assert len(model.received) == 4


async def test_specialist_models_are_pinned_before_settings_change(nova_world, db_client, agent_script, db_session, monkeypatch):
    from dotrix_backend.modules.intelligence.agent_definitions.models import AgentPreference
    from dotrix_backend.modules.workspace.projects.models import Project

    root = await parent_run(db_session, nova_world)
    project = await db_session.get(Project, root.project_id)
    project.specialist_model = "openai:routine"
    root.conversation_model = "openai:coordinator"
    preference = AgentPreference(workspace_id=root.workspace_id, user_id=root.requested_by_id,
                                 handle="research", model="openai:strong")
    db_session.add(preference)
    await db_session.commit()
    runner = db_client._transport.app.state.runner
    scheduler = DelegationService(runner)
    tasks = SpecialistBatch(tasks=[
        {"key": "product", "agent": "product", "brief": "Summarise", "expected_result": "Summary"},
        {"key": "research", "agent": "research", "brief": "Review", "expected_result": "Evidence"},
    ])
    await scheduler.submit(root.workspace_id, root.id, 1, "batch", tasks)
    children = list(await db_session.scalars(select(AgentRun).where(
        AgentRun.workspace_id == root.workspace_id, AgentRun.parent_run_id == root.id).order_by(AgentRun.task_key)))
    assert {child.agent: child.model for child in children} == {"product": "openai:routine", "research": "openai:strong"}
    project.specialist_model, preference.model = "openai:new-routine", "openai:new-strong"
    root.status, root.waiting_interrupts = RunStatus.WAITING_CHILDREN, {"interrupt": "batch"}
    for child in children:
        child.status = RunStatus.QUEUED
    await db_session.commit()
    agent_script.say(tool_call("submit_specialist_result", summary="Summary"), "Done.",
                     tool_call("submit_specialist_result", summary="Evidence"), "Done.")

    async def dispatch(_run_id, _payload):
        pass

    monkeypatch.setattr(runner, "_dispatch", dispatch)
    for child in children:
        await runner.execute(child.id, {"kind": "start", "message": child.message})
        await db_session.refresh(child)
        assert child.status is RunStatus.COMPLETED
    assert "openai:routine" in agent_script.models_used and "openai:strong" in agent_script.models_used
    assert "openai:new-routine" not in agent_script.models_used and "openai:new-strong" not in agent_script.models_used


async def test_pinned_specialist_does_not_require_new_project_model_key(nova_world, db_client, agent_script, db_session, monkeypatch):
    from dataclasses import replace

    from dotrix_backend.modules.intelligence.agents import fx_pilot
    from dotrix_backend.modules.workspace.projects.models import Project

    root = await parent_run(db_session, nova_world)
    project = await db_session.get(Project, root.project_id)
    project.specialist_model = "openai:original"
    await db_session.commit()
    runner = db_client._transport.app.state.runner
    await DelegationService(runner).submit(root.workspace_id, root.id, 1, "batch", batch("a"))
    child = await db_session.scalar(select(AgentRun).where(AgentRun.parent_run_id == root.id))
    assert child.model == "openai:original"
    project.specialist_model = "google_genai:changed"
    root.status, root.waiting_interrupts, child.status = RunStatus.WAITING_CHILDREN, {"interrupt": "batch"}, RunStatus.QUEUED
    await db_session.commit()
    agent_script.say(tool_call("submit_specialist_result", summary="Evidence"), "Done.")
    scripted_url = agent_script.factory(project, child=True).base_url
    connections = []

    async def keys(*_args, **_kwargs):
        return SimpleNamespace(keys={"openai": "personal-key"})

    real_connection = fx_pilot._connection

    def connect(model, provider_keys, **kwargs):
        connection = real_connection(model, provider_keys, **kwargs)
        connections.append((model, connection.api_key))
        return replace(connection, base_url=scripted_url)

    async def dispatch(_run_id, _payload):
        pass

    monkeypatch.setattr(fx_pilot, "run_keys", keys)
    monkeypatch.setattr(fx_pilot, "_connection", connect)
    monkeypatch.setattr(runner, "model_factory", None)
    monkeypatch.setattr(runner, "_dispatch", dispatch)
    await runner.execute(child.id, {"kind": "start", "message": child.message})
    await db_session.refresh(child)
    assert child.status is RunStatus.COMPLETED, child.error
    assert connections == [("openai:original", "personal-key")]


async def test_two_children_overlap_third_waits_and_completed_results_are_reused(nova_world, db_session):
    root = await parent_run(db_session, nova_world)
    started = []
    both_started = asyncio.Event()

    @asynccontextmanager
    async def sessions():
        yield db_session

    async def dispatch(run_id, payload):
        started.append((run_id, payload))
        if len(started) >= 2:
            both_started.set()
        await asyncio.wait_for(both_started.wait(), 2)

    runner = SimpleNamespace(session_factory=sessions, queue=None, stop_reasons=None, _dispatch=dispatch,
                           settings=SimpleNamespace(specialist_concurrency=2))
    service = DelegationService(runner)
    assert await service.submit(root.workspace_id, root.id, 1, "batch", batch("a", "b", "c", "d")) is None
    assert await service.submit(root.workspace_id, root.id, 1, "batch", batch("a", "b", "c", "d")) is None
    await service.wait(root.workspace_id, root.id, 1, {"interrupt": "batch"})
    assert len(started) == 2  # This would deadlock if publication ran children sequentially.
    tasks = list(await db_session.scalars(select(AgentRun).where(AgentRun.parent_run_id == root.id).order_by(AgentRun.task_key)))
    a, b, c, d = tasks
    assert a.status is b.status is RunStatus.QUEUED
    assert c.status is d.status is RunStatus.WAITING_DEPENDENCY
    a.status, a.task_result = RunStatus.COMPLETED, SpecialistResult(summary="A's saved result").model_dump()
    await db_session.commit()
    await DelegationService(runner).advance(root.workspace_id, root.id)
    assert len(started) == 3 and started[-1][0] == c.id
    await DelegationService(runner).advance(root.workspace_id, root.id)
    assert len(started) == 3
    for task in (b, c):
        task.status, task.task_result = RunStatus.COMPLETED, SpecialistResult(summary="Done").model_dump()
    await db_session.commit()
    await service.advance(root.workspace_id, root.id)
    assert len(started) == 4 and started[-1][0] == d.id
    assert "saved result" in d.message and '<data source="dependencies">' in d.message
    d.status, d.task_result = RunStatus.COMPLETED, SpecialistResult(summary="Done").model_dump()
    await db_session.commit()
    await service.advance(root.workspace_id, root.id)
    await service.advance(root.workspace_id, root.id)
    assert len(started) == 5 and started[-1][1]["kind"] == "delegation_ready"


async def test_four_read_children_overlap_and_partial_dependency_unblocks_when_allowed(nova_world, db_session):
    root = await parent_run(db_session, nova_world)
    started = []
    four_started = asyncio.Event()

    @asynccontextmanager
    async def sessions():
        yield db_session

    async def dispatch(run_id, payload):
        started.append((run_id, payload))
        if len(started) >= 4:
            four_started.set()
        await asyncio.wait_for(four_started.wait(), 2)

    runner = SimpleNamespace(session_factory=sessions, queue=None, stop_reasons=None, _dispatch=dispatch)
    service = DelegationService(runner)
    six = SpecialistBatch(tasks=[
        {"key": "a", "agent": "research", "brief": "Investigate a", "expected_result": "Evidence"},
        {"key": "b", "agent": "product", "brief": "Investigate b", "expected_result": "Evidence"},
        {"key": "c", "agent": "architecture", "brief": "Investigate c", "expected_result": "Evidence"},
        {"key": "d", "agent": "reviewer", "brief": "Investigate d", "expected_result": "Evidence",
         "depends_on": ["a"], "allow_partial_dependencies": True},
        {"key": "e", "agent": "documentation", "brief": "Investigate e", "expected_result": "Evidence"},
        {"key": "f", "agent": "research", "brief": "Investigate f", "expected_result": "Evidence"},
    ])
    assert await service.submit(root.workspace_id, root.id, 1, "batch", six) is None
    await service.wait(root.workspace_id, root.id, 1, {"interrupt": "batch"})
    assert len(started) == 4
    tasks = list(await db_session.scalars(select(AgentRun).where(AgentRun.parent_run_id == root.id).order_by(AgentRun.task_key)))
    a, b, _c, d, _e, f = tasks
    assert a.status is RunStatus.QUEUED and d.status is RunStatus.WAITING_DEPENDENCY and f.status is RunStatus.WAITING_DEPENDENCY
    a.status, a.task_result = RunStatus.COMPLETED, SpecialistResult(summary="Partial A", status="partial").model_dump()
    await db_session.commit()
    await service.advance(root.workspace_id, root.id)
    assert len(started) == 5 and started[-1][0] == d.id
    await db_session.refresh(d)
    assert "partial" in d.message and "Partial A" in d.message and '<data source="dependencies">' in d.message
    b.status, b.task_result = RunStatus.COMPLETED, SpecialistResult(summary="Done B").model_dump()
    await db_session.commit()
    await service.advance(root.workspace_id, root.id)
    assert len(started) == 6 and started[-1][0] == f.id


async def test_private_child_activity_and_cancellation(nova_world, db_client, db_session, signup):
    person, _, _, url, base = nova_world
    root = await parent_run(db_session, nova_world)

    @asynccontextmanager
    async def sessions():
        yield db_session

    stopped = []

    async def stop(run_id, reason):
        stopped.append(run_id)

    service = DelegationService(SimpleNamespace(session_factory=sessions, stop=stop))
    await service.submit(root.workspace_id, root.id, 1, "batch", batch("a"))
    stranger = await signup(email="stranger@example.com")
    hidden = await db_client.get(f"{base}/agent/runs/{root.id}/tasks", headers=stranger.headers)
    assert hidden.status_code == 404
    activity = (await db_client.get(f"{url}/agent/activity", headers=person.headers)).json()
    assert any(row["parent_run_id"] == str(root.id) and row["thread_id"] == str(root.thread_id) for row in activity)
    await service.cancel(root.workspace_id, root.id, "Stopped by the requester")
    rows = list(await db_session.scalars(select(AgentRun).where((AgentRun.id == root.id) | (AgentRun.parent_run_id == root.id))))
    assert len(stopped) == 2 and all(row.status is RunStatus.CANCELLED for row in rows)
    with pytest.raises(Conflict):
        await service.submit(root.workspace_id, root.id, 1, "batch", batch("a"))


@pytest.mark.parametrize("status", [CodingRunStatus.PR_OPENED, CodingRunStatus.FAILED, CodingRunStatus.DRAFT_READY])
async def test_coding_outcomes_and_juno_return_once_to_original_chat(nova_world, db_client, db_session, agent_script, status):
    from dotrix_backend.modules.intelligence.agents.coding_outcomes import (
        start_ready_outcomes,
        sync_coding_outcomes,
    )
    person, _, _, _, base = nova_world
    origin = await parent_run(db_session, nova_world)
    issue = (await db_client.post(f"{base}/issues", headers=person.headers,
        json={"type": "task", "title": "Build a change"})).json()
    draft = status is CodingRunStatus.DRAFT_READY
    coding = CodingRun(id=uuid7(), workspace_id=origin.workspace_id, project_id=origin.project_id,
        issue_id=uuid.UUID(issue["id"]), issue_key=issue["key"], session_id=uuid7(), agent=CodingAgent.CODEX,
        status=status, origin_run_id=origin.id, thread_id=origin.thread_id, brief="Implement the requested change",
        repo_full_name="" if draft else "example/project", base_branch="main", draft_workspace=draft,
        commit_sha=None if draft else "a" * 40,
        files_changed=[{"path": "src/main.py", "added": 1, "removed": 0}], diff="+print('changed')",
        summary="Implemented; checks were reported, not independently verified", requested_by_id=origin.requested_by_id,
        created_at=datetime.now(UTC), finished_at=datetime.now(UTC))
    db_session.add(coding)
    await db_session.commit()
    runner = db_client._transport.app.state.runner
    replies = ([tool_call("submit_result", items=[{"severity": "high", "title": "Missing validation", "detail": "Input is unchecked", "refs": ["src/main.py:1"]}]),
                tool_call("submit_specialist_result", summary="One finding", evidence=["src/main.py:1"]), "Review complete."]
               if status is CodingRunStatus.PR_OPENED else [])
    model = agent_script.say(*replies, "Here is the coding outcome and what remains unchecked.")
    await sync_coding_outcomes(runner)
    assert model.received == []
    origin.status = RunStatus.COMPLETED
    await db_session.commit()
    await start_ready_outcomes(runner)
    await sync_coding_outcomes(runner)
    outcomes = list(await db_session.scalars(select(AgentRun).where(AgentRun.source == "coding_outcome")))
    assert len(outcomes) == 1
    outcome = outcomes[0]
    assert outcome.thread_id == origin.thread_id and outcome.status is RunStatus.COMPLETED
    assert outcome.review_context["revision"] == (hashlib.sha256(coding.diff.encode()).hexdigest() if draft else "a" * 40)
    if draft:
        assert outcome.review_context["status"] == "draft_ready"
        assert outcome.review_context["pr_url"] is None
        assert "private draft is ready to download from Code" in outcome.message
        assert "Nothing was published to GitHub" in outcome.message
    assert "unchecked" in outcome.reply
    children = list(await db_session.scalars(select(AgentRun).where(AgentRun.parent_run_id == outcome.id)))
    if status is CodingRunStatus.PR_OPENED:
        assert len(children) == 1 and children[0].agent == "reviewer"
        assert children[0].review_context["coding_run_id"] == str(coding.id)
    else:
        assert children == []


async def _coding_turn(db_session, db_client, world, origin, *, status, after=None, sha="a" * 40):
    """A finished turn of Kai's linked to `origin`'s conversation; `after` makes it that turn's follow-up."""
    person, _, _, _, base = world
    if after is None:
        issue = (await db_client.post(f"{base}/issues", headers=person.headers,
            json={"type": "task", "title": "Build a change"})).json()
        issue_id, issue_key, session_id, turn = uuid.UUID(issue["id"]), issue["key"], uuid7(), 1
    else:
        issue_id, issue_key, session_id, turn = after.issue_id, after.issue_key, after.session_id, after.turn + 1
    coding = CodingRun(id=uuid7(), workspace_id=origin.workspace_id, project_id=origin.project_id,
        issue_id=issue_id, issue_key=issue_key, session_id=session_id, turn=turn, agent=CodingAgent.CODEX, status=status,
        origin_run_id=origin.id, thread_id=origin.thread_id, brief="Implement the requested change",
        repo_full_name="example/project", base_branch="main", commit_sha=sha,
        files_changed=[{"path": "src/main.py", "added": 1, "removed": 0}], diff="+print('changed')",
        summary="Implemented; checks were reported, not independently verified",
        requested_by_id=origin.requested_by_id, created_at=datetime.now(UTC), finished_at=datetime.now(UTC))
    db_session.add(coding)
    await db_session.commit()
    return coding


def _outcomes(db_session, coding):
    return db_session.scalars(select(AgentRun).where(
        AgentRun.source == "coding_outcome",
        AgentRun.review_context["coding_run_id"].as_string() == str(coding.id)))


JUNO_REPLIES = (tool_call("submit_result", items=[{"severity": "high", "title": "Missing validation",
                                                  "detail": "Input is unchecked", "refs": ["src/main.py:1"]}]),
                tool_call("submit_specialist_result", summary="One finding", evidence=["src/main.py:1"]),
                "Review complete.")


@pytest.mark.parametrize("status", [CodingRunStatus.CHANGES_READY, CodingRunStatus.RECOVERY_REQUIRED])
async def test_a_turn_waiting_on_the_person_is_reported_in_the_original_chat(
        nova_world, db_client, db_session, agent_script, status):
    """Phase 2: Kai's checked changes waiting to be accepted, or a turn needing recovery, is a
    decision for the person. Nova says so in the conversation that asked, without a review of
    unpublished work, and the turn's later outcome is still reported on its own."""
    from dotrix_backend.modules.intelligence.agents.coding_outcomes import sync_coding_outcomes

    origin = await parent_run(db_session, nova_world)
    origin.status = RunStatus.COMPLETED
    await db_session.commit()
    coding = await _coding_turn(db_session, db_client, nova_world, origin, status=status)
    runner = db_client._transport.app.state.runner
    if status is CodingRunStatus.RECOVERY_REQUIRED:
        # Not until the recovery sweep has tried it: a turn it settles needs no one.
        await sync_coding_outcomes(runner)
        assert list(await _outcomes(db_session, coding)) == []
        coding.recovery_checked_at = datetime.now(UTC)
        await db_session.commit()
    model = agent_script.say("Kai's changes are waiting for your decision.")
    await sync_coding_outcomes(runner)
    waiting = list(await _outcomes(db_session, coding))
    assert len(waiting) == 1, f"a {status.value} turn sent nothing back to its conversation"
    assert waiting[0].thread_id == origin.thread_id and waiting[0].status is RunStatus.COMPLETED
    assert waiting[0].review_context["status"] == status.value
    assert waiting[0].review_context["decision_needed"]
    assert "waiting on their decision" in str(model.received[0][-1].content)
    assert list(await db_session.scalars(select(AgentRun).where(AgentRun.parent_run_id == waiting[0].id))) == []
    await sync_coding_outcomes(runner)
    assert len(list(await _outcomes(db_session, coding))) == 1

    coding.status, coding.pr_number, coding.pr_url = CodingRunStatus.PR_OPENED, 7, "https://github.com/example/project/pull/7"
    await db_session.commit()
    agent_script.say(*JUNO_REPLIES, "The PR is open and Juno reviewed it.")
    await sync_coding_outcomes(runner)
    final = [run for run in await _outcomes(db_session, coding) if run.review_context["status"] == "pr_opened"]
    assert len(final) == 1
    assert [child.agent for child in await db_session.scalars(
        select(AgentRun).where(AgentRun.parent_run_id == final[0].id))] == ["reviewer"]


async def test_juno_review_from_a_conversation_is_posted_on_the_pr(
        nova_world, db_client, db_session, agent_script, monkeypatch):
    """Phase 2: Juno's review of a conversation's turn goes to GitHub like a standalone review,
    and Codes' review link opens the conversation where it was reported."""
    from dotrix_backend.modules.intelligence.agents.coding_outcomes import sync_coding_outcomes

    origin = await parent_run(db_session, nova_world)
    origin.status = RunStatus.COMPLETED
    await db_session.commit()
    coding = await _coding_turn(db_session, db_client, nova_world, origin, status=CodingRunStatus.PR_OPENED)
    coding.pr_number, coding.pr_url = 7, "https://github.com/example/project/pull/7"
    await db_session.commit()
    runner = db_client._transport.app.state.runner
    queued: list[tuple[str, dict]] = []
    enqueue = runner.jobs.enqueue

    async def record(name, **kwargs):
        queued.append((name, kwargs))
        await enqueue(name, **kwargs)

    monkeypatch.setattr(runner.jobs, "enqueue", record)
    agent_script.say(*JUNO_REPLIES, "Here is the coding outcome and Juno's review.")
    await sync_coding_outcomes(runner)
    await db_session.refresh(coding)
    review = await db_session.get(AgentRun, coding.review_run_id)
    assert review is not None and review.agent == "reviewer" and review.status is RunStatus.COMPLETED
    assert ("post_coding_review", {"run_id": str(review.id)}) in queued, \
        "Juno's conversation review was never queued for posting on the PR"
    assert coding.review_thread_id == origin.thread_id


async def test_a_follow_up_turn_reports_its_own_outcome_in_the_same_chat(nova_world, db_client, db_session, agent_script):
    """Phase 2: each turn of a session started from a conversation comes back to it, once."""
    from dotrix_backend.modules.intelligence.agents.coding_outcomes import sync_coding_outcomes

    origin = await parent_run(db_session, nova_world)
    origin.status = RunStatus.COMPLETED
    await db_session.commit()
    first = await _coding_turn(db_session, db_client, nova_world, origin, status=CodingRunStatus.FAILED)
    runner = db_client._transport.app.state.runner
    agent_script.say("The first turn failed.")
    await sync_coding_outcomes(runner)
    follow_up = await _coding_turn(db_session, db_client, nova_world, origin, status=CodingRunStatus.NO_CHANGES,
                                   after=first, sha="b" * 40)
    agent_script.say("The follow-up found nothing to change.")
    await sync_coding_outcomes(runner)
    await sync_coding_outcomes(runner)
    reported = list(await _outcomes(db_session, follow_up))
    assert len(reported) == 1 and reported[0].thread_id == origin.thread_id
    assert reported[0].status is RunStatus.COMPLETED and reported[0].review_context["status"] == "no_changes"
    assert len(list(await _outcomes(db_session, first))) == 1


async def test_automatic_routing_uses_host_task_policy_and_pins_choices(nova_world, db_client, db_session):
    from dotrix_backend.modules.workspace.projects.models import Project

    root = await parent_run(db_session, nova_world)
    project = await db_session.get(Project, root.project_id)
    project.specialist_model = "openai:routine"
    project.automatic_model_routing = True
    root.conversation_model = "openai:strong"
    await db_session.commit()
    tasks = SpecialistBatch(tasks=[
        {"key": "design", "agent": "architecture", "brief": "Design auth", "expected_result": "Design"},
        {"key": "review", "agent": "reviewer", "brief": "Check auth", "expected_result": "Review"},
        {"key": "docs", "agent": "documentation", "brief": "Outline docs", "expected_result": "Outline"},
        {"key": "write", "agent": "documentation", "brief": "Write docs", "expected_result": "Docs", "changes_project": True},
    ])
    scheduler = DelegationService(db_client._transport.app.state.runner)
    await scheduler.submit(root.workspace_id, root.id, 1, "policy-batch", tasks)
    children = list(await db_session.scalars(select(AgentRun).where(AgentRun.parent_run_id == root.id)))
    assert {task.task_key: task.model for task in children} == {
        "design": "openai:strong", "review": "openai:strong", "docs": "openai:routine", "write": "openai:strong"}
    project.automatic_model_routing = False
    project.specialist_model = "openai:different"
    await db_session.commit()
    await scheduler.submit(root.workspace_id, root.id, 1, "policy-batch", tasks)
    assert {task.task_key: task.model for task in children}["docs"] == "openai:routine"


async def test_a_refused_batch_is_told_to_nova_instead_of_ending_the_run(nova_world, db_client, agent_script):
    """Plan mode refuses a project-changing task: Nova reads why and answers, as with any refused tool call."""
    person, _, _, _, base = nova_world
    changing = [{"key": "draft", "agent": "product", "brief": "Write the requirements",
                 "expected_result": "requirements/product.md", "changes_project": True}]
    model = agent_script.say(tool_call("delegate_tasks", tasks=changing), "I'll keep this to a plan.")
    response = await db_client.post(f"{base}/agent/runs", headers=person.headers,
                                    json={"message": "Have Lyra write the requirements", "work_mode": "plan"})
    assert response.status_code == 202, response.text
    root = response.json()
    assert root["status"] == "completed" and root["reply"] == "I'll keep this to a plan.", root
    told = [m.content for m in model.received[-1] if m.type == "tool"]
    assert told and "Plan mode permits only read-only specialist tasks" in told[-1]
    assert (await db_client.get(f"{base}/agent/runs/{root['id']}/tasks", headers=person.headers)).json() == []
