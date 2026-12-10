# 07 — Kunl Platform Architecture

> **Current decision update (10 December 2026):** [Document 19](19-kunl-delivery-priorities.md) supersedes conflicting runtime, agent identity and client-scope decisions below. Kunl Code and Kunl Projects target Web, Desktop and CLI. Kai identity and fork are retired in the target architecture; official fx is the sole intended execution runtime, with multiple BYOK providers. OpenCode, Claude Code and Codex are not active engine targets. Runtime cutover is deferred; historical implementation statements remain tied to their original baseline.

**Status:** Proposed architecture · **Date:** 2026-12-09  
**Baseline:** Dotrix `staging`, commit `452a3108eabc2308874d4938cc3673d46720da97`  
**Scope:** Kunl Code, Kunl Projects and shared platform. Companion to documents 01–06.

## 1. Architecture decision

Retain the modular monorepo and one shared FastAPI platform. Code and Projects are navigation and domain experiences, not separate accounts, databases or execution stacks. A workspace is the tenancy boundary; membership, ownership and resource-specific permissions determine access within it. Project association is optional for standalone coding and never grants authority. Do not create hidden projects to satisfy legacy foreign keys.

The first deliverable is a private project-free session against an authorized GitHub repository, with durable follow-ups, diff, checks, approvals and Stop. Local-only and scratch sessions follow before advertising those capabilities. Preserve existing project workflows throughout.

## 2. Existing architecture and evidence

| Repository component | Documented responsibility | Proposed change |
|---|---|---|
| `apps/backend` | FastAPI, vertical feature modules, durable state, authorization | Extend session admission and repository binding |
| Backend worker | Dispatch, leases, fencing, outbox, execution and recovery | Remove mandatory project assumptions from coding jobs |
| `apps/web` | React/Vite, project and Codes UI | Add Code-first navigation and workspace session routes |
| `apps/desktop`, `apps/cli` | Electron client and Python local runner/CLI | Support explicit workspace-owned checkout bindings |
| `packages/engine` | UI-independent contracts, guidance, runtime and tools | Resolve optional project context via host-provided contracts |
| `packages/execution` | Sandbox providers, engine adapters, checkpoints | Reuse execution; validate project-free admission |
| `packages/api-client` | Generated OpenAPI client | Regenerate after additive API changes |
| `packages/ui` | Shared UI and chat components | Reuse composer, work panels and approval UI |
| `apps/admin` | Operator telemetry | Add scope-safe metrics without private content |
| `apps/site` | Public site | Update positioning only after feature gates pass |
| `infra` | Deployment and sandbox configuration | Retain; validate resource limits and isolation |

The staging frontend `apps/web/lib/coding.ts` uses a workspace-wide session list but project-scoped creation, detail, follow-up, decision, stop and streaming routes. Its cache keys and deep links also depend on project identity. `apps/web/lib/conversations.ts` describes general/cross-project conversations as private and read-only. These are concrete refactoring leads, not proof that every backend dependency has been traced.

README describes unified Kai Runtime `fx acp` for new Project Chat, with legacy embedded libfx retained for rollback/drain, and Claude Code, Codex and OpenCode coding adapters where configured. Older architecture prose describes DeepAgents and specialist scheduling; treat that as potentially stale, not a new implementation requirement. Resolve conflicts against executable source and tests before coding.

## 3. Target logical topology

```mermaid
flowchart TD
  W[Web: Code and Projects] --> API[Shared FastAPI API]
  D[Desktop] --> API
  C[CLI] --> API
  API --> AUTH[Identity and authorization]
  API --> CODE[Session and coding domain]
  API --> PROJ[Project and knowledge domain]
  CODE --> POL[Policy and approvals]
  PROJ --> POL
  CODE --> Q[Durable jobs and outbox]
  Q --> WORK[Worker and runtime orchestration]
  WORK --> ENG[Engine contracts and adapters]
  ENG --> EX[Execution providers]
  EX --> LOCAL[Authorized local runner]
  EX --> CLOUD[Isolated cloud sandbox]
  WORK --> PUB[Host-controlled GitHub publication]
  API --> DB[(Postgres)]
  WORK --> DB
  Q --> REDIS[(Redis)]
  WORK --> OBJ[(Object storage)]
```

