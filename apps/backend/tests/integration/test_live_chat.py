"""Opt-in provider checks through Nova and the fx runtime."""
import asyncio
import os

import pytest
from sqlalchemy import update

from apps.backend.tests.integration.test_fx_changes import _file, _has_fx, fx_chat
from apps.backend.tests.integration.test_runtime_tools import (
    nova_pilot_world,  # noqa: F401  (a fixture)
)
from dotrix_backend.modules.intelligence.agents.fx_pilot import _connection
from dotrix_backend.modules.intelligence.model_keys.models import UserModelKey
from dotrix_engine.runtimes import AgentRuntimeConfig, FxRuntime, RuntimeTool

LIVE = {"anthropic": ("DOTRIX_LIVE_ANTHROPIC_API_KEY", "anthropic:claude-haiku-5-5"),
        "openai": ("DOTRIX_LIVE_OPENAI_API_KEY", "openai:gpt-5.5"),
        "nvidia": ("DOTRIX_LIVE_NVIDIA_API_KEY", "nvidia:nvidia/nemotron-3-ultra-550b-a55b")}


GEMINI_KEY = "DOTRIX_LIVE_GOOGLE_API_KEY"


def _cases():
    for provider, (variable, model) in LIVE.items():
        marks = [
            pytest.mark.skipif(not os.environ.get(variable), reason=f"Live model test: set {variable}"),
            pytest.mark.skipif(not _has_fx(), reason="Install the optional fx host"),
        ]
        yield pytest.param("fx", provider, model, id=f"fx-{provider}", marks=marks)


CASES = list(_cases())


async def _live(world, db_client, outbox, storage, checkouts, provider):
    """The requester's own key for `provider`, for an fx turn."""
    existing, sessions, secrets = world
    variable, _ = LIVE[provider]
    key = secrets.encrypt(os.environ[variable])
    async with sessions() as session:  # the world already holds a placeholder OpenAI key
        changed = await session.execute(update(UserModelKey).where(
            UserModelKey.user_id == existing.requested_by_id, UserModelKey.provider == provider).values(encrypted=key))
        if not changed.rowcount:
            session.add(UserModelKey(user_id=existing.requested_by_id, provider=provider, encrypted=key, last4="live"))
        await session.commit()
    chat = fx_chat(world, db_client, outbox, storage, checkouts)
    fx = await chat.__aenter__()
    fx.client.timeout = 300
    return chat, fx


@pytest.mark.parametrize(("runtime", "provider", "model"), CASES)
async def test_live_chat_reads_project_knowledge_and_follows_up(
    nova_pilot_world, db_client, outbox, storage, checkouts, runtime, provider, model,  # noqa: F811
):
    """Nova reads the project's knowledge with the platform's tools, and a follow-up keeps the conversation."""
    chat, fx = await _live(nova_pilot_world, db_client, outbox, storage, checkouts, provider)
    try:
        first = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Read research/runtime.md in the project's knowledge and quote its one sentence of evidence.",
            "chat_runtime": runtime, "work_mode": "discuss", "model": model,
        })
        assert first.status_code == 202, first.text
        run = first.json()
        assert run["status"] == "completed", (run["status"], run.get("error"), run.get("reply"))
        assert run["chat_runtime"] == runtime and run["model"] == model
        assert "private project evidence" in run["reply"].lower(), run["reply"]
        second = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Which file did you read? Just its path.", "thread_id": run["thread_id"], "work_mode": "discuss",
        })
        assert second.status_code == 202 and second.json()["status"] == "completed", second.text
        assert second.json()["chat_runtime"] == runtime
        assert "runtime.md" in second.json()["reply"], second.json()["reply"]
        events = (await fx.client.get(f"{fx.base}/runs/{run['id']}/events", headers=fx.headers)).json()["events"]
        thought = "".join(e["data"].get("text", "") for e in events if e["kind"] == "thinking")
        print(f"LIVE {runtime}/{model}:", run["reply"], "|", second.json()["reply"], f"| thinking={thought[:200]!r}")
    finally:
        await chat.__aexit__(None, None, None)


