"""Project-changing tools for an fx Nova turn: the same builders and approval rules as DeepAgents.

Documents (`write_file`, `edit_file`), the board (`create_issue`, `update_issue`, `comment_issue`), graph
links (`link_items`) and the work mode's own tools (`save_plan`, `start_coding`) reach the project only
through these. A change the run's effective contract doesn't allow without asking (the person's approval
mode, an owner's standing rule) waits for a person: the call saves a pending approval and hands the turn
off; once someone decides, the turn resumes from its journal and the same call (same execution ID) runs
with that person as approver, or hears it was rejected.

Every call is claimed in `agent_runtime_calls` in its own commit before it changes anything, and its
result saved after, so a resumed or recovered turn gets the saved result rather than changing the
project twice. A claimed call without a result was cut off: it is never run again unasked.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.errors import Forbidden
from dotrix_engine.catalog import group, tool_id
from dotrix_engine.contracts import AgentPolicy, AgentSpec
from dotrix_engine.pipelines import checkpoint_tool
from dotrix_engine.runtimes import RuntimeHandoff, RuntimeTool, RuntimeToolContext
from dotrix_engine.tools import ToolDef
from dotrix_engine.work_modes import planning_spec

from .models import AgentApproval, AgentRuntimeCall, ApprovalStatus, WorkMode
from .runtime_sessions import admit_runtime_run
from .runtime_tools import RuntimeRunScope
from .schemas import ArtifactRef, ToolReceipt
from .storage_backend import SessionFactory, agent_role
from .unattended import Unattended

CUT_OFF = ("Cut off: this change was interrupted before its result was saved, so it may or may not have gone "
           "through. Check the project before trying again, and tell the person.")
_KNOWLEDGE_TOOLS = ("write_file", "edit_file")
_MODE_TOOLS = {"save_plan", "start_coding", "spawn_coding"}


def call_key(execution_id: str, tool: str, args: dict) -> str:
    """One call's key: libfx's execution ID (the provider's tool call ID, which some providers reuse
    within a turn) with a digest of it, the tool and its arguments."""
    digest = hashlib.sha256(json.dumps([execution_id, tool, args], sort_keys=True, default=str).encode()).hexdigest()
    return f"{execution_id[:64]}:{digest[:24]}"


ToolActivity = Callable[[str, str, str], Awaitable[None]]
TRACKED_TOOLS = {
    "read_file": "Read project document",
    "write_file": "Write project document",
    "edit_file": "Edit project document",
    "create_issue": "Create issue",
}


def observe_tool(tool: RuntimeTool, emit: ToolActivity) -> RuntimeTool:
    label = TRACKED_TOOLS.get(tool.name)
    if label is None:
        return tool

    async def execute(arguments: dict, context: RuntimeToolContext) -> Any:
        async def invoke() -> Any:
            if tool.execute_scoped is not None:
                return await tool.execute_scoped(arguments, context)
            assert tool.execute is not None
            return await tool.execute(arguments)

        if not context.execution_id:
            return await invoke()
        # Hash the host's call key again so neither provider IDs nor arguments leave the server.
        key = hashlib.sha256(call_key(context.execution_id, tool.name, arguments).encode()).hexdigest()
        await emit(key, label, "running")
        try:
            result = await invoke()
        except Exception:
            await emit(key, label, "failed")
            raise
        status = "completed"
        if isinstance(result, RuntimeHandoff):
            status = "awaiting_approval"
        elif isinstance(result, dict) and (error := result.get("error")):
            status = "rejected" if str(error).startswith("A person rejected this change") else "failed"
        await emit(key, label, status)
        return result

    return replace(tool, execute=None, execute_scoped=execute)


def approval_key(key: str) -> str:
    """The approval's interrupt_id for an fx call: distinct from LangGraph's interrupt IDs."""
    return f"fx:{key}"


@dataclass(frozen=True)
class _Change:
    name: str
    description: str
    schema: dict
    gated: bool
    make: Callable[[uuid.UUID | None], Callable[[dict], Awaitable[Any]]]
    mode_tool: ToolDef | None = None


def _dotrix_path(value: Any) -> Any:
    return "/dotrix/" + value.removeprefix("/dotrix/").lstrip("/") if isinstance(value, str) else value


def _schema(fn: Any) -> tuple[str, str, dict]:
    tool = fn if isinstance(fn, ToolDef) else ToolDef.from_function(coroutine=fn)
    return tool.name, tool.description, tool.args_schema.model_json_schema()


def _invoke(fn: Any) -> Callable[[dict], Awaitable[Any]]:
    tool = fn if isinstance(fn, ToolDef) else ToolDef.from_function(coroutine=fn)
    return tool.ainvoke


def _changes(sessions: SessionFactory, scope: RuntimeRunScope, spec: AgentSpec, policy: AgentPolicy,
             unattended: Unattended, work_mode: WorkMode | None, mode_context: Any, *,
             write_prefix: str | None = None, write_paths: list[str] | None = None,
             checkpoint: bool = False, checkpoint_gated: bool = True,
             required_approved_document: str | None = None) -> list[_Change]:
    """Every change the run's agent may make in this run, with whether it asks a person first."""
    from .board_tools import BoardContext, build_board_tools
    from .graph_tools import build_graph_tools
    from .storage_backend import PlatformKnowledgeBackend
    from .work_modes import codes, lead_tools

    if work_mode is WorkMode.PLAN:
        spec = planning_spec(spec)

    def asks(group_id: str) -> bool:
        return not all(spec.allowed(action) for action in group(group_id).actions)

    def board(approved_by_id: uuid.UUID | None) -> BoardContext:
        return BoardContext(sessions, scope.workspace_id, scope.project_id, scope.requested_by_id, approved_by_id,
                            policy=policy, unattended=unattended, coding=codes(work_mode), mode_context=mode_context)

    changes: list[_Change] = []
    if spec.can("knowledge.write"):
        def backend(approved_by_id: uuid.UUID | None) -> PlatformKnowledgeBackend:
            return PlatformKnowledgeBackend(sessions, workspace_id=scope.workspace_id, project_id=scope.project_id,
                                            instructed_by_id=scope.requested_by_id, approved_by_id=approved_by_id,
                                            policy=policy, unattended=unattended, write_prefix=write_prefix,
                                            write_paths=[required_approved_document] if required_approved_document else write_paths,
                                            run_id=scope.run_id,
                                            read_versions=scope.read_versions)

        def path(value: str) -> str:
            return "/" + value.removeprefix("/dotrix/").lstrip("/")

        def write(approved_by_id):
            async def call(args: dict) -> dict:
                return asdict(await backend(approved_by_id).awrite(path(args["file_path"]), args["content"]))
            return call

        def edit(approved_by_id):
            async def call(args: dict) -> dict:
                return asdict(await backend(approved_by_id).aedit(
                    path(args["file_path"]), args["old_string"], args["new_string"], bool(args.get("replace_all")),
                ))
            return call

        gated = required_approved_document is not None or asks("knowledge.write")
        changes += [
            _Change("write_file", "Write a project document under /dotrix/ (a new file, or all of an existing one).",
                    {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}},
                     "required": ["file_path", "content"]}, gated, write),
            _Change("edit_file", "Replace text in a project document under /dotrix/.",
                    {"type": "object", "properties": {
                        "file_path": {"type": "string"}, "old_string": {"type": "string"},
                        "new_string": {"type": "string"}, "replace_all": {"type": "boolean", "default": False}},
                     "required": ["file_path", "old_string", "new_string"]}, gated, edit),
        ]
    if required_approved_document is not None:
        return changes
    _, writes, _ = build_board_tools(board(None))
    links = [fn for fn in build_graph_tools(board(None)) if fn.__name__ == "link_items"]
    for index, fn in enumerate([*writes, *links]):
        group_id = tool_id(ToolDef.from_function(coroutine=fn))
        if group_id is None or not spec.can(group_id):
            continue
        name, description, schema = _schema(fn)
        is_link = index >= len(writes)

        def make(approved_by_id, *, _index=index, _link=is_link):
            ctx = board(approved_by_id)
            built = [fn for fn in build_graph_tools(ctx) if fn.__name__ == "link_items"] if _link else build_board_tools(ctx)[1]
            return _invoke(built[_index - len(writes) if _link else _index])

        changes.append(_Change(name, description, schema, asks(group_id), make))
    for fn in lead_tools(work_mode, mode_context) if mode_context is not None else []:
        name, description, schema = _schema(fn)
        if name in _MODE_TOOLS:
            changes.append(_Change(name, description, schema, False, lambda _approver, _fn=fn: _invoke(_fn), fn))
    if checkpoint:
        cp_tool = checkpoint_tool()
        cp_name, cp_desc, cp_schema = _schema(cp_tool)
        changes.append(_Change(cp_name, cp_desc, cp_schema, checkpoint_gated,
                               lambda _approver, _fn=cp_tool: _invoke(_fn)))
    return changes


