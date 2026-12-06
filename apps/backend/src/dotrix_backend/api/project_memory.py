"""Compose private project notes with repository evidence at the API boundary."""
from __future__ import annotations

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from dotrix_backend.api.deps import CurrentUser, SessionDep
from dotrix_backend.core.openapi import errors
from dotrix_backend.modules.knowledge.repo_knowledge.package_managers import (
    RepoMemoryFact,
    repository_fact,
)
from dotrix_backend.modules.workspace.projects.deps import ProjectViewer
from dotrix_backend.modules.workspace.projects.memory import MemoryUpdate, ProjectMemory

router = APIRouter(
    prefix="/workspaces/{workspace_id}/projects",
    tags=["projects"],
    responses=errors(401, 404),
)


class ProjectMemoryRead(BaseModel):
    note: str
    repository_fact: RepoMemoryFact | None


@router.get("/{project_id}/memory")
async def get_project_memory(
    access: ProjectViewer, user: CurrentUser, session: SessionDep, response: Response,
) -> ProjectMemoryRead:
    """Read your private note and the repository facts for this project."""
    response.headers["Cache-Control"] = "private, no-store"
    memory = ProjectMemory(session, access.project)
    return ProjectMemoryRead(note=await memory.note(user.id), repository_fact=await repository_fact(session, access.project))


@router.put("/{project_id}/memory", status_code=status.HTTP_204_NO_CONTENT)
async def save_project_memory(
    data: MemoryUpdate, access: ProjectViewer, user: CurrentUser, session: SessionDep,
) -> None:
    """Replace your private project note. An empty note forgets it."""
    await ProjectMemory(session, access.project).save(user.id, data.note)
