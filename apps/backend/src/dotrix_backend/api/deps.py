"""Shared FastAPI dependencies: session, settings, current user, workspace access.

Callers authenticate with a bearer token: either a short-lived access token
from login (a "session"), or an API token (`dtx_...`) from device login or
/v1/me/tokens. The web app sends no header: its access token is an httpOnly
cookie (`dx_access`, set by `modules/web`), and its changes carry
`X-Requested-With` so another site can't forge them. API tokens act as the user, narrowed by scopes; a read-only
token can't make changes, and API tokens can't mint more credentials.

Workspace routes take `workspace_id` in the path and depend on
`require_permission(...)`. A user who isn't a member gets 404, not 403, so
workspace IDs can't be probed.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal, Protocol

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core import security
from dotrix_backend.core.email import EmailSender, get_email_sender
from dotrix_backend.core.errors import Forbidden, NotFound, Unauthorized
from dotrix_backend.core.jobs import Jobs, get_jobs
from dotrix_backend.core.settings import Settings
from dotrix_backend.db.session import get_session
from dotrix_backend.modules.identity.api_tokens.models import Scope
from dotrix_backend.modules.identity.api_tokens.service import ApiTokenService, is_api_token
from dotrix_backend.modules.identity.auth.models import User
from dotrix_backend.modules.identity.auth.repository import AuthSessionRepository, UserRepository
from dotrix_backend.modules.identity.web.session import ACCESS_COOKIE, require_web_header
from dotrix_backend.modules.workspace.workspaces.availability import available
from dotrix_backend.modules.workspace.workspaces.models import Membership
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]
EmailDep = Annotated[EmailSender, Depends(get_email_sender)]
JobsDep = Annotated[Jobs, Depends(get_jobs)]

_bearer = HTTPBearer(
    auto_error=False, description="Access token from /v1/auth/login, or an API token (dtx_...)"
)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

AuthMethod = Literal["session", "api_token"]


async def get_current_user(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is not None:
        bearer = credentials.credentials
    else:
        # The web app: the access token in its httpOnly cookie (modules/web), and a header a page
        # on another site couldn't send, on anything that changes something (CSRF).
        bearer = request.cookies.get(ACCESS_COOKIE, "")
        if not bearer or is_api_token(bearer):
            raise Unauthorized("Not signed in")
        require_web_header(request)
    method: AuthMethod
    if is_api_token(bearer):
        token = await ApiTokenService(session).authenticate(bearer)
        if Scope.WRITE not in token.scopes and request.method not in _SAFE_METHODS:
            raise Forbidden("This API token is read-only")
        user_id, method = token.user_id, "api_token"
    else:
        claims = security.decode_access_claims(
            bearer, secret=settings.jwt_secret.get_secret_value(), issuer=settings.jwt_issuer
        )
        user_id, method = claims.user_id, "session"
        if claims.session_id is not None:
            # A signed-out browser or app loses access at once, not when its token expires.
            if await AuthSessionRepository(session).signed_out(claims.session_id):
                raise Unauthorized("This session was signed out")
            request.state.session_id = claims.session_id
    user = await UserRepository(session).get(user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Invalid or expired credentials")
    request.state.auth_method = method
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_session_user(request: Request, user: CurrentUser) -> User:
    """For actions an API token must never do, like creating credentials."""
    if request.state.auth_method != "session":
        raise Forbidden("Sign in to the web app to do this; API tokens can't")
    return user


SessionUser = Annotated[User, Depends(get_session_user)]


async def get_membership(
    workspace_id: uuid.UUID, user: CurrentUser, session: SessionDep, settings: SettingsDep
) -> Membership:
    membership = await MembershipRepository(session).get(workspace_id, user.id)
    # Unavailable Team workspaces respond like workspaces you do not belong to.
    if membership is None or not available(membership.workspace, settings):
        raise NotFound("Workspace not found")
    return membership


def require_permission(permission: Permission) -> Callable[..., Awaitable[Membership]]:
    async def dependency(
        membership: Annotated[Membership, Depends(get_membership)],
    ) -> Membership:
        if not can(membership, permission):
            raise Forbidden(f"Your role ({membership.role}) can't do this ({permission})")
        return membership

    return dependency


class CodingStarter(Protocol):
    async def start_for_assignment(self, access: Any, key: str) -> Any: ...


def get_coding_starter(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    jobs: Annotated[Jobs, Depends(get_jobs)],
) -> CodingStarter:
    from dotrix_backend.modules.execution.coding.router import get_coding_service
    from dotrix_backend.modules.integrations.connectors.github_app import get_github_app

    github_fn = request.app.dependency_overrides.get(get_github_app)
    github = github_fn() if github_fn is not None else get_github_app(settings)
    return get_coding_service(request, session, settings, jobs, github)


CodingStarterDep = Annotated[CodingStarter, Depends(get_coding_starter)]
