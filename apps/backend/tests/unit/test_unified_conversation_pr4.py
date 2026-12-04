from __future__ import annotations

import ast
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from dotrix_backend.api.features import get_features
from dotrix_backend.core.operations import Operations
from dotrix_backend.core.settings import Settings
from dotrix_backend.modules.execution.coordinator import RunCoordinator
from dotrix_backend.modules.execution.models import RunDispatch
from dotrix_backend.modules.intelligence.agents.coding_outcomes import start_ready_outcomes
from dotrix_backend.modules.intelligence.agents.models import AgentRun, RunKind, RunStatus
from dotrix_backend.modules.workspace.projects.models import ProjectStatus
from dotrix_backend.modules.workspace.projects.schemas import ProjectCreate, ProjectUpdate
from dotrix_backend.modules.workspace.projects.service import ProjectService
from dotrix_backend.modules.workspace.workspaces.models import Role

_BACKEND_SRC = Path(__file__).resolve().parents[2] / "src" / "dotrix_backend"
_FORBIDDEN_DIRECT_DISPATCH_NAMES = frozenset({
    "record_dispatch",
    "RunDispatcher",
    "expire_agent_leases",
    "expire_coding_leases",
})


def test_only_execution_module_uses_low_level_dispatch_primitives() -> None:
    violations: list[str] = []
    for py_file in sorted(_BACKEND_SRC.rglob("*.py")):
        rel = py_file.relative_to(_BACKEND_SRC).as_posix()
        if rel.startswith("modules/execution/"):
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in (
                "dotrix_backend.modules.execution.service",
                "execution.service",
            ):
                imported = {alias.name for alias in node.names}
                bad = imported & _FORBIDDEN_DIRECT_DISPATCH_NAMES
                if bad:
                    violations.append(f"{rel}:{node.lineno} imports {sorted(bad)}")
    assert violations == []


def test_settings_unified_conversation_rollout_and_rollback() -> None:
    jwt = "test-only-jwt-secret-not-used-anywhere-else"
    db = "postgresql+asyncpg://localhost/unused"
    redis = "redis://127.0.0.1:6379/0"
    base_deployed = {
        "database_url": db,
        "jwt_secret": jwt,
        "email_backend": "sendly",
        "sendly_api_key": "sk_test_123",
        "rate_limits": "redis",
        "coding_sandbox": "off",
        "redis_url": redis,
    }
    assert Settings(env="development", database_url=db, jwt_secret=jwt).unified_conversation_enabled is False
    assert Settings(env="test", database_url=db, jwt_secret=jwt).unified_conversation_enabled is False
    assert Settings(env="staging", **base_deployed).unified_conversation_enabled is True
    assert Settings(env="production", **base_deployed).unified_conversation_enabled is False
    # Rollback rehearsal: disabling the default overrides staging back to False cleanly.
    assert Settings(env="staging", unified_conversation_default=False, **base_deployed).unified_conversation_enabled is False
    assert Settings(env="production", unified_conversation_default=True, **base_deployed).unified_conversation_enabled is True


async def test_features_endpoint_exposes_unified_conversation_default() -> None:
    jwt = "test-only-jwt-secret-not-used-anywhere-else"
    db = "postgresql+asyncpg://localhost/unused"
    staging = Settings(
        env="staging",
        database_url=db,
        jwt_secret=jwt,
        email_backend="sendly",
        sendly_api_key="sk_test_123",
        rate_limits="redis",
        coding_sandbox="off",
    )
    features = await get_features(staging)
    assert features.unified_conversation_default is True

    rollback = Settings(
        env="staging",
        unified_conversation_default=False,
        database_url=db,
        jwt_secret=jwt,
        email_backend="sendly",
        sendly_api_key="sk_test_123",
        rate_limits="redis",
        coding_sandbox="off",
    )
    assert (await get_features(rollback)).unified_conversation_default is False


