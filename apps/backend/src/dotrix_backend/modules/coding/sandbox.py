"""Compatibility shim for sandbox providers moved to `dotrix_execution.providers`."""
from __future__ import annotations

from dotrix_execution.providers import build_sandbox
from dotrix_execution.providers.base import (
    CAPTURE_LIMIT,
    CLI_TIMEOUT,
    EXEC_TIMED_OUT,
    REPO_DIR,
    STDERR_TAIL,
    STOP_GRACE,
    TURN_PID,
    CodingSandbox,
    ExecResult,
    LineHandler,
    SandboxError,
    SandboxSession,
    _tar_of,
    interruptible,
    run_process,
)
from dotrix_execution.providers.local import LocalSandbox, LocalSession
from dotrix_execution.providers.openshell import (
    OpenShellSandbox,
    OpenShellSession,
    openshell_endpoint,
    sandbox_policy,
    secret_profile,
)

__all__ = [
    "CAPTURE_LIMIT",
    "CLI_TIMEOUT",
    "EXEC_TIMED_OUT",
    "REPO_DIR",
    "STDERR_TAIL",
    "STOP_GRACE",
    "TURN_PID",
    "CodingSandbox",
    "ExecResult",
    "LineHandler",
    "LocalSandbox",
    "LocalSession",
    "OpenShellSandbox",
    "OpenShellSession",
    "SandboxError",
    "SandboxSession",
    "_tar_of",
    "build_sandbox",
    "interruptible",
    "openshell_endpoint",
    "run_process",
    "sandbox_policy",
    "secret_profile",
]
