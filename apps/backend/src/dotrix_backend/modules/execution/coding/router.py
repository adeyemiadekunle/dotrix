"""Coding runs on a project's issues: Claude Code or Codex in a sandbox, a PR at the end."""
from __future__ import annotations

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter

from dotrix_backend.api.deps import SessionDep, SettingsDep, require_permission
from dotrix_backend.core.jobs import Jobs, get_jobs
from dotrix_backend.core.openapi import errors
from dotrix_backend.core.storage import BlobStorage, get_storage, optional_storage
from dotrix_backend.modules.integrations.connectors.github_app import GitHubApp, get_github_app
from dotrix_backend.modules.knowledge.code.checkouts import CodeCheckouts
from dotrix_backend.modules.workspace.projects.deps import (
    ProjectAccess,
    ProjectViewer,
    require_project_permission,
)
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import Permission

from . import inputs, private_sessions
from .environments import EnvironmentRead, EnvironmentSave, profile, require_approved_image
from .files import TurnFiles
from .live import live_replies
from .local import LocalRunners
from .network import SandboxNetwork
from .outcomes import shared_outcomes
from .schemas import (
    CodingAvailability,
    CodingClaimed,
    CodingDecision,
    CodingDiff,
    CodingEventPage,
    CodingFile,
    CodingFollowUp,
    CodingInputCreate,
    CodingInputRead,
    CodingRecover,
    CodingRevert,
    CodingRunCreate,
    CodingRunnerCreate,
    CodingRunnerRead,
    CodingRunRead,
    CodingSessionRead,
    CodingSessionUpdate,
    CodingTerminalRequest,
    CodingTerminalResult,
    CodingTree,
    RunnerHeartbeat,
    RunnerHeartbeatRead,
    RunnerResult,
    SandboxNetworkLimitUpdate,
    SandboxNetworkRead,
    SandboxNetworkUpdate,
    SharedCodingOutcomeRead,
    StandaloneCodingCreate,
    WorkspaceCommandClaimed,
    WorkspaceCommandHeartbeat,
    WorkspaceCommandHeartbeatRead,
    WorkspaceCommandResult,
)
from .secrets import (
    CodingSecretRead,
    CodingSecretSave,
    SharedSecretRead,
    SharedSecretSave,
    delete_secret,
    delete_shared,
    list_secrets,
    list_shared,
    save_secret,
    save_shared,
)
from .service import CodingService
from .stream import follow_session
from .workers import CodingWorkers, CodingWorkersRead, CodingWorkersUpdate

router = APIRouter(
    prefix="/workspaces/{workspace_id}/projects/{project_id}/coding",
    tags=["coding"],
    responses=errors(401, 404),
)

CodingInstructor = Annotated[
    ProjectAccess, Depends(require_project_permission(Permission.INSTRUCT_CODING_AGENT))
]
CodingApprover = Annotated[ProjectAccess, Depends(require_project_permission(Permission.APPROVE_ACTIONS))]


def get_coding_service(
    request: Request, session: SessionDep, settings: SettingsDep, jobs: Annotated[Jobs, Depends(get_jobs)],
    github: Annotated[GitHubApp, Depends(get_github_app)],
) -> CodingService:
    return CodingService(session, settings, jobs, secrets=request.app.state.secrets, github=github)


Coding = Annotated[CodingService, Depends(get_coding_service)]


@router.get("")
async def coding_availability(access: ProjectViewer, coding: Coding) -> CodingAvailability:
    """Whether this project's issues can be coded here, by which tool, and if not, why not.
    Anyone who sees the project."""
    return await coding.availability(access.project, access.member.user_id)


@router.post("/issues/{key}/runs", status_code=status.HTTP_201_CREATED, responses=errors(403, 409, 422))
async def start_coding(key: str, data: CodingRunCreate, access: CodingInstructor, coding: Coding) -> CodingRunRead:
    """Ask for a coding run on an issue: Kai, the coding agent, codes it in a sandbox on a new
    branch, and the platform opens a PR. It waits for someone who may approve agent changes;
    the brief it will get is in the run. People who may instruct the coding agent. 409
    `coding_unavailable` (not set up, or no connected repo), `coding_busy` (one is already open)."""
    return await coding.start(access, key, data)


@router.post("/sessions", status_code=status.HTTP_201_CREATED, responses=errors(403, 409, 422))
async def start_standalone_coding(
    data: StandaloneCodingCreate, access: CodingInstructor, coding: Coding,
) -> CodingRunRead:
    """Start a coding session on the project's connected repository from a prompt."""
    return await coding.start_standalone(access, data)


