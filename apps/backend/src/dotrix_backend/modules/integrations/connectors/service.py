"""Connecting a workspace to GitHub (the app's installations) and each project to its repo."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import Conflict, Forbidden, NotFound
from dotrix_backend.core.types import AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.identity.auth.github import GitHubClient
from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.projects.repo_urls import normalize_repo_url
from dotrix_backend.modules.workspace.workspaces.models import Membership

from .github_app import GitHubApp
from .models import ConnectedRepo, GitHubInstallation
from .schemas import (
    ConnectedRepoRead,
    GitHubStatus,
    InstallationAdd,
    InstallationRead,
    RepoConnect,
    RepoCreate,
    RepoOption,
    RepositoryReadiness,
)


class RepoTaken(Conflict):
    code = "repo_taken"


def _now() -> datetime:
    return datetime.now(UTC)


def _installation(row: GitHubInstallation) -> InstallationRead:
    return InstallationRead(
        id=row.id, installation_id=row.installation_id, account_login=row.account_login,
        account_type=row.account_type, suspended=row.suspended_at is not None, created_at=row.created_at,
    )


class ConnectorService:
    def __init__(self, session: AsyncSession, app: GitHubApp) -> None:
        self.session = session
        self.app = app

    # -- the workspace's installations -----------------------------------------------

    async def status(self, member: Membership) -> GitHubStatus:
        rows = await self._installations(member.workspace_id)
        return GitHubStatus(
            configured=self.app.configured,
            install_url=self.app.install_url() if self.app.configured else None,
            installations=[_installation(r) for r in rows],
        )

    async def add_installation(self, member: Membership, data: InstallationAdd, oauth: GitHubClient) -> InstallationRead:
        """Add an installation of the app to this workspace, once GitHub confirms the person can
        manage it. Adding it again refreshes its account details."""
        if data.installation_id not in await oauth.installation_ids(data.code):
            raise Forbidden("GitHub says you can't manage that installation of the app")
        found = await self.app.installation(data.installation_id)
        row = await self.session.scalar(
            select(GitHubInstallation).where(
                GitHubInstallation.workspace_id == member.workspace_id,
                GitHubInstallation.installation_id == found.id,
            )
        )
        if row is None:
            row = GitHubInstallation(
                workspace_id=member.workspace_id, installation_id=found.id, installed_by_id=member.user_id,
                account_login=found.account_login, account_type=found.account_type, created_at=_now(),
            )
            self.session.add(row)
            AuditLog(self.session).record(
                workspace_id=member.workspace_id, action="github.installation_added", target=found.account_login,
                actor_type=AuthorType.USER, actor_user_id=member.user_id,
                details={"installation_id": found.id, "account_type": found.account_type},
            )
        row.account_login, row.account_type = found.account_login, found.account_type
        row.suspended_at = _now() if found.suspended else None
        await self.session.commit()
        return _installation(row)

    async def remove_installation(self, member: Membership, installation_ref: uuid.UUID) -> None:
        """Forget an installation here; its projects' repos are disconnected. (It stays installed
        on GitHub: uninstall it there to take the app's access away.)"""
        row = await self._installation_row(member.workspace_id, installation_ref)
        AuditLog(self.session).record(
            workspace_id=member.workspace_id, action="github.installation_removed", target=row.account_login,
            actor_type=AuthorType.USER, actor_user_id=member.user_id, details={"installation_id": row.installation_id},
        )
        await self.session.delete(row)
        await self.session.commit()

    async def repos(self, member: Membership) -> list[RepoOption]:
        """Every repo the workspace's installations can see, with the project using each."""
        used = {
            repo_id: key
            for repo_id, key in await self.session.execute(
                select(ConnectedRepo.github_repo_id, Project.key)
                .join(Project, Project.id == ConnectedRepo.project_id)
                .where(ConnectedRepo.workspace_id == member.workspace_id)
            )
        }
        options: list[RepoOption] = []
        for row in await self._installations(member.workspace_id):
            if row.suspended_at is not None:
                continue
            try:
                found = await self.app.repositories(row.installation_id)
            except NotFound:  # uninstalled on GitHub since; the webhook will tidy up
                continue
            options += [
                RepoOption(
                    installation_ref=row.id, github_repo_id=r.id, full_name=r.full_name, private=r.private,
                    default_branch=r.default_branch, html_url=r.html_url, project_key=used.get(r.id),
                )
                for r in found
            ]
        return sorted(options, key=lambda o: o.full_name.lower())

    async def create_repo(self, member: Membership, data: RepoCreate) -> RepoOption:
        """A new repo on GitHub, in an organisation the app is installed on (GitHub doesn't let
        an app create repos in a person's own account); then connect it like any other."""
        row = await self._installation_row(member.workspace_id, data.installation_ref)
        if row.account_type != "Organization":
            raise Forbidden(
                f"GitHub lets the app create repositories only in organisations; create it on GitHub under "
                f"{row.account_login}, give the app access to it, then pick it"
            )
        # The setup page may have been open before an installation was suspended,
        # removed or transferred. Do not create under a stale confirmed owner.
        current = await self.app.installation(row.installation_id)
        if row.suspended_at is not None or current.suspended:
            raise Forbidden("This GitHub installation is suspended; restore access before creating a repository")
        if current.account_type != row.account_type or current.account_login.lower() != row.account_login.lower():
            raise Forbidden("The GitHub installation's owner changed; reconnect it before creating a repository")
        repo = await self.app.create_repository(
            row.installation_id, row.account_login, data.name, private=data.private, description=data.description
        )
        seeded_files = 0
        if data.template != "blank":
            from dotrix_engine.boilerplates import BOILERPLATE_MAP, render_boilerplate

            files = render_boilerplate(data.template, name=data.name, description=data.description)
            if files:
                label = BOILERPLATE_MAP[data.template].label
                await self.app.seed_files(
                    row.installation_id,
                    repo.id,
                    repo.full_name,
                    repo.default_branch,
                    files,
                    message=f"chore: initialize {label} boilerplate",
                )
                seeded_files = len(files)
        AuditLog(self.session).record(
            workspace_id=member.workspace_id, action="github.repo_created", target=repo.full_name,
            actor_type=AuthorType.USER, actor_user_id=member.user_id,
            details={"private": repo.private, "template": data.template, "seeded_files": seeded_files},
        )
        await self.session.commit()
        return RepoOption(
            installation_ref=row.id, github_repo_id=repo.id, full_name=repo.full_name, private=repo.private,
            default_branch=repo.default_branch, html_url=repo.html_url, project_key=None,
        )

    # -- a project's repo --------------------------------------------------------------

    async def readiness(self, project: Project, *, branch: str | None = None, check_empty: bool = False) -> RepositoryReadiness:
        row = await self.session.scalar(select(ConnectedRepo).where(
            ConnectedRepo.workspace_id == project.workspace_id, ConnectedRepo.project_id == project.id,
        ))
        if row is None:
            return RepositoryReadiness(ready=False, reason="Connect the project's GitHub repository before starting Kai.")
        installation = await self._installation_row(project.workspace_id, row.installation_ref)
        current = await self.app.installation(installation.installation_id)
        if installation.suspended_at is not None or current.suspended:
            return RepositoryReadiness(ready=False, reason="Restore the suspended GitHub App installation, then check the repository again.")
        return await self.repository_readiness(
            installation.installation_id, row.github_repo_id, branch=branch, check_empty=check_empty,
        )

    async def repository_readiness(
        self, installation_id: int, repo_id: int, *, branch: str | None = None, check_empty: bool = False,
    ) -> RepositoryReadiness:
        """Resolve the base after the caller has authorized the installation and repository."""
        repo = await self.app.repository(installation_id, repo_id)
        if repo.id != repo_id:
            raise NotFound("Repository not found")
        token = await self.app.access_token(installation_id, repository_id=repo_id)
        sha = await self.app.branch_head(repo.full_name, branch or repo.default_branch, token=token)
        return RepositoryReadiness(
            ready=bool(sha), full_name=repo.full_name, default_branch=repo.default_branch, commit_sha=sha,
            empty=bool(check_empty and branch is None and sha is None
                       and not await self.app.has_branches(repo.full_name, token=token)),
            reason=None if sha else (f"Choose an existing branch with a commit in {repo.full_name}." if branch else f"Create an initial commit (for example, a README) on {repo.default_branch} in "
            f"{repo.full_name}, or choose an existing default branch on GitHub, then check again before starting Kai."),
        )

    async def connected(self, access: ProjectAccess) -> ConnectedRepoRead | None:
        row = await self.session.execute(
            select(ConnectedRepo, GitHubInstallation.account_login)
            .join(GitHubInstallation, GitHubInstallation.id == ConnectedRepo.installation_ref)
            .where(ConnectedRepo.project_id == access.project.id, ConnectedRepo.workspace_id == access.project.workspace_id)
            # A sync records its result in another session (a job): read the row afresh.
            .execution_options(populate_existing=True)
        )
        found = row.first()
        if found is None:
            return None
        repo, account = found
        return ConnectedRepoRead(
            full_name=repo.full_name, html_url=repo.html_url, private=repo.private, default_branch=repo.default_branch,
            account_login=account, connected_at=repo.connected_at, connected_by_id=repo.connected_by_id,
            last_push_sha=repo.last_push_sha, last_push_at=repo.last_push_at,
            checkout_sha=repo.checkout_sha, checked_out_at=repo.checked_out_at, checkout_error=repo.checkout_error,
        )

    async def connect(self, access: ProjectAccess, data: RepoConnect) -> ConnectedRepoRead:
        """Connect the project to a repo one of the workspace's installations can see, replacing
        any repo it had. The project's repo address follows, so `dotrix connect` finds it."""
        project, member = access.project, access.member
        installation = await self._installation_row(project.workspace_id, data.installation_ref)
        repo = await self.app.repository(installation.installation_id, data.github_repo_id)
        other = await self.session.scalar(
            select(Project.key)
            .join(ConnectedRepo, ConnectedRepo.project_id == Project.id)
            .where(
                ConnectedRepo.workspace_id == project.workspace_id,
                ConnectedRepo.github_repo_id == repo.id,
                ConnectedRepo.project_id != project.id,
            )
        )
        repo_url = normalize_repo_url(repo.html_url)
        other = other or await self.session.scalar(
            select(Project.key).where(
                Project.workspace_id == project.workspace_id, Project.repo_url == repo_url, Project.id != project.id
            )
        )
        if other is not None:
            raise RepoTaken(f"{other} already uses {repo.full_name}")
        await self.session.execute(delete(ConnectedRepo).where(ConnectedRepo.project_id == project.id))
        self.session.add(ConnectedRepo(
            workspace_id=project.workspace_id, project_id=project.id, installation_ref=installation.id,
            github_repo_id=repo.id, full_name=repo.full_name, default_branch=repo.default_branch,
            private=repo.private, html_url=repo.html_url, connected_by_id=member.user_id, connected_at=_now(),
        ))
        project.repo_url = repo_url
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=project.id, action="project.repo_connected",
            target=repo.full_name, actor_type=AuthorType.USER, actor_user_id=member.user_id,
            details={"github_repo_id": repo.id, "account": installation.account_login},
        )
        await self.session.commit()
        connected = await self.connected(access)
        assert connected is not None
        return connected

    async def disconnect(self, access: ProjectAccess) -> None:
        """Stop reaching the project's repo through the app. Its repo address stays, for the CLI."""
        project = access.project
        repo = await self.session.scalar(select(ConnectedRepo).where(ConnectedRepo.project_id == project.id))
        if repo is None:
            raise NotFound("This project has no connected repo")
        AuditLog(self.session).record(
            workspace_id=project.workspace_id, project_id=project.id, action="project.repo_disconnected",
            target=repo.full_name, actor_type=AuthorType.USER, actor_user_id=access.member.user_id,
        )
        await self.session.delete(repo)
        await self.session.commit()

    # -- lookups -----------------------------------------------------------------------

    async def _installations(self, workspace_id: uuid.UUID) -> list[GitHubInstallation]:
        return list(await self.session.scalars(
            select(GitHubInstallation)
            .where(GitHubInstallation.workspace_id == workspace_id)
            .order_by(GitHubInstallation.account_login)
        ))

    async def _installation_row(self, workspace_id: uuid.UUID, ref: uuid.UUID) -> GitHubInstallation:
        row = await self.session.scalar(
            select(GitHubInstallation).where(GitHubInstallation.workspace_id == workspace_id, GitHubInstallation.id == ref)
        )
        if row is None:
            raise NotFound("No such GitHub installation in this workspace")
        return row
