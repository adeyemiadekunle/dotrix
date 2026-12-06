"""A run's events, kept: its steps, its reply as written, and each step's outcome, read from where a
client was (`after`); the stream falls back to them when the live one is gone and the run still works."""
import asyncio
import json
import uuid
from contextlib import aclosing
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import select, update

from dotrix_backend.modules.intelligence.agents.events import (
    RecordingStream,
    RunRecorder,
    follow_run,
)
from dotrix_backend.modules.intelligence.agents.models import AgentRun, RunEventKind, RunStatus
from dotrix_backend.modules.intelligence.agents.streams import RedisRunStreams, RunStreams
from dotrix_backend.modules.workspace.workspaces.models import Role
from dotrix_engine.testing import tool_call


async def _project(db_client: AsyncClient, signup, create_team, add_member):
    ada = await signup()
    bob = await signup(email="bob@example.com", name="Bob")
    team = await create_team(ada.headers)
    await add_member(team["id"], bob.id, Role.MEMBER)
    project = (await db_client.post(f"/v1/workspaces/{team['id']}/projects", json={"key": "KUN", "name": "K"},
                                    headers=ada.headers)).json()
    return ada, bob, team, f"/v1/workspaces/{team['id']}/projects/{project['id']}"


def _factory(db_client: AsyncClient):
    return db_client._transport.app.state.jobs.ctx.session_factory  # type: ignore[attr-defined]


