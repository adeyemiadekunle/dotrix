"""The web app's session routes (`/api/...`, served on the web app's origin).

Not part of the versioned API (`/v1`), nor of its OpenAPI schema: browsers call these, the CLI
and integrations use bearer tokens. Signing in puts the session into httpOnly cookies
(`session.py`); `/api/auth/refresh` trades the refresh cookie for a new pair. The GitHub routes
are top-level redirects: they keep their `state` in short-lived httpOnly cookies scoped to their
own paths, and send the browser on (to GitHub, or back into the app with `?github=` or
`?github_error=`).
"""
from __future__ import annotations

import hmac
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select

from dotrix_backend.api.deps import CurrentUser, SessionDep, SettingsDep, get_current_user
from dotrix_backend.core import security
from dotrix_backend.core.email import ConsoleEmailSender
from dotrix_backend.core.errors import DomainError, NotFound, Unauthorized
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.identity.auth.github import GitHubDep
from dotrix_backend.modules.identity.auth.limits import LOGIN, SIGNUP, ThrottleDep
from dotrix_backend.modules.identity.auth.models import RemotePairingToken, User
from dotrix_backend.modules.identity.auth.profile import ProfileService
from dotrix_backend.modules.identity.auth.router import Auth
from dotrix_backend.modules.identity.auth.schemas import (
    EmailSignupFinish,
    GitHubSignupStart,
    LoginRequest,
    SignupRequest,
    TermsVersion,
    TokenPair,
    TokenRequest,
)
from dotrix_backend.modules.identity.auth.service import AuthService, TermsRequired
from dotrix_backend.modules.integrations.connectors.github_app import get_github_app
from dotrix_backend.modules.integrations.connectors.schemas import InstallationAdd
from dotrix_backend.modules.integrations.connectors.service import ConnectorService
from dotrix_backend.modules.workspace.workspaces.availability import available
from dotrix_backend.modules.workspace.workspaces.models import Membership, Workspace
from dotrix_backend.modules.workspace.workspaces.permissions import Permission, can
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

from .session import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    clear_session,
    require_web_header,
    set_session,
    shared_refresh,
)

# Every POST here needs X-Requested-With (see session.py): a page on another site can't sign
# you in to its account, or out of yours.
router = APIRouter(prefix="/api", include_in_schema=False, dependencies=[Depends(require_web_header)])

GITHUB_STATE_COOKIE = "pm_github_state"
GITHUB_STATE_PATH = "/api/auth/github"
GITHUB_STATE_TTL = 10 * 60
GITHUB_INSTALL_COOKIE = "pm_github_install"
GITHUB_INSTALL_PATH = "/api/github"
INSTALL_URL = re.compile(r"^https://github\.com/apps/[\w-]+/installations/new$")
UUID_RE = re.compile(r"^[0-9a-f-]{36}$", re.IGNORECASE)


# -- sign in, sign up, refresh, sign out ---------------------------------------------------


@router.post("/auth/login", status_code=status.HTTP_204_NO_CONTENT)
async def web_login(data: LoginRequest, auth: Auth, settings: SettingsDep, throttle: ThrottleDep) -> Response:
    await throttle(LOGIN, data.email)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    set_session(response, await auth.login(data), settings)
    return response


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def web_signup(data: SignupRequest, auth: Auth, settings: SettingsDep, throttle: ThrottleDep) -> Response:
    await throttle(SIGNUP, data.email)
    created = await auth.signup(data)
    response = JSONResponse(created.user.model_dump(mode="json"), status_code=status.HTTP_201_CREATED)
    set_session(response, created.tokens, settings)
    return response


@router.post("/auth/magic-link", status_code=status.HTTP_204_NO_CONTENT)
async def web_magic_link(data: TokenRequest, auth: Auth, settings: SettingsDep) -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    set_session(response, await auth.sign_in_with_magic_link(data.token), settings)
    return response


@router.post("/auth/remote-pair")
async def web_remote_pair(
    data: TokenRequest, auth: Auth, session: SessionDep, settings: SettingsDep,
) -> Response:
    """Exchange a short-lived, single-use QR pairing code for an httpOnly browser session."""
    now = datetime.now(UTC)
    row = await session.scalar(
        select(RemotePairingToken)
        .where(RemotePairingToken.code_hash == security.hash_token(data.token))
        .with_for_update()
    )
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise Unauthorized("This QR code has expired or was already used.")
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active or not user.remote_control_enabled:
        raise Unauthorized("Remote control is disabled for this account.")
    member = await session.scalar(
        select(Membership).where(
            Membership.workspace_id == row.workspace_id,
            Membership.user_id == user.id,
        )
    )
    workspace = await session.get(Workspace, row.workspace_id) if member is not None else None
    if workspace is None:
        raise Unauthorized("This workspace is no longer available.")
    row.used_at = now
    tokens = auth._issue_tokens(user)
    await session.commit()
    target = f"/w/{workspace.slug}/codes"
    if row.project_key:
        target = _with_query(target, {"project": row.project_key})
    response = JSONResponse({"next": target})
    set_session(response, tokens, settings)
    return response


