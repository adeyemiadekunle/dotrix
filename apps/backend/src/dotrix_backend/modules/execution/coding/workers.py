"""Kai's workers: the named helpers Kai may start in a coding turn, and the model and effort level each runs on.

The workers themselves are defined once, in `dotrix_engine.coding_helpers`, with each engine's translation, so cloud
turns and turns on a person's computer start the same helpers. Here: who may tune them and how a session pins them.

A workspace's owners and admins may give each worker a model and an effort level (Settings → Agents → Kai's workers),
and a project's may override them field by field. A new coding session pins what applies at its first turn
(`pin`), and every follow-up keeps it, as fx keeps the profiles its session started with. Only what the session's
engine can use is pinned, on the session's own provider (the turn holds one key):

- fx: the model and the effort level (the provider's request field, `tools.FX_EFFORT`).
- Claude Code: the model and the effort level (Anthropic's).
- OpenCode: the model only (it gives a subagent no effort of its own).
- Codex: neither (its helpers are general and run on Kai's model).

A level must be one of the model's (`core/model_effort.py`) for the person whose turn it is; one that isn't is left
out, and the worker runs at its model's own. Turns on a person's computer don't take these (they code on the model
signed in there).
"""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Unprocessable
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.governance.audit.models import AuthorType
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.intelligence.model_keys.schemas import ModelEffortRead
from dotrix_backend.modules.intelligence.model_keys.service import PersonalKeys, effort_read
from dotrix_backend.modules.workspace.projects.models import Project
from dotrix_backend.modules.workspace.workspaces.models import Membership, Workspace
from dotrix_engine.coding_helpers import READ, READ_LIMITS, WORKER_NAMES, WORKERS

from .models import CodingAgent
from .tools import FX_EFFORT

__all__ = ["READ", "READ_LIMITS", "WORKERS", "WORKER_NAMES", "CodingWorkers", "pin"]

WorkerName = Literal["explorer", "tester", "triage", "reviewer"]
_LEVEL = r"^[a-z][a-z0-9_-]{0,23}$"


class WorkerTune(BaseModel):
    model: str | None = Field(default=None, max_length=100, description="provider:model; null: Kai's own")
    effort: str | None = Field(default=None, max_length=24, pattern=_LEVEL, description="One of the model's levels; null: its own")


class WorkerRead(BaseModel):
    name: str
    description: str
    runs_commands: bool = Field(description="It has the shell (a Plan turn leaves it out)")
    model: str | None = Field(description="What applies here: this scope's, else the workspace's; null: Kai's own")
    effort: str | None
    workspace_model: str | None = Field(default=None, description="The workspace's, which a project's overrides")
    workspace_effort: str | None = None


class CodingWorkersRead(BaseModel):
    scope: Literal["workspace", "project"]
    workers: list[WorkerRead]
    models: list[str] = Field(description="The models a worker can be given (a session uses one only on its own provider)")
    efforts: dict[str, ModelEffortRead] = Field(default_factory=dict, description="Each model's levels, as you see them")


class CodingWorkersUpdate(BaseModel):
    workers: dict[WorkerName, WorkerTune] = Field(description="Each worker's model and level; one left out is cleared")


def _clean(stored: Any) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for name, tune in (stored or {}).items() if isinstance(stored, dict) else ():
        if name in WORKER_NAMES and isinstance(tune, dict):
            kept = {k: str(tune[k]) for k in ("model", "effort") if tune.get(k)}
            if kept:
                out[name] = kept
    return out


def merged(workspace: Workspace | None, project: Project | None) -> dict[str, dict[str, str]]:
    """What applies to a project's sessions: its own choice for each worker's field, else the workspace's."""
    out = _clean(workspace.coding_workers if workspace else None)
    for name, tune in _clean(project.coding_workers if project else None).items():
        out[name] = {**out.get(name, {}), **tune}
    return out


def takes(agent: CodingAgent, provider: str) -> tuple[bool, bool]:
    """(a worker's model, a worker's effort level): what this engine can give its workers on this provider."""
    if agent is CodingAgent.FX:
        return True, provider in FX_EFFORT
    if agent is CodingAgent.CLAUDE_CODE:
        return True, provider == "anthropic"
    if agent is CodingAgent.OPENCODE:
        return True, False
    return False, False


async def pin(
    session: AsyncSession, secrets: Secrets, workspace: Workspace | None, project: Project, user_id: uuid.UUID,
    agent: CodingAgent, model: str | None,
) -> dict[str, dict[str, str]] | None:
    """A new session's workers: each one's model on the session's provider and level, where its engine takes them."""
    if not model:
        return None
    provider = model.partition(":")[0]
    takes_model, takes_effort = takes(agent, provider)
    out: dict[str, dict[str, str]] = {}
    keys = PersonalKeys(session, secrets)
    for name, tune in merged(workspace, project).items():
        chosen: dict[str, str] = {}
        if takes_model and tune.get("model") and tune["model"].partition(":")[0] == provider:
            chosen["model"] = tune["model"]
        if takes_effort and tune.get("effort"):
            runs_on = chosen.get("model", model)
            levels = (await keys.efforts(user_id, [runs_on])).get(runs_on)
            if levels and tune["effort"] in levels.levels:
                chosen["effort"] = tune["effort"]
        if chosen:
            out[name] = chosen
    return out or None


