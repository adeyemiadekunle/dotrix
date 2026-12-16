"""Isolated coding sandbox providers (OpenShell, Docker Cloud, Cloudflare skeleton, and local)."""
from __future__ import annotations

from typing import Any

from .base import (
    CAPTURE_LIMIT,
    CLI_TIMEOUT,
    EXEC_TIMED_OUT,
    REPO_DIR,
    STDERR_TAIL,
    STOP_GRACE,
    TURN_PID,
    CodingSandbox,
    ExecResult,
    HostSecret,
    LineHandler,
    SandboxError,
    SandboxSession,
    _tar_of,
    interruptible,
    run_process,
)
from .cloudflare import CloudflareSandboxError, CloudflareSandboxProvider
from .docker_cloud import (
    DockerCloudApi,
    DockerCloudSandbox,
    DockerCloudSession,
    delete_sandbox,
    delete_secret,
    display_name,
    key_injection,
    size_for,
)
from .local import LocalSandbox, LocalSession, remove_tree
from .openshell import (
    OpenShellSandbox,
    OpenShellSession,
    openshell_endpoint,
    sandbox_policy,
    secret_profile,
)
from .warm import Released, Retire, WarmPool, close_quietly


def build_sandbox(settings: Any) -> CodingSandbox | None:
    """Instantiate the configured `CodingSandbox` provider from settings."""
    if settings.coding_sandbox == "openshell":
        return OpenShellSandbox(settings)
    if settings.coding_sandbox == "docker-cloud":
        return DockerCloudSandbox(settings)
    if settings.coding_sandbox == "local":
        return LocalSandbox()
    return None


__all__ = [
    "CAPTURE_LIMIT",
    "CLI_TIMEOUT",
    "EXEC_TIMED_OUT",
    "REPO_DIR",
    "STDERR_TAIL",
    "STOP_GRACE",
    "TURN_PID",
    "CloudflareSandboxError",
    "CloudflareSandboxProvider",
    "CodingSandbox",
    "DockerCloudApi",
    "DockerCloudSandbox",
    "DockerCloudSession",
    "ExecResult",
    "HostSecret",
    "LineHandler",
    "LocalSandbox",
    "LocalSession",
    "OpenShellSandbox",
    "OpenShellSession",
    "Released",
    "Retire",
    "SandboxError",
    "SandboxSession",
    "WarmPool",
    "_tar_of",
    "build_sandbox",
    "close_quietly",
    "delete_sandbox",
    "delete_secret",
    "display_name",
    "interruptible",
    "key_injection",
    "openshell_endpoint",
    "remove_tree",
    "run_process",
    "sandbox_policy",
    "secret_profile",
    "size_for",
]