@router.get("/runs")
async def list_coding_runs(
    access: ProjectViewer, coding: Coding, issue: Annotated[str | None, Query(max_length=24)] = None
) -> list[CodingRunRead]:
    """The project's coding runs, newest first (one issue's with `issue=KEY`). Anyone who sees the project."""
    return await coding.list(access, issue)


@router.get("/runs/{coding_run_id}")
async def get_coding_run(coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding) -> CodingRunRead:
    """A coding run with what the agent has done so far (poll it while it runs)."""
    return await coding.get(access, coding_run_id)


@router.get("/runs/{coding_run_id}/events")
async def list_coding_run_events(
    coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding,
    after: Annotated[int, Query(ge=-1, description="Events after this `seq` (-1: from the start)")] = -1,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> CodingEventPage:
    """Every event of a coding run, oldest first, a page at a time (the run itself keeps only the
    latest). Poll with `after` set to the last `seq` you have. Anyone who sees the project."""
    return await coding.events(access, coding_run_id, after, limit)


@router.get(
    "/runs/{coding_run_id}/screenshots/{index}",
    responses={**errors(503), 200: {"content": {"image/png": {}, "image/jpeg": {}}, "description": "The image"}},
    response_class=Response,
)
async def get_coding_screenshot(
    coding_run_id: uuid.UUID, index: int, access: ProjectViewer, coding: Coding, storage: Annotated[BlobStorage, Depends(get_storage)]
) -> Response:
    """A screenshot the agent's browser captured in a coding run (the run lists them). Anyone who sees the project."""
    data, content_type = await coding.screenshot(access, coding_run_id, index, storage)
    return Response(content=data, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})


def get_checkouts(request: Request) -> CodeCheckouts | None:
    return getattr(request.app.state, "checkouts", None)


Checkouts = Annotated[CodeCheckouts | None, Depends(get_checkouts)]


@router.get("/runs/{coding_run_id}/diff")
async def get_coding_run_diff(
    coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding, session: SessionDep, checkouts: Checkouts,
) -> CodingDiff:
    """A turn's changes as a unified diff against the commit it started from, with each file's
    counts (the session's Changes). Kept after they're pushed or discarded."""
    run = await coding.run_for(access, coding_run_id)
    return await TurnFiles(session, checkouts).diff(access, run)


@router.get(
    "/runs/{coding_run_id}/draft.patch",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "Private draft patch"}},
)
async def export_coding_draft(
    coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding,
) -> Response:
    """Download the exact Git patch for an unpublished draft. Only its requester may export it."""
    return Response(
        await coding.export_draft(access, coding_run_id),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="dotrix-draft.patch"', "Cache-Control": "private, no-store"},
    )


@router.get("/runs/{coding_run_id}/tree", responses=errors(409))
async def get_coding_run_tree(
    coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding, session: SessionDep, checkouts: Checkouts,
) -> CodingTree:
    """Every file in the repository as a turn leaves it, and how each changed (the session's Files):
    its starting commit with its changes applied, whether pushed yet or not. 409 `files_unavailable`
    when the repository can't be read here."""
    run = await coding.run_for(access, coding_run_id)
    return await TurnFiles(session, checkouts).tree(access, run)


@router.get("/runs/{coding_run_id}/file", responses=errors(409, 422))
async def get_coding_run_file(
    coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding, session: SessionDep, checkouts: Checkouts,
    path: Annotated[str, Query(max_length=1_000, description="A path in the repository")],
) -> CodingFile:
    """One file before a turn and after it (text; not binary files or ones over 1 MB)."""
    run = await coding.run_for(access, coding_run_id)
    return await TurnFiles(session, checkouts).file(access, run, path)


@router.post("/runs/{coding_run_id}/terminal", responses=errors(409, 422))
async def run_coding_terminal(
    coding_run_id: uuid.UUID, data: CodingTerminalRequest, access: ProjectViewer, coding: Coding,
    session: SessionDep, checkouts: Checkouts,
) -> CodingTerminalResult:
    """Run a safe, read-only workspace inspection command (`git status`, `git diff`, `git log`, `ls`, `cat`, `pwd`)
    against the turn's prepared cloud repository snapshot."""
    run = await coding.run_for(access, coding_run_id)
    return await TurnFiles(session, checkouts).terminal(access, run, data.command)


@router.post("/sessions/{session_id}/close", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403, 409))
async def close_coding_session(session_id: uuid.UUID, access: ProjectViewer, coding: Coding) -> None:
    """Close a coding session: its sandbox kept between turns goes; its transcript, branch, and PR
    stay, and a new turn opens it again and resumes. Whoever started it, or owners and admins."""
    await coding.close_session(access, session_id)