def build_change_receipt(activity_id: str, tool: str, args: dict[str, Any], result: Any) -> dict[str, Any]:
    """Build a typed ToolReceipt for a project-changing tool execution."""
    failed = isinstance(result, dict) and bool(result.get("error"))
    status = "failed" if failed else "completed"
    artifacts: list[ArtifactRef] = []
    pub_result = "not_applicable"
    summary: str | None = None

    if failed:
        summary = str(result.get("error"))[:240]
    elif tool in _KNOWLEDGE_TOOLS:
        path = str(args.get("file_path") or "")
        if path:
            artifacts = [ArtifactRef(kind="document", path=path)]
        pub_result = "published"
        summary = f"Updated {path}" if path else f"Ran {tool}"
    elif tool in ("create_issue", "update_issue", "comment_issue"):
        issue_ref: str | None = None
        if isinstance(result, dict):
            raw = result.get("key") or result.get("issue_key") or result.get("id")
            if raw is not None:
                issue_ref = str(raw)
        if issue_ref is None:
            raw_arg = args.get("issue_key") or args.get("key")
            if raw_arg is not None:
                issue_ref = str(raw_arg)
        if issue_ref:
            artifacts = [ArtifactRef(kind="issue", id=issue_ref)]
        pub_result = "published"
        summary = f"{tool.replace('_', ' ')} {issue_ref or ''}".strip()
    elif tool == "link_items":
        src = str(args.get("source") or "")
        dst = str(args.get("target") or "")
        if src or dst:
            artifacts = [ArtifactRef(kind="graph_link", id=f"{src}->{dst}")]
        pub_result = "published"
        summary = f"Linked {src} -> {dst}".strip()
    else:
        summary = f"Completed {tool}"

    return ToolReceipt(
        activity_id=activity_id,
        tool=tool,
        status=status,  # type: ignore[arg-type]
        artifacts=artifacts,
        check_status="unrun",
        exit_code=None,
        publication_result=pub_result,  # type: ignore[arg-type]
        summary=summary,
    ).model_dump(mode="json")


