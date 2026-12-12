# 08 — Kunl Database and Domain Model

**Status:** Proposed design, not migration-ready · **Date:** 2026-12-09  
**Baseline:** Dotrix `staging` at `452a3108eabc2308874d4938cc3673d46720da97`  
**Companion:** 01–07, especially 05 Code PRD, 06 Projects PRD and 07 Platform Architecture.

## 1. Decision and scope

Retain PostgreSQL, SQLAlchemy and Alembic in the existing modular monolith. Code and Projects share identity, tenancy, execution and persistence. Standalone coding is workspace-scoped and requester-private; project context is optional and never a grant of authority. No hidden projects, separate database, or duplicate run ledger. Preserve existing project workflows and historical records. The first vertical slice supports an authorized GitHub repository without a project; local-only and scratch sources follow behind capability gates.

This document distinguishes observed source fields from proposed logical entities. Names of proposed tables and columns are provisional until the full service, migration and worker dependency trace is complete.

## 2. Source inventory

Paths below are relative to `apps/backend/src/dotrix_backend/modules/` at the pinned commit. Required means the inspected SQLAlchemy declaration is non-optional; deployed schema must still be checked against applied migrations.

| Model / table | Observed structure | Implication |
|---|---|---|
| `Workspace` / `workspaces` | Existing tenant | Retain |
| `Membership` / `memberships` | Unique workspace/user | Retain membership gate |
| `Project` / `projects` | Unique workspace/key | Optional coding context, not tenant |
| `ProjectMember` / `project_members` | Unique project/user | Preserve restricted access |
| `GitHubInstallation` / `github_installations` | Unique workspace/installation ID | Reuse installation identity |
| `ConnectedRepo` / `connected_repos` | Required project FK; unique project and workspace/GitHub repo ID | Separate source identity from project association |
| `CodingSession` / `coding_sessions` | Required project FK, optional issue FK; both cascade on deletion | Introduce explicit ownership and safe lifecycle |
| `CodingRun` / `coding_runs` | Required project FK, optional issue, requester, runner, origin run, plan, revert and decision references | Refactor admission and deletion semantics |
| `CodingRunEvent` / `coding_events` | Run FK; unique run/seq | Preserve ordered replay |
| `CodingInput` / `coding_inputs` | Required project, owner and run; unique workspace/owner/client ID | Support project-free queueing without weakening idempotency |
| `CodingRunner` / `coding_runners` | Unique workspace/user/name; JSONB project IDs | Add authorized checkout capability independent of projects |
| `CodingSecret` / `coding_secrets` | Unique project/name | Keep project secrets scoped; do not inherit into Code |
| `CodingSharedSecret` / `coding_shared_secrets` | Unique workspace/name | Explicit policy-controlled use only |
| `AgentRun` / `agent_runs` | Nullable project, optional project_ids array and requester | General chat already exists; not proof of writable standalone coding |
| `AgentApproval` / `agent_approvals` | Required project and agent run | Trace shared approval boundary |
| `ConversationPlan`, `AgentRunOutput`, `ChatInput`, `ChatPublication` | Required project | Keep project workflows; extend only if needed for Code |
| `ScratchWorkspace`, `ThreadRepoWorkspace`, `WorkspaceCommand`, `AcpSubagent` | Required project | Later project-free ACP work requires explicit refactor |
| `AgentRuntimeBinding`, `AgentRuntimeJournal`, `AgentRuntimeCheckpoint`, `AgentRuntimeCall` | Durable run/binding relationships and uniqueness constraints | Reuse where applicable; preserve replay guarantees |

Source `execution/coding/authorization.py` currently resolves a project using run workspace/project IDs and checks requester membership and project visibility. It cannot simply accept a null project. The frontend `apps/web/lib/coding.ts` has workspace listing but project-scoped create, detail, stream, follow-up and stop. Both layers must change together.

## 3. Target logical model