@router.delete("/sessions/{session_id}/sandbox", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403, 409))
async def delete_coding_sandbox(session_id: uuid.UUID, access: ProjectViewer, coding: Coding) -> None:
    """Delete a coding session's cloud sandbox now, warm or asleep: its installed dependencies and anything
    not committed go; the session, its branch, PR, and transcript stay, and its next turn starts a fresh
    sandbox and resumes. Whoever started it, or owners and admins; not while a turn waits or works."""
    await coding.delete_sandbox(access, session_id)


@router.patch("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403, 422))
async def update_coding_session(session_id: uuid.UUID, data: CodingSessionUpdate, access: ProjectViewer, coding: Coding) -> None:
    """Rename, pin, or archive a coding session. Whoever started it, or owners and admins."""
    await coding.update_session(access, session_id, data)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403, 409, 503))
async def delete_coding_session(
    session_id: uuid.UUID, access: ProjectViewer, coding: Coding, storage: Annotated[BlobStorage | None, Depends(optional_storage)]
) -> None:
    """Delete a coding session: its turns, their events and screenshots, and its saved transcript.
    Its branch and PR stay on GitHub, and the audit log keeps what happened. Whoever started it, or
    owners and admins; 409 while a turn waits or works."""
    await coding.delete_session(access, session_id, storage)


@router.post("/runs/{coding_run_id}/decision", responses=errors(403, 409))
async def decide_coding_run(
    coding_run_id: uuid.UUID, data: CodingDecision, access: CodingApprover, coding: Coding
) -> CodingRunRead:
    """Approve a coding run (it starts, and the issue is assigned to the tool) or reject it,
    with a reason; or, for a Manual turn whose changes are ready (`changes_ready`), accept them
    (they're pushed, and the PR opened or updated) or reject them (discarded, nothing pushed).
    People who may approve agent changes."""
    return await coding.decide(access, coding_run_id, data)


@router.post("/runs/{coding_run_id}/revert", status_code=status.HTTP_201_CREATED, responses=errors(403, 409, 422))
async def revert_coding_run(
    coding_run_id: uuid.UUID, data: CodingRevert, access: CodingInstructor, coding: Coding
) -> CodingRunRead:
    """Revert a pushed turn: a new turn in its session whose commit undoes it on the session's
    branch (never forced; the PR keeps its history). It waits for approval like any turn, and the
    agent doesn't run. Whoever started the session. 409 when its PR is merged or closed, the
    session has moved to a new branch, it's reverted already, or a turn waits or works."""
    return await coding.revert(access, coding_run_id, data)


@router.post("/runs/{coding_run_id}/stop", responses=errors(403, 409))
async def stop_coding_run(coding_run_id: uuid.UUID, access: ProjectViewer, coding: Coding) -> CodingRunRead:
    """Request that a waiting or running coding turn stop. A push already in flight may need
    reconciliation. Whoever asked for it, or owners and admins."""
    return await coding.stop(access, coding_run_id)


@router.post("/runs/{coding_run_id}/recover", responses=errors(403, 409, 503))
async def recover_coding_run(
    coding_run_id: uuid.UUID, data: CodingRecover, access: ProjectViewer, coding: Coding,
    app: Annotated[GitHubApp, Depends(get_github_app)],
) -> CodingRunRead:
    """Settle a coding run whose outcome is uncertain (`recovery_required`), once its worker's lease has
    run out: check GitHub (the push landed: its PR is adopted, or opened; nothing was published: the
    turn runs again, twice at most), or discard it. Whoever asked for it, or owners and admins."""
    return await coding.recover(access, coding_run_id, data, app)


@router.get("/sessions/{session_id}")
async def get_coding_session(session_id: uuid.UUID, access: ProjectViewer, coding: Coding) -> list[CodingRunRead]:
    """A coding session's turns, first to latest: each a run with what the agent did. Sessions are
    private like conversations: whoever started it, and approvers while a turn waits on them."""
    return await coding.session_turns(access, session_id)


_TURNS = TypeAdapter(list[CodingRunRead])


