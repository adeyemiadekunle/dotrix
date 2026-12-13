"""Asking for, approving, and stopping coding runs; the work itself is `runner.py`."""
from __future__ import annotations

import html
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from uuid_utils.compat import uuid7

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Conflict, DomainError, Forbidden, NotFound, Unprocessable
from dotrix_backend.core.events import get_notifier
from dotrix_backend.core.jobs import Jobs, QueuedJobs
from dotrix_backend.core.settings import Settings
from dotrix_backend.core.storage import BlobStorage, StorageUnavailable
from dotrix_backend.modules.execution.models import RunDispatch
from dotrix_backend.modules.governance.audit.models import AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.identity.auth.models import User
from dotrix_backend.modules.integrations.connectors.github_app import GitHubApp, GitHubAppClient
from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo
from dotrix_backend.modules.integrations.connectors.service import ConnectorService
from dotrix_backend.modules.intelligence.agents.queue import RunQueue
from dotrix_backend.modules.intelligence.model_keys.service import (
    PersonalKeys,
    effort_read,
    run_keys,
)
from dotrix_backend.modules.planning.issues.models import (
    CODING_AGENTS,
    Issue,
    IssueStatus,
    IssueType,
)
from dotrix_backend.modules.planning.issues.schemas import IssueRead, IssueUpdate
from dotrix_backend.modules.planning.issues.service import (
    IssueActor,
    IssueService,
    can_code_team_issue,
)
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository, visible_to
from dotrix_backend.modules.workspace.workspaces.approval_modes import (
    ApprovalMode,
    effective,
    goes_through,
)
from dotrix_backend.modules.workspace.workspaces.models import Membership, Workspace, WorkspaceKind
from dotrix_backend.modules.workspace.workspaces.permissions import (
    Permission,
    can,
    can_approve_others,
    can_approve_run,
)
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

from . import guard
from .admission import NOVA_KAI_PAUSED, handoff_paused
from .authorization import AUTHORITY_LOST, valid_project_binding
from .brief import build_brief, with_task
from .inputs import accepts_steering, queue_plan_tasks
from .models import (
    ACTIVE,
    ACTIVE_CODING_AGENTS,
    CODING_AGENT_NAME,
    DRAFT_SANDBOXES,
    RETIRED_CODING_AGENTS,
    WAITING,
    CodingAgent,
    CodingLocation,
    CodingOrigin,
    CodingRun,
    CodingRunEvent,
    CodingRunner,
    CodingRunStatus,
    CodingSession,
    CodingSessionState,
    PrState,
)
from .planning import escalation_for, questions_in, task_order
from .recovery import Recovered, discard, lease_live, recover
from .runner import needs_worker
from .schemas import (
    CodingAvailability,
    CodingDecision,
    CodingEvent,
    CodingEventPage,
    CodingEventRead,
    CodingFollowUp,
    CodingRecover,
    CodingRevert,
    CodingRunCreate,
    CodingRunRead,
    CodingScreenshot,
    CodingSessionRead,
    CodingSessionUpdate,
    CodingToolOption,
    StandaloneCodingCreate,
)
from .tools import (
    choose_agent,
    engine_for,
    kai_models,
    model_for,
    models_for,
    run_key,
    takes_effort,
    tool_for,
)

MAX_LISTED = 50
logger = logging.getLogger(__name__)
MAX_SESSION_RUNS = 500  # recent runs read to list a workspace's sessions
assert CODING_AGENTS  # re-exported from planning.issues.models


STATUS_WORDS = {
    CodingRunStatus.NO_CHANGES: "It changed nothing.", CodingRunStatus.FAILED: "It failed.",
    CodingRunStatus.RECOVERY_REQUIRED: "Its result needs reconciliation.",
    CodingRunStatus.STOPPED: "It was stopped.", CodingRunStatus.REJECTED: "It was rejected.",
    CodingRunStatus.PR_OPENED: "It opened the PR.", CodingRunStatus.DRAFT_READY: "Its private draft is ready.",
}


def visible_runs(member: Membership) -> Any:
    """The coding runs `member` sees: theirs (sessions are private, like conversations), and, when
    they may approve agent changes, those waiting on that decision (to start, or to push)."""
    clause = CodingRun.requested_by_id == member.user_id
    if can_approve_others(member):
        clause = or_(clause, CodingRun.status.in_(WAITING))
    return clause


def _sees(run: CodingRun, member: Membership) -> bool:
    return run.requested_by_id == member.user_id or (
        run.status in WAITING and can_approve_others(member))


def _earlier(turn: CodingRun) -> str:
    """What an earlier turn did, for the next turn's brief."""
    said = turn.summary or turn.error or STATUS_WORDS[turn.status]
    paths = [str(f.get("path")) for f in turn.files_changed or [] if isinstance(f, dict) and f.get("path")]
    if paths:  # what it touched, for this turn and for picking its skills (brief.py)
        said += f"\n(changed: {', '.join(paths[:12])}{', …' if len(paths) > 12 else ''})"
    if turn.status is CodingRunStatus.REJECTED and turn.summary:
        return f"(its changes were rejected and never pushed: they're not on the branch) {said}"
    return said


class CodingUnavailable(Conflict):
    code = "coding_unavailable"


class CodingBusy(Conflict):
    code = "coding_busy"


