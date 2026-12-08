"""Talk to the Project Manager agent; approve or reject its writes (FR-19, FR-35, FR-36)."""
from __future__ import annotations

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from dotrix_backend.api.deps import SessionDep, SettingsDep, require_permission
from dotrix_backend.core.openapi import errors
from dotrix_backend.modules.execution.lifecycle import UnifiedConversationRunsRead
from dotrix_backend.modules.integrations.connectors.github_app import GitHubAppDep
from dotrix_backend.modules.intelligence.agent_definitions.schemas import AgentRead
from dotrix_backend.modules.intelligence.model_keys.deps import Connected, Personal
from dotrix_backend.modules.intelligence.model_keys.router import SecretsDep
from dotrix_backend.modules.workspace.projects.deps import (
    KnowledgeEditor,
    ProjectAccess,
    require_project_permission,
)
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import Permission

from .defaults import ChatDefaultsRead, chat_defaults
from .events import PAGE_MAX as EVENTS_PAGE_MAX
from .events import follow_run
from .llm import available_models
from .models import RunKind
from .publication import ChatPublicationCreate, ChatPublicationRead, publications, publish
from .runner import AgentRunner
from .schemas import (
    AgentRunRead,
    ApprovalRead,
    ArchitectureDraftRequest,
    ChatInputCreate,
    ChatInputRead,
    ChatRuntimeOptions,
    ContinueRun,
    DecisionsRequest,
    ModelOption,
    OutputItemUpdate,
    PlanRead,
    RunCreate,
    RunEventPage,
    RunStopRead,
    ScratchDiffRead,
    ScratchFileRead,
    ScratchTreeRead,
    ThreadCompactRequest,
    ThreadRead,
    ThreadRename,
    ThreadWorkspaceRead,
    TriageRequest,
    WorkspaceAgentUsage,
    WorkspaceApprovalRead,
    WorkspaceConversation,
    WorkspaceRunCreate,
    WorkspaceThread,
)
from .service import AgentService
from .suggestions import ChatSuggestions, latest_suggestions
from .workspace_runs import WorkspaceRunService

router = APIRouter(
    prefix="/workspaces/{workspace_id}/projects/{project_id}/agent",
    tags=["agents"],
    responses=errors(401, 403, 404),
)


def get_runner(request: Request) -> AgentRunner:
    return request.app.state.runner


def get_agent_service(
    session: SessionDep, runner: Annotated[AgentRunner, Depends(get_runner)]
) -> AgentService:
    return AgentService(session, runner)


Agents = Annotated[AgentService, Depends(get_agent_service)]
Chatter = Annotated[ProjectAccess, Depends(require_project_permission(Permission.CHAT))]
SetupManager = Annotated[ProjectAccess, Depends(require_project_permission(Permission.MANAGE_PROJECTS))]
IssueEditor = Annotated[ProjectAccess, Depends(require_project_permission(Permission.EDIT_ISSUES))]


@router.get("/chat-suggestions")
async def list_chat_suggestions(access: Chatter, session: SessionDep, response: Response) -> ChatSuggestions:
    """Read this person's recent Nova suggestions for the project without starting a model."""
    response.headers["Cache-Control"] = "private, no-store"
    return await latest_suggestions(session, access)


@router.get("/chat-defaults")
async def get_chat_defaults(
    access: Chatter, session: SessionDep, settings: SettingsDep, connected: Connected, response: Response,
) -> ChatDefaultsRead:
    """Effective defaults for a new Nova chat without an explicit model; no model calls or writes."""
    from dotrix_engine.contracts import PM_HANDLE

    response.headers["Cache-Control"] = "private, no-store"
    available = available_models(settings, access.project.model, connected=connected)
    return await chat_defaults(session, access, PM_HANDLE, connected, available)