@router.get(
    "/sessions/{session_id}/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-sent events"}},
)
async def stream_coding_session(
    session_id: uuid.UUID, request: Request, access: ProjectViewer, coding: Coding, settings: SettingsDep,
    jobs: Annotated[Jobs, Depends(get_jobs)], github: Annotated[GitHubApp, Depends(get_github_app)],
) -> StreamingResponse:
    """A coding session as it changes, as server-sent events: `turns` (the session's turns, as
    `GET .../sessions/{session_id}` returns them) first and each time one moved, within about half
    a second; `live` (`{"run_id", "text"}`) as the working turn's message is written, its text so far
    (empty once it's recorded with the turns); then `end` once no turn waits or works. The connection closes after ten minutes:
    open it again. As private as the session; comment lines keep the connection open."""
    await coding.session_turns(access, session_id)
    secrets = request.app.state.secrets

    async def events():
        follow = follow_session(
            request.app.state.runner.session_factory,
            lambda session: CodingService(session, settings, jobs, secrets=secrets, github=github),
            access, session_id, live=live_replies(request.app.state.redis),
        )
        async for event, data in follow:
            if event == "ping":
                yield ": ping\n\n"
            elif data is None:
                yield f"event: {event}\ndata: {{}}\n\n"
            elif event == "live":
                yield f"event: live\ndata: {json.dumps(data)}\n\n"
            else:
                yield f"event: {event}\ndata: {_TURNS.dump_json(data).decode()}\n\n"

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.post("/sessions/{session_id}/turns", status_code=status.HTTP_201_CREATED, responses=errors(403, 409, 422))
async def follow_up_coding_session(
    session_id: uuid.UUID, data: CodingFollowUp, access: CodingInstructor, coding: Coding
) -> CodingRunRead:
    """Continue a session: another turn for the same agent on the session's branch, pushing to its PR
    (or opening one, if no turn has yet). It waits for approval like the first. People who may
    instruct the coding agent. 409 `coding_busy` while a turn waits or works."""
    return await coding.follow_up(access, session_id, data)


@router.get("/sessions/{session_id}/inputs")
async def list_coding_inputs(session_id: uuid.UUID, access: CodingInstructor, session: SessionDep) -> list[CodingInputRead]:
    """Your messages to one of your coding sessions while Kai worked: those still waiting first, then the latest.
    Only whoever started the session."""
    return await inputs.session_inputs(session, access, session_id)


@router.post("/sessions/{session_id}/inputs", status_code=status.HTTP_201_CREATED, responses=errors(409, 422))
async def send_coding_input(
    session_id: uuid.UUID, data: CodingInputCreate, access: CodingInstructor, session: SessionDep,
) -> CodingInputRead:
    """A message to a session while Kai works, as in Claude Code: `steer` the working turn (it takes the message at
    its next step; only when the turn `accepts_steering`), or `queue` it as the next turn. A steer the turn doesn't
    take before it ends goes to the next turn; queued messages become one follow-up once the session's last turn
    finished, and are cancelled if it failed or was stopped. The same `client_id` again returns the same message.
    409 when Kai isn't working (send a follow-up), the turn can't be steered, or 20 messages already wait."""
    return await inputs.submit(session, access, session_id, data)


@router.delete("/sessions/{session_id}/inputs/{input_id}", responses=errors(409))
async def cancel_coding_input(
    session_id: uuid.UUID, input_id: uuid.UUID, access: CodingInstructor, session: SessionDep,
) -> CodingInputRead:
    """Take back a message Kai doesn't have yet (pending). 409 once it's been sent."""
    return await inputs.cancel(session, access, session_id, input_id)


workspace_router = APIRouter(prefix="/workspaces/{workspace_id}/coding", tags=["coding"], responses=errors(401, 404))


@workspace_router.get("/sessions")
async def list_coding_sessions(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW))], coding: Coding,
    archived: Annotated[str, Query(pattern="^(exclude|include|only)$", description="Archived sessions: left out (default), included, or only them")] = "exclude",
) -> list[CodingSessionRead]:
    """The workspace's coding sessions across the projects you can see, pinned first, then the latest
    activity (Chat's Code tab). Guests see none: they see no projects."""
    return await coding.sessions(member, {"exclude": False, "include": None, "only": True}[archived])


def get_local_runners(
    session: SessionDep, settings: SettingsDep, jobs: Annotated[Jobs, Depends(get_jobs)], request: Request,
) -> LocalRunners:
    return LocalRunners(session, settings, jobs, live=live_replies(request.app.state.redis))


Runners = Annotated[LocalRunners, Depends(get_local_runners)]
Instructor = Annotated[Membership, Depends(require_permission(Permission.INSTRUCT_CODING_AGENT))]


@workspace_router.post("/private-sessions", status_code=201)
async def create_private_session(
    data: private_sessions.PrivateSessionCreate, member: Instructor, coding: Coding,
) -> private_sessions.PrivateSessionRead:
    """Create a private, requester-owned coding session in this workspace without creating a project."""
    return await private_sessions.create(coding, member, data)


@workspace_router.get("/private-sessions")
async def private_session_history(member: Instructor, coding: Coding) -> list[private_sessions.PrivateSessionRead]:
    """List your private, project-free coding sessions in this workspace, newest first."""
    return await private_sessions.history(coding, member)


@workspace_router.get("/private-sessions/{session_id}")
async def open_private_session(
    session_id: uuid.UUID, member: Instructor, coding: Coding,
) -> private_sessions.PrivateSessionRead:
    """Open one of your private coding sessions in this workspace."""
    return await private_sessions.open_session(coding, member, session_id)