def fx_change_tools(
    sessions: SessionFactory, secrets: Secrets, *, scope: RuntimeRunScope, spec: AgentSpec, policy: AgentPolicy,
    unattended: Unattended, work_mode: WorkMode | None, mode_context: Any, authorize: Callable[[], Awaitable[None]],
    write_prefix: str | None = None, write_paths: list[str] | None = None,
    checkpoint: bool = False, checkpoint_gated: bool = True, required_approved_document: str | None = None,
    tool_activity: Callable[..., Awaitable[None]] | None = None,
) -> list[RuntimeTool]:
    """The run's project-changing tools, each going through at most once (see the module docstring).

    `spec` is the run's effective contract (standing rules and the approval mode already applied, Manual
    for a recovered attempt); `authorize` rechecks the runtime binding before every call."""
    if spec.handle != scope.agent:
        raise ValueError("fx changes must match the admitted run's agent")

    def execute_for(change: _Change):
        async def execute(arguments: dict, context: RuntimeToolContext) -> Any:
            if context.session_id != scope.session_id or not context.execution_id:
                raise Forbidden("This change has no bound runtime call")
            await authorize()
            args = {**arguments, "file_path": _dotrix_path(arguments["file_path"])} if (
                change.name in _KNOWLEDGE_TOOLS and "file_path" in arguments) else dict(arguments)
            if required_approved_document and args.get("file_path") != f"/dotrix/{required_approved_document}":
                return {"error": f"This draft may only propose changes to /dotrix/{required_approved_document}"}
            if change.name in _KNOWLEDGE_TOOLS and not policy.can_write(scope.agent, args["file_path"].removeprefix("/dotrix/")):
                # Its folder access refuses it whoever approves: say so now, rather than ask a person first.
                return {"error": f"Permission denied: {spec.name} can't write {args['file_path']}; propose the change instead"}
            key = call_key(context.execution_id, change.name, args)
            created_approval: AgentApproval | None = None
            async with sessions() as session:
                await admit_runtime_run(session, scope.workspace_id, scope.run_id, scope.lease_token)
                call = await session.scalar(select(AgentRuntimeCall).where(
                    AgentRuntimeCall.workspace_id == scope.workspace_id, AgentRuntimeCall.run_id == scope.run_id,
                    AgentRuntimeCall.execution_id == key,
                ))
                if call is not None:
                    if call.tool != change.name:
                        raise Forbidden("This runtime call was a different change")
                    return json.loads(secrets.decrypt(call.encrypted_result)) if call.encrypted_result else {"error": CUT_OFF}
                approver: uuid.UUID | None = None
                approval_id: uuid.UUID | None = None
                if change.gated:
                    approval = await session.scalar(select(AgentApproval).where(
                        AgentApproval.workspace_id == scope.workspace_id, AgentApproval.run_id == scope.run_id,
                        AgentApproval.interrupt_id == approval_key(key),
                    ))
                    if approval is None:
                        created_approval = await _ask(session, scope, key, change.name, args)
                        await session.commit()
                    else:
                        if approval.tool != change.name or approval.args != _jsonable(args):
                            raise Forbidden("This runtime call doesn't match the change that was decided")
                        if approval.status is ApprovalStatus.PENDING:
                            return RuntimeHandoff()
                        if approval.status is ApprovalStatus.REJECTED:
                            reason = f": {approval.reason}" if approval.reason else ""
                            if change.name == "checkpoint":
                                from .service import STOP_MESSAGE

                                return {"message": STOP_MESSAGE.format(reason=reason)}
                            return {"error": f"A person rejected this change{reason}. Don't make it; say what you'd do instead."}
                        if change.name == "checkpoint" and (approval.reason or "").strip():
                            from .service import STEER_MESSAGE

                            return {"message": STEER_MESSAGE.format(reason=approval.reason)}
                        approver, approval_id = approval.decided_by_id, approval.id
                        if approver is None:
                            return {"error": "The person who approved this change is gone; ask again"}
                if created_approval is None:
                    session.add(AgentRuntimeCall(
                        workspace_id=scope.workspace_id, run_id=scope.run_id, execution_id=key, tool=change.name,
                        approval_id=approval_id, started_at=datetime.now(UTC),
                    ))
                    await session.commit()
            if created_approval is not None:
                if tool_activity is not None:
                    label = f"{change.name} {created_approval.target or ''}".strip()
                    await tool_activity(key, label, "awaiting_approval", approval_id=str(created_approval.id))
                return RuntimeHandoff()
            try:
                with agent_role(scope.agent):
                    if change.mode_tool is not None:
                        # Preserve the host-owned journal key for Kai handoffs across approval and recovery.
                        call_id = key if change.name == "spawn_coding" else context.execution_id
                        result = await change.mode_tool.ainvoke(args, call_id=call_id)
                    else:
                        result = await change.make(approver)(args)
            except ValidationError as exc:
                result = {"error": str(exc)}
            receipt = build_change_receipt(key, change.name, args, result)
            async with sessions() as session:
                call = await session.scalar(select(AgentRuntimeCall).where(
                    AgentRuntimeCall.workspace_id == scope.workspace_id, AgentRuntimeCall.run_id == scope.run_id,
                    AgentRuntimeCall.execution_id == key,
                ).with_for_update())
                assert call is not None
                call.encrypted_result = secrets.encrypt(json.dumps(result, default=str))
                call.receipt = receipt
                call.finished_at = datetime.now(UTC)
                await session.commit()
            if tool_activity is not None:
                target_label = str(args.get("file_path") or args.get("title") or args.get("issue_key") or "").strip()
                label = f"{change.name} {target_label}".strip()
                await tool_activity(
                    key,
                    label,
                    receipt["status"],
                    approval_id=str(approval_id) if approval_id else None,
                    receipt=receipt,
                )
            return json.loads(json.dumps(result, default=str))
        return execute

    return [RuntimeTool(change.name, change.description, change.schema, writes=True, hands_off=True,
                        execute_scoped=execute_for(change))
            for change in _changes(sessions, scope, spec, policy, unattended, work_mode, mode_context,
                                   write_prefix=write_prefix, write_paths=write_paths,
                                   checkpoint=checkpoint, checkpoint_gated=checkpoint_gated,
                                   required_approved_document=required_approved_document)]