@router.get("/runtime-options")
async def chat_runtime_options(access: Chatter) -> ChatRuntimeOptions:
    """The chat runtimes besides the default (fx) and fx's compatible personal model providers."""
    from .fx_pilot import fx_pilot_providers

    return ChatRuntimeOptions(fx_available=True, fx_providers=fx_pilot_providers())


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED, responses=errors(403, 409, 422, 503))
async def create_run(
    data: RunCreate, access: Chatter, agents: Agents, settings: SettingsDep, connected: Connected
) -> AgentRunRead:
    """Send a message to the project's agents: `agent` picks who answers (`auto`, the Project
    Manager with the specialists it needs, or one specialist, who leads and may ask the others).
    It runs in the background: poll the run until `status` is `completed`, `failed`, or
    `awaiting_approval`. Agents stay in Chat Mode unless you instruct a change, and every write
    pauses for approval. Pass `thread_id` to continue a conversation. FX project chat can select
    a new `model` on a follow-up; legacy conversations retain their model. A model outside the
    requester's available choices returns 422 `model_not_available`."""
    available = available_models(settings, access.project.model, connected=connected)
    return await agents.create_run(access, data, available=available)


@router.post("/briefing", status_code=status.HTTP_202_ACCEPTED, responses=errors(503))
async def create_briefing(access: Chatter, agents: Agents) -> AgentRunRead:
    """Ask for the daily briefing. Read-only: any write it attempts is rejected automatically."""
    return await agents.briefing(access)


@router.post("/triage", status_code=status.HTTP_202_ACCEPTED, responses=errors(422, 503))
async def triage_report(data: TriageRequest, access: Chatter, agents: Agents) -> AgentRunRead:
    """Have the Project Manager triage a bug report or feature request: it looks for duplicates on
    the board and in the documents, then proposes a comment on the existing issue or a new issue
    with its type, priority, and links (each waits for approval). A new conversation."""
    return await agents.triage(access, data)


@router.post("/issues/{key}/review", status_code=status.HTTP_202_ACCEPTED, responses=errors(503))
async def review_issue(key: str, access: Chatter, agents: Agents) -> AgentRunRead:
    """Have the Reviewer review one issue against its acceptance criteria. It recommends closing
    it or sending it back, and records each unmet criterion as a finding in the run's
    `outputs`. A new conversation; 404 for an unknown key."""
    return await agents.review_issue(access, key)


@router.post("/architecture-draft", status_code=status.HTTP_202_ACCEPTED, responses=errors(422, 503))
async def create_architecture_draft(
    data: ArchitectureDraftRequest, access: SetupManager, agents: Agents
) -> AgentRunRead:
    """Project setup (owners and admins): have the Architecture agent draft or update
    `architecture/overview.md` from the project's docs and an optional repo summary. It's never
    triggered by connecting a repo, and the write waits for an owner's or admin's approval."""
    return await agents.architecture_draft(access, data)


@router.get("/runs", responses=errors(422))
async def list_runs(
    access: Chatter,
    agents: Agents,
    thread_id: uuid.UUID | None = None,
    kind: RunKind | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[AgentRunRead]:
    """Recent runs, newest first; filter by `thread_id` to read one conversation, or by `kind`
    (e.g. `briefing` for past daily briefings)."""
    return await agents.list(access, thread_id=thread_id, kind=kind, limit=limit)


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, access: Chatter, agents: Agents) -> AgentRunRead:
    """A run's status, the PM's reply when done, and its approvals."""
    return await agents.get(access, run_id)


@router.post("/runs/{run_id}/stop", responses=errors(409))
async def stop_run(run_id: uuid.UUID, access: Chatter, agents: Agents) -> RunStopRead:
    """Stop a run that's still working or waiting for approval. Whoever asked can stop it, and so
    can owners and admins. Pending approvals are cancelled and invalidated; changes already approved
    stay, and the conversation can continue. Returns only the run ID and status; reading its
    conversation requires the usual run access."""
    return await agents.stop(access, run_id)


