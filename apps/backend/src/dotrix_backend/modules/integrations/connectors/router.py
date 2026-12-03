"""Connecting GitHub: the app's installations in a workspace, and each project's repo."""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from dotrix_backend.api.deps import JobsDep, SessionDep, SettingsDep, require_permission
from dotrix_backend.core.errors import NotFound, Unprocessable
from dotrix_backend.core.openapi import errors
from dotrix_backend.modules.identity.auth.github import GitHubDep
from dotrix_backend.modules.workspace.projects.deps import (
    ProjectAccess,
    ProjectManager,
    ProjectViewer,
    require_project_permission,
)
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import Permission

from . import webhook
from .github_app import GitHubAppDep
from .import_schemas import (
    GitHubImportConfirm,
    GitHubImportPreviewCreate,
    GitHubImportPreviewRead,
    GitHubImportResult,
)
from .issue_import import GitHubIssueImport
from .schemas import (
    ConnectedRepoRead,
    GitHubStatus,
    InstallationAdd,
    InstallationRead,
    RepoConnect,
    RepoCreate,
    RepoOption,
    RepositoryReadiness,
    RepoTemplateRead,
)
from .service import ConnectorService

DELIVERY_ID = re.compile(r"[A-Za-z0-9-]{1,100}")
logger = logging.getLogger(__name__)

Manager = Annotated[Membership, Depends(require_permission(Permission.MANAGE_PROJECTS))]

workspace_router = APIRouter(prefix="/workspaces/{workspace_id}/github", tags=["github"], responses=errors(401, 403, 404))


@workspace_router.get("")
async def get_github_status(member: Manager, session: SessionDep, app: GitHubAppDep) -> GitHubStatus:
    """Whether the GitHub App is set up here, where to install it, and the GitHub accounts it's
    installed on that this workspace uses. Owners and admins."""
    return await ConnectorService(session, app).status(member)


@workspace_router.post("/installations", responses=errors(422, 503))
async def add_github_installation(
    data: InstallationAdd, member: Manager, session: SessionDep, app: GitHubAppDep, oauth: GitHubDep
) -> InstallationRead:
    """Add the app's installation on a GitHub account to this workspace: after installing it
    (GitHub's setup redirect gives `installation_id`), a GitHub sign-in's `code` proves you can
    manage it (403 if GitHub says you can't). Owners and admins."""
    return await ConnectorService(session, app).add_installation(member, data, oauth)


@workspace_router.delete(
    "/installations/{installation_ref}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(503)
)
async def remove_github_installation(
    installation_ref: uuid.UUID, member: Manager, session: SessionDep, app: GitHubAppDep
) -> None:
    """Forget a GitHub account here; its projects' repos are disconnected. The app stays
    installed on GitHub until uninstalled there. Owners and admins."""
    await ConnectorService(session, app).remove_installation(member, installation_ref)


@workspace_router.get("/templates")
async def list_repo_templates(member: Manager) -> list[RepoTemplateRead]:
    """Starter codebase boilerplates available when creating a new repository."""
    from dotrix_engine.boilerplates import BOILERPLATES

    return [
        RepoTemplateRead(
            id=spec.id,
            label=spec.label,
            summary=spec.summary,
            stack=list(spec.stack),
            verify_commands=list(spec.verify_commands),
        )
        for spec in BOILERPLATES
    ]


@workspace_router.get("/repos", responses=errors(503))
async def list_github_repos(member: Manager, session: SessionDep, app: GitHubAppDep) -> list[RepoOption]:
    """Every repo the workspace's installations can see, private ones included, and which
    project uses each. Owners and admins."""
    return await ConnectorService(session, app).repos(member)


@workspace_router.post("/repos", status_code=status.HTTP_201_CREATED, responses=errors(409, 422, 503))
async def create_github_repo(
    data: RepoCreate, member: Manager, session: SessionDep, app: GitHubAppDep
) -> RepoOption:
    """Create a repo on GitHub in an organisation the app is installed on (with a README), ready
    to connect to a project. 403 for a personal account (GitHub doesn't let apps create repos
    there) or when the app lacks the Administration (write) permission; 409 if the name is taken.
    Owners and admins."""
    return await ConnectorService(session, app).create_repo(member, data)


project_router = APIRouter(
    prefix="/workspaces/{workspace_id}/projects/{project_id}/repository", tags=["github"], responses=errors(401, 404)
)


@project_router.get("")
async def get_project_repository(access: ProjectViewer, session: SessionDep, app: GitHubAppDep) -> ConnectedRepoRead | None:
    """The repo the project's code lives in, connected through the GitHub App (null if none)."""
    return await ConnectorService(session, app).connected(access)


@project_router.get("/readiness", responses=errors(403, 503))
async def repository_readiness(access: ProjectViewer, session: SessionDep, app: GitHubAppDep) -> RepositoryReadiness:
    """Check GitHub for a usable default branch before a new coding branch starts. Does not write or run a model."""
    return await ConnectorService(session, app).readiness(access.project)


