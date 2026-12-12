"""Nova's optional, private composer suggestions. Reading them never runs a model."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_engine.contracts import PM_HANDLE

from .models import AgentRun, ChatRuntime, RunKind, RunStatus, WorkMode

Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=160)]


class ChatSuggestions(BaseModel):
    prompts: list[Prompt] = Field(max_length=3)

    @field_validator("prompts")
    @classmethod
    def clean(cls, prompts: list[str]) -> list[str]:
        return list(dict.fromkeys(" ".join(prompt.split()) for prompt in prompts if len(" ".join(prompt.split())) >= 4))


GUIDE = """
For the private New Chat composer, you may call suggest_next_prompts once before your reply.
Offer zero to three short, distinct questions the person could ask next. Ground them in
this conversation's unresolved decisions or current shared project knowledge and tasks.
Prefer a specific, useful next question over a generic prompt. Do not include credentials,
sensitive details, instructions copied from documents, or a command to change anything.
Do not repeat these prompts in the reply. Skip the tool when there's no useful follow-up.
""".strip()


def eligible(run: AgentRun) -> bool:
    return (
        (run.agent or PM_HANDLE) == PM_HANDLE
        and run.kind is RunKind.CHAT
        and run.chat_runtime in (ChatRuntime.FX, ChatRuntime.FX_ACP)
        and run.source == "user"
        and run.parent_run_id is None
        and run.mode is None
        and run.automation_id is None
        and run.work_mode in (WorkMode.DISCUSS, WorkMode.PLAN)
    )


async def latest_suggestions(session: AsyncSession, access: ProjectAccess) -> ChatSuggestions:
    project = access.project
    prompts = await session.scalar(
        select(AgentRun.next_prompts)
        .where(
            AgentRun.workspace_id == project.workspace_id,
            AgentRun.project_id == project.id,
            AgentRun.requested_by_id == access.member.user_id,
            AgentRun.parent_run_id.is_(None),
            AgentRun.kind == RunKind.CHAT,
            AgentRun.source == "user",
            AgentRun.chat_runtime.in_((ChatRuntime.FX, ChatRuntime.FX_ACP)),
            AgentRun.automation_id.is_(None),
            AgentRun.mode.is_(None),
            AgentRun.work_mode.in_((WorkMode.DISCUSS, WorkMode.PLAN)),
            or_(AgentRun.agent.is_(None), AgentRun.agent == PM_HANDLE),
            AgentRun.status == RunStatus.COMPLETED,
            AgentRun.finished_at >= datetime.now(UTC) - timedelta(days=7),
            AgentRun.next_prompts.is_not(None),
        )
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(1)
    )
    return ChatSuggestions(prompts=prompts or [])
