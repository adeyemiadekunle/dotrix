"""`dotrix remote`: bridge local coding sessions so they can be viewed and controlled on Dotrix Web.

Reuses the authenticated `LocalRunner` protocol (no public ports or separate tunnels):
1. Registers this machine as a local runner for the linked repository.
2. Optionally starts a new local Code session (standalone or issue-linked) or attaches to an
   existing one, and prints its direct Dotrix Web URL (`/w/{slug}/codes?project={KEY}&session={ID}`).
3. Stays connected to execute the turn and any follow-ups, steers, approvals, or Stop actions
   sent from Dotrix Web while execution stays safely sandboxed on this machine.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from .codes import Codes
from .platform import PlatformClient, PlatformError
from .sync import LinkState


def web_base_url(api_url: str, override: str | None = None) -> str:
    """Derive the Dotrix Web origin from the linked API URL, unless overridden."""
    explicit = (override or os.environ.get("KUNL_WEB_URL") or os.environ.get("DOTRIX_WEB_URL") or "").strip().rstrip("/")
    if explicit:
        return explicit
    parsed = urlsplit(api_url.strip())
    if not parsed.scheme or not parsed.netloc:
        return api_url.strip().rstrip("/")
    host = parsed.hostname or ""
    if host.startswith("api."):
        web_host = "app." + host.removeprefix("api.")
        netloc = f"{web_host}:{parsed.port}" if parsed.port else web_host
    elif host in ("localhost", "127.0.0.1") and parsed.port == 8000:
        # Local development serves Dotrix Web on port 3000 (apps/web/vite.config.ts) and proxies API on 8000.
        netloc = f"{host}:3000"
    else:
        netloc = parsed.netloc
    path = parsed.path.rstrip("/")
    for suffix in ("/api/v1", "/v1", "/api"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
    return urlunsplit((parsed.scheme, netloc, path, "", "")).rstrip("/")


def resolve_workspace_slug(client: PlatformClient, workspace_id: str) -> str:
    """Resolve the workspace slug used in `/w/{slug}/codes` URLs; fall back to the ID."""
    try:
        workspaces = client.get("/workspaces")
        if isinstance(workspaces, list):
            for ws in workspaces:
                if isinstance(ws, dict) and ws.get("id") == workspace_id and ws.get("slug"):
                    return str(ws["slug"])
    except PlatformError:
        pass
    return workspace_id


def enable_remote_control(client: PlatformClient) -> None:
    """Best-effort sync of the user's Remote Control toggle in Settings when `dotrix remote` runs."""
    try:
        client.put("/me/remote-control", {"enabled": True})
    except (PlatformError, AttributeError):
        pass


def session_web_url(web_url: str, slug: str, project_key: str, session_id: str | None = None) -> str:
    """Build the direct Dotrix Web URL for a project's Code page or a specific session."""
    params: dict[str, str] = {"project": project_key}
    if session_id:
        params["session"] = session_id
    return f"{web_url.rstrip('/')}/w/{slug}/codes?{urlencode(params)}"


def normalize_approval_mode(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower().replace("-", "_")
    if cleaned not in {"manual", "accept_edits", "auto"}:
        raise ValueError("Approval mode must be manual, accept-edits, or auto")
    return cleaned


def start_remote_session(
    client: PlatformClient,
    state: LinkState,
    *,
    prompt: str | None = None,
    issue: str | None = None,
    session: str | None = None,
    tool: str | None = None,
    approvals: str | None = None,
    branch: str | None = None,
) -> tuple[str | None, dict[str, Any] | None]:
    """Start or attach a local Code session on the platform; returns `(session_id, run)`."""
    codes = Codes(client, state)
    approval_mode = normalize_approval_mode(approvals)
    if session:
        found = codes.find(session)
        session_id = str(found["session_id"])
        if prompt and prompt.strip():
            run = codes.follow_up(session_id, prompt.strip(), approval_mode, location="local")
            return session_id, run
        return session_id, None

    if issue:
        body: dict[str, Any] = {"location": "local"}
        if prompt and prompt.strip():
            body["note"] = prompt.strip()
        if tool:
            body["agent"] = tool
        if approval_mode:
            body["approval_mode"] = approval_mode
        run = client.post(f"{codes.project}/issues/{issue.strip().upper()}/runs", body)
        return str(run["session_id"]), run

    if prompt and prompt.strip():
        body = {"location": "local", "note": prompt.strip()}
        if tool:
            body["agent"] = tool
        if approval_mode:
            body["approval_mode"] = approval_mode
        if branch:
            body["base_branch"] = branch.strip()
        run = client.post(f"{codes.project}/sessions", body)
        return str(run["session_id"]), run

    return None, None