@router.get("/runs/{run_id}/events")
async def list_run_events(
    run_id: uuid.UUID, access: Chatter, agents: Agents,
    after: Annotated[int, Query(ge=0, description="The last `seq` you have (0: from the start)")] = 0,
    limit: Annotated[int, Query(ge=1, le=EVENTS_PAGE_MAX)] = 200,
    trace_only: bool = False,
) -> RunEventPage:
    """What a run did, kept after it: each attempt at a step, its reply as written (about a
    second's worth a piece), what the agents were doing, and each step's outcome, in order. Pass
    the last `seq` you have as `after` to pick up where you were; `active` says more will come."""
    return await agents.run_events(access, run_id, after, limit, trace_only=trace_only)


@router.get(
    "/runs/{run_id}/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-sent events"}},
)
async def stream_run(run_id: uuid.UUID, access: Chatter, agents: Agents) -> StreamingResponse:
    """The Project Manager's reply as it's written, as server-sent events: `text` (everything so
    far, first), then `delta` (each new piece), then `end`. `activity` says what the PM is doing
    meanwhile ("Reading roadmap.md"); each replaces the last. `tool` carries a saved tool
    status with a call ID and sequence number for reconnects. If the run isn't working right
    now it's just `end`: read the run for its saved reply. `ping` events keep the connection open."""
    guarded = await agents.check_run(access, run_id)
    runner = agents.runner

    async def events():
        async for event, data in follow_run(runner.streams, runner.session_factory, access.project.workspace_id, run_id):
            if guarded:
                from .models import AgentRun
                from .specialist_sessions import specialist_result_visible

                async with runner.session_factory() as session:
                    task = await session.get(AgentRun, run_id)
                    allowed = (task is not None and task.workspace_id == access.member.workspace_id
                               and await specialist_result_visible(session, task))
                if not allowed:
                    yield 'event: end\ndata: {"text": ""}\n\n'
                    return
            if event == "ping":
                yield ": ping\n\n"
                continue
            payload = data if event == "tool" else json.dumps({"text": data})
            yield f"event: {event}\ndata: {payload}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/threads/{thread_id}/plans", responses=errors(404))
async def list_thread_plans(thread_id: uuid.UUID, access: Chatter, agents: Agents) -> list[PlanRead]:
    """A conversation's plan versions (saved in Plan mode), first to latest. Whoever sees the conversation."""
    return await agents.plans(access, thread_id)


@router.get("/threads/{thread_id}/runs", responses=errors(404))
async def list_thread_runs(
    thread_id: uuid.UUID, access: Chatter, agents: Agents,
) -> UnifiedConversationRunsRead:
    """All conversation and coding runs in a thread under one typed lifecycle summary, with active escalations."""
    from dotrix_backend.modules.execution.coordinator import RunCoordinator

    return await RunCoordinator.list_conversation_runs(agents.session, access, thread_id)


@router.patch("/threads/{thread_id}", responses=errors(422))
async def rename_thread(thread_id: uuid.UUID, data: ThreadRename, access: Chatter, agents: Agents) -> ThreadRead:
    """Rename a conversation."""
    return await agents.rename_thread(access, thread_id, data)


@router.post("/threads/{thread_id}/compact", status_code=status.HTTP_202_ACCEPTED, responses=errors(403, 404, 409, 422, 503))
async def compact_thread(
    thread_id: uuid.UUID, data: ThreadCompactRequest, access: Chatter, agents: Agents
) -> AgentRunRead:
    """Compact a conversation's history into a fresh continuation thread, optionally switching to a new model."""
    return await agents.compact_thread(access, thread_id, data)


@router.get("/threads/{thread_id}/scratch/tree", responses=errors(404))
async def get_thread_scratch_tree(
    thread_id: uuid.UUID, access: Chatter, agents: Agents, response: Response
) -> ScratchTreeRead:
    """List files in the viewer's private repo-less scratch workspace for this thread without allocating one."""
    response.headers["Cache-Control"] = "private, no-store"
    return await agents.scratch_tree(access, thread_id)


