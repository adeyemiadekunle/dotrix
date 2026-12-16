from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from uuid_utils.compat import uuid7

from dotrix_backend.core.errors import Conflict, Forbidden, NotFound
from dotrix_backend.core.events import scaffold_project
from dotrix_backend.core.settings import Settings
from dotrix_backend.core.types import AuthorType
from dotrix_backend.db.base import Base
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.identity.auth.models import User
from dotrix_backend.modules.identity.auth.repository import UserRepository
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role, WorkspaceKind
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository
from dotrix_backend.modules.workspace.workspaces.storage import ensure_room, project_bytes
from dotrix_engine.layout import skeleton

from .models import Project, ProjectAccessLevel, ProjectMember, ProjectStar
from .repository import ProjectRepository, visible_to
from .schemas import ProjectCreate, ProjectMemberRead, ProjectRead, ProjectUpdate

_ACTIVE_AGENT_RUN_STATUSES = (
    "queued",
    "running",
    "awaiting_approval",
    "waiting_children",
    "waiting_dependency",
)
_ACTIVE_CODING_RUN_STATUSES = (
    "queued",
    "awaiting_approval",
    "running",
    "changes_ready",
    "recovery_required",
)


class KeyTaken(Conflict):
    code = "key_taken"


class RepoTaken(Conflict):
    code = "repo_taken"


# Everything a project owns that carries its workspace, moved with it. Audit events stay: each
# workspace's log keeps what happened while the project was there. The web page cache stays
# too: it belongs to the workspace, not the project.
_PROJECT_TABLE_NAMES = (
    "knowledge_files",
    "knowledge_versions",
    "issues",
    "agent_runs",
    "agent_approvals",
    "agent_run_outputs",
    "research_sources",
    "documents",
    "knowledge_chunks",
    "project_members",
    "issue_attachments",
    "repo_snapshots",
    "repo_baseline_reviews",
    "chat_publications",
    "github_imported_issues",
)


def _table(name: str):
    return Base.metadata.tables.get(name)