Logical boundaries do not imply new deployable services. Local runners claim authorized work through the platform protocol; the diagram is not a direct worker-to-device network specification. Preserve current import DAG and CI boundary checks. Engine and execution packages must not depend on application UI or FastAPI feature modules.

## 4. Domain ownership and dependency rules

| Domain | Owns | Must not own |
|---|---|---|
| Identity/workspace | Account, membership, roles, personal provider credentials | Coding or project business state |
| Repository binding | Authorized repository/checkout identity, source type, access state | Agent transcripts or GitHub token exposure |
| Coding | Sessions, turns, execution requests, private evidence | Shared issue closure or project permissions |
| Projects | Projects, issues, knowledge, graph, coordination | Private coding transcript ownership |
| Policy/approval | Effective policy, decision receipts, human gates | Model-generated authority |
| Execution | Runtime adapter, sandbox, worktree, process lifecycle | Tenant authorization decisions independent of host |
| Publication | Approved remote effects, reconciliation, selected evidence handoff | Automatic transcript sharing |

Use existing modules wherever ownership fits. Introduce a new module only after tracing actual models, service dependencies and transaction boundaries. Avoid circular imports; cross-domain effects use explicit service interfaces and durable events where asynchronous delivery is required.

## 5. Data and tenancy architecture

Postgres remains the durable source of truth; Redis is for coordination/live delivery, not sole persistence of approvals or run outcomes. Object storage holds larger artifacts with authorization-checked access. The following are logical entities, not confirmed table names:

- Workspace membership and requester identity.
- Repository binding: workspace, provider identity, authorized principal, remote repository ID or local runner/checkout reference, access status.
- Code session: workspace, owner, binding, optional project and issue context, pinned runtime/model and lifecycle metadata.
- Run/turn: session, requester, attempt/lease, context snapshot, execution target, policy, status and usage.
- Approval and evidence: canonical activity/approval IDs, action digest, decision, actor, result and provenance.
- Project handoff: explicit selected evidence, destination, publisher, idempotency key and immutable publication receipt.

An issue must belong to its selected project and workspace. Repository compatibility and current rights are checked independently. Use composite constraints where supported and service-level checks for dynamic authorization. Never infer tenant or owner from a client-supplied session ID. Preserve existing project-linked IDs and historical attribution. Document 08 will define exact schema changes after inspecting models and migrations.

## 6. API and client architecture

Proposed workspace-scoped API surface (illustrative, not implemented contracts):

| Method/path relative to `/v1/workspaces/{workspace_id}` | Purpose |
|---|---|
| GET/POST `/coding/sessions` | List authorized sessions / create private session |
| GET `/coding/sessions/{session_id}` | Read authorized session and turns |
| POST `/coding/sessions/{session_id}/turns` | Admit follow-up |
| GET `/coding/sessions/{session_id}/stream` | Authorized event replay and live delivery |
| POST `/coding/runs/{run_id}/decision` | Approve/reject eligible action |
| POST `/coding/runs/{run_id}/stop` | Cancel work |
| POST `/coding/runs/{run_id}/recover` | Reconcile uncertain outcome |
| POST `/coding/sessions/{session_id}/handoffs` | Explicit project publication |

Existing project-scoped endpoints remain compatibility entry points to the same canonical services, not separate implementations. Validate project path against stored context. Do not silently broaden existing list visibility. Scope client query keys by workspace, authenticated principal where necessary, session and relevant project context; clear sensitive caches on logout/workspace changes. Reconnect uses durable state, not a second run. Regenerate OpenAPI and typed clients with `pnpm openapi`.

## 7. Runtime and execution

