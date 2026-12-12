import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dotrix_backend.modules.execution.coding.authorization import authorized_project_requester
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_backend.modules.workspace.workspaces.models import Role
from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository


@pytest.mark.parametrize(("role", "visible", "allowed"), [
    (Role.OWNER, True, True),
    (Role.OWNER, False, False),
    (Role.GUEST, True, False),
    (None, False, False),
])
async def test_coding_requester_needs_current_permission_and_project_access(
    monkeypatch: pytest.MonkeyPatch, role: Role | None, visible: bool, allowed: bool,
) -> None:
    run = SimpleNamespace(workspace_id=uuid.uuid4(), project_id=uuid.uuid4(), requested_by_id=uuid.uuid4())
    project = object()
    member = SimpleNamespace(role=role) if role is not None else None
    monkeypatch.setattr(ProjectRepository, "get", AsyncMock(return_value=project))
    monkeypatch.setattr(MembershipRepository, "get", AsyncMock(return_value=member))
    can_see = AsyncMock(return_value=visible)
    monkeypatch.setattr(ProjectRepository, "can_see", can_see)

    assert await authorized_project_requester(AsyncMock(), run.workspace_id, run.project_id, run.requested_by_id) is (project if allowed else None)
    if role is Role.OWNER:
        can_see.assert_awaited_once_with(project, run.requested_by_id)