@pytest.mark.parametrize(("runtime", "provider", "model"), CASES)
async def test_live_build_change_waits_for_approval_then_goes_through_once(
    nova_pilot_world, db_client, outbox, storage, checkouts, runtime, provider, model,  # noqa: F811
):
    """In Build (Manual), Nova's document change waits for a person, then is written once."""
    chat, fx = await _live(nova_pilot_world, db_client, outbox, storage, checkouts, provider)
    try:
        asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "Write /dotrix/progress/status.md containing exactly the line: Runtime check passed.",
            "chat_runtime": runtime, "work_mode": "build", "model": model,
        })
        assert asked.status_code == 202, asked.text
        run = asked.json()
        assert run["status"] == "awaiting_approval", (run["status"], run.get("error"), run.get("reply"))
        [approval] = run["approvals"]
        assert approval["tool"] in ("write_file", "edit_file"), approval
        assert approval["target"].endswith("progress/status.md"), approval
        decided = await fx.client.post(f"{fx.base}/runs/{run['id']}/decisions", headers=fx.headers, json={
            "decisions": [{"approval_id": approval["id"], "decision": "approve"}],
        })
        assert decided.status_code == 200, decided.text
        done = (await fx.client.get(f"{fx.base}/runs/{run['id']}", headers=fx.headers)).json()
        assert done["status"] == "completed", done
        written = await _file(fx.sessions, fx.existing.project_id, "progress/status.md")
        assert written is not None and "Runtime check passed." in written.content and written.version == 1
        print(f"LIVE {runtime}/{model}:", done["reply"])
    finally:
        await chat.__aexit__(None, None, None)


@pytest.mark.parametrize(("runtime", "provider", "model"), CASES)
async def test_live_a_general_question_is_answered_without_reading_the_project(
    nova_pilot_world, db_client, outbox, storage, checkouts, runtime, provider, model,  # noqa: F811
):
    """Nova decides first: a question that isn't about the project gets an answer, not a search."""
    chat, fx = await _live(nova_pilot_world, db_client, outbox, storage, checkouts, provider)
    try:
        asked = await fx.client.post(f"{fx.base}/runs", headers=fx.headers, json={
            "message": "What is the capital of France?", "chat_runtime": runtime, "work_mode": "discuss", "model": model,
        })
        run = asked.json()
        assert run["status"] == "completed" and "paris" in run["reply"].lower(), (run["status"], run.get("error"), run["reply"])
        events = (await fx.client.get(f"{fx.base}/runs/{run['id']}/events", headers=fx.headers)).json()["events"]
        steps = [e["data"].get("label") for e in events if e["kind"] == "activity"]
        assert steps == [], steps  # nothing read, searched or asked of a specialist
        thought = "".join(e["data"].get("text", "") for e in events if e["kind"] == "thinking")
        print(f"LIVE {runtime}/{model}: {run['reply']!r} thinking={thought[:200]!r}")
    finally:
        await chat.__aexit__(None, None, None)


@pytest.mark.skipif(not os.environ.get(GEMINI_KEY), reason=f"Live model test: set {GEMINI_KEY}")
@pytest.mark.skipif(not _has_fx(), reason="Install the optional fx host")
async def test_live_gemini_on_fx():
    """Exercise Gemini's real streaming tool-call protocol with synthetic data only."""
    connection = _connection("google_genai:gemini-3.8-flash", {"google_genai": os.environ[GEMINI_KEY]})
    calls = []

    async def read_sample(arguments):
        calls.append(arguments)
        return "violet-turtle-42"

    tool = RuntimeTool(
        "read_sample", "Read the synthetic sample by ID.",
        {"type": "object", "properties": {"sample_id": {"type": "string"}}, "required": ["sample_id"]},
        execute=read_sample, idempotent=True, writes=False,
    )
    session = "live-gemini-smoke"
    runtime = await FxRuntime.create(
        AgentRuntimeConfig("gemini-smoke", "Read the requested sample with read_sample and quote its value.", (tool,)),
        model=connection.model, base_url=connection.base_url, api_key=connection.api_key,
        engine_session=session, ephemeral_engine=True,
    )
    try:
        turn = await asyncio.wait_for(runtime.prompt(session, "Read synthetic sample example-a and report its value."), timeout=90)
        assert turn.stop_reason == "end_turn"
        assert calls == [{"sample_id": "example-a"}]
        assert "violet-turtle-42" in turn.text
    finally:
        await runtime.close()