@router.get("/threads/{thread_id}/scratch/file", responses=errors(404, 422))
async def get_thread_scratch_file(
    thread_id: uuid.UUID,
    access: Chatter,
    agents: Agents,
    response: Response,
    path: str = Query(min_length=1, max_length=240),
) -> ScratchFileRead:
    """Read one file from the viewer's private repo-less scratch workspace for this thread."""
    response.headers["Cache-Control"] = "private, no-store"
    return await agents.scratch_file(access, thread_id, path)


@router.get("/threads/{thread_id}/scratch/diff", responses=errors(404))
async def get_thread_scratch_diff(
    thread_id: uuid.UUID, access: Chatter, agents: Agents, response: Response
) -> ScratchDiffRead:
    """Inspect unified diff of the viewer's private repo-less scratch workspace without allocating one."""
    response.headers["Cache-Control"] = "private, no-store"
    return await agents.scratch_diff(access, thread_id)


@router.get("/threads/{thread_id}/workspace", responses=errors(404))
async def get_thread_workspace(
    thread_id: uuid.UUID, access: Chatter, agents: Agents, response: Response
) -> ThreadWorkspaceRead:
    """Inspect the viewer's private repo or scratch workspace (diff, files, terminal, self-review) without allocating."""
    response.headers["Cache-Control"] = "private, no-store"
    return await agents.thread_workspace(access, thread_id)


@router.get("/threads/{thread_id}/workspace/file", responses=errors(404, 422))
async def get_thread_workspace_file(
    thread_id: uuid.UUID,
    access: Chatter,
    agents: Agents,
    response: Response,
    path: str = Query(min_length=1, max_length=240),
) -> ScratchFileRead:
    """Read one file from the viewer's private repo or scratch workspace without allocating."""
    response.headers["Cache-Control"] = "private, no-store"
    return await agents.thread_workspace_file(access, thread_id, path)


@router.get("/approvals")
async def list_pending_approvals(access: Chatter, agents: Agents) -> list[ApprovalRead]:
    """Every action waiting for a decision in this project: the tool, what it changes, and a
    diff for file writes."""
    return await agents.pending_approvals(access)


@router.post("/runs/{run_id}/decisions", responses=errors(403, 409, 422))
async def decide_approvals(
    run_id: uuid.UUID, data: DecisionsRequest, access: Chatter, agents: Agents
) -> AgentRunRead:
    """Decide every pending action of a paused run (one decision each), then the run resumes.
    Changes are approved or rejected, with the reason sent back to the agent; they need the
    approve permission. Team Members may decide their own runs and can be delegated approvals
    for other people's runs. Applying Knowledge changes or closing a Team issue needs an Owner
    or Admin. A checkpoint (`checkpoint`, the agent's plan before a large job)
    is answered by whoever asked, or anyone who may approve: approve to continue, `steer` with
    the changes as `reason`, or reject to stop. Your decision is recorded next to who
    instructed the run."""
    return await agents.decide(access, run_id, data)


@router.post("/runs/{run_id}/approvals/{approval_id}/always-allow", responses=errors(403, 409))
async def always_allow_approval(
    run_id: uuid.UUID, approval_id: uuid.UUID, access: Chatter, agents: Agents
) -> AgentRead:
    """"Always allow this": the agent that proposed this change may make that kind of change
    (its `action`: writing documents, opening or editing issues, comments, links) without asking
    from now on, saved as a new version of its contract where it's defined for this project.
    Owners only (403). The change itself still waits for a decision; closing issues and coding
    always ask. 409 `cannot_always_allow` when the change doesn't name its agent or isn't one a
    rule covers (a checkpoint, say)."""
    return await agents.always_allow(access, run_id, approval_id)