async def apply_approved_fx_change(
    sessions: SessionFactory,
    secrets: Secrets,
    *,
    scope: RuntimeRunScope,
    spec: AgentSpec,
    policy: AgentPolicy,
    unattended: Unattended,
    work_mode: WorkMode | None,
    approval: AgentApproval,
    tool_activity: Callable[..., Awaitable[None]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply an approved project-changing tool call once (idempotent across ACP resume/restart)."""
    activity_id = approval.activity_id or (
        approval.interrupt_id.removeprefix("fx:") if approval.interrupt_id else str(approval.id)
    )
    args = dict(approval.args or {})
    async with sessions() as session:
        await admit_runtime_run(session, scope.workspace_id, scope.run_id, scope.lease_token)
        existing_call = await session.scalar(
            select(AgentRuntimeCall)
            .where(
                AgentRuntimeCall.workspace_id == scope.workspace_id,
                AgentRuntimeCall.run_id == scope.run_id,
                AgentRuntimeCall.execution_id == activity_id,
            )
            .with_for_update()
        )
        if existing_call is not None:
            if existing_call.finished_at is None:
                err_receipt = build_change_receipt(activity_id, approval.tool, args, {"error": CUT_OFF})
                return {"error": CUT_OFF}, err_receipt
            saved_result = (
                json.loads(secrets.decrypt(existing_call.encrypted_result))
                if existing_call.encrypted_result
                else {}
            )
            saved_receipt = existing_call.receipt or build_change_receipt(activity_id, approval.tool, args, saved_result)
            return saved_result, saved_receipt

        session.add(
            AgentRuntimeCall(
                workspace_id=scope.workspace_id,
                run_id=scope.run_id,
                execution_id=activity_id,
                tool=approval.tool,
                approval_id=approval.id,
                started_at=datetime.now(UTC),
            )
        )
        await session.commit()

    changes = _changes(sessions, scope, spec, policy, unattended, work_mode, mode_context=None, checkpoint=False)
    change = next((item for item in changes if item.name == approval.tool), None)
    if change is None:
        result: Any = {"error": f"Tool `{approval.tool}` is unavailable for the current permissions"}
    elif approval.decided_by_id is None:
        result = {"error": "The person who approved this change is gone; ask again"}
    else:
        try:
            with agent_role(scope.agent):
                result = await change.make(approval.decided_by_id)(args)
        except ValidationError as exc:
            result = {"error": str(exc)}

    receipt = build_change_receipt(activity_id, approval.tool, args, result)
    normalized = json.loads(json.dumps(result, default=str))
    async with sessions() as session:
        call = await session.scalar(
            select(AgentRuntimeCall)
            .where(
                AgentRuntimeCall.workspace_id == scope.workspace_id,
                AgentRuntimeCall.run_id == scope.run_id,
                AgentRuntimeCall.execution_id == activity_id,
            )
            .with_for_update()
        )
        assert call is not None
        call.encrypted_result = secrets.encrypt(json.dumps(normalized, default=str))
        call.receipt = receipt
        call.finished_at = datetime.now(UTC)
        await session.commit()

    if tool_activity is not None:
        label = f"{approval.tool} {approval.target or ''}".strip()
        await tool_activity(
            activity_id,
            label,
            receipt["status"],
            approval_id=str(approval.id),
            receipt=receipt,
        )
    return normalized if isinstance(normalized, dict) else {"result": normalized}, receipt


async def _ask(session: Any, scope: RuntimeRunScope, key: str, tool: str, args: dict) -> AgentApproval:
    """A pending approval for this call, shown and decided like any other (AgentService.decide)."""
    from dotrix_backend.modules.knowledge.repository import KnowledgeRepository

    from .runner import _preview

    files = {}
    if tool in _KNOWLEDGE_TOOLS:
        files = {f"/dotrix/{f.path}": f.content for f in await KnowledgeRepository(session).list_files(scope.project_id)}
    target, diff = _preview({"tool": tool, "args": args}, files)
    position = await session.scalar(select(func.coalesce(func.max(AgentApproval.position) + 1, 0)).where(
        AgentApproval.run_id == scope.run_id))
    approval = AgentApproval(
        id=uuid.uuid4(),
        workspace_id=scope.workspace_id,
        run_id=scope.run_id,
        project_id=scope.project_id,
        position=position,
        interrupt_id=approval_key(key),
        activity_id=key,
        tool=tool,
        agent=scope.agent,
        args=_jsonable(args),
        target=target,
        diff=diff,
        status=ApprovalStatus.PENDING,
        created_at=datetime.now(UTC),
    )
    session.add(approval)
    return approval


def _jsonable(args: dict) -> dict:
    from .runner import _jsonable as jsonable

    return jsonable(args)
