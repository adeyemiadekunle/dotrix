"""Repository tools for a coding runtime whose ACP workspace is private."""

import json
from collections.abc import Awaitable, Callable
from typing import Literal

from ..repo_workspace import RepoWorkspaceCommand, RepoWorkspaceResult, contains_secret_leak
from .contracts import RuntimeTool, RuntimeToolContext, RuntimeToolError

Operation = Literal["list", "read", "patch", "exec"]
RepositoryExecutor = Callable[[RepoWorkspaceCommand], Awaitable[RepoWorkspaceResult]]


def repository_tools(execute: RepositoryExecutor, secret: str) -> tuple[RuntimeTool, ...]:
    """Delegate to the caller's authorized, turn-scoped executor."""

    def tool(operation: Operation, description: str, fields: dict[str, type], required: tuple[str, ...] = ()):
        async def invoke(args: dict, context: RuntimeToolContext):
            if args.keys() - fields.keys() or any(field not in args for field in required):
                raise RuntimeToolError("Invalid repository tool arguments")
            if any(type(value) is not fields[name] for name, value in args.items()):
                raise RuntimeToolError("Invalid repository tool argument types")
            result = await execute(RepoWorkspaceCommand(context.execution_id or "", operation, args))
            answer = json.dumps({
                "ok": result.ok, "data": result.data, "stdout": result.stdout, "stderr": result.stderr,
                "exit_code": result.exit_code, "error": result.error,
            })
            if contains_secret_leak(secret, answer):
                raise RuntimeToolError("The repository operation returned a protected credential")
            if operation != "exec" and not result.ok and result.error:
                raise RuntimeToolError(result.error)
            return answer

        return RuntimeTool(
            f"repo_{operation}", description,
            {"type": "object", "required": list(required), "additionalProperties": False,
             "properties": {name: {"type": {str: "string", bool: "boolean", int: "integer"}[kind]}
                            for name, kind in fields.items()}},
            execute_scoped=invoke, writes=operation in {"patch", "exec"},
        )

    return (
        tool("list", "List files in the worktree.", {"prefix": str}),
        tool("read", "Read a worktree text file.", {"path": str, "start_line": int, "end_line": int}, ("path",)),
        tool("patch", "Create, edit or delete a worktree text file.",
             {"path": str, "content": str, "old_text": str, "new_text": str, "delete": bool}, ("path",)),
        tool("exec", "Run a bounded shell command in the worktree sandbox.",
             {"command": str, "timeout_seconds": int}, ("command",)),
    )
