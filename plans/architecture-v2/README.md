# Dotrix Architecture V2 — Implementation Plan

Generated from a source-level AST, import-graph, and hotspot audit of `staging` (commit `3e2c8a22`, 2026-12-02).

## Core architectural posture

Dotrix remains a **polyglot modular monolith with distributed execution capabilities** — keep the 6 apps (`admin`, `backend`, `cli`, `desktop`, `site`, `web`) and existing shared packages (`engine`, `api-client`, `ui`), and do **not** split into microservices.

Architecture V2 strengthens four boundaries in a strict, incremental order where every PR keeps CI, Alembic migrations, SQLAlchemy model discovery (`apps/backend/src/dotrix_backend/db/models.py`), and all 1,958+ backend tests green:

1. **Extract `packages/execution`** (sandbox providers, coding engine adapters, checkpoints, telemetry — zero FastAPI/SQLAlchemy/auth coupling).
2. **Enforce backend domain boundaries** across the 27 modules (resolving the 5 overlapping clusters and decomposing the `coding/` 11.5k LOC and `agents/` 11.1k LOC gravity wells).
3. **Adopt feature-first frontend architecture** in `apps/web/src/features/` while breaking up the measured monolith hotspots (`dotrix.css` 6,251 LOC, `Settings.tsx` 3,486 LOC, `Chat.tsx` 3,485 LOC, `Modals.tsx` 1,464 LOC, `live.ts` 1,269 LOC).
4. **Consolidate `infra/` and Cloudflare** (`deploy/cloudflare/` + `infra/coding/` + Dokploy) and expand AST boundary guards (`scripts/check_boundaries.py`, `scripts/check-boundaries.mjs`).

## Measured baseline (`staging` @ `3e2c8a22`)

| Surface | Baseline measurement | Primary hotspots |
| --- | --- | --- |
| `apps/backend` | 27 modules, ~40,400 LOC | `coding/` (31 files, 11,455 LOC), `agents/` (41 files, 11,095 LOC), `admin/` (2,797 LOC), `issues/` (2,230 LOC) |
| `packages/engine` | Shared agent orchestration & runtimes | `agent.py` (649 LOC), `runtimes/fx.py` (472 LOC), `web/fetch.py` (350 LOC) |
| `apps/web/src` | 139 files, ~42,800 LOC | `dotrix.css` (6,251 LOC), `screens/Settings.tsx` (3,486 LOC), `screens/Chat.tsx` (3,485 LOC), `overlays/Modals.tsx` (1,464 LOC), `data/live.ts` (1,269 LOC), `overlays/PopLayer.tsx` (1,214 LOC), `screens/Onboarding.tsx` (1,190 LOC), `overlays/Drawer.tsx` (1,134 LOC) |
| `packages/ui` | 62 files, 9,004 LOC | Healthy shared design system; keep generic primitives here |
| `packages/api-client` | 2 generated files, 31,452 LOC | Generated OpenAPI client |
| `infra/` + `deploy/` | Split across `infra/coding/` (30 files) and `deploy/` (18 files including `deploy/cloudflare/`) | Cloudflare Worker/Wrangler live under `deploy/cloudflare/`; 19 OpenShell policy YAMLs live flat in `infra/coding/` |
| Existing CI guards | `scripts/check_boundaries.py` (Python AST), `scripts/check-boundaries.mjs` (TS AST) | Already enforce app/package direction in `CI/guards`; ready to extend for `packages/execution`, backend domains, and web features |

## Execution order & status

| Phase | Plan | Scope | Depends on | Status |
| --- | --- | --- | --- | --- |
| Phase 1 | This folder (`plans/architecture-v2/`) | Source-level audit + self-contained implementation plans | Dev/staging release pipeline (done) | DONE (#381) |
| Phase 2 | [01-packages-execution.md](01-packages-execution.md) | Extract `packages/execution` (`dotrix_execution`) contracts, providers, engines, and CI guard | Phase 1 | DONE (#382, #384, #385, #392) |
| Phase 3 | [02-backend-domain-boundaries.md](02-backend-domain-boundaries.md) | Backend domain boundaries, overlap resolution, and Python AST domain rules | Phase 2 | IN PROGRESS (#387, #389, #390, #399, #401, #402, #404, #408; final PR 2H next) |
| Phase 4 | [03-web-feature-first.md](03-web-feature-first.md) | Feature-first `apps/web/src/features/` migration, hotspot splits, and TS feature-isolation guard | Phase 1 (can run in parallel with Phase 3) | DONE (#383, #386, #388, #391, #393, #395, #397, #403, #405, #407; PR 3I) |
| Phase 5 | [04-infra-cloudflare-and-guards.md](04-infra-cloudflare-and-guards.md) | Consolidate `infra/` (local, docker, cloudflare, deployment, observability) & CI `affected.py` | Phase 2 | DONE (#394, #396, #398) |

## Deferred & future seams (reserved, not built in Arch V2)

- **Commercial / Billing (`modules/commercial/`):** Intentionally paused per product decision while tier packaging is finalized. Architecture V2 reserves the `commercial/` domain slot (`billing`, `subscriptions`, `entitlements`, `metering`, `credits`) and emits provider-agnostic `ExecutionUsage` records from `packages/execution` so metering can plug in cleanly later without touching execution drivers.
- **Swarm (planned immediately after Arch V2):** Each Arch V2 plan explicitly marks the extension points Swarm will build on:
  - `packages/execution`: multi-slice `WorkspaceHandle` / concurrent sandbox leases per session (`01-packages-execution.md`).
  - Backend `intelligence/` + `governance/`: host-owned swarm message board, `@mention` wake-up scheduler, max-wakeup / token caps, and bounded automation playbooks (`02-backend-domain-boundaries.md`).
  - Web `features/coding/` + `features/chat/`: swarm roster/board side-panel and slice status cards (`03-web-feature-first.md`).

## Non-negotiable invariants across every PR

1. **Dotrix owns identities and governance:** People only see Nova, Lyra, Orion, Vega, Juno, Echo, and Kai — never underlying engines (`fx`, Claude Code, Codex, OpenCode, Antigravity). Authorization, session admission, leases, approvals, BYOK keys, audit, and human merge decisions stay in `apps/backend`.
2. **Zero big-bang rewrites:** Move one seam per PR with temporary re-export shims where needed; remove shims only after all internal imports and tests are migrated.
3. **Alembic & SQLAlchemy safety:** Never rename database tables or break `apps/backend/src/dotrix_backend/db/models.py` discovery during module reorganization.
4. **Target branch:** Every Architecture V2 PR targets `staging`, is validated via `CI` + staging dev releases, and promotes to `main` via merge commit.

## Next Phase: Unified Project Conversation & Run Model

- [plans/unified-project-conversation.md](../unified-project-conversation.md) defines the 4-PR follow-on rollout built on top of Architecture V2:
  - **PR 1:** One primary project conversation with an embedded Kai coding run card (reusing existing terminal, diff, logs, approvals, and cancel controls).
  - **PR 2:** Typed `spawn` delegation from Nova to Kai with parent/child resume links, deduplication, and root cancellation.
  - **PR 3:** Shared run coordinator and unified SSE envelope wrapping both lightweight chat runs and sandboxed coding runs behind a routing flag.
  - **PR 4:** Retiring the legacy chat-only orchestration path after staging telemetry parity and release-cycle validation.
- Remaining Plan 02 (`modules/intelligence/agents/` decomposition and allowlist reduction) and Plan 03 (`screens/Chat.tsx` → `features/chat/` + `features/coding/`) splits prepare directly for PR 1 and PR 2.