```mermaid
erDiagram
  USER ||--o{ MEMBERSHIP : joins
  WORKSPACE ||--o{ MEMBERSHIP : contains
  WORKSPACE ||--o{ PROJECT : owns
  WORKSPACE ||--o{ REPOSITORY_BINDING : owns
  USER ||--o{ CODING_SESSION : requests
  WORKSPACE ||--o{ CODING_SESSION : scopes
  REPOSITORY_BINDING ||--o{ CODING_SESSION : source
  PROJECT o|--o{ CODING_SESSION : optional_context
  PROJECT ||--o{ ISSUE : contains
  CODING_SESSION ||--o{ CODING_RUN : contains
  CODING_RUN ||--o{ CODING_EVENT : emits
  CODING_RUN ||--o{ PRIVATE_EVIDENCE : produces
  CODING_RUN ||--o{ APPROVAL_RECEIPT : requires
  CODING_SESSION ||--o{ PROJECT_HANDOFF : source
  PROJECT ||--o{ PROJECT_HANDOFF : destination
  PROJECT_HANDOFF ||--o{ PUBLISHED_EVIDENCE : contains
```

Logical diagram only: evidence and approval receipt may be existing records or projections, not mandatory new tables. Existing coding session identity and run association must be preserved after inspecting the complete models. A local or scratch binding is a source descriptor, not necessarily a remote repository.

## 4. Repository identity and association

Proposed `repository_bindings`: id, workspace_id, source_kind (github/local/scratch), provider repository stable ID where applicable, installation reference, creator, state (active/revoked/archived), timestamps. Local binding references an authorized runner checkout identifier, not a client-supplied arbitrary filesystem path. Scratch binding has an owner and no remote publication capability. Store mutable display names separately from stable identity. Never persist GitHub tokens in session payloads.

Proposed project association: project_id, binding_id, workspace_id, linked_by, timestamps. Preserve current one connected repository per project and existing workspace/repository uniqueness until a separately approved change. Prefer additive binding records with existing `connected_repos` retained as compatibility mapping; do not copy credentials or create a second independent installation authority. A project association must not expose a private binding or transcript to other members. Access to the underlying GitHub installation and repository must be rechecked independently of membership.

## 5. Session, run and input contracts

| Logical field | Rule |
|---|---|
| workspace_id | Required and immutable for session/run |
| owner_user_id | Required for new private sessions; derive from authenticated requester, never trust client value |
| project_id | Nullable; explicit authorized context only |
| issue_id | Nullable; requires matching project and workspace |
| binding_id | Required for new Code sessions; source must be authorized |
| engine/model | Pin supported combination; no silent fallback on recovery |
| location | Explicit local/cloud; never silently switch |
| base revision | Pin exact commit for remote execution; local/scratch use explicit snapshot identity |
| state | Preserve existing state machine and distinct terminal outcomes |
| policy snapshot | Record effective policy and version; recheck current authority at effects |
| timestamps | Preserve creation, update, archival and lifecycle evidence |

Keep `coding_runs` as the coding-turn ledger and `agent_runs` as existing chat ledger; do not merge tables merely for conceptual symmetry. Correlate cross-domain activity using existing identifiers where supported. A run inherits immutable session scope; server validates any redundant scope fields. New runs require an attributable requester; legacy nullable requester rows remain readable only under existing safe rules, never executable by guessed ownership. Inputs, events, patches, checks and checkpoints inherit scope through their parent; verify direct access as well as parent access. Use stable session identity in cache keys with workspace and authenticated-user partitioning; invalidate on logout or membership change.

## 6. Constraints and indexing

Proposed invariants: composite unique parent keys `(workspace_id,id)` where required for composite foreign keys; same-workspace references for session/binding/project/run; issue/project consistency; source-kind-specific checks; non-null owner for new standalone records; immutable scope after admission. PostgreSQL nullable unique semantics require explicit partial unique indexes or suitable null handling; do not rely on nullable project ID to deduplicate standalone operations. Preserve existing unique run/seq, workspace/owner/client ID and runtime-call idempotency constraints. Review existing workspace-level run idempotency index before changing it; ensure collisions cannot disclose another user's record.

Candidate indexes: workspace/owner/updated_at/id for private session lists; workspace/session/created_at for turns; binding/state for revocation; destination project/created_at for published evidence. Validate query plans and existing indexes before adding duplicates. Use keyset pagination for growing histories. Database constraints complement, not replace, service authorization. RLS is an optional later defense-in-depth decision, not assumed current functionality.