@workspace_router.get("/private-sessions/{session_id}/cloud-readiness", responses=errors(403, 409))
async def private_cloud_readiness(
    session_id: uuid.UUID, member: Instructor, coding: Coding,
) -> private_sessions.CloudTurnReadiness:
    """Check the initial source, personal model key and approval mode without starting a turn."""
    return await private_sessions.cloud_readiness(coding, member, session_id)


@workspace_router.post("/private-sessions/{session_id}/first-turn")
async def private_request_turn(
    session_id: uuid.UUID, data: private_sessions.PrivateTurnCreate, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Request a first private cloud turn for explicit approval."""
    return await private_sessions.request_turn(coding, member, session_id, data)


@workspace_router.get("/private-sessions/{session_id}/first-turn")
async def private_first_turn(
    session_id: uuid.UUID, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Read your first turn and its checked private changes."""
    return await private_sessions.read_turn(coding, member, session_id)


@workspace_router.post("/private-sessions/{session_id}/first-turn/decision")
async def private_decide_turn(
    session_id: uuid.UUID, data: CodingDecision, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Approve or reject your pending private cloud turn."""
    return await private_sessions.decide_turn(coding, member, session_id, data)


@workspace_router.post("/private-sessions/{session_id}/first-turn/stop", status_code=204)
async def stop_private_turn(session_id: uuid.UUID, member: Instructor, coding: Coding) -> None:
    """Stop your private cloud turn without publishing."""
    await private_sessions.stop_turn(coding, member, session_id)


@workspace_router.get("/private-sessions/{session_id}/turns")
async def private_turn_history(
    session_id: uuid.UUID, member: Instructor, coding: Coding, before: int | None = None,
) -> list[private_sessions.PrivateTurnSummary]:
    """List up to 50 private turns, newest first, before an optional turn number."""
    return await private_sessions.turn_history(coding, member, session_id, before)


@workspace_router.post("/private-sessions/{session_id}/turns")
async def private_follow_up(
    session_id: uuid.UUID, data: private_sessions.PrivateFollowUp, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Request a follow-up after a specific turn, with a new approval."""
    return await private_sessions.request_turn(coding, member, session_id, data)


@workspace_router.get("/private-sessions/{session_id}/turns/{run_id}")
async def private_read_turn(
    session_id: uuid.UUID, run_id: uuid.UUID, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Read one of your turns and its cumulative private diff."""
    return await private_sessions.read_turn(coding, member, session_id, run_id)


@workspace_router.get("/private-sessions/{session_id}/turns/{run_id}/events")
async def private_turn_events(
    session_id: uuid.UUID,
    run_id: uuid.UUID,
    member: Instructor,
    coding: Coding,
    after: Annotated[int, Query(ge=-1, description="Events after this `seq` (-1: from the start)")] = -1,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> CodingEventPage:
    """Durable event log for one private coding turn, oldest first, paged by `after`."""
    return await private_sessions.turn_events(coding, member, session_id, run_id, after=after, limit=limit)


@workspace_router.post("/private-sessions/{session_id}/turns/{run_id}/recover", responses=errors(409))
async def private_recover_turn(
    session_id: uuid.UUID, run_id: uuid.UUID, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Settle a private coding turn stuck in `recovery_required` after its worker lease expires."""
    return await private_sessions.recover_turn(coding, member, session_id, run_id)


@workspace_router.post("/private-sessions/{session_id}/turns/{run_id}/handoff", responses=errors(404, 409, 422))
async def private_handoff_turn(
    session_id: uuid.UUID,
    run_id: uuid.UUID,
    data: private_sessions.PrivateTurnHandoffCreate,
    member: Instructor,
    coding: Coding,
) -> private_sessions.PrivateTurnHandoffRead:
    """Explicitly publish selected private turn evidence to a same-workspace project issue."""
    return await private_sessions.handoff_turn(coding, member, session_id, run_id, data)


@workspace_router.get("/private-sessions/{session_id}/handoffs")
async def private_list_handoffs(
    session_id: uuid.UUID, member: Instructor, coding: Coding,
) -> list[private_sessions.PrivateTurnHandoffRead]:
    """List explicit project handoff receipts for this private session."""
    return await private_sessions.list_handoffs(coding, member, session_id)


@workspace_router.post("/private-sessions/{session_id}/turns/{run_id}/decision")
async def private_follow_up_decision(
    session_id: uuid.UUID, run_id: uuid.UUID, data: CodingDecision, member: Instructor, coding: Coding,
) -> private_sessions.PrivateTurnRead:
    """Approve or reject one specific private turn."""
    return await private_sessions.decide_turn(coding, member, session_id, data, run_id)


@workspace_router.post("/private-sessions/{session_id}/turns/{run_id}/stop", status_code=204)
async def stop_private_follow_up(session_id: uuid.UUID, run_id: uuid.UUID, member: Instructor, coding: Coding) -> None:
    """Cancel one specific private turn."""
    await private_sessions.stop_turn(coding, member, session_id, run_id)


@workspace_router.post("/runners", responses=errors(403, 422))
async def register_coding_runner(data: CodingRunnerCreate, member: Instructor, runners: Runners) -> CodingRunnerRead:
    """Register this computer to code your local turns (`dotrix runner`), or update it (the same name):
    its coding tools, whether it isolates them (`srt`), and the projects it has checkouts of (those
    you can't see are left out). It claims only your turns. People who may instruct the coding agent."""
    return await runners.register(member, data)


@workspace_router.get("/runners")
async def list_coding_runners(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW))], runners: Runners,
) -> list[CodingRunnerRead]:
    """Your computers that code your local turns here, last seen first."""
    return await runners.list(member)


