"""Provider-agnostic execution resource and token telemetry contract."""
from __future__ import annotations

from dataclasses import dataclass

from .sandbox import SandboxKind


@dataclass(frozen=True, slots=True)
class ExecutionUsage:
    """Resource and model usage emitted by a completed execution turn.

    Reserved so future commercial metering can consume one struct regardless of whether the turn
    ran in Docker, Docker Cloud, OpenShell, Cloudflare, or a local runner.
    """

    provider: SandboxKind | str
    sandbox_seconds: float = 0.0
    cpu_ms: int = 0
    peak_memory_mb: int = 0
    network_egress_bytes: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