## 7. Authorization and visibility

Every read, write, stream, runner claim, recovery and external effect must resolve current membership, ownership or narrowly scoped approval grant, repository access, policy and lease. Project-associated runs additionally require current project visibility and action rights. Workspace administrators do not automatically gain private transcript access. Runner IDs and runtime IDs are correlation identifiers, not credentials. An owner losing membership or repository access cannot resume or publish; cancel or quarantine pending effects and retain evidence according to retention policy. Never fall back to another user's provider key. Approval mode cannot override mandatory human gates, protected paths or denied actions.

Replace the project-only authorization helper with a typed execution scope resolver, retaining a compatibility wrapper for legacy project callers. Return explicit denial for missing requester, revoked membership, inconsistent scope, missing binding or unsupported execution capability. No permissive null-project branch. Approvers receive only decision-relevant evidence. Keep project secret access out of standalone Code unless a separately authorized project-context turn explicitly needs it.

## 8. Evidence and handoff

Private evidence includes prompts, transcripts, raw events, diffs, logs, usage and checkpoints. Shared project evidence is a separate, deliberately published snapshot: approved summary, permitted branch/commit/PR references, checks pinned to commit, destination issue/document reference and publication provenance. Never expose private session URLs to recipients without independent access.

Proposed `project_handoffs`: id, workspace_id, source_session_id (private internal reference), source_run_id, destination_project_id, optional destination_issue_id, actor_id, client_request_id, payload_digest, status, created_at, published_at. Unique workspace/actor/client_request_id; same key with different payload returns conflict. Recheck destination rights and repository compatibility at commit. Atomic local transaction creates selected shared evidence and receipt; remote effects use durable outbox/reconciliation rather than claiming cross-system atomicity. Project readers see sanitized published records, not the internal source linkage. Handoff never automatically closes issues, merges PRs, grants access or starts a run.

## 9. Lifecycle, deletion and retention

Existing project and issue FKs use CASCADE on several coding records. Before relaxing nullability, define behavior for project deletion, issue deletion, user removal, binding revocation and workspace deletion. Standalone history must not be deleted by unrelated project/issue deletion. Do not silently detach active project runs: stop/reconcile them first; preserve required audit and provenance. Prefer explicit archival and controlled deletion for sessions and bindings; choose SET NULL, RESTRICT or snapshot/tombstone references only after dependency and retention review. Do not change existing cascade behavior globally without product approval. Preserve audit history without retaining unnecessary private content. Define retention windows for logs, patches, artifacts, checkpoints and backups before beta; no invented durations. Object storage access and cleanup must follow the same tenant and owner checks as database metadata.

## 10. Migration and rollout

Observed migration inventory includes `79724b8e8e6a` GitHub installations/connected repos, `20be969ff47a` coding runs, `68f0b2a29705` and `75cbcf2c307a` coding sessions, `8e3a6c2b4d19` leases, `a3b132cf7a97` local runners, `b5287c0a1a05` coding inputs, `c0d146a04602` standalone coding, `c0d146a04616` spawn idempotency, `a04f7359ce10` draft workspaces and `c2d3e4f5a602` ACP repo workspace. Filenames/revision IDs were inspected, not every upgrade/downgrade body. The standalone migration name is not evidence of project-free execution.

1. Trace actual schema, migration heads, session/run linkage, requester derivation, repository services, worker queries, approval adapters, local claims and deletion paths. Capture baseline integration tests and representative anonymized migration fixtures.
2. Expand schema additively: binding and ownership fields, compatibility mappings and indexes. Keep old clients working. Backfill deterministic source identity from existing connected repos and ownership from verified session/run provenance; quarantine ambiguous or inconsistent rows, never infer from project owner.
3. Reconcile counts, duplicates, missing references and cross-tenant mismatches. Add validated constraints only after checks. Plan lock duration, batch size and backup/restore rehearsal.
4. Deploy dual-compatible readers/writers, scope resolver and workspace routes; retain project routes as adapters to the same service. Regenerate OpenAPI and typed client. Test old and new clients/workers together.
5. Enable project-free GitHub sessions behind a feature gate only after all dependencies accept explicit scope. Do not create fake projects. Validate Stop, approvals, resume, publication and recovery before pilot.
6. Expand to local/scratch after runner and workspace command scope changes. Contract old columns/routes only after telemetry shows no remaining dependencies and retention/rollback approval.

