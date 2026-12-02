# Plan 01: Extract `packages/execution` (`dotrix_execution`)

## Goal

Separate **how** coding workloads run (sandbox lifecycle, engine CLI/ACP adapters, egress/network config, checkout checkpoints, usage telemetry) from **whether** a person is allowed to run them (workspace permissions, session admission, leases, BYOK key decryption, Inbox approvals, GitHub PR publication, and `coding/outcomes.py`).

## Verified baseline (`apps/backend/src/dotrix_backend/modules/coding/`)

`coding/` is currently the largest module in the backend (**31 files, 11,455 LOC**). Its files split cleanly along a single product-vs-execution seam:

| Stays in `apps/backend` (Product, Auth, Governance) | Moves to `packages/execution` (Runtime & Sandbox Mechanics) |
| --- | --- |
| `router.py` (629), `schemas.py` (523), `models.py` (388) | `tools.py` (1,405) → `engines/{fx,claude_code,codex,opencode,antigravity}/` |
| `service.py` (1,183), `inputs.py` (431), `outcomes.py` (45) | `sandbox.py` (566) → shared base helpers in `contracts/sandbox.py` + `providers/` |
| `brief.py` (220), `planning.py` (109), `workers.py` (211) | `docker_cloud.py` (676) → `providers/docker_cloud/` |
| `github_reviews.py` (378), `secrets.py` (544), `environments.py` (109) | `warm.py` (132), `network.py` (154), `fences.py` (23), `capabilities.py` (63) |
| `runner.py` (1,971) — split: orchestration/DB state stays; driver loop delegates to `dotrix_execution` | `recovery.py` (238) patch/checkpoint primitives → `checkpoints/` |
| `local.py` (356), `files.py` (300), `live.py` (122), `stream.py` (98) | Shared `local/` worktree & protocol contracts (reused by `apps/cli` too) |

## Target package layout

```text
packages/execution/
├── pyproject.toml
├── src/
│   └── dotrix_execution/
│       ├── __init__.py
│       ├── contracts/
│       │   ├── sandbox.py       # SandboxProvider, SandboxHandle, SandboxSpec, ExecResult
│       │   ├── runtime.py       # CodingEngine, TurnRequest, TurnEvent, SteeringInbox
│       │   ├── workspace.py     # WorkspaceCheckout, SliceWorkspaceSpec (Swarm-ready)
│       │   └── usage.py         # ExecutionUsage, ResourceTelemetry (metering-ready)
│       ├── providers/
│       │   ├── docker_cloud/    # Docker Cloud sandboxes + gVisor warm pool
│       │   ├── openshell/       # OpenShell gateway adapter
│       │   ├── cloudflare/      # Cloudflare Sandbox provider (new)
│       │   └── local/           # Local worktree / native namespace protocol types
│       ├── engines/
│       │   ├── fx/              # Kai fx ACP adapter
│       │   ├── claude_code/     # Headless Claude Code adapter
│       │   ├── codex/           # Headless Codex adapter
│       │   ├── opencode/        # Headless OpenCode adapter
│       │   └── antigravity/     # Google Antigravity CLI (`agy`) adapter
│       ├── checkpoints/         # Bounded encrypted git-patch checkpoint helpers
│       ├── fences.py            # Untrusted data fencing utilities
│       └── telemetry/           # Structured duration, exit, and token/resource events
└── tests/
    ├── test_contracts.py
    ├── test_engines.py
    └── test_providers.py
```

## Boundary rule (enforced in CI)

Add `"packages/execution"` to `scripts/check_boundaries.py`:

```python
"packages/execution": {
    "apps", "dotrix_backend", "dotrix_cli", "fastapi", "typer", "sqlalchemy", "alembic"
},
```

- `packages/execution` may import standard library, pure runtime SDKs, and `dotrix_engine` contracts if strictly needed — **never** `dotrix_backend`, FastAPI, SQLAlchemy, or Alembic.
- `apps/backend` and `apps/cli` both depend on `dotrix-execution` as a workspace package in `pyproject.toml` / `uv.lock`.

## Incremental PR sequence

1. **PR 1A — Scaffold `packages/execution` + pure contracts + CI guard:**
   - Create `packages/execution/pyproject.toml`, `contracts/{sandbox,runtime,workspace,usage}.py`, `fences.py`, and `capabilities.py`.
   - Register in root `pyproject.toml` workspace members, `uv.lock`, `scripts/check_boundaries.py`, and `scripts/affected.py`.
   - Keep `modules/coding/fences.py` and `modules/coding/capabilities.py` as thin re-exports.
2. **PR 1B — Extract coding engine adapters (`tools.py` 1,405 LOC → `dotrix_execution.engines`):**
   - Split `tools.py` into `engines/{fx,claude_code,codex,opencode,antigravity}/` implementing `CodingEngine`.
   - Preserve the critical invariant: user-facing steps/errors/commit messages never expose engine names (keep the existing engine-redaction unit tests green).
3. **PR 1C — Extract sandbox providers (`sandbox.py`, `docker_cloud.py`, `warm.py`, `network.py`):**
   - Move Docker Cloud, OpenShell, shared warm pool, and egress network policy builders into `dotrix_execution.providers.*`.
   - Add the `providers/cloudflare/` skeleton implementing `SandboxProvider` behind feature flags.
4. **PR 1D — Slim `coding/runner.py` (1,971 LOC → <700 LOC):**
   - Extract patch-checkpoint helpers into `dotrix_execution.checkpoints` and move the engine-execution loop behind `dotrix_execution.RunnerDriver`, leaving `coding/runner.py` focused on DB state transitions, leases, outbox events, and Juno review handoff.

## Reserved extension points

- **Swarm (post-Arch-V2):** `contracts/workspace.py` includes `SliceWorkspaceSpec(session_id, slice_id, base_ref, branch_name)` and `SandboxProvider.acquire(spec)` accepts an explicit `slice_id`, so parallel Kai workers in one Swarm session can lease isolated sandboxes or worktrees without changing single-session callers (`slice_id=None`).
- **Billing / Metering (paused):** `contracts/usage.py` defines `ExecutionUsage(provider, sandbox_seconds, cpu_ms, peak_memory_mb, network_egress_bytes, engine_tokens)` emitted on every completed turn so future `modules/commercial/metering` only subscribes to this struct.

## Verification

- `python3 scripts/check_boundaries.py` passes with `"packages/execution"` rules active.
- `uv run pytest packages/execution/tests` passes.
- `uv run pytest apps/backend/tests/unit apps/backend/tests/integration/test_coding.py apps/backend/tests/integration/test_sandbox_network.py apps/backend/tests/integration/test_shared_coding_outcomes.py` passes.
