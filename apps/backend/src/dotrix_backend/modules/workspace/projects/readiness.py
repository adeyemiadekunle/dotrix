"""Saved project evidence and private next-step guidance; no external calls or writes."""
import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.events import load_baseline_state
from dotrix_backend.core.model_providers import available_models
from dotrix_backend.core.settings import Settings
from dotrix_backend.core.types import AuthorType
from dotrix_backend.db.base import Base
from dotrix_backend.modules.identity.auth.models import User
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_engine.layout import skeleton

from .deps import ProjectAccess
from .models import ProjectSource

Action = Literal["purpose", "knowledge", "repository", "models", "tasks", "discuss", "plan"]


class ReadinessCheck(BaseModel):
    key: str
    title: str
    state: Literal["ready", "missing", "optional", "review", "unverified", "blocked"]
    detail: str
    action: Action
    allowed: bool = True
    restriction: str | None = None


class ProjectReadiness(BaseModel):
    source: ProjectSource
    checks: list[ReadinessCheck]
    next_action: Action
    next_title: str
    next_detail: str
    next_allowed: bool
    next_restriction: str | None
    model_success_at: datetime | None


async def project_readiness(
    session: AsyncSession, access: ProjectAccess, user: User, settings: Settings, *, secrets_configured: bool,
) -> ProjectReadiness:
    project, member = access.project, access.member
    checks = []

    def add(key, title, state, detail, action, permission=None):
        permitted = permission is None or can(member, permission)
        checks.append(ReadinessCheck(key=key, title=title, state=state, detail=detail, action=action,
            allowed=permitted, restriction=None if permitted else "Your role cannot perform this action. Ask a project owner or admin."))

    purpose = bool(project.description.strip())
    add("purpose", "Project purpose", "ready" if purpose else "missing",
        "A project goal is saved." if purpose else "Capture the problem, intended users and goal; the project name alone is not a brief.",
        "purpose", Permission.MANAGE_PROJECTS)

    knowledge_files = Base.metadata.tables["knowledge_files"]
    knowledge_versions = Base.metadata.tables["knowledge_versions"]
    count = await session.scalar(select(func.count()).select_from(knowledge_files).where(
        knowledge_files.c.workspace_id == project.workspace_id, knowledge_files.c.project_id == project.id,
        knowledge_files.c.deleted.is_(False), func.length(func.trim(knowledge_files.c.content)) > 0,
        knowledge_files.c.content_hash.notin_([hashlib.sha256(content.encode()).hexdigest()
                                               for content in skeleton(project.name, project.description).values()]),
        ~exists(select(knowledge_versions.c.id).where(
            knowledge_versions.c.workspace_id == project.workspace_id, knowledge_versions.c.project_id == project.id,
            knowledge_versions.c.file_id == knowledge_files.c.id, knowledge_versions.c.version == 1,
            knowledge_versions.c.author_type == AuthorType.SYSTEM, knowledge_versions.c.message == "Project created",
            knowledge_versions.c.content_hash == knowledge_files.c.content_hash,
        )),
        (knowledge_files.c.path.startswith("requirements/", autoescape=True)
         | knowledge_files.c.path.startswith("decisions/", autoescape=True)
         | knowledge_files.c.path.startswith("research/", autoescape=True)
         | knowledge_files.c.path.startswith("architecture/", autoescape=True)
         | knowledge_files.c.path.startswith("design/", autoescape=True)
         | knowledge_files.c.path.startswith("docs/wiki/", autoescape=True)
         | knowledge_files.c.path.startswith("docs/normalized/", autoescape=True)
         | knowledge_files.c.path.in_(["project.md", "vision.md", "roadmap.md", "current-state.md"])),
    ))
    add("knowledge", "Project knowledge", "ready" if count else "missing",
        f"{count} saved scope, decision, research or repository documents. Review their relevance before using them."
        if count else "Save useful scope, decisions or research in Knowledge. Default agent guidance does not count as project knowledge.", "knowledge")

    connected_repos = Base.metadata.tables["connected_repos"]
    github_installations = Base.metadata.tables["github_installations"]
    repo_row = (await session.execute(select(
        connected_repos.c.checkout_error, connected_repos.c.checkout_sha, github_installations.c.suspended_at,
    ).join(
        github_installations, github_installations.c.id == connected_repos.c.installation_ref,
    ).where(connected_repos.c.workspace_id == project.workspace_id, connected_repos.c.project_id == project.id,
            github_installations.c.workspace_id == project.workspace_id))).first()
    has_repo = repo_row is not None
    repository_ok = bool(repo_row and not repo_row.suspended_at and not repo_row.checkout_error)
    if repository_ok:
        repository_state = "ready" if repo_row.checkout_sha else "unverified"
        repository_detail = (
            "Repository linked and a checkout was recorded. Kai checks current access before starting."
            if repo_row.checkout_sha else
            "Repository linked. No checkout has been recorded yet. Kai checks live access and the branch before starting."
        )
    elif has_repo:
        repository_state = "blocked"
        if repo_row.suspended_at:
            repository_detail = "Repository linked, but the GitHub App is suspended. Restore the installation before coding."
        elif "couldn't find remote ref" in (repo_row.checkout_error or "").lower():
            repository_detail = (
                "Repository linked, but its configured branch was not found during checkout. "
                "Create an initial commit if the repository is empty, or select an existing default branch on GitHub."
            )
        else:
            repository_detail = "Repository linked, but the last checkout failed. Check the repository and sync again before coding."
    else:
        repository_state = "optional" if project.source == ProjectSource.DOCS_ONLY else "missing"
        repository_detail = (
            "GitHub is optional while exploring an idea or managing tasks. Connect it when code is needed."
            if project.source == ProjectSource.DOCS_ONLY else
            "Connect a GitHub repository before implementation. Planning and task management can continue."
        )
    add("repository", "Repository connection", repository_state, repository_detail, "repository", Permission.MANAGE_PROJECTS)
    baseline = await load_baseline_state(session, project) if has_repo else None
    needs_baseline = project.source == ProjectSource.EXISTING_REPO
    baseline_relevant = bool(has_repo and (needs_baseline or (baseline and baseline.review)))
    add("baseline", "Repository baseline", "ready" if baseline and baseline.current else "review" if baseline_relevant else "optional",
        "A person confirmed the current saved evidence and shared context. Unreported remote changes still need a fresh check."
        if baseline and baseline.current else "Review repository evidence, goals and corrections; stale or changed evidence needs renewed confirmation."
        if baseline_relevant else "A reviewed baseline is useful for existing code. An idea or first implementation can begin with agreed scope.", "knowledge")

    # This evidence is private to the current person, project and current key revision.
    model = user.default_model or project.model
    provider = model.partition(":")[0]
    user_model_keys = Base.metadata.tables["user_model_keys"]
    agent_runs = Base.metadata.tables["agent_runs"]
    key_row = (await session.execute(select(
        user_model_keys.c.credential_saved_at, user_model_keys.c.limit_reached_at,
    ).where(user_model_keys.c.user_id == user.id, user_model_keys.c.provider == provider))).first()
    available = bool(key_row and secrets_configured and model in available_models(settings, model, connected={provider}))
    success = None
    observed_model = None
    if available and key_row is not None:
        # FX may report token usage without a call count. A nonempty completed reply with
        # positive provider output tokens is still saved evidence for the current credential.
        call = (await session.execute(select(agent_runs.c.model, agent_runs.c.finished_at).where(
            agent_runs.c.workspace_id == project.workspace_id, agent_runs.c.project_id == project.id,
            agent_runs.c.requested_by_id == user.id, agent_runs.c.model.startswith(f"{provider}:", autoescape=True),
            agent_runs.c.status == "completed", agent_runs.c.kind == "chat", agent_runs.c.source == "user",
            agent_runs.c.parent_run_id.is_(None), agent_runs.c.finished_at.is_not(None),
            agent_runs.c.created_at >= key_row.credential_saved_at,
            agent_runs.c.input_tokens + agent_runs.c.output_tokens > 0,
            or_(agent_runs.c.model_calls > 0, and_(
                agent_runs.c.chat_runtime == "fx", agent_runs.c.output_tokens > 0,
                func.length(func.trim(agent_runs.c.reply)) > 0,
            )),
        ).order_by(case((agent_runs.c.model == model, 0), else_=1), agent_runs.c.finished_at.desc()).limit(1))).first()
        if call:
            observed_model, success = call
    model_usable = available and not key_row.limit_reached_at
    model_state = "blocked" if key_row and not model_usable else "ready" if success else "unverified" if available else "missing"
    if key_row and key_row.limit_reached_at:
        model_detail = "A provider limit is recorded. Review your personal model settings before using agents."
    elif not available:
        model_detail = "The default model has no usable personal connection here. Task and knowledge work do not require a model key."
    elif observed_model == model:
        model_detail = "A successful chat with the current key and default model is recorded. This is not a live check."
    elif observed_model:
        model_detail = f"Your current key worked with {observed_model} in this project. The default model has not been verified here."
    else:
        model_detail = "Your personal connection is saved. No successful call is recorded here yet; you do not need to reconnect it."
    add("model", "Your model access (private)", model_state, f"Default model: {model}. {model_detail}", "models")
    issues = Base.metadata.tables["issues"]
    tasks = await session.scalar(select(func.count()).select_from(issues).where(
        issues.c.workspace_id == project.workspace_id, issues.c.project_id == project.id,
        issues.c.archived_at.is_(None), issues.c.status == "todo",
    ))
    blockers = [
        (not purpose, "add a project goal", "purpose", Permission.MANAGE_PROJECTS),
        (not repository_ok, "fix the repository checkout" if has_repo else "link a repository", "repository", Permission.MANAGE_PROJECTS),
        (not model_usable, "set up usable personal model access", "models", None),
        (not tasks, "move a task to To do", "tasks", Permission.EDIT_ISSUES),
        (needs_baseline and not (baseline and baseline.current), "review the repository baseline", "knowledge", None),
    ]
    pending = [(detail, action, permission) for missing, detail, action, permission in blockers if missing]
    prerequisites = not pending
    if project.source == ProjectSource.DOCS_ONLY and not has_repo:
        add("implementation", "Implementation preparation", "optional",
            "Not needed for planning, chat or task management. Link a repository when you want to start coding.",
            "repository", Permission.MANAGE_PROJECTS)
    elif pending:
        add("implementation", "Implementation preparation", "missing",
            "Still needed for Kai: " + "; ".join(detail for detail, _, _ in pending) + ". Manual project work can continue.",
            pending[0][1], pending[0][2])
    else:
        add("implementation", "Implementation preparation", "ready",
            "A To do task and saved prerequisites are available. Starting Kai still requires live repository checks and the usual approvals.",
            "plan", Permission.INSTRUCT_CODING_AGENT)
    if not purpose:
        action, title, detail = "purpose", "Clarify the project goal", "Save the problem and intended outcome before deciding scope."
    elif needs_baseline and not has_repo:
        action, title, detail = "repository", "Connect the existing repository", "Keep planning or managing tasks while repository access is arranged."
    elif has_repo and not repository_ok:
        action, title, detail = "repository", "Fix the repository checkout", repository_detail
    elif needs_baseline and not (baseline and baseline.current):
        action, title, detail = "knowledge", "Understand and review the repository", "Review cited evidence and shared human context before planning substantial changes."
    elif not count:
        if available and key_row is not None and not key_row.limit_reached_at and can(member, Permission.CHAT):
            action, title, detail = "discuss", "Explore the idea" if project.source == ProjectSource.DOCS_ONLY else "Clarify the project scope", "Open an editable Nova discussion starter. Nothing is sent or implemented automatically."
        else:
            action, title, detail = "knowledge", "Capture the first useful scope", "Write or publish requirements, a decision or research. Chat is optional."
    elif not tasks:
        action, title, detail = "tasks", "Create or review a To do task", "Agree a small task and acceptance criteria. Creating it does not start coding."
    elif project.source == ProjectSource.NEW_REPO and not has_repo:
        action, title, detail = "repository", "Prepare a repository for implementation", "Your saved scope and tasks remain available while GitHub is set up."
    elif prerequisites and can(member, Permission.INSTRUCT_CODING_AGENT):
        action, title, detail = "plan", "Review the implementation plan", "Open an editable Plan draft. Kai starts only after an explicit implementation request."
    else:
        action, title, detail = "tasks", "Review the next task", "Continue organising scope and acceptance criteria; use your personal model connection when you choose agent work."
    permission = {"purpose": Permission.MANAGE_PROJECTS, "repository": Permission.MANAGE_PROJECTS,
                  "tasks": Permission.EDIT_ISSUES, "plan": Permission.INSTRUCT_CODING_AGENT}.get(action)
    allowed = permission is None or can(member, permission)
    return ProjectReadiness(source=project.source, checks=checks, next_action=action, next_title=title,
        next_detail=detail, next_allowed=allowed,
        next_restriction=None if allowed else "Your role cannot perform this action. Ask a project owner or admin; you can still read project knowledge and tasks.",
        model_success_at=success)
