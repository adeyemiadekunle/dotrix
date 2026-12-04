"""The deepagents storage backend for a project's `.dotrix/` on the platform.

Agent file tools (ls, read_file, glob, grep, write_file, edit_file) land here.
Reads come from the knowledge store. Writes go through KnowledgeService, so the
per-agent folder permissions (FR-41), version history, and audit log all apply:
each write records which agent made it, who instructed the run, and who
approved the action.

Which agent is writing comes from LangGraph's run config: deepagents tags each
subagent's calls with `metadata.lc_agent_name`; anything else is the Project
Manager. Mounted at `/dotrix/` behind a CompositeBackend, so paths arrive here
as `/requirements/product.md`.

Built against deepagents 0.7.19 (pinned <0.8): the read/glob/grep helpers are
the same ones its StateBackend uses, so behaviour matches its other backends.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager, contextmanager
from contextvars import ContextVar
from typing import Any

from deepagents.backends.protocol import (
    BackendProtocol,
    DeleteResult,
    EditResult,
    FileData,
    FileDownloadResponse,
    FileInfo,
    FileUploadResponse,
    GlobResult,
    GrepResult,
    LsResult,
    ReadResult,
    WriteResult,
)
from deepagents.backends.utils import (
    InvalidGlobPatternError,
    _glob_search_files,
    grep_matches_from_files,
    perform_string_replacement,
    slice_read_response,
)
from langgraph.config import get_config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dotrix_backend.core.errors import DomainError
from dotrix_backend.modules.governance.audit.service import AuditLog
from dotrix_backend.modules.knowledge.models import AuthorType, KnowledgeFile, KnowledgeVersion
from dotrix_backend.modules.knowledge.repository import KnowledgeRepository
from dotrix_backend.modules.knowledge.service import Actor, KnowledgeService
from dotrix_backend.modules.workspace.projects.repository import ProjectRepository
from dotrix_engine.agent import role_for_agent_name
from dotrix_engine.contracts import AgentPolicy

from .unattended import Unattended, audit_action

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


_CURRENT_ROLE: ContextVar[str | None] = ContextVar("current_agent_role", default=None)


@contextmanager
def agent_role(role: str) -> Iterator[None]:
    """Bind the active agent handle for backends and board tools outside LangGraph."""
    token = _CURRENT_ROLE.set(role)
    try:
        yield
    finally:
        _CURRENT_ROLE.reset(token)


def current_agent_role() -> str:
    if (role := _CURRENT_ROLE.get()) is not None:
        return role
    try:
        metadata = get_config().get("metadata") or {}
    except RuntimeError:  # not inside a graph run
        metadata = {}
    return role_for_agent_name(metadata.get("lc_agent_name"))


class PlatformKnowledgeBackend(BackendProtocol):
    def __init__(
        self,
        session_factory: SessionFactory,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        instructed_by_id: uuid.UUID | None,
        approved_by_id: uuid.UUID | None = None,
        policy: AgentPolicy | None = None,
        unattended: Unattended | None = None,
        write_prefix: str | None = None,
        write_paths: list[str] | None = None,
        run_id: uuid.UUID | None = None,
        read_versions: dict[str, int] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.policy = policy  # the run's agent contracts (built-ins when None)
        self.workspace_id = workspace_id
        self.project_id = project_id
        self.instructed_by_id = instructed_by_id
        # Set only when a run resumes after a person approved its pending writes.
        self.approved_by_id = approved_by_id
        # Owners' standing rules: writes an agent may make without a person approving them.
        self.unattended = unattended
        self.write_prefix = write_prefix
        self.write_paths = frozenset(write_paths) if write_paths is not None else None
        # Overwriting a document someone changed after the agent read it would lose their edit,
        # as Claude Code's Write refuses to. `read_versions` is the version each path's last
        # read_file saw (shared by the run's backends where a runtime builds several); without
        # one, a person's change since the run started (`run_id`) refuses the overwrite instead,
        # which holds across an approval wait, a resume, or a restart.
        self.run_id = run_id
        self.read_versions = read_versions if read_versions is not None else {}
        self._versions: dict[str, int] = {}
        self._loaded = run_id is None  # what earlier backends of this run saw, read once on first need

    # -- reads -------------------------------------------------------------------------

    async def _files(self) -> dict[str, FileData]:
        async with self.session_factory() as session:
            files = await KnowledgeRepository(session).list_files(self.project_id)
        self._versions = {f"/{f.path}": f.version for f in files}
        return {
            f"/{f.path}": {
                "content": f.content,
                "encoding": "utf-8",
                "created_at": f.created_at.isoformat(),
                "modified_at": f.updated_at.isoformat(),
            }
            for f in files
        }

    async def aread(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        file = (await self._files()).get(file_path)
        if file is None:
            return ReadResult(error=f"File '{file_path}' not found")
        await self._saw(file_path, self._versions[file_path])
        return slice_read_response(file, offset, limit)

    async def als(self, path: str) -> LsResult:
        files = await self._files()
        prefix = path if path.endswith("/") else path + "/"
        entries: list[FileInfo] = []
        subdirs: set[str] = set()
        for key, data in files.items():
            if not key.startswith(prefix):
                continue
            rest = key[len(prefix):]
            if "/" in rest:
                subdirs.add(prefix + rest.split("/")[0] + "/")
                continue
            entries.append(
                {
                    "path": key,
                    "is_dir": False,
                    "size": len(data["content"].encode("utf-8")),
                    "modified_at": data.get("modified_at", ""),
                }
            )
        entries.extend({"path": d, "is_dir": True, "size": 0} for d in sorted(subdirs))
        return LsResult(entries=sorted(entries, key=lambda e: e["path"]))

    async def aglob(self, pattern: str, path: str | None = None) -> GlobResult:
        files = await self._files()
        try:
            result = _glob_search_files(files, pattern, path)
        except InvalidGlobPatternError as exc:
            return GlobResult(error=str(exc))
        if result == "No files found":
            return GlobResult(matches=[])
        return GlobResult(
            matches=[
                {"path": p, "is_dir": False, "size": len(files[p]["content"].encode("utf-8"))}
                for p in result.split("\n")
                if p in files
            ]
        )

    async def agrep(
        self, pattern: str, path: str | None = None, glob: str | None = None, *, max_count: int | None = None
    ) -> GrepResult:
        files = await self._files()
        return grep_matches_from_files(files, pattern, path if path is not None else "/", glob, max_count=max_count)

    # -- writes ------------------------------------------------------------------------

    async def awrite(self, file_path: str, content: str) -> WriteResult:
        await self._load_read_versions()
        error = await self._write(file_path, content, base_version=self.read_versions.get(file_path), overwrite=True)
        return WriteResult(error=error) if error else WriteResult(path=file_path)

    async def aedit(
        self, file_path: str, old_string: str, new_string: str, replace_all: bool = False
    ) -> EditResult:
        file = (await self._files()).get(file_path)
        if file is None:
            return EditResult(error=f"Error: File '{file_path}' not found")
        replaced = perform_string_replacement(file["content"], old_string, new_string, replace_all)
        if isinstance(replaced, str):
            return EditResult(error=replaced)
        new_content, occurrences = replaced
        # The version this edit was made against: a change between that read and the write fails.
        error = await self._write(file_path, new_content, base_version=self._versions[file_path])
        return EditResult(error=error) if error else EditResult(path=file_path, occurrences=int(occurrences))

    async def _write(
        self, file_path: str, content: str, *, base_version: int | None = None, overwrite: bool = False,
    ) -> str | None:
        """Write through KnowledgeService; returns an error message for the agent, or None."""
        if self.instructed_by_id is None:
            return "Permission denied: writes need a person's instruction and approval"
        agent = current_agent_role()
        path = file_path.lstrip("/")
        if self.write_prefix is not None and not path.startswith(self.write_prefix):
            return "Permission denied: repository discovery only writes docs/wiki/; keep human requirements and decisions separate"
        if self.write_paths is not None and path not in self.write_paths:
            return "Permission denied: this repository refresh only writes the selected wiki pages"
        approved_by_id, rule = self.approved_by_id, None
        if approved_by_id is None:
            # Not approved by a person in this step: only an owner's standing rule lets it through,
            # and only where the agent's folder access lets it write.
            if self.unattended is None:
                return "Permission denied: writes need a person's instruction and approval"
            if self.policy is not None and not self.policy.can_write(agent, path):
                return f"Permission denied: the {agent} agent can't write {path}"
            granted = self.unattended.grant(agent, "knowledge.write")
            if isinstance(granted, str):
                return f"Permission denied: {granted}"
            approved_by_id, rule = granted
        actor = Actor.agent_run(agent, self.instructed_by_id, approved_by_id, self.policy)
        async with self.session_factory() as session:
            project = await ProjectRepository(session).get(self.workspace_id, self.project_id)
            if project is None:
                return "Project not found"
            if overwrite and base_version is None and (changed := await self._changed_by_others(session, path)):
                return f"Error: {changed}"
            try:
                written = await KnowledgeService(session).write(project, path, content, actor, base_version=base_version)
            except DomainError as exc:
                return f"Error: {exc.detail}"
            await self._saw(file_path, written.version, session)
            if rule is not None:
                AuditLog(session).record(
                    workspace_id=self.workspace_id, project_id=self.project_id, action=audit_action("knowledge.write", rule),
                    target=path, actor_type=AuthorType.AGENT, agent=agent, instructed_by_id=self.instructed_by_id,
                    approved_by_id=approved_by_id, details={"rule": rule},
                )
            await session.commit()  # the run's record of what it saw, and any rule's audit
        return None

    async def _load_read_versions(self) -> None:
        """Bring in what this run's earlier backends read (before an approval wait, a resume or a
        restart). Versions seen here since win: they're newer."""
        if self._loaded:
            return
        self._loaded = True
        from .models import AgentRun

        async with self.session_factory() as session:
            saved = await session.scalar(select(AgentRun.read_versions).where(
                AgentRun.workspace_id == self.workspace_id, AgentRun.id == self.run_id))
        for path, version in (saved or {}).items():
            self.read_versions.setdefault(path, int(version))

    async def _saw(self, file_path: str, version: int, session: AsyncSession | None = None) -> None:
        """Record the version the agent has now seen of `file_path`, here and on the run."""
        self.read_versions[file_path] = version
        if self.run_id is None:
            return
        from sqlalchemy import func, update

        from .models import AgentRun

        stmt = update(AgentRun).where(AgentRun.workspace_id == self.workspace_id, AgentRun.id == self.run_id).values(
            read_versions=func.coalesce(AgentRun.read_versions, func.jsonb_build_object()).op("||")(
                func.jsonb_build_object(file_path, version)))
        if session is not None:
            await session.execute(stmt)  # committed with the write it records
            return
        async with self.session_factory() as own:
            await own.execute(stmt)
            await own.commit()

    async def _changed_by_others(self, session: AsyncSession, path: str) -> str | None:
        """Why overwriting `path` unread would lose someone else's change since the run started, or None."""
        if self.run_id is None:
            return None
        from .models import AgentRun

        started = await session.scalar(select(AgentRun.created_at).where(
            AgentRun.workspace_id == self.workspace_id, AgentRun.id == self.run_id))
        latest = await session.scalar(
            select(KnowledgeVersion).join(KnowledgeFile, KnowledgeFile.id == KnowledgeVersion.file_id).where(
                KnowledgeFile.project_id == self.project_id, KnowledgeFile.path == path,
                KnowledgeFile.deleted.is_(False), KnowledgeVersion.version == KnowledgeFile.version,
            ))
        if started is None or latest is None or latest.created_at <= started:
            return None
        if latest.author_type is AuthorType.AGENT and latest.instructed_by_id == self.instructed_by_id:
            return None  # this person's own agents wrote it
        return (f"/{path} changed since this conversation's turn started (version {latest.version}). "
                "Read it again and apply your change to what it says now.")

    # -- not offered to agents -----------------------------------------------------------

    async def adelete(self, file_path: str) -> DeleteResult:
        return DeleteResult(error="Agents can't delete project knowledge; ask a person")

    async def aupload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        return [FileUploadResponse(path=p, error="permission_denied") for p, _ in files]

    async def adownload_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        return [FileDownloadResponse(path=p, error="permission_denied") for p in paths]

    def _sync_unsupported(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("PlatformKnowledgeBackend is async-only; run agents with ainvoke")

    ls = read = write = edit = glob = grep = delete = upload_files = download_files = _sync_unsupported