Keep one canonical coding lifecycle. Distinguish agent harness, inference provider, model, execution location and policy. Use existing Kai Runtime/ACP and adapter capabilities; do not promise arbitrary combinations. Pin engine/model, authorized source and base revision per session or turn according to existing contracts; pin effective policy and context at admission, then recheck current authority before effects. A retry cannot switch engine or silently change location.

```mermaid
flowchart LR
 A[Admission] --> B[Authorize and validate source]
 B --> C[Applicable start approval]
 C --> D[Queue and lease]
 D --> E[Isolated execution]
 E --> F[Diff and checks]
 F --> G[Applicable acceptance]
 G --> H[Host publication or private draft]
 H --> I[Outcome and evidence]
 E --> J[Stopped or failed]
 H --> K[Recovery required]
 K --> L[Reconcile actual evidence]
```

Retain existing distinct statuses including queued, running, awaiting approval, changes ready, PR opened, draft ready, no changes, rejected, stopped, failed and recovery required. This is a conceptual lifecycle, not a replacement enum. Stop revokes further effects, cancels active and queued work, resolves pending approvals and retains audit evidence. Worker leases and fencing prevent stale attempts from committing. Uncertain remote writes require reconciliation rather than blind retry.

Cloud: documented Docker Cloud in staging/production and OpenShell in development. Local: explicitly authorized runner and isolated worktree plus supported process sandbox. Worktrees alone are not security boundaries. No silent Local-to-Cloud fallback. Scratch has no remote publication rights. Local Plan and engine-specific isolation limitations must remain visible until verified. Document 09 will specify adapter and lifecycle contracts.

## 8. Security and governance

Preserve personal BYOK; no workspace/server/colleague fallback. Credentials remain encrypted and excluded from logs and artifacts. GitHub publication tokens stay host-side. Apply the lowest permitted approval mode, workspace cap and requester rights; workspace pause forces Manual. Retain mandatory human merge, protected-path restrictions and CI-sensitive gates. An agent or repository instruction cannot change its own permissions.

Authorization applies at admission, reads, streaming, runner claims, callbacks, approvals, recovery and publication. Bind runner claims to workspace, requester, session, attempt and approved checkout; runner IDs are not credentials. Deny cross-tenant access and recheck revoked membership/repository rights. Restrict network and filesystem access to the admitted environment; fail closed on unsupported isolation. Separate untrusted repository/web/tool content from host policy.

Private transcript, briefs, events and usage remain private, subject only to existing narrowly authorized approval access. Project handoff publishes a reviewed summary and permitted commit/PR/check references, not a private transcript URL. Destination rights and source compatibility are checked again at commit. No automatic issue closure, merge or follow-up run. Document 10 will expand threat model and controls.

## 9. Product integration and UI

Signup offers Start coding or Set up a project as a preference, not an account type. Invitations and existing deep links take precedence. Code shows session history, source, environment, composer, changes, files, terminal and review as supported. Projects retains boards, tasks, knowledge, graph and project chat. Switching views must not restart work, alter privileges or duplicate a session.

Track in project: choose destination and existing issue or explicitly create task; preview selected evidence; confirm; receive durable receipt. Keep original private session unchanged. Future project-scoped turns require fresh authorization and context selection. No cross-workspace handoff in MVP.

## 10. Infrastructure, reliability and observability

Retain current deployment topology until measured load justifies separation. API, worker, Postgres, Redis, object storage and execution providers have independent health checks. Enforce bounded queue depth, concurrent runs, per-user/workspace compute and artifact limits; current per-process limits are not proof of distributed enforcement. Use transactional outbox for durable effects, bounded retries and dead-letter/recovery workflows. Track queue latency, run duration, stop latency, recovery rate, provider errors, compute usage and publication reconciliation. Do not log private prompts, code, keys or diffs in operator telemetry.

Set retention, backup/restore, RPO/RTO and latency targets after measurement and owner approval. Verify migration rollback/forward recovery and restore drills before beta. Document 12 will quantify infrastructure and cost assumptions.