def helper_note(name: str, agent: CodingAgent) -> str:
    """The brief's ask when a person starts a turn with one of Kai's workers (`/explore`, `/test`, `/triage`,
    `/review` in Code): Kai hands the request to that worker and reports what it found."""
    worker = next(w for w in WORKERS if w["name"] == name)
    how = (f"start a helper of your own with these instructions, since your tools don't name it: {worker['prompt']}"
           if agent is CodingAgent.CODEX else
           "start it as that worker (by its profile where your tool asks for one), never as a general helper")
    return (f"## The person asked for your {name} worker\n"
            f"Hand this request to your {name} worker ({worker['description']}): {how}. Give it what it needs, "
            "check its report, then reply with what it found. Do only what the worker does; change nothing it "
            "wouldn't.")


class CodingWorkers:
    def __init__(self, session: AsyncSession, settings: Settings, secrets: Secrets) -> None:
        self.session, self.settings, self.secrets = session, settings, secrets

    def _models(self) -> list[str]:
        return list(dict.fromkeys([*self.settings.models, self.settings.default_model]))

    async def _read(self, member: Membership, scope: str, own: Any, workspace: Workspace) -> CodingWorkersRead:
        models = self._models()
        mine = _clean(own)
        theirs = _clean(workspace.coding_workers) if scope == "project" else {}
        workers = []
        for w in WORKERS:
            tune, above = mine.get(w["name"], {}), theirs.get(w["name"], {})
            workers.append(WorkerRead(
                name=w["name"], description=w["description"], runs_commands=not set(w["tools"]) <= set(READ),
                model=tune.get("model") or above.get("model"), effort=tune.get("effort") or above.get("effort"),
                workspace_model=above.get("model"), workspace_effort=above.get("effort"),
            ))
        found = await PersonalKeys(self.session, self.secrets).efforts(member.user_id, models)
        return CodingWorkersRead(scope=scope, workers=workers, models=models,  # type: ignore[arg-type]
                                 efforts={m: effort_read(e) for m, e in found.items()})

    async def workspace(self, member: Membership) -> CodingWorkersRead:
        workspace = await self.session.get(Workspace, member.workspace_id)
        assert workspace is not None
        return await self._read(member, "workspace", workspace.coding_workers, workspace)

    async def project(self, member: Membership, project: Project) -> CodingWorkersRead:
        workspace = await self.session.get(Workspace, member.workspace_id)
        assert workspace is not None
        await self.session.refresh(project, ["coding_workers"])
        return await self._read(member, "project", project.coding_workers, workspace)

    def _checked(self, data: CodingWorkersUpdate) -> dict[str, dict[str, str]] | None:
        models = self._models()
        out: dict[str, dict[str, str]] = {}
        for name, tune in data.workers.items():
            if tune.model is not None and tune.model not in models:
                raise Unprocessable(f"{tune.model} isn't a model here; choose one of: {', '.join(models)}")
            kept = {k: v for k, v in (("model", tune.model), ("effort", tune.effort)) if v}
            if kept:
                out[name] = kept
        return out or None

    def _audit(self, member: Membership, project: Project | None, before: Any, after: Any) -> None:
        AuditLog(self.session).record(
            workspace_id=member.workspace_id, project_id=project.id if project else None,
            action="coding_workers.updated", target=str(project.id if project else member.workspace_id),
            actor_type=AuthorType.USER, actor_user_id=member.user_id,
            details={"scope": "project" if project else "workspace", "before": _clean(before), "after": _clean(after)},
        )

    async def set_workspace(self, member: Membership, data: CodingWorkersUpdate) -> CodingWorkersRead:
        workspace = await self.session.get(Workspace, member.workspace_id, with_for_update=True)
        assert workspace is not None
        after = self._checked(data)
        if _clean(workspace.coding_workers) != _clean(after):
            self._audit(member, None, workspace.coding_workers, after)
            workspace.coding_workers = after
        await self.session.commit()
        return await self.workspace(member)

    async def set_project(self, member: Membership, project: Project, data: CodingWorkersUpdate) -> CodingWorkersRead:
        await self.session.refresh(project, ["coding_workers"], with_for_update=True)
        after = self._checked(data)
        if _clean(project.coding_workers) != _clean(after):
            self._audit(member, project, project.coding_workers, after)
            project.coding_workers = after
        await self.session.commit()
        return await self.project(member, project)