class CodingService:
    def __init__(self, session: AsyncSession, settings: Settings, jobs: Jobs, *, secrets: Secrets | None = None,
                 github: GitHubApp | None = None) -> None:
        self.session, self.settings, self.jobs = session, settings, jobs
        self.secrets = secrets or Secrets.from_settings(settings)
        self.github = github or GitHubAppClient(settings)

    def _require_handoff_enabled(self, origin_run_id: uuid.UUID | None) -> None:
        # Only an explicit server-side origin denotes a Nova tool call. A user's
        # direct coding request may also be linked to a conversation later.
        if origin_run_id is not None and handoff_paused(self.settings):
            raise CodingUnavailable(NOVA_KAI_PAUSED)

    async def _starting_workspace(
        self, project: Project, branch: str | None = None, *, allow_draft: bool = False,
    ) -> tuple[str | None, bool]:
        repo = await self._repo(project, for_update=True)
        if repo is None:
            if allow_draft and branch is None:
                return None, True
            raise CodingUnavailable("Connect the project's GitHub repository before starting Kai.")
        try:
            ready = await ConnectorService(self.session, self.github).readiness(
                project, branch=branch, check_empty=allow_draft and branch is None,
            )
        except DomainError as exc:
            raise CodingUnavailable(f"Couldn't verify the repository's {branch or 'default'} branch: {exc.detail}. "
                                    "Check GitHub App access and try again before starting Kai.") from exc
        if not ready.ready and not ready.empty:
            raise CodingUnavailable(ready.reason or "Check the connected repository before starting Kai")
        assert ready.full_name and ready.default_branch and (ready.commit_sha or ready.empty)
        # Snapshot the current remote identity, but never turn an empty repo into a publish target.
        repo.full_name, repo.default_branch = ready.full_name, ready.default_branch
        return ready.commit_sha, ready.empty

    async def _require_base(self, project: Project, branch: str | None = None) -> str:
        sha, draft = await self._starting_workspace(project, branch)
        assert sha and not draft
        return sha

    def _may_start_draft(self, location: CodingLocation, mode: str) -> bool:
        return location is CodingLocation.CLOUD and mode == "build" and self.settings.coding_sandbox in DRAFT_SANDBOXES

    async def _effort(self, user_id: uuid.UUID, model: str | None, effort: str | None, agent: CodingAgent) -> str | None:
        """The effort level a turn asks for: one of its model's levels for this person that its engine can send, or
        None to send none."""
        if effort is None or effort == "default":
            return None
        if not model or not takes_effort(agent, model.partition(":")[0]):
            raise Unprocessable("This model takes no effort level here; choose Default")
        levels = (await PersonalKeys(self.session, self.secrets).efforts(user_id, [model] if model else [])).get(model or "")
        if levels is None:
            raise Unprocessable("This model takes no effort level; choose Default")
        if effort not in levels.levels:
            raise Unprocessable(f"Choose one of this model's effort levels: {', '.join(levels.levels)}")
        return effort

    async def _keys(self, workspace_id: uuid.UUID, user_id: uuid.UUID | None) -> dict[str, str]:
        keys = await run_keys(self.session, self.secrets, workspace_id, user_id)
        return keys.keys

    async def _selection(
        self, project: Project, user_id: uuid.UUID, location: CodingLocation, *,
        agent: CodingAgent | None = None, model: str | None = None, fixed: bool = False,
    ) -> tuple[CodingAgent, str | None]:
        if agent in RETIRED_CODING_AGENTS:
            if fixed:
                raise CodingUnavailable("This session used a retired coding engine; start a new session to continue with Kai")
            raise Unprocessable("Only Kai's built-in coding runtime is supported for new sessions")
        if location is CodingLocation.LOCAL:
            runner, reason = await self.local_availability(project, user_id)
            if reason or not runner:
                raise CodingUnavailable(reason or "Update dotrix runner to code with Kai's built-in runtime")
            selected = agent or CodingAgent.FX
            if selected is not CodingAgent.FX:
                raise Unprocessable("Only Kai's built-in coding runtime is supported for new sessions")
            return selected, model if fixed else None
        return await self.cloud_selection(project.workspace_id, user_id, agent=agent, model=model, fixed=fixed)

    async def cloud_selection(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID, *,
        agent: CodingAgent | None = None, model: str | None = None, fixed: bool = False,
    ) -> tuple[CodingAgent, str | None]:
        user = await self.session.get(User, user_id)
        keys = await self._keys(workspace_id, user_id)
        # A new session codes on the model picked, else the person's default model.
        if agent is None and not fixed:
            choices = kai_models(self.settings, set(keys))
            default = user.default_model if user else None
            wanted = model if model is not None else (default if default in choices else None)
            if wanted is not None:
                if wanted not in choices:
                    raise Unprocessable("Choose one of your models (Account → Your models)")
                agent, model = engine_for(self.settings, wanted, set(keys)), wanted
        selected = agent or choose_agent(
            self.settings, set(keys), preferred_model=user.default_model if user else None,
        )
        if selected is None:
            raise CodingUnavailable("Connect a model provider in Account → Your models before coding")
        chosen = model if fixed or model is not None else model_for(
            self.settings, selected, set(keys), preferred_model=user.default_model if user else None,
        )
        if not fixed and model is not None:
            if model not in models_for(self.settings, selected, set(keys)):
                raise Unprocessable("Choose an available provider:model")
        tool = tool_for(selected, chosen, self.settings)
        if tool is None or not run_key(tool, self.settings, keys):
            raise CodingUnavailable(f"Connect a compatible provider key in Account → Your models to code with {CODING_AGENT_NAME}")
        return selected, chosen

    async def availability(self, project: Project, user_id: uuid.UUID | None) -> CodingAvailability:
        """Whether `user_id` (who asks for the run, and whose own key it may use) can code here."""
        keys = await self._keys(project.workspace_id, user_id)
        providers = set(keys)
        user = await self.session.get(User, user_id) if user_id else None
        agent = choose_agent(self.settings, providers, preferred_model=user.default_model if user else None)
        tools = []
        for candidate in ACTIVE_CODING_AGENTS:
            model = model_for(self.settings, candidate, providers, preferred_model=user.default_model if user else None)
            tool = tool_for(candidate, model, self.settings)
            usable = tool is not None and bool(run_key(tool, self.settings, keys))
            tools.append(CodingToolOption(
                agent=candidate, available=usable, model=model,
                models=models_for(self.settings, candidate, providers),
                reason=None if usable else "Connect a compatible provider in Account → Your models",
            ))
        sandbox = None if self.settings.coding_sandbox == "off" else self.settings.coding_sandbox
        reason = None
        if sandbox is None:
            reason = "Coding runs aren't set up on this server (DOTRIX_CODING_SANDBOX)"
        elif agent is None:
            reason = "Connect your own model provider in Account → Your models"
        elif await self._repo(project) is None:
            if sandbox not in DRAFT_SANDBOXES:
                reason = "Connect the project's GitHub repository first (project settings → Repository)"
        elif not GitHubAppClient(self.settings).configured:
            reason = "The dotrix GitHub App isn't set up on this server"
        runner, local_reason = await self.local_availability(project, user_id)
        # What a new session offers: every model you can code on, starting from your default model.
        models = kai_models(self.settings, providers)
        default_model = user.default_model if user and user.default_model in models else None
        if default_model is None and agent is not None:
            fallback = model_for(self.settings, agent, providers, preferred_model=user.default_model if user else None)
            default_model = fallback if fallback in models else next(iter(models), None)
        found = {
            model: effort for model, effort in
            (await PersonalKeys(self.session, self.secrets).efforts(user_id, models) if user_id else {}).items()
            if (engine := engine_for(self.settings, model, providers)) and takes_effort(engine, model.partition(":")[0])
        }
        environment = project.coding_environment or {}
        return CodingAvailability(available=reason is None, agent=agent, sandbox=sandbox, reason=reason,
                                  cloud_environment_name=environment.get("name") if environment.get("enabled") else None,
                                  models=models, default_model=default_model,
                                  efforts={model: effort_read(effort) for model, effort in found.items()},
                                  local_available=local_reason is None, local_runner=runner.name if runner else None,
                                  local_reason=local_reason, tools=tools, default_tool=agent,
                                  local_tools=[CodingAgent.FX] if runner and CodingAgent.FX.value in runner.tools else [])

    async def local_availability(self, project: Project, user_id: uuid.UUID | None) -> tuple[CodingRunner | None, str | None]:
        """Whether `user_id` can code here on their own computer: an online runner serving this
        project, or why not. Its result is pushed by the platform, so the repo must be connected."""
        from .local import ONLINE

        runners = list(await self.session.scalars(select(CodingRunner).where(
            CodingRunner.workspace_id == project.workspace_id, CodingRunner.user_id == user_id,
            CodingRunner.revoked_at.is_(None), CodingRunner.project_ids.contains([str(project.id)]),
        ).order_by(CodingRunner.last_seen_at.desc()))) if user_id else []
        if not runners:
            return None, f"Run `dotrix runner` in a checkout of {project.key} on your computer first"
        cutoff = datetime.now(UTC) - ONLINE
        online = [r for r in runners if r.last_seen_at > cutoff]
        if not online:
            return runners[0], f"{runners[0].name} is offline. Bring it online to run locally, or switch to Cloud."
        compatible = next((r for r in online if CodingAgent.FX.value in (r.tools or ())), None)
        if compatible is None:
            return online[0], f"Update dotrix runner on {online[0].name} to code with Kai's built-in runtime"
        return compatible, await self._publishable(project)

    async def _publishable(self, project: Project) -> str | None:
        """Why the platform can't push to the project's repository (None: it can): what a local turn
        and a revert need, whatever coding is set up on the server."""
        if not GitHubAppClient(self.settings).configured:
            return "The dotrix GitHub App isn't set up on this server"
        if await self._repo(project) is None:
            return "Connect the project's GitHub repository first (project settings → Repository)"
        return None

    async def _attach_plan(self, access: ProjectAccess, run: CodingRun, plan_id: uuid.UUID | None) -> None:
        """Freeze the selected private plan into the brief shown for approval."""
        if plan_id is None:
            return
        from dotrix_backend.modules.intelligence.agents.models import AgentRun, ConversationPlan

        plan = await self.session.scalar(select(ConversationPlan).join(AgentRun, AgentRun.id == ConversationPlan.run_id).where(
            ConversationPlan.id == plan_id, ConversationPlan.workspace_id == access.project.workspace_id,
            ConversationPlan.project_id == access.project.id, ConversationPlan.thread_id == run.thread_id,
            AgentRun.requested_by_id == access.member.user_id,
        ))
        if plan is None:
            raise NotFound("Plan not found")
        snapshot = {"id": str(plan.id), "version": plan.version, "title": plan.title, "summary": plan.summary,
                    "tasks": plan.tasks, "acceptance_criteria": plan.acceptance_criteria,
                    "open_questions": plan.open_questions, "execution": plan.execution}
        if run.draft_workspace and plan.execution:
            raise Unprocessable("This implementation plan requires a Git revision; select a plan without a repository dependency")
        run.execution_plan = {"execution": plan.execution, "tasks": plan.tasks} if plan.execution else None
        run.plan_id = plan.id
        run.brief = with_task(run.brief, "## Selected implementation plan\n" + html.escape(json.dumps(snapshot, ensure_ascii=False)))

    async def _verify_thread_access(self, access: ProjectAccess, thread_id: uuid.UUID) -> uuid.UUID:
        from dotrix_backend.modules.intelligence.agents.models import AgentRun

        found = await self.session.scalar(
            select(AgentRun.id).where(
                AgentRun.workspace_id == access.project.workspace_id,
                AgentRun.project_id == access.project.id,
                AgentRun.thread_id == thread_id,
                AgentRun.requested_by_id == access.member.user_id,
                AgentRun.parent_run_id.is_(None),
            ).order_by(AgentRun.orchestration.desc(), AgentRun.created_at.desc()).limit(1)
        )
        if found is None:
            raise NotFound("Conversation not found")
        return found

    async def start(
        self, access: ProjectAccess, key: str, data: CodingRunCreate, *,
        thread_id: uuid.UUID | None = None, plan_id: uuid.UUID | None = None,
        origin_run_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
        spawn_context_refs: list[dict[str, Any]] | None = None,
    ) -> CodingRunRead:
        """Ask for a coding run on an issue: a new session, waiting for an approval (or started at
        once, when the person's approval mode lets it go through). From a conversation in Build mode:
        that conversation, and the plan version it builds from."""
        self._require_handoff_enabled(origin_run_id)
        if data.work_mode == "plan" and data.location is CodingLocation.LOCAL:
            raise Unprocessable("Plan mode requires a platform sandbox with read-only enforcement")
        effective_thread_id = thread_id or data.thread_id
        resolved_origin_run_id = origin_run_id
        if thread_id is None and data.thread_id is not None:
            verified_run_id = await self._verify_thread_access(access, data.thread_id)
            if resolved_origin_run_id is None:
                resolved_origin_run_id = verified_run_id
        if effective_thread_id or idempotency_key:
            await ProjectRepository(self.session).get(access.member.workspace_id, access.project.id, for_update=True)
        if idempotency_key:
            existing = await self.session.scalar(select(CodingRun).where(
                CodingRun.workspace_id == access.member.workspace_id,
                CodingRun.idempotency_key == idempotency_key,
            ))
            if existing is not None:
                if existing.project_id != access.project.id or existing.requested_by_id != access.member.user_id:
                    raise Conflict("Idempotency key belongs to another coding request")
                return self._read(existing, access)
        if effective_thread_id:
            busy = await self.session.scalar(select(CodingRun.id).where(
                CodingRun.workspace_id == access.member.workspace_id, CodingRun.thread_id == effective_thread_id,
                CodingRun.status.in_(ACTIVE)).limit(1))
            if busy:
                raise CodingBusy("Kai already has an active turn in this conversation")
        issue = await self._codable(access.project, access.member, key, location=data.location)
        _, draft = await self._starting_workspace(
            access.project, allow_draft=self._may_start_draft(data.location, data.work_mode),
        )
        run = await self._create(access.project, access.member, issue, data.note, CodingOrigin.START,
                                 approval=data.approval_mode, location=data.location, draft_workspace=draft,
                                 requested_agent=data.agent, requested_model=data.model, effort=data.effort)
        run.work_mode = data.work_mode
        self._ask_helper(run, data.helper)
        run.thread_id, run.plan_id = effective_thread_id, plan_id
        run.origin_run_id = resolved_origin_run_id
        run.idempotency_key = idempotency_key
        run.spawn_context_refs = list(spawn_context_refs) if spawn_context_refs else None
        await self._attach_plan(access, run, plan_id)
        return await self._settle(access, run)

    async def start_standalone(
        self, access: ProjectAccess, data: StandaloneCodingCreate, *,
        thread_id: uuid.UUID | None = None, plan_id: uuid.UUID | None = None,
        origin_run_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
        spawn_context_refs: list[dict[str, Any]] | None = None,
    ) -> CodingRunRead:
        self._require_handoff_enabled(origin_run_id)
        if data.work_mode == "plan" and data.location is CodingLocation.LOCAL:
            raise Unprocessable("Plan mode requires a platform sandbox with read-only enforcement")
        await ProjectRepository(self.session).get(access.project.workspace_id, access.project.id, for_update=True)
        if idempotency_key:
            existing = await self.session.scalar(select(CodingRun).where(
                CodingRun.workspace_id == access.member.workspace_id,
                CodingRun.idempotency_key == idempotency_key,
            ))
            if existing is not None:
                if existing.project_id != access.project.id or existing.requested_by_id != access.member.user_id:
                    raise Conflict("Idempotency key belongs to another coding request")
                return self._read(existing, access)
        effective_thread_id = thread_id or data.thread_id
        resolved_origin_run_id = origin_run_id
        if thread_id is None and data.thread_id is not None:
            verified_run_id = await self._verify_thread_access(access, data.thread_id)
            if resolved_origin_run_id is None:
                resolved_origin_run_id = verified_run_id
        if effective_thread_id is not None:
            busy = await self.session.scalar(select(CodingRun.id).where(
                CodingRun.workspace_id == access.member.workspace_id, CodingRun.thread_id == effective_thread_id,
                CodingRun.status.in_(ACTIVE)).limit(1))
            if busy:
                raise CodingBusy("Kai already has an active turn in this conversation")
        await self._require_location(access.project, access.member.user_id, data.location)
        source_sha, draft = await self._starting_workspace(
            access.project, data.base_branch, allow_draft=self._may_start_draft(data.location, data.work_mode),
        )
        note = data.note.strip()
        run = await self._create(
            access.project, access.member, None, note, CodingOrigin.START,
            approval=data.approval_mode, location=data.location, requested_agent=data.agent,
            requested_model=data.model, effort=data.effort, task_title=" ".join(note.splitlines()[0].split())[:200],
            base_branch=data.base_branch, source_sha=source_sha, draft_workspace=draft,
        )
        run.work_mode = data.work_mode
        run.thread_id, run.plan_id = effective_thread_id, plan_id
        run.origin_run_id = resolved_origin_run_id
        run.idempotency_key = idempotency_key
        run.spawn_context_refs = list(spawn_context_refs) if spawn_context_refs else None
        self._ask_helper(run, data.helper)
        await self._attach_plan(access, run, plan_id)
        return await self._settle(access, run)

    async def start_for_assignment(self, access: ProjectAccess, key: str) -> CodingRunRead | None:
        """An issue was just assigned to a coding tool: start a session in the background (waiting for
        an approval as always), when coding is available and the person may instruct the coding agent.
        Quietly nothing otherwise: the assignment stands either way."""
        if access.member.workspace.kind is not WorkspaceKind.PERSONAL:
            return None
        if not can(access.member, Permission.INSTRUCT_CODING_AGENT):
            return None
        try:
            issue = await self._codable(access.project, access.member, key)
            await self._require_base(access.project)
        except (CodingUnavailable, CodingBusy, Conflict, Unprocessable):
            return None
        run = await self._create(access.project, access.member, issue, None, CodingOrigin.ASSIGNED)
        await self.session.commit()
        return self._read(run, access)

    async def follow_up(self, access: ProjectAccess, session_id: uuid.UUID, data: CodingFollowUp, *,
                        origin_run_id: uuid.UUID | None = None, plan_id: uuid.UUID | None = None) -> CodingRunRead:
        """Another turn in a session: the same agent, on the session's branch, pushing to its PR
        (or opening one, if no turn has yet). It waits for an approval like the first."""
        self._require_handoff_enabled(origin_run_id)
        # Where the session codes, unless told: its latest turn that coded (a revert codes nowhere).
        location = data.location or next(
            (t.location for t in reversed(await self._turns(access, session_id)) if t.revert_of is None),
            CodingLocation.CLOUD,
        )
        if data.work_mode == "plan" and location is CodingLocation.LOCAL:
            raise Unprocessable("Plan mode requires a platform sandbox with read-only enforcement")
        turns, issue, with_branch, earlier, source_sha = await self._next_turn(access, session_id, location=location)
        thread_id = turns[-1].thread_id
        if thread_id:
            await self.session.scalar(select(Project).where(Project.workspace_id == access.member.workspace_id,
                                                           Project.id == access.project.id).with_for_update())
            if await self.session.scalar(select(CodingRun.id).where(
                CodingRun.workspace_id == access.member.workspace_id, CodingRun.thread_id == thread_id,
                CodingRun.status.in_(ACTIVE)).limit(1)):
                raise CodingBusy("Kai already has an active turn in this conversation")
        if data.source_plan_id and (data.step_by_step or data.plan_task):  # checked before anything is made
            chosen = next((t for t in turns if t.id == data.source_plan_id and t.plan_result), None)
            if chosen is None or data.work_mode != "build":
                raise Unprocessable("Select a completed plan from this coding session to build")
            if data.plan_task and data.plan_task not in task_order(list(chosen.plan_result.get("tasks") or [])):
                raise Unprocessable("That task isn't in the plan")
        previous = next(t for t in reversed(turns) if t.revert_of is None)
        selection = await self._selection(access.project, access.member.user_id, location,
                                          agent=previous.agent, model=previous.model, fixed=True)
        run = await self._create(
            access.project, access.member, issue, data.message, CodingOrigin.FOLLOW_UP,
            session_id=session_id, turn=turns[-1].turn + 1, earlier=earlier, carry=with_branch,
            approval=data.approval_mode, location=location, selection=selection,
            session_environment=self._session_environment(turns),
            task_title=turns[0].task_title, base_branch=turns[0].base_branch if issue is None else None,
            source_sha=source_sha, effort=data.effort if data.effort is not None else previous.effort,
            keep_effort=data.effort is None,
        )
        run.work_mode = data.work_mode
        self._ask_helper(run, data.helper)
        later: list[int] = []  # step by step: the plan's other tasks, queued as turns of their own
        if data.source_plan_id:
            selected = next((t for t in turns if t.id == data.source_plan_id and t.plan_result), None)
            if selected is None or data.work_mode != "build":
                raise Unprocessable("Select a completed plan from this coding session to build")
            run.execution_plan = selected.plan_result if selected.plan_result.get("execution") else None
            run.brief = with_task(run.brief, "## Selected coding plan\n" + html.escape(json.dumps(selected.plan_result)))
            if data.step_by_step or data.plan_task:
                tasks = list(selected.plan_result.get("tasks") or [])
                order = task_order(tasks)
                index = data.plan_task or (order[0] if order else 1)
                if index not in order:
                    raise Unprocessable("That task isn't in the plan")
                task = tasks[index - 1]
                run.execution_plan = None  # one task, on the session's branch: never the plan's parallel build
                run.brief = with_task(run.brief, (
                    f"## This turn: task {index} of {len(tasks)}\n"
                    f"Do only this task of the plan; the others have their own turns. Tasks it depends on "
                    f"were done in this session's earlier turns.\n\n"
                    f"{html.escape(str(task.get('title', '')))}\n\n{html.escape(str(task.get('detail', '')))}"))
                if data.step_by_step:
                    later = [i for i in order if i != index]
        run.thread_id, run.plan_id = thread_id, turns[-1].plan_id
        run.origin_run_id = origin_run_id or turns[-1].origin_run_id
        if data.source_plan_id is None:
            await self._attach_plan(access, run, plan_id or turns[-1].plan_id)
            if plan_id is None:
                run.execution_plan = None  # Prior plans inform ordinary follow-ups without replaying their base.
        else:
            run.plan_id = None  # This turn builds the explicitly selected Codes plan.
        if later:
            queue_plan_tasks(self.session, access, run, selected, later, data.approval_mode)
        return await self._settle(access, run)

    async def revert(self, access: ProjectAccess, run_id: uuid.UUID, data: CodingRevert) -> CodingRunRead:
        """Undo a pushed turn: a new turn whose commit reverts it on the session's branch (never a
        force-push, so the PR keeps its history). It waits for an approval like any turn; the agent
        doesn't run."""
        target = await self._get(access, run_id)
        if target.status is not CodingRunStatus.PR_OPENED or not target.commit_sha:
            raise Conflict("Only a turn that pushed its changes can be reverted")
        if target.pr_state in (PrState.MERGED, PrState.CLOSED):
            raise Conflict("Its PR is merged or closed: revert it on GitHub")
        # Wherever the session codes, a revert is a publish-only pass on the platform.
        turns, issue, with_branch, earlier, _ = await self._next_turn(access, target.session_id,
                                                                   location=CodingLocation.CLOUD, publish_only=True)
        if any(t.revert_of == target.id and t.status is CodingRunStatus.PR_OPENED for t in turns):
            raise Conflict(f"Turn {target.turn} is already reverted")
        if with_branch is None or with_branch.branch != target.branch:
            raise Conflict("The session has moved on to a new branch: revert it on GitHub")
        run = await self._create(
            access.project, access.member, issue, f"Revert turn {target.turn} ({target.commit_sha[:7]})",
            CodingOrigin.FOLLOW_UP, session_id=target.session_id, turn=turns[-1].turn + 1, earlier=earlier,
            carry=with_branch, approval=data.approval_mode, location=CodingLocation.CLOUD, agent=target.agent,
            session_environment=self._session_environment(turns), task_title=turns[0].task_title,
        )
        run.revert_of = target.id
        return await self._settle(access, run)

    async def _session_network(self, project: Project, session_id: uuid.UUID | None) -> list[str]:
        """The network policy a turn's session pinned (network.py), cloud or local: what its first pinned turn got.
        A new session, or one from before sessions pinned theirs, pins its project's choice within the limit now."""
        from .network import allowed_hosts

        if session_id is not None:
            pinned = await self.session.scalar(select(CodingRun.network_snapshot).where(
                CodingRun.session_id == session_id, CodingRun.workspace_id == project.workspace_id,
                CodingRun.network_snapshot.is_not(None)).order_by(CodingRun.turn).limit(1))
            if pinned is not None:
                return list(pinned)
        await self.session.refresh(project, ["sandbox_network"])
        return allowed_hosts(await self.session.get(Workspace, project.workspace_id), project)

    def _ask_helper(self, run: CodingRun, helper: str | None) -> None:
        """A turn the person started with one of Kai's workers: the brief asks Kai to hand it over."""
        if helper is None:
            return
        from .workers import READ, WORKERS, helper_note

        worker = next(w for w in WORKERS if w["name"] == helper)
        if run.work_mode == "plan" and not set(worker["tools"]) <= set(READ):
            raise Unprocessable(f"A Plan turn runs no commands, so it has no {helper} worker")
        run.brief = with_task(run.brief, helper_note(helper, run.agent))

    async def _session_workers(
        self, project: Project, session_id: uuid.UUID | None, user_id: uuid.UUID, agent: CodingAgent, model: str | None,
    ) -> dict | None:
        """Kai's workers' models and levels as the session pinned them at its first turn (workers.py), kept by
        every follow-up; a new session pins what its project and workspace choose now, as its engine takes it."""
        from .workers import pin

        if session_id is not None:
            return await self.session.scalar(select(CodingRun.workers_snapshot).where(
                CodingRun.session_id == session_id, CodingRun.workspace_id == project.workspace_id,
            ).order_by(CodingRun.turn).limit(1))
        await self.session.refresh(project, ["coding_workers"])
        return await pin(self.session, self.secrets, await self.session.get(Workspace, project.workspace_id), project,
                         user_id, agent, model)

    async def _session_secrets(self, project: Project, session_id: uuid.UUID | None) -> list[dict]:
        """The host secrets a turn's session pinned (secrets.py; names, hosts, headers, no values): its first pinned
        turn's. A new session, or one from before sessions pinned them, pins its project's secrets now."""
        from .secrets import project_snapshot

        if session_id is not None:
            pinned = await self.session.scalar(select(CodingRun.secret_snapshot).where(
                CodingRun.session_id == session_id, CodingRun.workspace_id == project.workspace_id,
                CodingRun.secret_snapshot.is_not(None)).order_by(CodingRun.turn).limit(1))
            if pinned is not None:
                return list(pinned)
        return await project_snapshot(self.session, project)

    @staticmethod
    def _session_environment(turns: list[CodingRun]) -> tuple[dict | None, str | None] | None:
        """The first cloud admission owns the environment, independently of PR/branch history.

        A tuple with a null snapshot preserves an admitted absence; None means
        this session has not yet admitted a cloud turn. Local/revert turns cannot
        erase it. Image resolution may occur on a later attempt of that profile.
        """
        cloud = [turn for turn in turns if turn.location is CodingLocation.CLOUD and turn.revert_of is None]
        if not cloud:
            return None
        snapshot = cloud[0].environment_snapshot
        image = next((turn.environment_image_id for turn in reversed(cloud)
                      if turn.environment_snapshot == snapshot and turn.environment_image_id), None)
        return snapshot, image

    async def _next_turn(
        self, access: ProjectAccess, session_id: uuid.UUID, *, location: CodingLocation, publish_only: bool = False,
    ) -> tuple[list[CodingRun], IssueRead | None, CodingRun | None, list[tuple[int, str]], str | None]:
        """What a new turn in a session builds on: its turns, its issue, the branch and PR it carries
        on (None: a new one from the default branch), and what the earlier turns did."""
        # Same lock as a first start, so the turns read next are current and the new turn's number is free.
        await ProjectRepository(self.session).get(access.project.workspace_id, access.project.id, for_update=True)
        turns = await self._turns(access, session_id)
        if turns[0].requested_by_id != access.member.user_id:
            raise Forbidden("Only whoever started this session can continue it")
        if not await valid_project_binding(self.session, turns[0]):
            raise Forbidden(AUTHORITY_LOST)
        if turns[0].draft_workspace:
            raise CodingUnavailable("Export this draft to continue it in a Git repository")
        if any(t.status in ACTIVE for t in turns):
            raise CodingBusy("This session has a turn waiting or working; follow up once it's done")
        issue = None
        if turns[0].issue_id is not None:
            issue = await self._codable(access.project, access.member, turns[-1].issue_key, location=location,
                                        publish_only=publish_only)
        else:
            await self._require_location(access.project, access.member.user_id, location, publish_only=publish_only)
        with_branch = next((t for t in reversed(turns) if t.branch and t.pr_number), None)
        if with_branch is not None and with_branch.pr_state in (PrState.MERGED, PrState.CLOSED):
            with_branch = None  # its PR is merged or closed: this turn starts a new branch and PR from the default branch
        source_sha = None
        if with_branch is None:
            checked_sha = await self._require_base(access.project, turns[0].base_branch if issue is None else None)
            if issue is None:
                source_sha = checked_sha
        repo = await self._repo(access.project, for_update=with_branch is not None)
        first = turns[0]
        if repo is None or (repo.github_repo_id != first.source_repo_id if first.source_repo_id is not None
                            else repo.full_name.casefold() != first.repo_full_name.casefold()):
            raise CodingUnavailable("The project's connected repository changed; start a new coding session")
        earlier = [(t.turn, _earlier(t)) for t in turns
                   if t.status not in (CodingRunStatus.REJECTED, CodingRunStatus.STOPPED) or t.summary]
        return turns, issue, with_branch, earlier, source_sha

    async def _settle(self, access: ProjectAccess, run: CodingRun) -> CodingRunRead:
        """Commit a new turn: it waits for an approval, or starts at once under the person's mode."""
        if not goes_through(ApprovalMode(run.approval_mode)):
            await self.session.commit()
            return self._read(run, access)
        # Their instruction is the approval (their mode needs the right to approve agent changes).
        run.decided_by_id, run.decided_at = access.member.user_id, datetime.now(UTC)
        run.decision_reason = f"Started at once ({run.approval_mode.replace('_', ' ')})"
        dispatch = await self._queue(access, run)
        await self.session.commit()
        await self._send(run, dispatch)
        await self.session.refresh(run)
        return self._read(run, access)

    async def _require_location(
        self, project: Project, user_id: uuid.UUID, location: CodingLocation, *, publish_only: bool = False,
    ) -> None:
        if publish_only:  # a revert: the platform pushes it, no coding tool runs anywhere
            if why := await self._publishable(project):
                raise CodingUnavailable(why)
        elif location is CodingLocation.LOCAL:
            _, why = await self.local_availability(project, user_id)
            if why:
                raise CodingUnavailable(why)
        else:
            available = await self.availability(project, user_id)
            if not available.available or available.agent is None:
                raise CodingUnavailable(available.reason or "Coding runs aren't available")
    async def _codable(
        self, project: Project, member: Membership, key: str, *, busy_ok: bool = False,
        location: CodingLocation = CodingLocation.CLOUD, publish_only: bool = False,
    ) -> IssueRead:
        await self._require_location(project, member.user_id, location, publish_only=publish_only)
        # One start at a time per project: the busy check below and the insert that follows it
        # can't interleave with another request's.
        await ProjectRepository(self.session).get(project.workspace_id, project.id, for_update=True)
        issue = await IssueService(self.session).get(project, key)
        if (member.workspace.kind is WorkspaceKind.TEAM
                and not can_code_team_issue(member, issue.assignee_user_id)):
            raise Forbidden("Start Codes for a Team issue assigned to you")
        if issue.type is IssueType.EPIC:
            raise Unprocessable("An epic is too big for one coding run: start one on each of its stories")
        if issue.status is IssueStatus.DONE:
            raise Conflict(f"{issue.key} is done")
        busy = await self.session.scalar(
            select(CodingRun.id).where(CodingRun.issue_id == issue.id, CodingRun.status.in_(ACTIVE))
        )
        if busy is not None and not busy_ok:
            raise CodingBusy(f"{issue.key} already has a coding run waiting or working")
        return issue

    async def _create(
        self, project: Project, member: Membership, issue: IssueRead | None, note: str | None, origin: CodingOrigin, *,
        session_id: uuid.UUID | None = None, turn: int = 1, earlier: list[tuple[int, str]] | None = None,
        carry: CodingRun | None = None, approval: ApprovalMode | None = None,
        location: CodingLocation = CodingLocation.CLOUD, agent: CodingAgent | None = None,
        requested_agent: CodingAgent | None = None, requested_model: str | None = None,
        selection: tuple[CodingAgent, str | None] | None = None,
        session_environment: tuple[dict | None, str | None] | None = None,
        task_title: str | None = None, base_branch: str | None = None, source_sha: str | None = None,
        effort: str | None = None, keep_effort: bool = False, draft_workspace: bool = False,
    ) -> CodingRun:
        model: str | None = None
        if agent is not None:  # a revert: the session's engine, on record only (nothing runs it)
            pass
        else:
            agent, model = selection or await self._selection(
                project, member.user_id, location, agent=requested_agent, model=requested_model,
            )
        from dotrix_backend.modules.intelligence.agents.skill_snapshots import (
            for_role,
            resolve,
            with_resources,
        )

        from .fences import fence

        pinned_skills = await with_resources(self.session, project.id,
            for_role(await resolve(self.session, project.workspace_id, project.id), "coding"))
        repo = await self._repo(project)
        if repo is None and not draft_workspace:
            raise CodingUnavailable("Connect the project's GitHub repository before starting Kai.")
        run_id = uuid7()
        run = CodingRun(
            id=run_id, session_id=session_id or run_id,  # a new session is named after its first turn
            workspace_id=project.workspace_id, project_id=project.id,
            issue_id=issue.id if issue else None, issue_key=issue.key if issue else "",
            task_title=task_title, source_sha=source_sha, draft_workspace=draft_workspace,
            source_repo_id=repo.github_repo_id if repo is not None and (draft_workspace or issue is None) else None,
            turn=turn, origin=origin, agent=agent, model=model, location=location,
            status=CodingRunStatus.AWAITING_APPROVAL,
            brief=await build_brief(self.session, project, issue, note, earlier, user_id=member.user_id,
                                    inline_skills=location is CodingLocation.LOCAL),
            note=note, repo_full_name=repo.full_name if repo is not None else "",
            base_branch=base_branch or (repo.default_branch if repo is not None else "main"),
            skill_snapshot=pinned_skills,
            requested_by_id=member.user_id, created_at=datetime.now(UTC),
            # The mode this turn was asked in, as far as the workspace and the person allow.
            approval_mode=effective(approval, member).value,
        )
        try:
            run.effort = await self._effort(member.user_id, model, effort, agent)
        except Unprocessable:
            if not keep_effort:
                raise
            run.effort = None  # the session's level is no longer offered (another key, say): the provider's own
        if location is CodingLocation.CLOUD and not draft_workspace:
            from .environments import profile, require_approved_image

            await self.session.refresh(project, ["coding_environment"])
            environment, image_id = (session_environment if session_environment is not None
                                     else (project.coding_environment, None))
            if environment and profile(environment).enabled:
                run.environment_snapshot = dict(environment)
                configured = profile(environment)
                require_approved_image(configured.image, self.settings.coding_environment_images)
                run.environment_image_id = image_id
                run.brief = with_task(run.brief, (
                    f"## Cloud environment: {configured.name} (revision {configured.revision})\n"
                    f"Image: {configured.image or self.settings.coding_image}\n"
                    "Administrator setup runs before Kai; verification must pass before changes can be published.\n"
                    + fence("Setup script (administrator configuration)", configured.setup_script)
                    + fence("Verification script (administrator configuration)", configured.verify_script)
                    + (fence("Variables (administrator configuration, set for setup, your commands and verification)",
                             "\n".join(f"{k}={v}" for k, v in configured.variables.items()))
                       if configured.variables else "")))
        if location is CodingLocation.LOCAL:
            catalog = ("## Pinned skill catalog\nUse these exact versions for this turn. Skills do not grant tools or permissions.\n"
                       + "\n\n".join(fence(f"skill {name} sha256:{item['sha256']}", item["content"])
                                     for name, item in pinned_skills.items()))
            for name, item in pinned_skills.items():
                for path, resource in item.get("resources", {}).items():
                    catalog += "\n\n" + fence(f"skill resource {name}/{path} sha256:{resource['sha256']}", resource["content"])
        else:
            from .skills import catalog_brief

            catalog = catalog_brief(pinned_skills)
        run.brief = with_task(run.brief, catalog)
        if draft_workspace:
            run.brief = with_task(run.brief, "## Private draft workspace\nStart from an empty Git tree. Build and test in "
                                  "this sandbox. Save changes for private export only; no GitHub branch or pull request will be written.")
        if carry is not None:  # the session's branch and PR: this turn builds on them
            run.branch, run.pr_number, run.pr_url, run.pr_state = carry.branch, carry.pr_number, carry.pr_url, carry.pr_state
            run.base_branch = carry.base_branch
        run.network_snapshot = await self._session_network(project, session_id)
        run.workers_snapshot = await self._session_workers(project, session_id, member.user_id, agent, model)
        run.secret_snapshot = None if draft_workspace else await self._session_secrets(project, session_id)
        if location is CodingLocation.CLOUD and run.secret_snapshot:
            from .secrets import brief_note

            run.brief = with_task(run.brief, brief_note(run.secret_snapshot))
        self.session.add(run)
        await self.session.flush()
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=project.id, action="coding.requested", target=run.issue_key or str(run.session_id),
            actor_type=AuthorType.USER, actor_user_id=member.user_id, instructed_by_id=member.user_id,
            details={"run_id": str(run.id), "session_id": str(run.session_id), "turn": turn,
                     "origin": origin.value, "agent": agent.value},
        )
        if goes_through(ApprovalMode(run.approval_mode)):
            return run  # it starts at once: nobody waits on it
        await get_notifier(self.session).coding_waiting(
            project, run.id, run.issue_id, f"Coding {issue.key}: {issue.title}" if issue else f"Coding: {task_title}",
            run.created_at, agent.value,
            requester_id=member.user_id,
        )
        return run

    async def decide(self, access: ProjectAccess, run_id: uuid.UUID, data: CodingDecision) -> CodingRunRead:
        """Approve (it's queued for the worker) or reject a run that waits for approval."""
        run = await self._get(access, run_id, for_update=True)
        if data.decision == "approve" and run.status in (CodingRunStatus.AWAITING_APPROVAL, CodingRunStatus.CHANGES_READY):
            if not await valid_project_binding(self.session, run):
                raise Forbidden(AUTHORITY_LOST)
        if run.status is CodingRunStatus.CHANGES_READY:
            return await self._decide_changes(access, run, data)
        if run.status is not CodingRunStatus.AWAITING_APPROVAL:
            raise Conflict("This coding run isn't waiting for a decision")
        run.decided_by_id, run.decided_at = access.member.user_id, datetime.now(UTC)
        run.decision_reason = data.reason
        if run.requested_by_id and run.requested_by_id != access.member.user_id:
            title = await self.session.scalar(select(Issue.title).where(Issue.id == run.issue_id)) or run.task_title or run.issue_key
            get_notifier(self.session).decided(
                access.project, run.requested_by_id, None, f"Coding {run.issue_key}: {title}" if run.issue_key else f"Coding: {title}", run.decided_at,
                approved=int(data.decision == "approve"), rejected=int(data.decision == "reject"), reason=data.reason,
                actor_user_id=access.member.user_id, coding_run_id=run.id,
            )
        if data.decision == "reject":
            run.status, run.finished_at = CodingRunStatus.REJECTED, datetime.now(UTC)
            self._audit(access.project, access, "coding.rejected", run)
            await self.session.commit()
            return self._read(run, access)
        dispatch = await self._queue(access, run)
        await self.session.commit()
        await self._send(run, dispatch)
        await self.session.refresh(run)
        return self._read(run, access)

    async def _decide_changes(self, access: ProjectAccess, run: CodingRun, data: CodingDecision) -> CodingRunRead:
        """Manual: accept a turn's checked changes (they're pushed, and the PR opened or updated) or
        reject them (discarded: nothing reached GitHub)."""
        now = datetime.now(UTC)
        if run.requested_by_id and run.requested_by_id != access.member.user_id:
            title = await self.session.scalar(select(Issue.title).where(Issue.id == run.issue_id)) or run.task_title or run.issue_key
            get_notifier(self.session).decided(
                access.project, run.requested_by_id, None, f"Changes for {run.issue_key}: {title}" if run.issue_key else f"Changes for {title}", now,
                approved=int(data.decision == "approve"), rejected=int(data.decision == "reject"), reason=data.reason,
                actor_user_id=access.member.user_id, coding_run_id=run.id,
            )
        if data.decision == "reject":
            run.status, run.finished_at, run.pending_patch = CodingRunStatus.REJECTED, now, None
            run.pending_patch_bytes = None
            run.error = "Its changes were rejected" + (f": {data.reason}" if data.reason else "")
            self._audit(access.project, access, "coding.changes_rejected", run)
            await self.session.commit()
            return self._read(run, access)
        run.accepted_by_id, run.accepted_at, run.status = access.member.user_id, now, CodingRunStatus.QUEUED
        self._audit(access.project, access, "coding.changes_accepted", run)
        dispatch = self._dispatch(self.session, run)
        await self.session.commit()
        await self._send(run, dispatch)
        await self.session.refresh(run)
        return self._read(run, access)

    async def _queue(self, access: ProjectAccess, run: CodingRun) -> RunDispatch | None:
        """Queue an approved run and stage its audit and dispatch in the current transaction."""
        # The run codes on its requester's keys (or computer), not the approver's; a revert codes nowhere.
        if run.draft_workspace and not self._may_start_draft(run.location, run.work_mode):
            raise CodingUnavailable("A private draft requires an isolated cloud sandbox")
        if run.revert_of is not None:
            if why := await self._publishable(access.project):
                raise CodingUnavailable(why)
        elif run.location is CodingLocation.LOCAL:
            _, why = await self.local_availability(access.project, run.requested_by_id)
            if why:
                raise CodingUnavailable(why)
            await self._selection(access.project, run.requested_by_id, run.location,
                                  agent=run.agent, model=run.model, fixed=True)
        else:
            available = await self.availability(access.project, run.requested_by_id)
            if not available.available:
                raise CodingUnavailable(available.reason or "Coding runs aren't available")
            await self._selection(access.project, run.requested_by_id, run.location,
                                  agent=run.agent, model=run.model, fixed=True)
        run.status = CodingRunStatus.QUEUED
        if run.issue_id is not None and access.member.workspace.kind is WorkspaceKind.TEAM:
            requester = await MembershipRepository(self.session).get(run.workspace_id, run.requested_by_id) \
                if run.requested_by_id else None
            if requester is None or not await ProjectRepository(self.session).can_see(access.project, requester.user_id):
                raise Forbidden("The person who requested Codes needs access to this Team project")
            await IssueService(self.session).update(
                access.project, run.issue_key,
                IssueActor(requester, agent=run.agent.assignee, approved_by_id=access.member.user_id,
                           team_coding_assistance=True),
                IssueUpdate(status=IssueStatus.IN_PROGRESS, note=f"{CODING_AGENT_NAME} is assisting in Codes"),
                commit=False,
            )
        elif run.issue_id is not None:
            # In a Personal workspace, Kai takes ownership of the issue when the run is approved.
            issue = await IssueService(self.session).get(access.project, run.issue_key)
            change = IssueUpdate(assignee_agent=run.agent.assignee, assignee_user_id=None,
                                 note=f"Coding run approved: {CODING_AGENT_NAME} is working on it")
            if issue.status is not IssueStatus.IN_PROGRESS:
                change.status = IssueStatus.IN_PROGRESS
            await IssueService(self.session).update(
                access.project, run.issue_key, IssueActor(access.member, coding_instructed=True), change, commit=False,
            )
        self._audit(access.project, access, "coding.approved", run)
        return self._dispatch(self.session, run)

    async def recover(self, access: ProjectAccess, run_id: uuid.UUID, data: CodingRecover, app: GitHubApp) -> CodingRunRead:
        """Settle a run whose outcome is uncertain: check GitHub (adopt or open its PR, or run the
        turn again when nothing was published), or discard it after looking yourself."""
        run = await self._get(access, run_id, for_update=True)
        if not self._can_stop(run, access):
            raise Forbidden("Only whoever asked for this run, or an owner or admin, can recover it")
        if run.status is not CodingRunStatus.RECOVERY_REQUIRED:
            raise Conflict("This coding run doesn't need recovering")
        if lease_live(run):
            raise Conflict("Its worker may still be working on it; try again in a couple of minutes")
        if data.action == "discard":
            await discard(self.session, run, by=access.member.user_id)
        else:
            dispatches: list[RunDispatch | None] = []

            async def requeue(session: AsyncSession, run: CodingRun) -> None:
                dispatches.append(self._dispatch(session, run))

            if await recover(self.session, app, self.settings, run, requeue, by=access.member.user_id) \
                    is Recovered.RETRIED:
                await self._send(run, dispatches[0])
        await self.session.refresh(run)
        return self._read(run, access)

    def _dispatch(self, session: AsyncSession, run: CodingRun) -> RunDispatch | None:
        """A queued run's dispatch, in the caller's transaction, when a worker runs it."""
        if not needs_worker(run):
            return None  # a local turn: its runner claims it
        if isinstance(self.jobs, QueuedJobs):
            from dotrix_backend.modules.execution.coordinator import RunCoordinator

            return RunCoordinator.prepare_dispatch(session, run, {}, queue_name=self.jobs.queue_name)
        return None

    async def _send(self, run: CodingRun, dispatch: RunDispatch | None) -> None:
        """After the commit: wake the worker, or run it here (a local turn: its runner claims it)."""
        if not needs_worker(run):
            return
        if isinstance(self.jobs, QueuedJobs):
            # The service's transaction is complete; use a fresh session for the
            # best-effort publication. The worker sweep recovers any missed wake-up.
            if dispatch is None or dispatch.coding_run_id != run.id:
                raise ValueError("Worker runs require dispatch intent committed with their state")
            if self.jobs.session_factory is not None:
                from dotrix_backend.modules.execution.coordinator import RunCoordinator

                await RunCoordinator.kick_dispatch(
                    self.jobs.session_factory,
                    RunQueue(self.jobs.redis, self.jobs.queue_name),
                    dispatch.workspace_id,
                    dispatch.id,
                )
        else:
            await self.jobs.enqueue("run_coding", run_id=str(run.id))

    async def stop(self, access: ProjectAccess, run_id: uuid.UUID) -> CodingRunRead:
        run = await self._get(access, run_id, for_update=True)
        if not self._can_stop(run, access):
            raise Forbidden("Only whoever asked for this run, or an owner or admin, can stop it")
        await self.stop_locked_run(run)
        self._audit(access.project, access, "coding.stop_requested", run)
        await self.session.commit()
        return self._read(run, access)

    async def stop_locked_run(self, run: CodingRun) -> None:
        """Caller has authorized Stop and holds the run row until commit."""
        if run.status is CodingRunStatus.RECOVERY_REQUIRED:
            raise Conflict("Its outcome is uncertain: recover it (check GitHub, or discard it) instead")
        if run.status not in ACTIVE:
            raise Conflict("This coding run has finished")
        run.stop_requested = True  # a running one: the worker sees it within seconds and stops the agent
        if run.status is CodingRunStatus.CHANGES_READY:
            run.status, run.finished_at, run.pending_patch = CodingRunStatus.STOPPED, datetime.now(UTC), None
            run.pending_patch_bytes = None
            run.error = "Stopped: its changes were discarded, never pushed"
        elif run.status is not CodingRunStatus.RUNNING:
            run.status, run.finished_at = CodingRunStatus.STOPPED, datetime.now(UTC)
            run.error = "Stopped before it started"
        from dotrix_backend.modules.execution.coordinator import RunCoordinator

        await RunCoordinator.discard_pending_dispatches(self.session, run, reason="stopped")

    async def list(self, access: ProjectAccess, issue_key: str | None) -> list[CodingRunRead]:
        query = select(CodingRun).where(CodingRun.project_id == access.project.id, visible_runs(access.member))
        if issue_key:
            query = query.where(CodingRun.issue_key == issue_key.strip().upper())
        runs = await self.session.scalars(query.order_by(CodingRun.created_at.desc()).limit(MAX_LISTED))
        return [self._read(run, access) for run in runs]

    async def export_draft(self, access: ProjectAccess, run_id: uuid.UUID) -> bytes:
        run = await self._get(access, run_id)
        if (not run.draft_workspace or run.status is not CodingRunStatus.DRAFT_READY
                or run.requested_by_id != access.member.user_id):
            raise NotFound("Coding draft not found")
        patch = await self.session.scalar(select(CodingRun.draft_patch).where(
            CodingRun.id == run.id, CodingRun.workspace_id == run.workspace_id,
            CodingRun.project_id == access.project.id,
        ))
        if patch is None:
            raise NotFound("Coding draft not found")
        return patch

    async def run_for(self, access: ProjectAccess, run_id: uuid.UUID) -> CodingRun:
        """A run you may see (as for every read: yours, or one waiting on your decision)."""
        return await self._get(access, run_id)

    async def get(self, access: ProjectAccess, run_id: uuid.UUID) -> CodingRunRead:
        return self._read(await self._get(access, run_id), access)

    async def events_for_run(self, run: CodingRun, after: int, limit: int) -> CodingEventPage:
        """A run's events after `seq` `after` (-1: from the start), oldest first, a page at a time."""
        rows = (await self.session.scalars(
            select(CodingRunEvent)
            .where(CodingRunEvent.workspace_id == run.workspace_id, CodingRunEvent.run_id == run.id, CodingRunEvent.seq > after)
            .order_by(CodingRunEvent.seq).limit(limit + 1)
        )).all()
        page = rows[:limit]
        return CodingEventPage(
            events=[CodingEventRead(seq=e.seq, at=e.at, kind=e.kind, text=e.text, ref=e.ref) for e in page],
            next=page[-1].seq if len(rows) > limit else None,
        )

    async def events(self, access: ProjectAccess, run_id: uuid.UUID, after: int, limit: int) -> CodingEventPage:
        """A run's events after `seq` `after` (-1: from the start), oldest first, a page at a time."""
        return await self.events_for_run(await self._get(access, run_id), after, limit)

    async def close_session(self, access: ProjectAccess, session_id: uuid.UUID) -> None:
        """Close a session: its sandbox kept between turns goes (the worker drops it); its transcript,
        branch, and PR stay, and a new turn opens it again and resumes. Whoever started it, or owners and admins."""
        turns = await self._turns(access, session_id)
        if not self._can_stop(turns[0], access):
            raise Forbidden("Only whoever started the session, or owners and admins, can close it")
        if any(t.status in ACTIVE for t in turns):
            raise CodingBusy("A turn is waiting or working: stop it first")
        row = await self.session.get(CodingSession, session_id)
        if row is not None and row.workspace_id == access.project.workspace_id and row.state is not CodingSessionState.CLOSED:
            await self.session.refresh(row, with_for_update=True)  # as the worker last left it
            asleep = self._let_sandbox_go(row)
            row.state, row.closed_at = CodingSessionState.CLOSED, datetime.now(UTC)
            self._audit(access.project, access, "coding.session_closed", turns[-1])
            await self.session.commit()
            await self._discard(asleep)

    async def delete_sandbox(self, access: ProjectAccess, session_id: uuid.UUID) -> None:
        """Delete a session's cloud sandbox now, warm or asleep (its installed dependencies and anything not
        committed go); the session, its branch, PR and transcript stay, and its next turn starts a fresh
        sandbox and resumes. Whoever started it, or owners and admins; not while a turn waits or works."""
        row = await self._own_session(access, session_id)
        turns = await self._turns(access, session_id)
        if any(t.status in ACTIVE for t in turns):
            raise CodingBusy("A turn is waiting or working: stop it first")
        await self.session.refresh(row, with_for_update=True)  # as the worker last left it
        if row.state is not CodingSessionState.WARM and row.sandbox_handle is None:
            return
        asleep = self._let_sandbox_go(row)
        self._audit(access.project, access, "coding.sandbox_deleted", turns[-1])
        await self.session.commit()
        await self._discard(asleep)

    @staticmethod
    def _let_sandbox_go(row: CodingSession) -> dict[str, Any] | None:
        """Forget the session's sandbox: an asleep one is returned for a worker to delete (after the commit);
        a warm one is closed by its worker's next sweep, which sees the session isn't warm any more."""
        asleep = dict(row.sandbox_handle) if row.sandbox_handle else None
        row.sandbox_handle, row.sandbox_slept_at = None, None
        if row.state is CodingSessionState.WARM:
            row.state = CodingSessionState.IDLE
        return asleep

    async def _discard(self, handle: dict[str, Any] | None) -> None:
        if handle is None:
            return
        try:
            await self.jobs.enqueue("discard_coding_sandbox", handle=handle)
        except Exception:  # the worker's sweep deletes what nothing refers to
            logger.warning("couldn't queue deleting a coding sandbox", exc_info=True)

    async def update_session(self, access: ProjectAccess, session_id: uuid.UUID, data: CodingSessionUpdate) -> None:
        """Rename, pin, or archive a session. Whoever started it, or owners and admins."""
        row = await self._own_session(access, session_id)
        now = datetime.now(UTC)
        if data.title is not None:
            row.title = data.title.strip() or None
        if data.pinned is not None:
            row.pinned_at = now if data.pinned else None
        if data.archived is not None:
            row.archived_at = now if data.archived else None
        await self.session.commit()

    async def delete_session(self, access: ProjectAccess, session_id: uuid.UUID, storage: BlobStorage | None) -> None:
        """Delete a session: its turns, their events and screenshots, and its saved transcript. Its
        branch and PR stay on GitHub, and the audit log keeps what happened. Whoever started it, or
        owners and admins; not while a turn waits or works."""
        row = await self._own_session(access, session_id)
        turns = await self._turns(access, session_id)
        if any(t.status in ACTIVE for t in turns):
            raise CodingBusy("A turn is waiting or working: stop it first")
        keys = [s["key"] for t in turns for s in (t.screenshots or [])] + ([row.transcript_key] if row.transcript_key else [])
        if keys and storage is None:
            raise StorageUnavailable("File storage isn't configured, so its files can't be deleted")
        self._audit(access.project, access, "coding.session_deleted", turns[-1])
        await self.session.refresh(row, with_for_update=True)  # as the worker last left it
        asleep = self._let_sandbox_go(row)
        for turn in turns:
            await self.session.delete(turn)
        await self.session.delete(row)
        await self.session.commit()
        await self._discard(asleep)
        for key in keys:  # after the commit: a file left behind is harmless, a session pointing at a gone one isn't
            try:
                await storage.delete(key)  # type: ignore[union-attr]
            except Exception:
                logger.warning("couldn't delete a coding session's file", exc_info=True)

    async def _own_session(self, access: ProjectAccess, session_id: uuid.UUID) -> CodingSession:
        turns = await self._turns(access, session_id)
        if not self._can_stop(turns[0], access):
            raise Forbidden("Only whoever started the session, or owners and admins, can change it")
        row = await self.session.get(CodingSession, session_id)
        if row is None or row.workspace_id != access.project.workspace_id:
            raise NotFound("Coding session not found")
        return row

    async def screenshot(self, access: ProjectAccess, run_id: uuid.UUID, index: int, storage: BlobStorage) -> tuple[bytes, str]:
        """One of the screenshots the agent's browser captured in a turn: its bytes and type."""
        run = await self._get(access, run_id)
        shots = list(run.screenshots or [])
        if not 0 <= index < len(shots):
            raise NotFound("Screenshot not found")
        return await storage.get(shots[index]["key"]), shots[index]["content_type"]

    async def session_turns(self, access: ProjectAccess, session_id: uuid.UUID) -> list[CodingRunRead]:
        """A session's turns, first to latest."""
        return [self._read(run, access) for run in await self._turns(access, session_id)]

    async def sessions(self, member: Membership, archived: bool | None = False) -> list[CodingSessionRead]:
        """The workspace's coding sessions across the projects you can see, latest activity first."""
        rows = (await self.session.execute(
            select(CodingRun, Project.key, Project.name, Issue.title)
            .join(Project, Project.id == CodingRun.project_id)
            .outerjoin(Issue, Issue.id == CodingRun.issue_id)
            .where(CodingRun.workspace_id == member.workspace_id, Project.workspace_id == member.workspace_id,
                   visible_to(member.user_id, member.role),
                   CodingRun.session_id.in_(select(CodingRun.session_id).where(
                       CodingRun.workspace_id == member.workspace_id, visible_runs(member))))
            .order_by(CodingRun.created_at.desc())
            .limit(MAX_SESSION_RUNS)
        )).all()
        sessions: dict[uuid.UUID, CodingSessionRead] = {}
        rows_by_id = {
            r.id: r for r in await self.session.scalars(select(CodingSession).where(
                CodingSession.workspace_id == member.workspace_id, CodingSession.id.in_({r[0].session_id for r in rows})
            ))
        }
        for run, project_key, project_name, issue_title in rows:  # newest first: the first seen is the latest turn
            found = sessions.get(run.session_id)
            if found is None:
                sessions[run.session_id] = CodingSessionRead(
                    session_id=run.session_id, project_id=run.project_id, project_key=project_key,
                    project_name=project_name, issue_key=run.issue_key, issue_title=issue_title or run.task_title or run.issue_key, agent=run.agent,
                    status=run.status, draft_workspace=run.draft_workspace, turns=run.turn, branch=run.branch, pr_number=run.pr_number,
                    pr_url=run.pr_url, pr_state=run.pr_state, started_at=run.created_at, location=run.location,
                    updated_at=run.finished_at or run.started_at or run.created_at,
                )
            else:
                found.started_at = run.created_at
            # Its conversation, for whoever's it is (conversations are private: nobody else gets its id).
            if run.thread_id is not None and run.requested_by_id == member.user_id:
                sessions[run.session_id].thread_id = run.thread_id
        for sid, read in sessions.items():
            row = rows_by_id.get(sid)
            if row is not None:
                read.state, read.pinned, read.archived = row.state, row.pinned_at is not None, row.archived_at is not None
                read.sandbox = "warm" if row.state is CodingSessionState.WARM else "asleep" if row.sandbox_handle else None
                read.title = row.title or read.issue_title
            else:
                read.title = read.issue_title
        shown = [s for s in sessions.values() if s.archived == archived] if archived is not None else list(sessions.values())
        # Pinned first, then the latest activity.
        return sorted(shown, key=lambda s: (s.pinned, s.updated_at), reverse=True)

    # -- helpers -------------------------------------------------------------------------

    async def _repo(self, project: Project, *, for_update: bool = False) -> ConnectedRepo | None:
        query = select(ConnectedRepo).where(ConnectedRepo.project_id == project.id,
                                            ConnectedRepo.workspace_id == project.workspace_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self.session.scalar(query)

    async def _turns(self, access: ProjectAccess, session_id: uuid.UUID) -> list[CodingRun]:
        """A session's turns, when you may see it (any of its turns: see `_sees`)."""
        turns = list(await self.session.scalars(
            select(CodingRun).where(CodingRun.project_id == access.project.id, CodingRun.session_id == session_id)
            .order_by(CodingRun.turn).execution_options(populate_existing=True)
        ))
        if not turns or not any(_sees(t, access.member) for t in turns):
            raise NotFound("Coding session not found")
        return turns

    async def _get(self, access: ProjectAccess, run_id: uuid.UUID, *, for_update: bool = False) -> CodingRun:
        query = select(CodingRun).where(CodingRun.project_id == access.project.id, CodingRun.id == run_id)
        if for_update:
            query = query.with_for_update()
        run = await self.session.scalar(query.execution_options(populate_existing=True))
        if run is None or not _sees(run, access.member):
            raise NotFound("Coding run not found")
        return run

    @staticmethod
    def _can_stop(run: CodingRun, access: ProjectAccess) -> bool:
        return run.requested_by_id == access.member.user_id or can(access.member, Permission.MANAGE_PROJECTS)

    def _read(self, run: CodingRun, access: ProjectAccess) -> CodingRunRead:
        from .capabilities import describe, skills

        capabilities = describe(run, self.settings)
        usage = can(access.member, Permission.VIEW_USAGE)
        questions = questions_in(run.summary) if run.status not in ACTIVE and run.work_mode != "plan" else []
        return CodingRunRead(
            environment_image_id=run.environment_image_id,
            id=run.id, project_id=run.project_id, issue_key=run.issue_key, agent=run.agent, model=run.model, effort=run.effort,
            session_id=run.session_id, turn=run.turn, origin=run.origin, pr_state=run.pr_state,
            status=run.status, draft_workspace=run.draft_workspace, brief=run.brief, note=run.note, repo_full_name=run.repo_full_name,
            base_branch=run.base_branch, base_sha=run.base_sha, branch=run.branch, commit_sha=run.commit_sha,
            pr_number=run.pr_number, pr_url=run.pr_url, files_changed=list(run.files_changed or []),
            ci_sensitive=guard.ci_sensitive([f["path"] for f in run.files_changed or [] if f.get("path")]),
            screenshots=[
                CodingScreenshot(index=i, name=s["name"], size=s["size"], content_type=s["content_type"])
                for i, s in enumerate(run.screenshots or [])
            ],
            events=[CodingEvent.model_validate(e) for e in run.events or []], event_count=run.event_count,
            summary=run.summary, error=run.error,
            input_tokens=run.input_tokens if usage else None, output_tokens=run.output_tokens if usage else None,
            cost_usd=run.cost_usd if usage else None, requested_by_id=run.requested_by_id,
            decided_by_id=run.decided_by_id, decision_reason=run.decision_reason, review_run_id=run.review_run_id,
            review_thread_id=run.review_thread_id, review_posted_url=_posted(run.review_posted_url),
            ci_state=run.ci_state if run.ci_state in ("passed", "failed") else None,  # type: ignore[arg-type]
            ci_review_run_id=run.ci_review_run_id, ci_review_posted_url=_posted(run.ci_review_posted_url),
            created_at=run.created_at, decided_at=run.decided_at, started_at=run.started_at,
            finished_at=run.finished_at,
            can_decide=run.status in WAITING and can_approve_run(access.member, run.requested_by_id),
            can_revert=run.status is CodingRunStatus.PR_OPENED and run.commit_sha is not None
            and run.pr_state not in (PrState.MERGED, PrState.CLOSED) and run.requested_by_id == access.member.user_id
            and can(access.member, Permission.INSTRUCT_CODING_AGENT),
            accepted_by_id=run.accepted_by_id, accepted_at=run.accepted_at, revert_of=run.revert_of,
            location=run.location, runner_name=run.runner_name, runner_id=run.runner_id,
            worktree=run.worktree if run.requested_by_id == access.member.user_id else None,
            can_stop=run.status in ACTIVE and run.status is not CodingRunStatus.RECOVERY_REQUIRED
            and self._can_stop(run, access),
            can_recover=run.status is CodingRunStatus.RECOVERY_REQUIRED and self._can_stop(run, access),
            questions=questions,
            accepts_steering=accepts_steering(run) and run.requested_by_id == access.member.user_id
            and can(access.member, Permission.INSTRUCT_CODING_AGENT),
            work_mode=run.work_mode, plan_result=run.plan_result,
            capabilities=capabilities, skills=skills(run.skill_snapshot, capabilities),
            tasks=[{"key": key, "status": item.get("status", "queued"), "attempt": item.get("attempt", 0),
                    "owned_paths": item.get("owned_paths", []), "checks": item.get("checks", []),
                    "usage": item.get("usage", {}) if usage else {}}
                   for key, item in (run.task_records or {}).items()],
            thread_id=run.thread_id, plan_id=run.plan_id, approval_mode=run.approval_mode or "manual",
            origin_run_id=run.origin_run_id if run.requested_by_id == access.member.user_id else None,
            spawn_context_refs=list(run.spawn_context_refs or []),
            escalation=escalation_for(run, questions=questions),
        )

    def _audit(self, project: Project, access: ProjectAccess, action: str, run: CodingRun) -> None:
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=project.id, action=action, target=run.issue_key or str(run.session_id),
            actor_type=AuthorType.USER, actor_user_id=access.member.user_id,
            instructed_by_id=run.requested_by_id, approved_by_id=run.decided_by_id,
            details={"run_id": str(run.id), "agent": run.agent.value, "reason": run.decision_reason,
                     "approval_mode": run.approval_mode or "manual"},
        )


def _posted(url: str | None) -> str | None:
    """A review's page on GitHub; nothing while it's still being posted."""
    return url if url and url.startswith("http") else None