@router.post("/runs/{run_id}/continue", responses=errors(409))
async def continue_run(run_id: uuid.UUID, data: ContinueRun, access: Chatter, agents: Agents) -> AgentRunRead:
    """Continue a run that stopped at its model's limit (`error_kind: model_limit`), or was
    interrupted (`interrupted`: its worker stopped again and again), from where it stopped, without
    sending the message again: now, or once a limit resets (`when_reset`, when the provider said
    when: `resumes_at`). An interrupted run asks for approval before every change it makes. Only
    whoever asked. 409 `nothing_to_continue` for any other run, or when the conversation went on since."""
    return await agents.continue_run(access, run_id, data)


models_router = APIRouter(prefix="/workspaces/{workspace_id}/models", tags=["agents"], responses=errors(401, 404))


@models_router.get("")
async def list_models(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW))],
    session: SessionDep,
    settings: SettingsDep,
    secrets: SecretsDep,
    connected: Connected,
    personal: Personal,
) -> list[ModelOption]:
    """Models backed by your own provider keys. The deterministic test model is available only
    in the isolated test environment. No workspace or server key is used."""
    from dotrix_backend.modules.intelligence.model_keys.service import PersonalKeys, effort_read

    models = available_models(settings, connected=connected)
    efforts = await PersonalKeys(session, secrets).efforts(member.user_id, models)
    return [
        ModelOption(
            id=model, provider=model.partition(":")[0], name=model.partition(":")[2],
            source="test" if model.startswith("e2e:") else "personal",
            effort=effort_read(efforts[model]) if model in efforts else None,
        )
        for model in models
    ]


workspace_router = APIRouter(
    prefix="/workspaces/{workspace_id}/approvals", tags=["agents"], responses=errors(401, 403, 404)
)
usage_router = APIRouter(
    prefix="/workspaces/{workspace_id}/agent-usage", tags=["agents"], responses=errors(401, 403, 404)
)


@usage_router.get("", responses=errors(422))
async def get_workspace_agent_usage(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW_USAGE))],
    agents: Agents,
    days: int = Query(default=7, ge=1, le=90),
) -> WorkspaceAgentUsage:
    """What the agents did in the last `days` days across the projects you can see: runs,
    tokens, model calls, changes approved and rejected, and runs per agent. Owners and admins."""
    return await agents.workspace_usage(member, days=days)


threads_router = APIRouter(
    prefix="/workspaces/{workspace_id}/threads", tags=["agents"], responses=errors(401, 403, 404)
)


@threads_router.get("", responses=errors(422))
async def list_workspace_threads(
    member: Annotated[Membership, Depends(require_permission(Permission.CHAT))],
    agents: Agents,
    limit: int = Query(default=100, ge=1, le=500),
    project_id: uuid.UUID | None = Query(default=None),
) -> list[WorkspaceThread]:
    """The workspace's conversations with the agents, most recently active first, each with its
    project, title, and whether it waits for a decision. A project-scoped list reserves the
    first slot for your primary conversation. Only projects you can see. Read one
    with `GET .../projects/{project_id}/agent/runs?thread_id=`."""
    return await agents.workspace_threads(member, limit=limit, project_id=project_id)


@workspace_router.get("")
async def list_workspace_approvals(
    member: Annotated[Membership, Depends(require_permission(Permission.CHAT))], agents: Agents
) -> list[WorkspaceApprovalRead]:
    """Every agent action waiting for a decision across the workspace's projects, oldest first,
    with the project and the instruction it came from. Decide them per run with
    `POST .../agent/runs/{run_id}/decisions`."""
    return await agents.workspace_pending(member)


@router.patch("/runs/{run_id}/outputs/{output_id}/items/{index}", responses=errors(422))
async def update_run_output_item(
    run_id: uuid.UUID, output_id: uuid.UUID, index: int, data: OutputItemUpdate, access: IssueEditor, agents: Agents
) -> AgentRunRead:
    """Act on one item of a run's result: `done` with what it became (e.g. the issue key you
    created from a finding), `dismissed` with why, or `open` again. Anyone who works the board."""
    return await agents.update_output_item(access, run_id, output_id, index, data)