class ProjectService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.projects = ProjectRepository(session)

    async def create(
        self,
        workspace_id: uuid.UUID,
        user: User,
        data: ProjectCreate,
        *,
        default_model: str,
        unified_conversation: bool = False,
    ) -> ProjectRead:
        """Create the project and its `.dotrix/` skeleton (agent rules included) in one go."""
        if await self.projects.key_exists(workspace_id, data.key):
            raise KeyTaken(f"This workspace already has a project with key {data.key}")
        if data.repo_url and (existing := await self.projects.list(workspace_id, repo_url=data.repo_url)):
            raise RepoTaken(
                f"{existing[0].key} already uses {data.repo_url}; link to it instead of creating another"
            )
        project = Project(
            workspace_id=workspace_id,
            key=data.key,
            name=data.name,
            description=data.description,
            source=data.source,
            repo_url=data.repo_url,
            model=data.model or default_model,
            access=data.access,
            icon=data.icon,
            color=data.color,
            unified_conversation=unified_conversation,
            created_by_id=user.id,
        )
        self.projects.add(project)
        try:
            await self.session.flush()
        except IntegrityError as exc:  # concurrent create with the same key
            raise KeyTaken(f"This workspace already has a project with key {data.key}") from exc
        await scaffold_project(self.session, project, skeleton(data.name, data.description, readme=data.readme))
        await self.session.commit()
        await self.session.refresh(project)  # scaffolding bumped the revision (and updated_at)
        return ProjectRead.model_validate(project)

    async def list(self, member: Membership, *, repo_url: str | None = None) -> list[ProjectRead]:
        projects = await self.projects.list(member.workspace_id, repo_url=repo_url, member=member)
        return [ProjectRead.model_validate(p) for p in projects]

    async def update(self, project: Project, data: ProjectUpdate, actor: Membership) -> ProjectRead:
        model_changes = {}
        for name in ("model", "specialist_model", "automatic_model_routing"):
            if name in data.model_fields_set:
                before, after = getattr(project, name), getattr(data, name)
                # Null keeps the model and routing toggle unchanged; it clears optional defaults.
                if before != after and (name not in ("model", "automatic_model_routing") or after is not None):
                    model_changes[name] = {"from": before, "to": after}
        if model_changes:
            self._audit(actor, project, "project.agent_model_settings_changed", changes=model_changes)
        if data.access is not None and data.access is not project.access:
            self._audit(actor, project, "project.access_changed", **{"from": project.access.value, "to": data.access.value})
            project.access = data.access
            if data.access is ProjectAccessLevel.RESTRICTED:
                await self._drop_people_who_cant_see(project, project.workspace_id, actor)
        if data.name is not None:
            project.name = data.name
        if data.description is not None:
            project.description = data.description
        if data.model is not None:
            project.model = data.model
        if data.automatic_model_routing is not None:
            project.automatic_model_routing = data.automatic_model_routing
        if "specialist_model" in data.model_fields_set:
            project.specialist_model = data.specialist_model
        if "health" in data.model_fields_set:
            project.health = data.health
        if "target_date" in data.model_fields_set:
            project.target_date = data.target_date
        if data.status is not None:
            project.status = data.status
        if "icon" in data.model_fields_set:
            project.icon = data.icon
        if "color" in data.model_fields_set:
            project.color = data.color
        if data.archived is not None and data.archived != (project.archived_at is not None):
            project.archived_at = datetime.now(UTC) if data.archived else None
            self._audit(actor, project, "project.archived" if data.archived else "project.restored")
        if data.unified_conversation is not None and data.unified_conversation != project.unified_conversation:
            project.unified_conversation = data.unified_conversation
            self._audit(
                actor,
                project,
                "project.unified_conversation_changed",
                **{"from": not data.unified_conversation, "to": data.unified_conversation},
            )
        if "repo_url" in data.model_fields_set and data.repo_url != project.repo_url:
            if data.repo_url and (
                taken := [p for p in await self.projects.list(project.workspace_id, repo_url=data.repo_url)
                          if p.id != project.id]
            ):
                raise RepoTaken(f"{taken[0].key} already uses {data.repo_url}")
            project.repo_url = data.repo_url
        await self.session.commit()
        await self.session.refresh(project)  # updated_at is set by the database
        return ProjectRead.model_validate(project)

    async def delete(self, project: Project, actor: Membership) -> list[str]:
        """Delete a project and everything in it (issues, knowledge, documents, runs). Not while an
        agent run is working or waiting. Its audit history stays, recorded in the workspace.
        Returns the storage keys of its files, to delete once this is committed."""
        agent_runs = _table("agent_runs")
        if agent_runs is not None:
            active = await self.session.scalar(
                select(agent_runs.c.id)
                .where(agent_runs.c.project_id == project.id, agent_runs.c.status.in_(_ACTIVE_AGENT_RUN_STATUSES))
                .limit(1)
            )
            if active is not None:
                raise Conflict("An agent run is still working or waiting for approval; stop it or decide it first")
        coding_runs = _table("coding_runs")
        if coding_runs is not None:
            active_coding = await self.session.scalar(
                select(coding_runs.c.id)
                .where(
                    coding_runs.c.project_id == project.id,
                    coding_runs.c.status.in_(_ACTIVE_CODING_RUN_STATUSES),
                )
                .limit(1)
            )
            if active_coding is not None:
                raise Conflict("A coding run is still active or waiting for approval; stop or decide it first")
        documents = _table("documents")
        issue_attachments = _table("issue_attachments")
        keys = [
            *(
                await self.session.scalars(select(documents.c.storage_key).where(documents.c.project_id == project.id))
                if documents is not None
                else ()
            ),
            *(
                await self.session.scalars(
                    select(issue_attachments.c.storage_key).where(issue_attachments.c.project_id == project.id)
                )
                if issue_attachments is not None
                else ()
            ),
        ]
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=None, action="project.deleted", target=project.key,
            actor_type=AuthorType.USER, actor_user_id=actor.user_id,
            details={"project_id": str(project.id), "name": project.name},
        )
        await self.session.delete(project)
        await self.session.commit()
        return keys

    # -- stars (per person) --------------------------------------------------------------

    async def starred(self, member: Membership) -> list[uuid.UUID]:
        """The projects this person starred here, among those they can still see."""
        ids = await self.session.scalars(
            select(ProjectStar.project_id)
            .join(Project, Project.id == ProjectStar.project_id)
            .where(
                ProjectStar.workspace_id == member.workspace_id,
                ProjectStar.user_id == member.user_id,
                visible_to(member.user_id, member.role),
            )
            .order_by(ProjectStar.created_at)
        )
        return list(ids)

    async def star(self, project: Project, member: Membership, starred: bool) -> None:
        existing = await self.session.scalar(
            select(ProjectStar).where(ProjectStar.project_id == project.id, ProjectStar.user_id == member.user_id)
        )
        if starred and existing is None:
            self.session.add(ProjectStar(workspace_id=project.workspace_id, project_id=project.id, user_id=member.user_id))
        elif not starred and existing is not None:
            await self.session.delete(existing)
        await self.session.commit()

    async def move(
        self,
        project: Project,
        actor: Membership,
        target_id: uuid.UUID,
        *,
        teams: bool = True,
        settings: Settings,
    ) -> ProjectRead:
        """Move a project, with everything in it, to another workspace where you can set up
        projects (owners and admins in both). Its key and repo must be free there, and no agent
        run may be working or waiting on an approval. Not into a Team workspace while they're off."""
        target = await MembershipRepository(self.session).get(target_id, actor.user_id)
        if target is None or not teams and target.workspace.kind is not WorkspaceKind.PERSONAL:
            raise NotFound("Workspace not found")
        if not can(target, Permission.MANAGE_PROJECTS):
            raise Forbidden(f"Your role there ({target.role}) can't add projects")
        source_id = project.workspace_id
        if target_id == source_id:
            raise Conflict("The project is already in that workspace")
        project = await self.projects.get(source_id, project.id, for_update=True)
        assert project is not None  # the route found it
        if await self.projects.key_exists(target_id, project.key):
            raise KeyTaken(f"{target.workspace.name} already has a project with key {project.key}")
        if project.repo_url and await self.projects.list(target_id, repo_url=project.repo_url):
            raise RepoTaken(f"{target.workspace.name} already has a project for {project.repo_url}")
        agent_runs = _table("agent_runs")
        if agent_runs is not None:
            active = await self.session.scalar(
                select(agent_runs.c.id)
                .where(agent_runs.c.project_id == project.id, agent_runs.c.status.in_(_ACTIVE_AGENT_RUN_STATUSES))
                .limit(1)
            )
            if active is not None:
                raise Conflict("An agent run is still working or waiting for approval; stop it or decide it first")
        coding_runs = _table("coding_runs")
        if coding_runs is not None:
            active_coding = await self.session.scalar(
                select(coding_runs.c.id)
                .where(
                    coding_runs.c.project_id == project.id,
                    coding_runs.c.status.in_(_ACTIVE_CODING_RUN_STATUSES),
                )
                .limit(1)
            )
            if active_coding is not None:
                raise Conflict("A coding run is still active or waiting for approval; stop or decide it first")
        # Its uploads must fit in the other workspace's storage limit.
        await ensure_room(self.session, target_id, settings, await project_bytes(self.session, project.id))

        # Its repo was reached through this workspace's GitHub installation: connect it again there.
        if (connected_repos := _table("connected_repos")) is not None:
            await self.session.execute(delete(connected_repos).where(connected_repos.c.project_id == project.id))
        # Stars are per workspace (a sidebar's order there); people star it again where it went.
        await self.session.execute(delete(ProjectStar).where(ProjectStar.project_id == project.id))
        issues = _table("issues")
        issue_stars = _table("issue_stars")
        if issues is not None and issue_stars is not None:
            moving = select(issues.c.id).where(issues.c.project_id == project.id).scalar_subquery()
            await self.session.execute(delete(issue_stars).where(issue_stars.c.issue_id.in_(moving)))
        for table_name in _PROJECT_TABLE_NAMES:
            if (table := _table(table_name)) is not None:
                await self.session.execute(
                    update(table).where(table.c.project_id == project.id).values(workspace_id=target_id)
                )
        issue_events = _table("issue_events")
        if issues is not None and issue_events is not None:
            issue_ids = select(issues.c.id).where(issues.c.project_id == project.id).scalar_subquery()
            await self.session.execute(
                update(issue_events).where(issue_events.c.issue_id.in_(issue_ids)).values(workspace_id=target_id)
            )
        repo_snapshots = _table("repo_snapshots")
        repo_paths = _table("repo_paths")
        if repo_snapshots is not None and repo_paths is not None:
            snapshots = select(repo_snapshots.c.id).where(repo_snapshots.c.project_id == project.id).scalar_subquery()
            await self.session.execute(
                update(repo_paths).where(repo_paths.c.snapshot_id.in_(snapshots)).values(workspace_id=target_id)
            )
        project.workspace_id = target_id
        # Only people in the new workspace stay on a restricted project's list.
        await self.session.execute(
            delete(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id.not_in(select(Membership.user_id).where(Membership.workspace_id == target_id)),
            )
        )
        unassigned, unwatched = await self._drop_people_who_cant_see(
            project, target_id, actor, drop_agent_assignees=target.workspace.kind is WorkspaceKind.TEAM,
        )
        audit = AuditLog(self.session)
        for workspace_id, direction, other in (
            (source_id, "project.moved_out", target_id), (target_id, "project.moved_in", source_id)
        ):
            audit.record(
                workspace_id=workspace_id, project_id=project.id, action=direction, target=project.key,
                actor_type=AuthorType.USER, actor_user_id=actor.user_id,
                details={
                    "from": str(source_id), "to": str(target_id), "other_workspace": str(other),
                    "unassigned": unassigned, "watchers_removed": unwatched,
                },
            )
        await self.session.commit()
        await self.session.refresh(project)
        return ProjectRead.model_validate(project)

    async def _drop_people_who_cant_see(
        self, project: Project, workspace_id: uuid.UUID, actor: Membership, *, drop_agent_assignees: bool = False,
    ) -> tuple[int, int]:
        """Clear assignments and watches for people who lose access to the project.
        A move into Team also clears agent assignees. Each unassignment is logged.
        Returns (unassigned, watchers removed)."""
        issues_tbl = _table("issues")
        if issues_tbl is None:
            return 0, 0
        who = select(Membership.user_id).where(Membership.workspace_id == workspace_id, Membership.role != Role.GUEST)
        if project.access is ProjectAccessLevel.RESTRICTED:
            added = select(ProjectMember.user_id).where(ProjectMember.project_id == project.id)
            who = who.where(or_(Membership.role.in_((Role.OWNER, Role.ADMIN)), Membership.user_id.in_(added)))
        can_see = who.scalar_subquery()
        issues_subq = select(issues_tbl.c.id).where(issues_tbl.c.project_id == project.id).scalar_subquery()

        unavailable_assignee = issues_tbl.c.assignee_user_id.not_in(can_see)
        if drop_agent_assignees:
            unavailable_assignee = or_(unavailable_assignee, issues_tbl.c.assignee_agent.is_not(None))
        stranded = (
            await self.session.execute(
                select(issues_tbl.c.id, issues_tbl.c.assignee_agent, issues_tbl.c.assignee_user_id).where(
                    issues_tbl.c.project_id == project.id,
                    unavailable_assignee,
                )
            )
        ).all()
        now = datetime.now(UTC)
        issue_events = _table("issue_events")
        for row in stranded:
            field = "assignee_agent" if row.assignee_agent is not None else "assignee_user_id"
            old_value = row.assignee_agent if field == "assignee_agent" else row.assignee_user_id
            if issue_events is not None:
                await self.session.execute(
                    insert(issue_events).values(
                        id=uuid7(),
                        workspace_id=workspace_id,
                        issue_id=row.id,
                        kind="updated",
                        author_user_id=actor.user_id,
                        changes={field: [str(old_value), None]},
                        created_at=now,
                        reactions={},
                    )
                )
            await self.session.execute(
                update(issues_tbl).where(issues_tbl.c.id == row.id).values(**{field: None, "updated_at": now})
            )
        issue_watchers = _table("issue_watchers")
        watchers_count = 0
        if issue_watchers is not None:
            watchers = await self.session.execute(
                delete(issue_watchers).where(
                    issue_watchers.c.issue_id.in_(issues_subq),
                    issue_watchers.c.user_id.not_in(can_see),
                )
            )
            watchers_count = watchers.rowcount or 0
        return len(stranded), watchers_count

    # -- who can see a project -------------------------------------------------------------

    async def members(self, project: Project) -> list[ProjectMemberRead]:
        """Everyone who can see the project, and why: their role (owners and admins), the
        workspace (an open project), or being added to it (a restricted one)."""
        rows = await MembershipRepository(self.session).list_with_users(project.workspace_id)
        added = set(
            await self.session.scalars(select(ProjectMember.user_id).where(ProjectMember.project_id == project.id))
        )
        out = []
        for membership, user in rows:
            if membership.role is Role.GUEST:
                continue
            if membership.role in (Role.OWNER, Role.ADMIN):
                via = "role"
            elif project.access is ProjectAccessLevel.WORKSPACE:
                via = "workspace"
            elif membership.user_id in added:
                via = "added"
            else:
                continue
            out.append(
                ProjectMemberRead(
                    user_id=user.id, email=user.email, display_name=user.display_name,
                    role=membership.role, via=via, added=membership.user_id in added,
                )
            )
        return out

    async def add_member(self, project: Project, actor: Membership, user_id: uuid.UUID) -> list[ProjectMemberRead]:
        """Add someone from the workspace (not a guest) to the project's people. It matters once
        the project is restricted; adding them again changes nothing."""
        membership = await MembershipRepository(self.session).get(project.workspace_id, user_id)
        if membership is None:
            raise NotFound("No such person in this workspace")
        if membership.role is Role.GUEST:
            raise Conflict("Guests don't see projects; change their role first")
        exists = await self.session.scalar(
            select(ProjectMember.id).where(ProjectMember.project_id == project.id, ProjectMember.user_id == user_id)
        )
        if exists is None:
            self.session.add(
                ProjectMember(
                    workspace_id=project.workspace_id, project_id=project.id, user_id=user_id,
                    added_by_id=actor.user_id,
                )
            )
            await self._audit_person(actor, project, "project.member_added", user_id)
            await self.session.commit()
        return await self.members(project)

    async def remove_member(self, project: Project, actor: Membership, user_id: uuid.UUID) -> None:
        """Take someone off the project's people. On a restricted project they lose sight of it
        (unless they're an owner or admin), and are unassigned from its issues and stop watching."""
        removed = await self.session.execute(
            delete(ProjectMember).where(ProjectMember.project_id == project.id, ProjectMember.user_id == user_id)
        )
        if not removed.rowcount:
            raise NotFound("That person wasn't added to this project")
        await self._audit_person(actor, project, "project.member_removed", user_id)
        await self._drop_people_who_cant_see(project, project.workspace_id, actor)
        await self.session.commit()

    def _audit(self, actor: Membership, project: Project, action: str, **details: object) -> None:
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=project.id, action=action, target=project.key,
            actor_type=AuthorType.USER, actor_user_id=actor.user_id, details=details,
        )

    async def _audit_person(self, actor: Membership, project: Project, action: str, user_id: uuid.UUID) -> None:
        user = await UserRepository(self.session).get(user_id)
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=project.id, action=action,
            target=user.email if user else str(user_id), actor_type=AuthorType.USER, actor_user_id=actor.user_id,
            details={"user_id": str(user_id), "project": project.key},
        )