async def test_project_service_create_sets_flag_and_update_rolls_back_with_audit() -> None:
    ws_id, user_id = uuid.uuid4(), uuid.uuid4()
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    created_projects = []

    def add_capture(obj: object) -> None:
        if hasattr(obj, "unified_conversation"):
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()  # type: ignore[attr-defined]
            if getattr(obj, "created_at", None) is None:
                from datetime import UTC, datetime

                now = datetime.now(UTC)
                obj.created_at = now  # type: ignore[attr-defined]
                obj.updated_at = now  # type: ignore[attr-defined]
                obj.rev = 1  # type: ignore[attr-defined]
            obj.automatic_model_routing = getattr(obj, "automatic_model_routing", None) or False  # type: ignore[attr-defined]
            obj.status = getattr(obj, "status", None) or ProjectStatus.PLANNING  # type: ignore[attr-defined]
            obj.knowledge_revision = getattr(obj, "knowledge_revision", None) or 0  # type: ignore[attr-defined]
            created_projects.append(obj)

    session.add.side_effect = add_capture

    async def refresh_noop(obj: object) -> None:
        return None

    session.refresh = AsyncMock(side_effect=refresh_noop)
    service = ProjectService(session)
    service.projects = SimpleNamespace(
        key_exists=AsyncMock(return_value=False),
        list=AsyncMock(return_value=[]),
        add=add_capture,
    )  # type: ignore[assignment]

    user = SimpleNamespace(id=user_id)
    with patch("dotrix_backend.modules.workspace.projects.service.scaffold_project", new=AsyncMock()):
        proj_read = await service.create(
            ws_id,
            user,  # type: ignore[arg-type]
            ProjectCreate(key="UNI", name="Unified"),
            default_model="openai:gpt-5",
            unified_conversation=True,
        )
    assert proj_read.unified_conversation is True

    project_obj = created_projects[0]
    audits: list[tuple[str, dict]] = []
    fake_audit = SimpleNamespace(record=lambda **kw: audits.append((kw["action"], kw["details"])))
    actor = SimpleNamespace(user_id=user_id, role=Role.OWNER)
    with patch("dotrix_backend.modules.workspace.projects.service.AuditLog", return_value=fake_audit):
        updated = await service.update(
            project_obj,
            ProjectUpdate(unified_conversation=False),
            actor,  # type: ignore[arg-type]
        )
    assert updated.unified_conversation is False
    assert ("project.unified_conversation_changed", {"from": True, "to": False}) in audits


async def test_coding_outcomes_routes_kick_through_run_coordinator() -> None:
    ws_id, run_id, thread_id, proj_id = (uuid.uuid4() for _ in range(4))
    session = AsyncMock()
    session.add = MagicMock()
    root = AgentRun(
        id=run_id,
        workspace_id=ws_id,
        project_id=proj_id,
        thread_id=thread_id,
        kind=RunKind.CHAT,
        status=RunStatus.WAITING_DEPENDENCY,
        dispatch_generation=1,
        lease_token=1,
        message="Follow up",
    )
    session.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: [(ws_id, run_id)]))
    session.scalar = AsyncMock(side_effect=[proj_id, None, root, None, False])

    @asynccontextmanager
    async def factory():
        yield session

    fake_queue = SimpleNamespace(queue_name="arq:queue")
    runner = SimpleNamespace(session_factory=factory, outbox=fake_queue, queue=fake_queue, stop_reasons=fake_queue)
    fake_dispatch = RunDispatch(
        id=uuid.uuid4(),
        workspace_id=ws_id,
        agent_run_id=run_id,
        generation=2,
        queue_name="arq:queue",
        payload={},
    )

    with (
        patch.object(RunCoordinator, "prepare_dispatch", return_value=fake_dispatch) as prep,
        patch.object(RunCoordinator, "kick_dispatch", new=AsyncMock()) as kick,
    ):
        await start_ready_outcomes(runner)

    prep.assert_called_once()
    kick.assert_awaited_once_with(factory, fake_queue, ws_id, fake_dispatch.id)


async def test_operations_snapshot_exposes_run_coordinator_metrics() -> None:
    today = {
        b"first_nova_event": b"2",
        b"first_nova_event_total_ms": b"300",
        b"run_dispatch_published": b"14",
        b"run_conversation_lease_expired": b"3",
        b"run_coding_lease_expired": b"1",
        b"run_coding_reconciled": b"2",
    }

    class _FakePipe:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def hgetall(self, *_):
            return None

        def get(self, *_):
            return None

        async def execute(self):
            return ({}, None, today)

    fake_redis = SimpleNamespace(pipeline=lambda transaction=False: _FakePipe())
    snap = await Operations(fake_redis).snapshot()
    assert snap is not None
    assert snap.run_dispatches_published_today == 14
    assert snap.conversation_leases_expired_today == 3
    assert snap.coding_leases_expired_today == 1
    assert snap.coding_runs_reconciled_today == 2