@workspace_router.delete("/runners/{runner_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_coding_runner(
    runner_id: uuid.UUID, member: Annotated[Membership, Depends(require_permission(Permission.VIEW))], runners: Runners,
) -> None:
    """Stop one of your computers from claiming turns. A turn it holds needs recovery once its lease lapses."""
    await runners.revoke(member, runner_id)


@workspace_router.post("/runners/{runner_id}/claim", responses=errors(403))
async def claim_coding_run(
    runner_id: uuid.UUID, member: Instructor, runners: Runners, managed_worktrees: bool = False,
) -> CodingClaimed:
    """The runner's poll: the oldest approved local turn of yours in a project it serves, now held by
    it under a new lease (`run` is null when none waits). Counts as its heartbeat."""
    return await runners.claim(member, runner_id, managed_worktrees=managed_worktrees)


@workspace_router.post("/runners/{runner_id}/runs/{coding_run_id}/heartbeat", responses=errors(403, 409))
async def coding_run_heartbeat(
    runner_id: uuid.UUID, coding_run_id: uuid.UUID, data: RunnerHeartbeat, member: Instructor, runners: Runners,
) -> RunnerHeartbeatRead:
    """Renew a held turn's lease, with what the agent did since (its events) and the commit it codes
    on; says whether to stop. 409 `lease_lost` once this runner no longer holds it."""
    return await runners.heartbeat(member, runner_id, coding_run_id, data)


@workspace_router.post(
    "/runners/{runner_id}/runs/{coding_run_id}/result", status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(403, 409, 422),
)
async def report_coding_result(
    runner_id: uuid.UUID, coding_run_id: uuid.UUID, data: RunnerResult, member: Instructor, runners: Runners,
) -> None:
    """A held turn's outcome: its changes as a patch against `base_sha`, or none, failed, or stopped.
    Changes are checked (no `.dotrix/`, no CI configuration); in Manual they wait for a person to
    accept them, otherwise they're pushed by the platform. 409 `lease_lost` when no longer held."""
    await runners.result(member, runner_id, coding_run_id, data)


@workspace_router.post("/runners/{runner_id}/commands/claim", responses=errors(403, 404))
async def claim_workspace_command(
    runner_id: uuid.UUID, member: Instructor, runners: Runners,
) -> WorkspaceCommandClaimed:
    """Claim the oldest queued repository workspace command for this registered runner."""
    return await runners.claim_command(member, runner_id)


@workspace_router.post(
    "/runners/{runner_id}/commands/{command_id}/heartbeat",
    responses=errors(403, 404, 409),
)
async def heartbeat_workspace_command(
    runner_id: uuid.UUID,
    command_id: uuid.UUID,
    data: WorkspaceCommandHeartbeat,
    member: Instructor,
    runners: Runners,
) -> WorkspaceCommandHeartbeatRead:
    """Renew a running repository command lease and signal cancellation if stopped."""
    return await runners.command_heartbeat(member, runner_id, command_id, data)


@workspace_router.post(
    "/runners/{runner_id}/commands/{command_id}/result",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(403, 404, 409),
)
async def report_workspace_command_result(
    runner_id: uuid.UUID,
    command_id: uuid.UUID,
    data: WorkspaceCommandResult,
    member: Instructor,
    runners: Runners,
) -> None:
    """Report completion, failure, or cancellation of a held repository workspace command."""
    await runners.command_result(member, runner_id, command_id, data)


# -- Network policy: the hosts Kai's sandboxes may reach besides the model API (network.py) --

WorkspaceSettingsEditor = Annotated[Membership, Depends(require_permission(Permission.MANAGE_WORKSPACE))]
ProjectNetworkEditor = Annotated[ProjectAccess, Depends(require_project_permission(Permission.MANAGE_WORKSPACE))]