## 11. Migration and rollout

1. Trace session, run, thread, approval, repository, runner, worker, notification and publication dependencies on project IDs. Record actual source paths, constraints and tests.
2. Add compatible workspace ownership/binding representation; backfill from authoritative project links; report orphan or conflicting rows rather than guessing ownership.
3. Introduce shared authorization and canonical services behind existing project routes. Add project-free API admission behind a proposed feature flag (name TBD).
4. Enable authorized GitHub repository slice: create, resume, diff, checks, Stop, approval and recovery. Validate existing project paths and no hidden projects.
5. Add Code navigation and onboarding preference; test refresh, invite and deep-link behavior.
6. Add local-only and scratch sources after runner/sandbox verification; then explicit project handoff.
7. Expand provider coverage and concurrency only after real-host and paid-provider acceptance. Remove compatibility paths only after usage/drain evidence and separate approval.

Use expand/backfill/validate/contract migrations; avoid destructive changes during beta. Rollback disables new admission while preserving access to existing sessions and draining active runs safely. Never roll back by deleting private evidence or rewriting ownership.

## 12. Acceptance and release gates

| ID | Required evidence |
|---|---|
| ARCH-01 | Project-free session creates no project or issue; survives refresh and follow-up |
| ARCH-02 | Existing project and issue coding routes preserve behavior and IDs |
| ARCH-03 | Other user/workspace cannot read, stream, stop, approve or publish private run |
| ARCH-04 | Revoked repo/membership blocks new effects including resumed runs |
| ARCH-05 | Duplicate admission/handoff and worker retry do not duplicate external effects |
| ARCH-06 | Stop during approval/execution prevents later unauthorized effects |
| ARCH-07 | Worker restart and reconnect recover durable state; uncertain PR reconciles |
| ARCH-08 | Local offline/unsupported sandbox fails closed without cloud fallback |
| ARCH-09 | Explicit handoff exposes only approved evidence; no transcript leakage |
| ARCH-10 | Actual provider and deployment checks pass for advertised combinations |
| ARCH-11 | API schema generation, import boundaries and migration/restore checks pass |
| ARCH-12 | Operator telemetry contains no private content or credentials |

Synthetic tests establish application contracts, not live provider availability. Pilot targets from document 02 remain directional: 8/10 complete unaided, 4/5 team participants complete handoff, zero observed scope/privacy regressions. Any security regression blocks release.

## 13. Architecture decisions and open questions

| Decision | Status |
|---|---|
| One backend/database and two experiences | Proposed, aligned with 01–06 |
| Workspace-owned private coding sessions | Proposed P0 |
| Existing runtime and adapters reused | Proposed, documented baseline |
| GitHub-first vertical slice | Proposed sequencing |
| Exact schema, route payloads and feature flag | Open pending source trace |
| Repository binding ownership/sharing semantics | Open; default private and least privilege |
| Local-only checkout identity and retention | Open pending runner trace |
| Distributed limits and SLOs | Open pending load/cost evidence |
| Team beta enablement | Separate release decision |

## 14. Sources and limitations

Pinned repository sources:

- [Staging commit](https://github.com/adeyemiadekunle/dotrix/commit/452a3108eabc2308874d4938cc3673d46720da97)
- [README](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md)
- [Architecture and agents](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/architecture.md)
- [Product and release readiness](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/product.md)
- [Coding client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts)
- [Conversations client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/conversations.ts)

Staging head was freshly verified; architecture documentation was inspected in this review, with README, product and client evidence from earlier reviews at the same head. Older architecture prose conflicts with newer README runtime descriptions. No exhaustive backend/schema trace, application execution, live provider tests or deployment verification was performed. Diagrams, domain names, proposed endpoints and migration order are design recommendations, not implemented facts. No repository changes made.

**Next:** 08 — Database and domain model; inspect actual ORM models, migrations, constraints and repository bindings before finalizing physical schema.