async def test_a_run_keeps_its_steps_and_reply_and_reads_from_a_cursor(
    db_client: AsyncClient, signup, create_team, add_member, agent_script
) -> None:
    ada, bob, _, base = await _project(db_client, signup, create_team, add_member)
    agent_script.say(tool_call("write_file", file_path="/dotrix/roadmap.md", content="# Plan"), "I wrote the roadmap.")
    run = (await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Write it"})).json()
    assert run["status"] == "awaiting_approval"
    page = (await db_client.get(f"{base}/agent/runs/{run['id']}/events", headers=ada.headers)).json()
    kinds = [e["kind"] for e in page["events"]]
    assert kinds[0] == "step" and kinds[-1] == "status" and not page["active"]
    assert page["events"][0]["data"] == {"attempt": 1, "step": "start", "recovered": False}
    assert page["events"][-1]["data"] == {"status": "awaiting_approval", "pending": 1}
    assert [e["seq"] for e in page["events"]] == list(range(1, len(kinds) + 1))

    # Approved: the resumed step's events follow, from where the client was.
    last = page["events"][-1]["seq"]
    decision = [{"approval_id": run["approvals"][0]["id"], "decision": "approve"}]
    await db_client.post(f"{base}/agent/runs/{run['id']}/decisions", json={"decisions": decision}, headers=ada.headers)
    more = (await db_client.get(f"{base}/agent/runs/{run['id']}/events?after={last}", headers=ada.headers)).json()
    assert more["events"][0]["kind"] == "step" and more["events"][0]["data"]["step"] == "resume"
    assert more["events"][0]["attempt"] == 2  # each step's attempt takes the next lease
    text = "".join(e["data"]["text"] for e in more["events"] if e["kind"] == "text")
    assert text == "I wrote the roadmap."
    assert more["events"][-1]["data"] == {"status": "completed", "pending": 0}

    # As private as the run.
    assert (await db_client.get(f"{base}/agent/runs/{run['id']}/events", headers=bob.headers)).status_code == 404


async def test_the_stream_falls_back_to_kept_events_when_the_live_one_is_gone(
    db_client: AsyncClient, signup, create_team, add_member, agent_script
) -> None:
    ada, _, team, base = await _project(db_client, signup, create_team, add_member)
    agent_script.say("Hello.")
    run = (await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Hi"})).json()
    run_id, workspace_id = uuid.UUID(run["id"]), uuid.UUID(team["id"])
    factory = _factory(db_client)
    # Its worker died mid-reply, and a new attempt is writing: no live stream here.
    async with factory() as session:
        await session.execute(update(AgentRun).where(AgentRun.id == run_id).values(status=RunStatus.RUNNING, lease_token=5))
        await session.commit()
    recorder = RunRecorder(factory, workspace_id, run_id, 5)
    await recorder.write(RunEventKind.STEP, {"attempt": 5, "step": "start", "recovered": True})
    await recorder.write(RunEventKind.TEXT, {"text": "Three issues "})
    await recorder.write(RunEventKind.ACTIVITY, {"label": "Reading the board"})

    async def finish() -> None:
        await asyncio.sleep(1.2)
        await recorder.write(RunEventKind.TEXT, {"text": "are open."})
        async with factory() as session:
            await session.execute(update(AgentRun).where(AgentRun.id == run_id).values(
                status=RunStatus.COMPLETED, finished_at=datetime.now(UTC)))
            await session.commit()

    finishing = asyncio.create_task(finish())
    seen = [e async for e in follow_run(RunStreams(), factory, workspace_id, run_id)]
    await finishing
    assert seen == [("text", "Three issues "), ("activity", "Reading the board"), ("delta", "are open."), ("end", "")]

    # A run that isn't working: just the end.
    assert [e async for e in follow_run(RunStreams(), factory, workspace_id, run_id)] == [("end", "")]


async def test_tool_events_follow_live_and_replay_after_losing_the_stream(
    db_client: AsyncClient, signup, create_team, add_member, agent_script,
) -> None:
    ada, bob, team, base = await _project(db_client, signup, create_team, add_member)
    agent_script.say("Hello.")
    run = (await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Hi"})).json()
    run_id, workspace_id = uuid.UUID(run["id"]), uuid.UUID(team["id"])
    factory = _factory(db_client)
    async with factory() as session:
        await session.execute(update(AgentRun).where(AgentRun.id == run_id).values(status=RunStatus.RUNNING, lease_token=5))
        await session.commit()

    streams = RunStreams()
    stream = RecordingStream(await streams.open(run_id), RunRecorder(factory, workspace_id, run_id, 5))
    stale = RecordingStream(stream.inner, RunRecorder(factory, workspace_id, run_id, 4))
    await stream.tool_state("stable-call", "Read project document", "running")
    async with aclosing(follow_run(streams, factory, workspace_id, run_id)) as follower:
        assert await anext(follower) == ("text", "")
        kind, payload = await anext(follower)
        assert kind == "tool"
        first = json.loads(payload)
        assert first["tool_call_id"] == "stable-call" and first["status"] == "running"
        await stale.tool_state("stable-call", "Read project document", "failed")
        await stream.tool_state("stable-call", "Read project document", "completed")
        kind, payload = await asyncio.wait_for(anext(follower), 3)
        assert kind == "tool"
        completed = json.loads(payload)
        assert completed == {**first, "status": "completed", "seq": first["seq"] + 1}
    await streams.close(run_id)

    async with aclosing(follow_run(streams, factory, workspace_id, run_id)) as follower:
        assert (await anext(follower))[0] == "text"
        kind, payload = await anext(follower)
        assert kind == "tool" and json.loads(payload) == completed
    assert (await db_client.get(f"{base}/agent/runs/{run_id}/events?trace_only=true", headers=bob.headers)).status_code == 404


async def test_tool_event_can_be_recorded_while_another_event_holds_the_run_key(
    db_client: AsyncClient, signup, create_team, add_member, agent_script,
) -> None:
    ada, _, team, base = await _project(db_client, signup, create_team, add_member)
    agent_script.say("Hello.")
    run = (await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Hi"})).json()
    run_id = uuid.UUID(run["id"])
    factory = _factory(db_client)
    async with factory() as other:
        # The same parent-row lock PostgreSQL takes to check an event's run foreign key.
        query = select(AgentRun).where(AgentRun.id == run_id).with_for_update(read=True, key_share=True)
        bound = (await other.execute(query)).scalar_one()
        recorder = RunRecorder(factory, uuid.UUID(team["id"]), run_id, bound.lease_token)
        seq = await asyncio.wait_for(recorder.write(
            RunEventKind.ACTIVITY, {"tool_call_id": "read-call", "label": "Read project document", "status": "completed"},
            tool=True,
        ), timeout=3)
        assert seq is not None


async def test_parallel_activity_writes_keep_every_label(
    db_client: AsyncClient, signup, create_team, add_member, agent_script,
) -> None:
    ada, _, team, base = await _project(db_client, signup, create_team, add_member)
    agent_script.say("Ready.")
    response = await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Hi"})
    assert response.status_code == 202, response.text
    run_id = uuid.UUID(response.json()["id"])
    factory = _factory(db_client)
    async with factory() as session:
        await session.execute(update(AgentRun).where(AgentRun.id == run_id).values(status=RunStatus.RUNNING, lease_token=2))
        await session.commit()
    recorder = RunRecorder(factory, uuid.UUID(team["id"]), run_id, 2)
    labels = [f"Parallel read {index}" for index in range(16)]
    await asyncio.gather(*(recorder.write(RunEventKind.ACTIVITY, {"label": label}) for label in labels))

    response = await db_client.get(f"{base}/agent/runs/{run_id}/events", headers=ada.headers)
    assert response.status_code == 200, response.text
    events = response.json()["events"]
    assert sorted(event["data"]["label"] for event in events if event["kind"] == "activity") == sorted(labels)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))


async def test_nova_s_thinking_is_kept_apart_from_its_reply(
    db_client: AsyncClient, signup, create_team, add_member, agent_script
) -> None:
    from langchain_core.messages import AIMessage

    ada, _, _, base = await _project(db_client, signup, create_team, add_member)
    thought = "This isn't about the project: no documents to read, I'll answer directly."
    agent_script.say(AIMessage(content=[{"type": "thinking", "thinking": thought, "signature": "s"},
                                        {"type": "text", "text": "Paris."}]))
    run = (await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                                json={"message": "What is the capital of France?"})).json()
    assert run["status"] == "completed" and run["reply"] == "Paris.", run
    events = (await db_client.get(f"{base}/agent/runs/{run['id']}/events", headers=ada.headers)).json()["events"]
    assert "".join(e["data"]["text"] for e in events if e["kind"] == "thinking") == thought
    assert "".join(e["data"]["text"] for e in events if e["kind"] == "text") == "Paris."
    kinds = [e["kind"] for e in events]
    assert kinds.index("thinking") < kinds.index("text")  # in the order it happened


async def test_queued_sse_attaches_to_the_worker_stream_when_it_opens(
    db_client: AsyncClient, signup, create_team, add_member, agent_script, redis,
) -> None:
    ada, _, team, base = await _project(db_client, signup, create_team, add_member)
    agent_script.say("Hello.")
    run = (await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={"message": "Hi"})).json()
    run_id, workspace_id = uuid.UUID(run["id"]), uuid.UUID(team["id"])
    factory = _factory(db_client)
    # Model a reconnect during dispatch: the response has arrived but the worker has not
    # opened the Redis stream yet. Each client gets its own cursor on the same Redis keys.
    async with factory() as session:
        await session.execute(update(AgentRun).where(AgentRun.id == run_id).values(status=RunStatus.QUEUED))
        await session.commit()
    streams = RedisRunStreams(redis, prefix=f"dotrix:test:{uuid.uuid4().hex}")
    async with aclosing(follow_run(streams, factory, workspace_id, run_id)) as follower:
        first = await anext(follower)
        assert first[0] == "text"
        live = await streams.open(run_id)
        try:
            await live.publish("First")
            # A switch replaces the durable snapshot, rather than appending a duplicate.
            assert await asyncio.wait_for(anext(follower), 3) == ("text", "First")
            await live.publish(" piece")
            # A publisher has not flushed a durable event or completed, but the browser
            # must now receive this individual delta through the Redis live stream.
            assert await asyncio.wait_for(anext(follower), 3) == ("delta", " piece")
            payload = {"tool_call_id": "stable-call", "label": "Read project document", "status": "running", "seq": 7}
            await live.tool(json.dumps(payload))
            kind, data = await asyncio.wait_for(anext(follower), 3)
            assert kind == "tool" and json.loads(data) == payload
        finally:
            await streams.close(run_id)
        assert await anext(follower) == ("end", "")