@workspace_router.get("/network")
async def get_workspace_sandbox_network(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW))], session: SessionDep,
) -> SandboxNetworkRead:
    """The workspace's network limit (the most any project's network policy may allow besides the model API, or
    none), and the presets to choose from. Anyone in the workspace can read it (a blocked turn says where to ask)."""
    return await SandboxNetwork(session).workspace(member)


@workspace_router.put("/network", responses=errors(403, 409, 422))
async def set_workspace_sandbox_network(
    data: SandboxNetworkLimitUpdate, member: WorkspaceSettingsEditor, session: SessionDep,
) -> SandboxNetworkRead:
    """Set or remove the workspace's network limit: the presets and hosts (exact, *.domain, either with :port) that
    projects may choose from. Lowering it applies to running sessions' next turns too. Owners and admins; audited."""
    return await SandboxNetwork(session).set_workspace(member, data)


@workspace_router.get("/shared-secrets")
async def list_shared_coding_secrets(member: WorkspaceSettingsEditor, session: SessionDep) -> list[SharedSecretRead]:
    """The workspace's shared host secrets (names, hosts, headers and how many projects reference each; never
    values). A project uses one only by referencing it by name. Owners and admins."""
    return await list_shared(session, member)


@workspace_router.put("/shared-secrets/{name}", responses=errors(403, 409, 422, 503))
async def set_shared_coding_secret(
    name: str, data: SharedSecretSave, member: WorkspaceSettingsEditor, session: SessionDep, request: Request,
) -> SharedSecretRead:
    """Add or change a shared host secret. Its host must be within the workspace's network limit when there is one
    (409); a new one needs a value. Projects that reference it get a new value on their sessions' next turns.
    Stored encrypted, never returned; audited without the value. Owners and admins."""
    return await save_shared(session, request.app.state.secrets, member, name, data)