@router.post("/runs/{run_id}/outputs/{output_id}/items/{index}/github-issue", responses=errors(409, 503))
async def open_github_issue_from_finding(
    run_id: uuid.UUID, output_id: uuid.UUID, index: int, access: IssueEditor, agents: Agents,
    session: SessionDep, app: GitHubAppDep,
) -> AgentRunRead:
    """Open a GitHub issue in the project's connected repository from one finding (e.g. from Juno's
    review of a PR): its title, detail, suggested fix and where it is, opened by the GitHub App at your
    request and audited as you. The finding is marked done with the issue's page. 409 when the finding
    is already a GitHub issue or the project has no connected repository; the App needs Issues (write)."""
    from dotrix_backend.modules.execution.coding.github_reviews import open_github_issue

    return await open_github_issue(session, app, agents, access, run_id, output_id, index)


@router.post("/runs/{run_id}/outputs/{output_id}/note", responses=errors(403, 422))
async def save_research_note(
    run_id: uuid.UUID, output_id: uuid.UUID, access: KnowledgeEditor, agents: Agents
) -> AgentRunRead:
    """Save a research report as a note in `research/` (`YYYY-MM-DD-question.md`): the short
    answer, the findings backed by what was read, the assumptions (claims no quote was found
    for), what it affects, and every source with its tier and dates. Written as you; saving
    again updates the same note. Needs permission to edit documents."""
    return await agents.save_research_note(access, run_id, output_id)


# -- conversations across projects (workspace_runs.py) -------------------------------------

conversations_router = APIRouter(
    prefix="/workspaces/{workspace_id}/conversations", tags=["agents"], responses=errors(401, 403, 404)
)
WorkspaceChatter = Annotated[Membership, Depends(require_permission(Permission.CHAT))]


def get_workspace_runs(session: SessionDep, runner: Annotated[AgentRunner, Depends(get_runner)]) -> WorkspaceRunService:
    return WorkspaceRunService(session, runner)


WorkspaceRuns = Annotated[WorkspaceRunService, Depends(get_workspace_runs)]


@conversations_router.get("")
async def list_conversations(member: WorkspaceChatter, runs: WorkspaceRuns) -> list[WorkspaceConversation]:
    """Your conversations across projects (or about none), most recently active first. Each is
    yours alone, and only while you can still see every project in it."""
    return await runs.conversations(member)


@conversations_router.post("/runs", status_code=status.HTTP_202_ACCEPTED, responses=errors(409, 422, 503))
async def create_workspace_run(
    data: WorkspaceRunCreate, member: WorkspaceChatter, runs: WorkspaceRuns, settings: SettingsDep,
    connected: Connected,
) -> AgentRunRead:
    """Ask about several projects at once (`project_ids`, fixed when the conversation starts),
    or none. Read-only: agents read each project's documents and board but change nothing; they
    say which project's conversation to make a change in. Poll the run, or follow its stream,
    as for a project's runs. 404 for a project you can't see; 409 `scope_locked` for other
    projects or another model on an existing conversation, `thread_busy` while it's answering."""
    available = available_models(settings, settings.default_model, connected=connected)
    return await runs.create(member, data, default_model=settings.default_model, available=available)


@conversations_router.get("/runs")
async def list_workspace_runs(thread_id: uuid.UUID, member: WorkspaceChatter, runs: WorkspaceRuns) -> list[AgentRunRead]:
    """A conversation's runs, newest first."""
    return await runs.list_runs(member, thread_id)


@conversations_router.get("/runs/{run_id}")
async def get_workspace_run(run_id: uuid.UUID, member: WorkspaceChatter, runs: WorkspaceRuns) -> AgentRunRead:
    """One run of a conversation across projects."""
    return await runs.get(member, run_id)