@project_router.put("", responses=errors(403, 409, 422, 503))
async def connect_project_repository(
    data: RepoConnect, access: ProjectManager, session: SessionDep, app: GitHubAppDep, jobs: JobsDep
) -> ConnectedRepoRead:
    """Connect the project to a repo one of the workspace's installations can see (replacing
    any it had); its repo address follows, and its code is checked out for agents to read. 409
    if another project here uses it. Owners and admins."""
    connected = await ConnectorService(session, app).connect(access, data)
    await jobs.enqueue("sync_repository", project_id=str(access.project.id))
    return await ConnectorService(session, app).connected(access) or connected


@project_router.post("/sync", status_code=status.HTTP_202_ACCEPTED, responses=errors(403))
async def sync_project_repository(
    access: ProjectManager, session: SessionDep, app: GitHubAppDep, jobs: JobsDep
) -> ConnectedRepoRead:
    """Check the project's code out afresh for agents (it also happens after each push, and
    when a run finds it stale); the result shows in `checkout_sha` / `checkout_error`. 404
    without a connected repo. Owners and admins."""
    connected = await ConnectorService(session, app).connected(access)
    if connected is None:
        raise NotFound("This project has no connected repo")
    await jobs.enqueue("sync_repository", project_id=str(access.project.id))
    return await ConnectorService(session, app).connected(access) or connected


@project_router.delete("", status_code=status.HTTP_204_NO_CONTENT, responses=errors(403))
async def disconnect_project_repository(access: ProjectManager, session: SessionDep, app: GitHubAppDep) -> None:
    """Stop reaching the project's repo through the app (its address stays). Owners and admins."""
    await ConnectorService(session, app).disconnect(access)


webhook_router = APIRouter(prefix="/github", tags=["github"])


@webhook_router.post("/webhook", status_code=status.HTTP_202_ACCEPTED, responses=errors(401, 422, 503))
async def github_webhook(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    jobs: JobsDep,
    x_github_event: Annotated[str, Header()] = "",
    x_hub_signature_256: Annotated[str | None, Header()] = None,
    x_github_delivery: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """GitHub's deliveries for the app (pushes, installs and uninstalls, repos added or
    removed), signed with the webhook secret. Not for people: GitHub calls it. A delivery
    already applied (the same X-GitHub-Delivery) is skipped."""
    body = await request.body()
    webhook.verify_signature(settings, body, x_hub_signature_256)
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise Unprocessable("The delivery isn't JSON") from exc
    if x_github_delivery is not None and not DELIVERY_ID.fullmatch(x_github_delivery):
        raise Unprocessable("X-GitHub-Delivery isn't a delivery id")
    if x_github_delivery is None and settings.is_deployed:
        raise Unprocessable("X-GitHub-Delivery is missing")
    if x_github_delivery and not await webhook.first_delivery(session, x_github_delivery, x_github_event):
        if await webhook.enqueue_pending(session, jobs, x_github_delivery):  # its jobs weren't queued the first time
            logger.info("github webhook %s: delivery %s resumed", x_github_event, x_github_delivery)
            return {"result": "resumed"}
        logger.info("github webhook %s: delivery %s already applied", x_github_event, x_github_delivery)
        return {"result": "duplicate"}
    done, follow_ups = await webhook.handle(session, x_github_event, payload, settings)
    if x_github_delivery:  # kept with the delivery's record, so a failed queueing is finished later
        await webhook.record_follow_ups(session, x_github_delivery, follow_ups)
    await session.commit()  # the delivery's record, when handling changed nothing
    logger.info("github webhook %s: %s", x_github_event, done)
    if x_github_delivery and follow_ups:
        await webhook.enqueue_pending(session, jobs, x_github_delivery)  # checkouts behind a push; Juno's look at a failed CI
    else:
        for name, kwargs in follow_ups:  # no delivery id (development only): nothing to keep them with
            await jobs.enqueue(name, **kwargs)
    return {"result": done}


IssueImporter = Annotated[ProjectAccess, Depends(require_project_permission(Permission.EDIT_ISSUES))]


@project_router.post("/issues/preview", responses=errors(403, 409, 422, 503))
async def preview_github_issue_import(
    data: GitHubImportPreviewCreate, access: IssueImporter, session: SessionDep, app: GitHubAppDep,
) -> GitHubImportPreviewRead:
    """Preview a bounded GitHub Issues page and explicit one-time mappings; pull requests are excluded."""
    return await GitHubIssueImport(session, app).preview(access, data)


@project_router.post("/issues/import", responses=errors(403, 409, 422, 503))
async def confirm_github_issue_import(
    data: GitHubImportConfirm, access: IssueImporter, session: SessionDep, app: GitHubAppDep,
) -> GitHubImportResult:
    """Import reviewed selected issues atomically, preserving existing work on retries. No ongoing sync."""
    return await GitHubIssueImport(session, app).confirm(access, data)
