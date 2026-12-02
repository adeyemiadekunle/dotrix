"""Sandbox lifecycle contracts independent of backend authorization and storage models."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


class SandboxKind(enum.StrEnum):
    """Supported execution isolation backends."""

    DOCKER = "docker"
    DOCKER_CLOUD = "docker-cloud"
    OPENSHELL = "openshell"
    CLOUDFLARE = "cloudflare"
    LOCAL_NATIVE = "local-native"
    LOCAL_SBX = "local-sbx"


@dataclass(frozen=True, slots=True)
class NetworkPolicySpec:
    """Explicit network policy applied to a sandbox egress proxy or gateway."""

    mode: str = "none"
    allowed_hosts: tuple[str, ...] = ()
    dns_servers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SandboxSpec:
    """Instructions for acquiring or reusing an isolated execution container or worktree.

    `slice_id` is reserved for future Swarm parallel task slices within one session while keeping
    single-session execution unchanged when `None`.
    """

    session_id: str
    run_id: str
    image: str | None = None
    workdir: str = "/sandbox/repo"
    timeout_seconds: int = 1800
    env: dict[str, str] = field(default_factory=dict)
    network: NetworkPolicySpec = field(default_factory=NetworkPolicySpec)
    slice_id: str | None = None


@dataclass(frozen=True, slots=True)
class ExecResult:
    """Output of a single bounded command executed inside a sandbox or worktree."""

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_ms: int = 0


@dataclass(frozen=True, slots=True)
class SandboxHandle:
    """Opaque handle to an active or warm sandbox owned by a `SandboxProvider`."""

    provider: SandboxKind
    sandbox_id: str
    workdir: str
    reused: bool = False
    slice_id: str | None = None


@runtime_checkable
class SandboxProvider(Protocol):
    """Lifecycle interface implemented by Docker, Docker Cloud, OpenShell, Cloudflare, and local."""

    kind: SandboxKind

    async def acquire(self, spec: SandboxSpec) -> SandboxHandle: ...

    async def exec(
        self, handle: SandboxHandle, command: list[str], *, timeout_seconds: int = 60
    ) -> ExecResult: ...

    async def release(self, handle: SandboxHandle, *, keep_warm: bool = False) -> None: ...