@conversations_router.post("/runs/{run_id}/stop", responses=errors(409))
async def stop_workspace_run(run_id: uuid.UUID, member: WorkspaceChatter, runs: WorkspaceRuns) -> AgentRunRead:
    """Stop a run that's still working; the conversation can continue."""
    return await runs.stop(member, run_id)


@conversations_router.get("/runs/{run_id}/events")
async def list_workspace_run_events(
    run_id: uuid.UUID, member: WorkspaceChatter, runs: WorkspaceRuns,
    after: Annotated[int, Query(ge=0, description="The last `seq` you have (0: from the start)")] = 0,
    limit: Annotated[int, Query(ge=1, le=EVENTS_PAGE_MAX)] = 200,
) -> RunEventPage:
    """A run's kept events, as for a project's runs (`after` picks up where you were)."""
    return await runs.run_events(member, run_id, after, limit)


@conversations_router.get(
    "/runs/{run_id}/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-sent events"}},
)
async def stream_workspace_run(run_id: uuid.UUID, member: WorkspaceChatter, runs: WorkspaceRuns) -> StreamingResponse:
    """The reply as it's written, as server-sent events (the same events as a project's runs)."""
    await runs.check_run(member, run_id)
    runner = runs.runner

    async def events():
        async for event, data in follow_run(runner.streams, runner.session_factory, member.workspace_id, run_id):
            if event == "ping":
                yield ": ping\n\n"
                continue
            yield f"event: {event}\ndata: {json.dumps({'text': data})}\n\n"

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.post("/threads/{thread_id}/inputs", status_code=202, responses=errors(403, 404, 409, 422))
async def submit_chat_input(thread_id: uuid.UUID, data: ChatInputCreate, access: Chatter, agents: Agents) -> ChatInputRead:
    """Steer an active project turn at a safe point, or queue an ordered follow-up.

    Only the conversation owner can submit. Pending inputs can be cancelled;
    accepted steering means persisted/accepted by the runtime, not acted upon.
    Queued messages recheck current permissions and approval policy at delivery.
    """
    from .chat_inputs import submit
    return await submit(agents.session, access, thread_id, data)


@router.get("/threads/{thread_id}/inputs", responses=errors(403, 404))
async def list_chat_inputs(thread_id: uuid.UUID, access: Chatter, agents: Agents) -> list[ChatInputRead]:
    """The owner's steering and queued follow-ups, with pending inputs first (at most 100).

    Acceptance records runtime delivery, not model completion. Queued follow-ups
    link to their new run once dispatched. Other people's inputs are not found.
    """
    from .chat_inputs import inputs
    return [ChatInputRead.model_validate(item) for item in await inputs(agents.session, access, thread_id)]


@router.delete("/threads/{thread_id}/inputs/{input_id}", responses=errors(403, 404, 409))
async def cancel_chat_input(thread_id: uuid.UUID, input_id: uuid.UUID, access: Chatter, agents: Agents) -> ChatInputRead:
    """Cancel the owner's pending instruction. Retrying a cancellation is safe.

    Instructions already entering delivery cannot be withdrawn here (409).
    This does not stop the active turn; use its Stop control for that.
    """
    from .chat_inputs import cancel
    return await cancel(agents.session, access, thread_id, input_id)


@router.post("/runs/{run_id}/publications", responses=errors(403, 409, 422))
async def publish_chat_outcome(
    run_id: uuid.UUID, data: ChatPublicationCreate, access: Chatter, session: SessionDep,
) -> ChatPublicationRead:
    """Publish only the edited, explicitly selected content; never a private transcript link."""
    return await publish(session, access, run_id, data)


@router.get("/runs/{run_id}/publications")
async def list_chat_publications(
    run_id: uuid.UUID, access: Chatter, session: SessionDep,
) -> list[ChatPublicationRead]:
    """The conversation owner's links to outcomes they explicitly shared."""
    return await publications(session, access, run_id)