@workspace_router.delete("/shared-secrets/{name}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403, 404))
async def delete_shared_coding_secret(name: str, member: WorkspaceSettingsEditor, session: SessionDep) -> Response:
    """Delete a shared host secret. Projects' references to it stay, listed as missing, and their turns go on without
    it. Owners and admins; audited."""
    await delete_shared(session, member, name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/network")
async def get_project_sandbox_network(access: ProjectViewer, session: SessionDep) -> SandboxNetworkRead:
    """This project's network policy: the hosts its new coding sessions pin, within the workspace's limit."""
    return await SandboxNetwork(session).project(access.member, access.project)


@router.put("/network", responses=errors(403, 409, 422))
async def set_project_sandbox_network(
    data: SandboxNetworkUpdate, access: ProjectNetworkEditor, session: SessionDep,
) -> SandboxNetworkRead:
    """Set this project's network policy (presets and hosts: exact, *.domain, either with :port). 409 when an entry
    is outside the workspace's limit. New sessions pin it; running sessions keep theirs. Owners and admins; audited."""
    return await SandboxNetwork(session).set_project(access.member, access.project, data)


@workspace_router.get("/workers")
async def get_workspace_coding_workers(
    member: Annotated[Membership, Depends(require_permission(Permission.VIEW))], session: SessionDep, request: Request,
) -> CodingWorkersRead:
    """Kai's workers (explorer, tester, triage, reviewer) and the model and effort level the workspace gives each."""
    return await CodingWorkers(session, request.app.state.settings, request.app.state.secrets).workspace(member)


@workspace_router.put("/workers", responses=errors(403, 422))
async def set_workspace_coding_workers(
    data: CodingWorkersUpdate, member: WorkspaceSettingsEditor, session: SessionDep, request: Request,
) -> CodingWorkersRead:
    """Give each of Kai's workers a model and an effort level (null: Kai's own). A session uses a worker's model only on
    its own provider, and what its engine takes; new sessions pin it, running ones keep theirs. Owners and admins;
    audited."""
    return await CodingWorkers(session, request.app.state.settings, request.app.state.secrets).set_workspace(member, data)


@router.get("/workers")
async def get_project_coding_workers(access: ProjectViewer, session: SessionDep, request: Request) -> CodingWorkersRead:
    """This project's choice for Kai's workers, over the workspace's (each field it leaves empty is the workspace's)."""
    return await CodingWorkers(session, request.app.state.settings, request.app.state.secrets).project(
        access.member, access.project)


@router.put("/workers", responses=errors(403, 422))
async def set_project_coding_workers(
    data: CodingWorkersUpdate, access: ProjectNetworkEditor, session: SessionDep, request: Request,
) -> CodingWorkersRead:
    """Set this project's models and effort levels for Kai's workers, over the workspace's. New sessions pin them.
    Owners and admins; audited."""
    return await CodingWorkers(session, request.app.state.settings, request.app.state.secrets).set_project(
        access.member, access.project, data)


@router.get("/issues/{key}/outcomes")
async def shared_issue_coding_outcomes(
    key: str, access: ProjectViewer, session: SessionDep,
) -> list[SharedCodingOutcomeRead]:
    """Latest published PR evidence for a shared task, without access to private sessions."""
    return await shared_outcomes(session, access, key)


# Profiles are executable administrator configuration, not repository instructions.


@router.get("/environment")
async def get_cloud_environment(access: ProjectViewer, settings: SettingsDep) -> EnvironmentRead:
    """Read the project's current cloud setup/verification profile and operator-approved image choices.
    Saving or reading a profile does not execute scripts; native local runs ignore the profile."""
    return profile(access.project.coding_environment).model_copy(update={"available_images": settings.coding_environment_images})


@router.put("/environment", responses=errors(403, 409, 422))
async def set_cloud_environment(data: EnvironmentSave, access: ProjectNetworkEditor, session: SessionDep, settings: SettingsDep) -> EnvironmentRead:
    """Save an administrator's cloud environment (name, image, scripts, variables) using its current revision, and,
    when `network` is given, the project's network policy with it, in one transaction. Stale revisions, unapproved
    images and hosts outside the workspace's limit return 409; refused variable names 422. New cloud sessions pin the
    saved environment; existing sessions keep theirs. This action never starts coding or runs scripts."""
    from sqlalchemy import select

    from dotrix_backend.core.errors import Conflict
    from dotrix_backend.modules.governance.audit.models import AuthorType
    from dotrix_backend.modules.governance.audit.service import AuditLog
    from dotrix_backend.modules.workspace.projects.models import Project

    project = await session.scalar(select(Project).where(
        Project.id == access.project.id, Project.workspace_id == access.member.workspace_id).with_for_update().execution_options(populate_existing=True))
    assert project is not None
    require_approved_image(data.image, settings.coding_environment_images)
    before = profile(project.coding_environment)
    if before.revision != data.revision:
        raise Conflict("The environment changed; reload it before saving")
    from .secrets import secret_names

    clash = sorted(set(data.variables) & await secret_names(session, project))
    if clash:
        raise Conflict(f"{', '.join(clash)} is a host secret's name; a variable can't share it")
    if data.network is not None:  # first: a refusal (outside the workspace's limit) changes nothing
        from dotrix_backend.modules.workspace.workspaces.models import Workspace

        SandboxNetwork(session).change_project(access.member, project, data.network,
                                               await session.get(Workspace, access.member.workspace_id))
    updated = profile({**data.model_dump(exclude={"network"}), "revision": before.revision + 1})
    project.coding_environment = updated.model_dump(exclude={"image_policy", "available_images"})
    AuditLog(session).record(workspace_id=project.workspace_id, project_id=project.id,
        action="coding_environment.updated", target=str(project.id), actor_type=AuthorType.USER,
        actor_user_id=access.member.user_id, details={"revision": updated.revision, "enabled": updated.enabled,
                                                       "variables": sorted(updated.variables)})
    await session.commit()
    return updated.model_copy(update={"available_images": settings.coding_environment_images})


# Host secrets (secrets.py): write-only values for hosts in the project's network policy, kept out of the sandbox.


@router.get("/secrets")
async def list_coding_secrets(access: ProjectNetworkEditor, session: SessionDep) -> list[CodingSecretRead]:
    """The project's host secrets: names, hosts and headers, never values. Owners and admins."""
    return await list_secrets(session, access.project)


@router.put("/secrets/{name}", responses=errors(403, 409, 422, 503))
async def set_coding_secret(
    name: str, data: CodingSecretSave, access: ProjectNetworkEditor, session: SessionDep, request: Request,
) -> CodingSecretRead:
    """Add or change a host secret named after the environment variable Kai's commands read its placeholder from:
    the project's own (host, header, prefix, value), or `shared`, a reference to the workspace's shared secret of the
    same name. `phase: setup` gives it to the setup script only, removed before Kai runs. Its host must be in the
    project's network policy (409 otherwise); a new one of its own needs a value, and leaving `value` out keeps the
    stored one. Stored encrypted (503 when the server has no encryption key), never returned; audited
    without the value. New sessions pin it; running sessions get a changed value on their next turn."""
    return await save_secret(session, request.app.state.secrets, access.member, access.project, name, data)


@router.delete("/secrets/{name}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403, 404))
async def delete_coding_secret(name: str, access: ProjectNetworkEditor, session: SessionDep) -> Response:
    """Delete a host secret. Sessions that pinned it go on without it. Owners and admins; audited."""
    await delete_secret(session, access.member, access.project, name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
