"""Cloudflare Sandboxes provider contract skeleton (pending transport wiring)."""
from __future__ import annotations

from dotrix_execution.contracts import (
    ExecResult as ContractExecResult,
)
from dotrix_execution.contracts import (
    SandboxHandle,
    SandboxKind,
    SandboxSpec,
)

from .base import SandboxError


class CloudflareSandboxError(SandboxError):
    """Raised when a Cloudflare Sandbox operation is unavailable or fails."""


class CloudflareSandboxProvider:
    """Skeleton `SandboxProvider` for Cloudflare Workers Sandboxes (Plan 01)."""

    kind = SandboxKind.CLOUDFLARE

    def __init__(self, *, account_id: str | None = None, worker_url: str | None = None) -> None:
        self.account_id = account_id
        self.worker_url = worker_url

    async def acquire(self, spec: SandboxSpec) -> SandboxHandle:
        raise CloudflareSandboxError(
            f"Cloudflare sandbox provider is not yet wired for session {spec.session_id}."
        )

    async def exec(
        self, handle: SandboxHandle, command: list[str], *, timeout_seconds: int = 60
    ) -> ContractExecResult:
        raise CloudflareSandboxError(
            f"Cloudflare sandbox provider cannot execute commands in {handle.sandbox_id}."
        )

    async def release(self, handle: SandboxHandle, *, keep_warm: bool = False) -> None:
        return None