Rollback: disable new admissions, drain or safely stop active work, keep compatible readers for new rows. A destructive downgrade that discards standalone sessions is unacceptable; use forward fixes or restore only with explicit data-loss assessment. Test upgrade from actual staging head and fresh install.

## 11. API implications

Candidate workspace routes (not existing contracts): `POST /v1/workspaces/{workspace_id}/coding/sessions`, `GET .../coding/sessions/{session_id}`, `POST .../sessions/{session_id}/turns`, `GET .../sessions/{session_id}/stream`, workspace-scoped run decision/stop/recovery and explicit handoff preview/commit. Existing workspace list is already present. Resolve scope server-side; never accept project ID as proof of access. Keep legacy project routes and verify path project matches stored association. Include capability and denial reasons without leaking inaccessible resource existence. Use idempotency keys for creation and publication, stable event cursors for replay, and current auth on stream reconnect. Exact schemas belong to implementation design after tracing.

## 12. Acceptance gates

| ID | Required test outcome |
|---|---|
| DB-01 | New authorized GitHub session persists without project or issue; no hidden project created |
| DB-02 | Cross-workspace binding/project/issue/run references rejected |
| DB-03 | Same-workspace non-owner cannot read private session, events, artifacts or stream |
| DB-04 | Revoked membership/repo blocks new effects and resume |
| DB-05 | Duplicate create/input/handoff returns same authorized receipt; changed payload conflicts |
| DB-06 | Worker restart and reconnect preserve run identity and event order without duplicate effects |
| DB-07 | Stop during approval prevents later publication |
| DB-08 | Existing project coding, board, knowledge and issue workflows pass regression tests |
| DB-09 | Project/issue deletion cannot accidentally delete unrelated standalone history |
| DB-10 | Shared handoff contains only approved evidence; private source links inaccessible |
| DB-11 | Migration backfill reconciles counts; ambiguous ownership quarantined |
| DB-12 | Old/new clients and workers operate during rollout; feature rollback preserves new records |
| DB-13 | Local/scratch cannot publish without authorized remote binding; no silent cloud fallback |
| DB-14 | Secrets, logs, object artifacts and admin telemetry respect scope and redaction |

Use real PostgreSQL integration tests for FK, uniqueness, transaction and concurrency behavior. Synthetic provider tests do not establish deployed execution or GitHub compatibility.

## 13. Open decisions and limitations

- Exact session ownership field and run/session FK representation require full model/service inspection; logical fields above are proposals.
- Choose additive binding table versus refactoring connected_repos after mapping all connector consumers and webhook routing.
- Decide deletion/retention policy, project moves, and whether existing private project sessions can ever detach; default no implicit detach.
- Determine approval representation for standalone runs without duplicating canonical activity/approval IDs.
- Determine local checkout identity, runner registration and scratch lifecycle after capability trace.
- Do not widen project-free ACP chat writes until its separate project-bound models are addressed.
- No database connection, migration execution, live schema introspection or test run was performed. No repository modifications were made.

## 14. Repository references

All source links pinned to the reviewed staging commit:

- [Coding models](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/models.py)
- [Coding authorization](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/authorization.py)
- [Connector models](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/integrations/connectors/models.py)
- [Project models](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/workspace/projects/models.py)
- [Workspace models](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/workspace/workspaces/models.py)
- [Agent models](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/intelligence/agents/models.py)
- [Alembic migration inventory](https://github.com/adeyemiadekunle/dotrix/tree/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/migrations/versions)
- [Frontend coding API hooks](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts)

Next: 09 — Kunl Agent Runtime Architecture, including scope admission, adapters, capability negotiation, durable execution, approval and cancellation contracts.