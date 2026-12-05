"""New Chat prompts are private, scoped, and drawn only from completed eligible runs."""

import uuid
from datetime import UTC, datetime, timedelta

from dotrix_backend.modules.intelligence.agents.models import (
    AgentRun,
    ChatRuntime,
    RunKind,
    RunStatus,
    WorkMode,
)


async def test_suggestions_are_private_recent_and_completed(db_client, github_world, db_session, agent_script):
    owner, member, ws, project, other = await github_world()
    workspace_id = uuid.UUID(ws.rsplit("/", 1)[-1])
    now = datetime.now(UTC)
    model = agent_script.say("Reading suggestions must never call a model.")

    def add(text, *, person=owner, scope=project, ago=0, **kwargs):
        ts = now - timedelta(seconds=ago)
        fields = {
            "status": RunStatus.COMPLETED, "chat_runtime": ChatRuntime.FX, "work_mode": WorkMode.DISCUSS,
            "source": "user", "finished_at": ts,
        } | kwargs
        db_session.add(AgentRun(
            workspace_id=workspace_id, project_id=uuid.UUID(scope["id"]), thread_id=uuid.uuid4(),
            kind=RunKind.CHAT, requested_by_id=uuid.UUID(person.id), next_prompts=[text],
            message="Not returned", reply="Not returned", created_at=ts, updated_at=ts, **fields,
        ))

    add("Has expired", ago=8 * 86400)
    add("Old prompt", ago=10)
    add("What should we clarify?", ago=5)
    add("Pending or failed", status=RunStatus.FAILED)
    add("Preview from a build", work_mode=WorkMode.BUILD)
    add("Colleague only", person=member)
    add("Another project", scope=other)
    await db_session.commit()
    url = f"{ws}/projects/{project['id']}/agent/chat-suggestions"
    response = await db_client.get(url, headers=owner.headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {"prompts": ["What should we clarify?"]}
    assert (await db_client.get(url, headers=member.headers)).json() == {"prompts": ["Colleague only"]}
    assert (await db_client.get(f"{ws}/projects/{other['id']}/agent/chat-suggestions",
                                headers=owner.headers)).json() == {"prompts": ["Another project"]}
    assert model.received == []
