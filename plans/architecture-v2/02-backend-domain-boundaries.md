# Plan 02: Backend Domain Boundaries & Overlap Resolution

## Goal

Organize the 27 backend modules (`apps/backend/src/dotrix_backend/modules/`, ~40,400 LOC) into explicit business domains with enforced dependency direction, resolve the 5 overlapping module clusters, and break up `agents/` (11,095 LOC) without breaking SQLAlchemy model discovery (`db/models.py`), Alembic migrations, or API routes.

## Verified overlap analysis (`staging` @ `3e2c8a22`)

From the AST import audit, the 5 suspected overlap clusters have distinct actual responsibilities:

| Cluster | Actual responsibility today | Architecture V2 resolution |
| --- | --- | --- |
| `code` (325 LOC) / `coding` (11,455 LOC) / `execution` (449 LOC) | `code/` = read-only connected repo checkouts; `coding/` = Kai sessions + runtime drivers; `execution/` = shared execution records/audit bridge | Move runtime/sandbox drivers to `packages/execution` (Plan 01); group `coding/` + `execution/` under `execution/`; move `code/` repo-checkout helper under `knowledge/repository/` (or `integrations/github/`). |
| `documents` (492 LOC) / `knowledge` (749 LOC, imported by 17 modules!) / `repo_knowledge` (1,243 LOC) | `knowledge/` holds shared primitives (`AuthorType`, knowledge records); `documents/` handles uploads/originals; `repo_knowledge/` handles repo indexing | Group under `knowledge/{core,documents,repository,graph,search}/`; extract shared value enums (`AuthorType`) to `core/types.py` or `knowledge/core/` to cut 17-module fan-in. |
| `agents` (11,095 LOC) / `agent_definitions` (948 LOC) / `rules` (554 LOC) | `agents/` = Chat runner, scheduler, fx pilot, approvals, continuity; `agent_definitions/` = contracts/overrides; `rules/` = layered rules | Group under `intelligence/{agents,definitions,rules,research,model_keys}/` and split `agents/` internals into `chat_runner/`, `scheduler/`, `approvals/` (moving approval primitives to `governance/`). |
| `activity` (279 LOC) / `audit` (183 LOC, imported by 16 modules) / `observe` (466 LOC) | Completely distinct: `activity/` = user-facing project feed; `audit/` = security audit log; `observe/` = operator process/health metrics | Separate cleanly: `planning/activity/`, `governance/audit/`, `operations/observability/`. |
| `research` (353 LOC) / `search` (676 LOC) / `web` (550 LOC) | `research/` = agent research tasks; `search/` = workspace/project search; `web/` = **OAuth/web-facing auth & connector glue** (imports `auth`(8), `workspaces`(4), `connectors`(3)) — NOT web search! | Move `research/` → `intelligence/research/`, `search/` → `knowledge/search/`, and rename/fold `web/` into `identity/web_auth/` or `integrations/web/` so its name matches its behavior. |

## Target domain map

```text
apps/backend/src/dotrix_backend/
├── api/                         # Composition root, router registration, deps
├── core/                        # Config, errors, crypto, email templates, shared enums
├── db/                          # Base, session, explicit models.py registry
└── modules/
    ├── identity/                # auth, api_tokens, invites, web_auth
    ├── workspace/               # workspaces, projects
    ├── knowledge/               # core, documents, repo_knowledge, graph, search
    ├── planning/                # issues, activity
    ├── intelligence/            # agents, agent_definitions, rules, research, model_keys
    ├── execution/               # coding (product workflow), execution (records) -> calls dotrix_execution
    ├── automation/              # automations (scheduled + event outbox)
    ├── integrations/            # connectors (GitHub App, future external connectors)
    ├── governance/              # audit, approvals, policies
    ├── commercial/              # RESERVED (paused): billing, subscriptions, entitlements, metering
    └── operations/              # admin, notifications, observe
```

## Dependency direction rules (added to `scripts/check_boundaries.py`)

Enforce a clean DAG between domains (no upward cycles):

1. `core/` and `db/` infrastructure (`base.py`, `session.py`, etc.) depend on nothing in `modules/`, with `db/models.py` explicitly exempted as the SQLAlchemy metadata composition root imported by `migrations/env.py`.
2. `governance/audit` and `identity/` are leaf-level foundations (only depend on `core/`, `db/`, and each other where strictly required).
3. `workspace/` depends only on `identity/`, `governance/audit`, and `core/`.
4. `planning/` and `knowledge/` depend on `workspace/`, `identity/`, `governance/`, and `core/` — **never** on `intelligence/` or `execution/` (use domain events/outbox or explicit service interfaces instead of `issues` importing `coding` internals directly).
5. `intelligence/` and `execution/` may read `workspace/`, `planning/`, `knowledge/`, `integrations/`, and `governance/`, and communicate with each other only via explicit handoff contracts (`Nova -> Kai` brief and `Kai -> Juno -> Nova` outcome).
6. `operations/` (`admin`, `observe`, `notifications`) sits at the top and may read any domain's public repository/service interfaces.

## Migration strategy (zero breakage)

1. **PR 2A — Document & enforce current boundaries first (baseline lock):**
   - Add domain ownership map and an allowlist of existing cross-domain violations to `scripts/check_boundaries.py` so **no new cross-domain coupling can be introduced** while we refactor.
2. **PR 2B — Extract shared kernel types & `governance/` (`audit` + approval contracts):**
   - Move `AuthorType` and shared enum primitives out of `knowledge/models.py` (with re-exports) so `audit/` and `workspaces/` don't depend on `knowledge/`.
3. **PR 2C — Move low-coupling domains first (`identity/`, `operations/`, `integrations/`, `automation/`):**
   - Move files into domain packages, keep thin `modules/<old_name>/` compatibility shims for one PR cycle, update `db/models.py` and `api/router.py`, verify `alembic check` produces zero diff.
4. **PR 2D — Move `workspace/`, `planning/`, `knowledge/`, `intelligence/`, `execution/`:**
   - Remove the `issues -> coding` direct import by routing through `execution/outcomes` contract.
   - Break `agents/` (41 files, 11k LOC) into sub-packages (`chat/`, `scheduler/`, `fx/`, `continuity/`).
   - Shrink the `check_boundaries.py` allowlist to zero and delete temporary shims.

## Reserved extension points

- **Swarm (post-Arch-V2):**
  - `intelligence/scheduler/` + `governance/` will host the Swarm board tables (`swarm_sessions`, `swarm_messages`, `swarm_members`), wake-up cap enforcement, and personal BYOK budget checks.
  - `automation/` keeps its loop-free outer trigger (`AutomationEvent`) while gaining an optional `playbook_mode = "swarm"` target inside `intelligence/scheduler/`.
- **Unified Project Conversation & Run Model ([../unified-project-conversation.md](../unified-project-conversation.md)):**
  - `modules/execution/` (`RunDispatch` / `RunDispatcher`) evolves into the shared run coordinator wrapping lightweight conversational `AgentRun` execution and sandboxed `CodingRun` execution, with typed `spawn` delegation from `intelligence/agents` to `execution/coding`.
- **Commercial / Billing (paused):**
  - `modules/commercial/` stays an empty reserved slot until pricing tiers are finalized; `governance/` and `execution/` will query a single `EntitlementChecker` protocol (defaulting to allow-all in solo/dev mode).

## Verification

- `python3 scripts/check_boundaries.py` passes with domain DAG rules enabled.
- `uv run --project apps/backend alembic check` reports no unintended schema drift.
- Full `apps/backend/tests/unit` and `apps/backend/tests/integration` pass.