@router.post("/auth/signup-link", status_code=status.HTTP_201_CREATED)
async def web_signup_link(
    data: EmailSignupFinish, auth: Auth, settings: SettingsDep, throttle: ThrottleDep
) -> Response:
    await throttle(SIGNUP, await auth.email_signup_address(data.token))
    created = await auth.finish_email_signup(data)
    response = JSONResponse(created.user.model_dump(mode="json"), status_code=status.HTTP_201_CREATED)
    set_session(response, created.tokens, settings)
    return response


async def _refreshed(request: Request, auth: AuthService) -> TokenPair | None:
    """A new pair for the refresh cookie (shared with requests refreshing at the same time)."""
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        return None

    async def do(refresh_token: str) -> TokenPair | None:
        try:
            return await auth.refresh(refresh_token)
        except Unauthorized:
            return None

    return await shared_refresh.refresh(token, do)


@router.post("/auth/refresh", status_code=status.HTTP_204_NO_CONTENT)
async def web_refresh(request: Request, auth: Auth, settings: SettingsDep) -> Response:
    tokens = await _refreshed(request, auth)
    if tokens is None:
        response = JSONResponse(
            {"type": "about:blank", "title": "Unauthorized", "status": 401, "detail": "Your session ended. Sign in again."},
            status_code=status.HTTP_401_UNAUTHORIZED,
            media_type="application/problem+json",
        )
        clear_session(response)
        return response
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    set_session(response, tokens, settings)
    return response


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def web_logout(request: Request, auth: Auth) -> Response:
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        await auth.logout(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session(response)
    return response


@router.get("/e2e/verification-token")
async def e2e_verification_token(request: Request, user: CurrentUser) -> dict[str, str]:
    """E2E test helper: returns the latest verification token logged for the current user."""
    email = getattr(request.app.state, "e2e_email_sender", None)
    if not isinstance(email, ConsoleEmailSender):
        raise NotFound("Not found")
    msg = email.last_by_recipient.get(user.email.lower())
    match = re.search(r"/verify-email\?token=([^\s&\"']+)", msg.body if msg else "")
    if not match:
        raise NotFound("No verification email recorded")
    return {"token": match.group(1)}


# -- GitHub: sign in, link to your account, install the app ---------------------------------


def safe_next_path(next_path: str | None) -> str:
    """A path on this site to go to afterwards, or "/" (never another site)."""
    if next_path and next_path.startswith("/") and not next_path.startswith(("//", "/\\")):
        return next_path
    return "/"


def _with_query(path: str, params: dict[str, str]) -> str:
    parts = urlsplit(path)
    query = "&".join(q for q in (parts.query, urlencode(params)) if q)
    return f"{parts.path}?{query}" if query else parts.path


def _redirect(location: str) -> RedirectResponse:
    # Relative locations resolve against the web app's own address (requests reach us through it).
    return RedirectResponse(location, status_code=status.HTTP_303_SEE_OTHER)


def _login_with_error(message: str, next_path: str) -> RedirectResponse:
    params = {"error": message} | ({"next": next_path} if next_path != "/" else {})
    return _redirect(_with_query("/login", params))


def _read_cookie(request: Request, name: str) -> dict[str, Any]:
    try:
        value = json.loads(request.cookies.get(name) or "{}")
    except ValueError:
        return {}  # a mangled cookie counts as none
    return value if isinstance(value, dict) else {}


def _github_terms_proof(state: str, version: TermsVersion, accepted_at: int, settings: Settings) -> str:
    return hmac.digest(
        settings.jwt_secret.get_secret_value().encode(),
        f"github-signup:{state}:{version}:{accepted_at}".encode(),
        "sha256",
    ).hex()


def _set_github_state(response: Response, settings: Settings, saved: dict[str, Any]) -> None:
    response.set_cookie(
        GITHUB_STATE_COOKIE,
        json.dumps(saved),
        max_age=GITHUB_STATE_TTL,
        path=GITHUB_STATE_PATH,
        httponly=True,
        secure=settings.is_deployed,
        # Lax: sent on GitHub's top-level redirect back here, never on cross-site subrequests.
        samesite="lax",
    )


@router.post("/auth/github/signup")
async def web_github_signup(data: GitHubSignupStart, settings: SettingsDep, github: GitHubDep) -> Response:
    """Start signup after the app's terms checkbox was accepted."""
    state = security.generate_token()
    accepted_at = int(datetime.now(UTC).timestamp())
    response = JSONResponse({"authorize_url": github.authorize_url(state)})
    _set_github_state(response, settings, {
        "state": state, "next": data.next or "/onboarding", "signup": True,
        "terms_accepted_at": accepted_at,
        "terms_proof": _github_terms_proof(state, data.terms_version, accepted_at, settings),
    })
    return response


@router.get("/auth/github")
async def web_github_start(request: Request, settings: SettingsDep, github: GitHubDep) -> RedirectResponse:
    """Step 1: send the browser to GitHub, keeping `state` and where to go after in a cookie.
    `?link=1` links the GitHub account to the person signed in (Settings → Profile); `?install=
    <workspace id>:<installation id>` proves they manage an installation they just made."""
    params = request.query_params
    next_path = safe_next_path(params.get("next"))
    link = params.get("link") == "1"
    match = re.fullmatch(r"([0-9a-f-]{36}):(\d+)", params.get("install") or "", re.IGNORECASE)
    install = {"workspace": match[1], "installation_id": int(match[2])} if match else None
    if not github.configured:
        message = "Sign-in with GitHub isn't available right now."
        if link or install:
            return _redirect(_with_query(next_path, {"github_error": message}))
        return _login_with_error(message, next_path)
    state = security.generate_token()
    response = _redirect(github.authorize_url(state))
    _set_github_state(response, settings, {"state": state, "next": next_path, "link": link, "install": install})
    return response


@router.get("/auth/github/callback")
async def web_github_callback(
    request: Request, auth: Auth, session: SessionDep, settings: SettingsDep, github: GitHubDep
) -> RedirectResponse:
    """Step 2: GitHub sends the browser back with a code. Check the state matches the one this
    browser started with (so nobody can sign you in to their account), then sign in, link, or
    add the installation, as the sign-in started."""
    params = request.query_params
    saved = _read_cookie(request, GITHUB_STATE_COOKIE)
    next_path = safe_next_path(saved.get("next"))
    in_app = bool(saved.get("link") or saved.get("install"))
    signup = saved.get("signup") is True

    def finish(response: RedirectResponse) -> RedirectResponse:
        response.delete_cookie(GITHUB_STATE_COOKIE, path=GITHUB_STATE_PATH)
        return response

    def fail(message: str) -> RedirectResponse:
        if in_app:
            return finish(_redirect(_with_query(next_path, {"github_error": message})))
        if signup:
            return finish(_redirect(_with_query("/signup", {
                "error": message, **({"next": next_path} if next_path != "/" else {}),
            })))
        return finish(_login_with_error(message, next_path))

    if params.get("error"):
        cancelled = params.get("error") == "access_denied"
        return fail("GitHub sign-in was cancelled." if cancelled else "GitHub sign-in didn't work. Try again.")
    code = params.get("code")
    if not code or not saved.get("state") or params.get("state") != saved["state"]:
        return fail("That GitHub sign-in expired or came from another browser. Try again.")

    if in_app:
        user, refreshed = await _cookie_user(request, session, settings, auth)
        if user is None:
            return fail("Your session ended. Sign in and try again.")
        try:
            if saved.get("link"):
                await ProfileService(session).link_github(user, await github.profile(code))
                done = {"github": "linked"}
            else:
                await _add_installation(session, settings, user, saved["install"], code, github)
                done = {"github": "installed"}
        except DomainError as error:
            response = fail(error.detail)
        else:
            response = finish(_redirect(_with_query(next_path, done)))
        if refreshed:
            set_session(response, refreshed, settings)
        return response

    try:
        proof = saved.get("terms_proof")
        accepted_at = saved.get("terms_accepted_at")
        now = int(datetime.now(UTC).timestamp())
        accepted = (
            signup and type(accepted_at) is int and now - GITHUB_STATE_TTL <= accepted_at <= now
            and isinstance(proof, str) and proof.isascii()
            and hmac.compare_digest(proof, _github_terms_proof(saved["state"], TermsVersion.CURRENT, accepted_at, settings))
        )
        tokens = await auth.sign_in_with_github(
            await github.profile(code), terms_version=TermsVersion.CURRENT if accepted else None,
            terms_accepted_at=datetime.fromtimestamp(accepted_at, UTC) if accepted else None,
        )
    except TermsRequired:
        if signup:
            return fail("Accept the Terms of Service to create a Dotrix account.")
        return fail(
            "No Dotrix account matches this GitHub account. Create an account to sign up with GitHub, "
            "or use your existing sign-in method and link GitHub in Settings."
        )
    except DomainError as error:
        return fail(error.detail)
    response = finish(_redirect(next_path))
    set_session(response, tokens, settings)
    return response


async def _cookie_user(
    request: Request, session: SessionDep, settings: Settings, auth: AuthService
) -> tuple[User | None, TokenPair | None]:
    """Who's signed in, from the session cookies (refreshing them if the access token expired)."""
    refreshed = None
    token = request.cookies.get(ACCESS_COOKIE)
    for attempt in range(2):
        if token:
            try:
                credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
                return await get_current_user(request, session, settings, credentials), refreshed
            except Unauthorized:
                pass
        if attempt == 0:
            refreshed = await _refreshed(request, auth)
            token = refreshed.access_token if refreshed else None
    return None, None


async def _add_installation(
    session: SessionDep, settings: Settings, user: User, install: dict[str, Any], code: str, github: GitHubDep
) -> None:
    """The app was just installed: GitHub confirms this person manages the installation, and
    they must be an owner or admin of the workspace it's for (like the API's route)."""
    workspace_id = uuid.UUID(str(install["workspace"]))
    membership = await MembershipRepository(session).get(workspace_id, user.id)
    usable = membership is not None and available(membership.workspace, settings)
    if not usable or not can(membership, Permission.MANAGE_PROJECTS):
        raise Unauthorized("Only the workspace's owners and admins can add GitHub accounts.")
    data = InstallationAdd(installation_id=int(install["installation_id"]), code=code)
    await ConnectorService(session, get_github_app(settings)).add_installation(membership, data, github)


@router.get("/github/install")
async def web_github_install(request: Request, settings: SettingsDep) -> RedirectResponse:
    """Install the GitHub App (Settings → GitHub), step 1: remember which workspace it's for in a
    short httpOnly cookie, then go to GitHub's install page. GitHub comes back to /api/github/setup."""
    params = request.query_params
    next_path = safe_next_path(params.get("next"))
    workspace = params.get("workspace") or ""
    install_url = params.get("install_url") or ""
    # Only GitHub's own install pages: never an open redirect.
    if not UUID_RE.match(workspace) or not INSTALL_URL.match(install_url):
        return _redirect(_with_query(next_path, {"github_error": "That install link isn't right. Try again from Settings."}))
    state = security.generate_token()
    response = _redirect(f"{install_url}?{urlencode({'state': state})}")
    response.set_cookie(
        GITHUB_INSTALL_COOKIE,
        json.dumps({"state": state, "workspace": workspace, "next": next_path}),
        max_age=30 * 60,
        path=GITHUB_INSTALL_PATH,
        httponly=True,
        secure=settings.is_deployed,
        samesite="lax",
    )
    return response


@router.get("/github/setup")
async def web_github_setup(request: Request) -> RedirectResponse:
    """Step 2: GitHub's "Setup URL" sends the browser here with the new installation's id. Check
    it's the install this browser started, then sign in with GitHub in install mode, so the API
    can confirm this person manages it. GitHub says "update" when the app was already on that
    account: started from Settings, it's still added to this workspace (which may not have it);
    changed on GitHub alone, there's nothing to add, so back to Settings."""
    params = request.query_params
    saved = _read_cookie(request, GITHUB_INSTALL_COOKIE)
    next_path = safe_next_path(saved.get("next"))

    def back(location: str) -> RedirectResponse:
        response = _redirect(location)
        response.delete_cookie(GITHUB_INSTALL_COOKIE, path=GITHUB_INSTALL_PATH)
        return response

    installation = params.get("installation_id") or ""
    started_here = bool(saved.get("workspace") and saved.get("state") and params.get("state") == saved["state"])
    known = installation.isdigit() and int(installation) > 0
    if params.get("setup_action") == "update" and not (started_here and known):
        return back(_with_query(next_path, {"github": "updated"}))
    if not started_here or not known:
        message = "That GitHub install expired or came from another browser. Start it again from Settings."
        return back(_with_query(next_path, {"github_error": message}))
    return back(_with_query("/api/auth/github", {"install": f"{saved['workspace']}:{installation}", "next": next_path}))
