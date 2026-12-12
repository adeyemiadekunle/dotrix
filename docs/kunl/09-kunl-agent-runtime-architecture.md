# 09 — Kunl Agent Runtime Architecture

> **Current decision update (10 December 2026):** [Document 19](19-kunl-delivery-priorities.md) supersedes conflicting runtime, agent identity and client-scope decisions below. Kunl Code and Kunl Projects target Web, Desktop and CLI. Kai identity and fork are retired in the target architecture; official fx is the sole intended execution runtime, with multiple BYOK providers. OpenCode, Claude Code and Codex are not active engine targets. Runtime cutover is deferred; historical implementation statements remain tied to their original baseline.

**Status:** Proposed engineering specification | **Date:** 2026-12-09  
**Baseline:** Dotrix `staging`, `452a3108eabc2308874d4938cc3673d46720da97` (2026-12-08).  
**Dependencies:** 05 Code PRD, 06 Projects PRD, 07 Platform Architecture, 08 Database and Domain Model.

## 1. Decision and scope

Retain Kai Runtime (`fx acp`) as the primary unified conversation runtime and the existing coding adapter infrastructure. Expose Code and Projects as entry points to shared execution services, not independent agent platforms. Preserve existing project-linked coding sessions and introduce project-free sessions incrementally. Do not assume that conversation runs and dedicated coding turns already share identical persistence or runtime semantics. Unify policy and lifecycle contracts first; defer physical table consolidation.

## 2. Verified repository baseline

| Component | Evidence / status |
|---|---|
| Unified ACP | Rollout plan records slices 1–4 merged, default outside test; slice 5 retirement preparation in progress. |
| Legacy libfx | Admission rollback/drain path; preserve historical sessions. |
| DeepAgents | Retired according to newer README; older architecture guide conflicts. |
| Dedicated Codes | Existing coding sessions and turns, project-scoped authorization. |
| Engines | README documents fx, Claude Code, Codex and OpenCode where configured; not a live compatibility certification. |
| Capability description | `coding/capabilities.py` delegates to execution capability functions using agent, model, location, work mode and sandbox configuration. Descriptions do not grant rights. |
| Admission | `coding/admission.py` retains a Nova-to-Kai handoff pause setting; compatibility path, not a new standalone admission policy. |
| Local/cloud | ACP plan records CloudRepoExecutor, LocalRepoExecutor, thread repository workspace and command transport. |
| Subagents | Unified chat coordinator documented with five active helpers maximum; distinct coding helper policies. |
| Naming | Latest commit standardizes Nova naming; README and older plans contain Kai and historical role names. Keep internal IDs stable; public branding is an open decision. |

The rollout plan contains historical targets and merged-status notes. A merged slice does not prove deployed behavior. The older architecture guide is not authoritative for current runtime defaults.

## 3. Target logical architecture

```mermaid
flowchart TD
  C[Kunl Code] --> A[Shared API and admission]
  P[Kunl Projects] --> A
  A --> S[Scope and policy resolver]
  S --> O[Durable orchestration]
  O --> U[Unified conversation ACP host]
  O --> D[Dedicated coding adapter host]
  D --> E[fx / Claude Code / Codex / OpenCode]
  U --> T[Authorized tool gateway]
  E --> T
  T --> L[Local executor]
  T --> R[Cloud executor]
  T --> K[Project tools when authorized]
  O --> J[Journal, checkpoints and events]
  T --> G[Host-controlled publication]
```

This is a logical contract, not a claim that all existing adapters already call a single gateway. Keep adapter-native sandbox controls and move shared policy into reusable host services. No second model loop merely to execute a file operation in unified chat.

## 4. Runtime contracts and admission

Proposed logical `RunContext`: workspace ID, requester ID, session ID, run ID, optional project/issue IDs, source binding, pinned repository/base revision, model credential reference, engine/version, work mode, execution location, effective policy, skill snapshot, budget, attempt and lease identity. No raw credentials in serialized context. Project ID is context, not authority.

Admission validates active membership, ownership, project access where present, source authorization, provider configuration, compatible engine/location/mode, current policy and capacity. Missing prerequisites produce typed blocked states without starting a model. A project-free run cannot obtain project tools by guessing an ID. Reauthorize on resume, tool effects and publication. Pin engine/model for each admitted run; changes apply only to a new compatible turn or explicitly forked session. Do not silently switch provider, engine or location.

## 5. Runtime selection and capabilities

| Runtime | Proposed role | Validation required |
|---|---|---|
| fx ACP | Default unified conversation host; compatible coding adapter | Model streaming, tool parity, budget, cancellation |
| Claude Code | Dedicated coding adapter | Exact version, model auth, sandbox and approval behavior |
| Codex | Dedicated coding adapter | Exact version, model auth, sandbox and approval behavior |
| OpenCode | Dedicated coding adapter | Exact version, model mapping, local/cloud isolation |
| Embedded libfx | Legacy drain/rollback only | Compatibility readers and rollback rehearsal |

Resolve compatibility from current adapter registry and pinned deployment versions, not marketing names. Capability manifest should distinguish supported, configured, admitted and verified. Unsupported Plan, terminal, browser or helper combinations fail closed. Additional engines (including any experimental entries in migrations) require source and live verification before listing as supported. Preserve BYOK: use only the requesting person's authorized key; no colleague or platform fallback. Account for provider usage and infrastructure separately.

## 6. Context and tool architecture

Context layers: host-owned policy and contracts; authorized workspace guidance; optional authorized project guidance; pinned skills/resources; user instructions; selected source and revision; private session history; bounded tool results. Repository files, web pages and model output are untrusted data. A skill or prompt cannot grant capabilities. Project-free runs receive no implicit project knowledge or issue tools. Use selective retrieval, bounded outputs and provenance rather than dumping entire repositories. Persist context revision references and hashes for recovery; recheck current access before reusing sensitive material. Summarization must not erase approval or source provenance. Do not claim token savings without measured paired trials.

Tool receipts include run/attempt identity, action, scope, result status, artifact references, observed check results and approval reference where required. Model prose is not execution evidence. Preserve canonical activity/approval identity across UI surfaces. Project publication remains an explicit host operation, not an agent capability inferred from context.

## 7. Execution environments

Ordinary discussion allocates no sandbox. Lazily allocate a private scratch or isolated repository workspace only for authorized work. Cloud uses existing Docker Cloud (staging/production) and OpenShell (development) paths; verify actual deployment configuration. Local uses the existing desktop/CLI runner and explicit user-selected source. Worktrees separate changes but do not provide process isolation. Require supported sandbox policy, bounded resources, restricted network and host-controlled credentials. Local offline means wait or fail with a clear state; never silently move code to cloud. Scratch has no remote publication authority. Local-only and scratch parity are separate release gates after the first authorized GitHub slice.

## 8. Orchestration and subagents

Default to one primary agent. Unified ACP chat's documented feature-gated policy permits at most five active helpers, including approval waits; queue a sixth only while parent is live and within budget. No nested delegation; read-only by default, disjoint or serialized writes, shared budget and inherited scope. Dedicated coding helpers have separate engine/environment constraints (older architecture guide describes up to three); do not impose chat's five-helper policy on them without verifying actual code. Enforce host limits rather than relying solely on prompts. Stop cancels queued and active descendants and revokes pending approvals; require runner confirmation before claiming termination. Defer broader Swarm or multi-agent marketplace.

## 9. Durable lifecycle and recovery

```mermaid
stateDiagram-v2
  [*] --> Admitted
  Admitted --> AwaitingApproval: policy requires
  Admitted --> Queued: authorized
  AwaitingApproval --> Queued: approved
  AwaitingApproval --> Rejected
  Queued --> Running
  Running --> ChangesReady
  Running --> NoChanges
  Running --> Failed
  Running --> RecoveryRequired: uncertain effect
  ChangesReady --> Completed: accepted and verified
  ChangesReady --> Rejected
  RecoveryRequired --> Completed: reconcile evidence
  RecoveryRequired --> Queued: safe retry
  Running --> Stopped
  Queued --> Stopped
  AwaitingApproval --> Stopped
  ChangesReady --> Stopped
```

Logical states only; map to existing coding and agent enums, including `pr_opened`, `draft_ready`, `changes_ready` and `recovery_required`, without rewriting historical states. Persist admission, ordered inputs, event sequence, checkpoints, leases, approvals and effect receipts. Fence stale workers; use idempotency keys for create, tool effects and publication. On disconnect replay authorized persisted events, then stream; polling fallback is not a second run. Reconcile uncertain external writes against actual GitHub evidence before retry. Stop blocks further effects, cancels commands and records partial results; distinguish requested from confirmed cancellation. Never invent a successful PR or test result.

## 10. Policy, approvals and publication

Effective approval mode is constrained by requester rights, workspace cap and pause/block policy. Manual is default. Accept edits and Auto do not expand authority. Retain human gates for merge, issue closure, agent rules and protected/CI-sensitive changes. Host performs approved GitHub publication; agent sandbox receives no GitHub token and cannot push default branch. Recheck repository installation rights, pinned base and destination before external effects. Private transcripts, raw logs, usage and diffs remain requester-scoped. Project handoff publishes selected approved evidence only; same workspace, authorized destination and idempotent receipt. No hidden project or automatic issue creation.

## 11. Observability, budgets and reliability

Record runtime/version, provider/model, environment, admission result, queue latency, time to first output, duration, tool outcomes, approval waits, token usage (including cache reads where available), sandbox duration, recovery and confirmed cancellation. Operator telemetry excludes private prompts, code and secrets. Track unknown usage separately from zero; reconcile provider usage where available. Shared budget covers child calls; reserve before dispatch and settle actual usage. Enforce per-user/workspace concurrency across workers; current per-process limits are not proof of distributed enforcement. Use bounded retry/backoff for provider rate limits, no blind retry of uncertain writes. Define SLOs after baseline measurement rather than inventing production guarantees.

## 12. Engineering delivery sequence

| Phase | Work | Exit condition |
|---|---|---|
| P0 trace | Inspect coding service/router/authorization, agent runtime bindings, runner claims, secrets, approvals and event paths | Dependency map and tests for existing project flows |
| P0 scope | Introduce workspace/requester source admission and optional project context | Unauthorized access denied; no hidden project |
| P0 first slice | Create/resume project-free authorized GitHub coding session using existing adapter and worker | Bounded change, diff/checks, approval and Stop verified |
| P0 parity | Reuse composer, stream, recovery, local/scratch paths and capability gating | Supported environment matrix tested; no silent fallback |
| P1 handoff | Publish selected evidence to authorized project | Idempotent receipt and no private data leak |
| P1 rollout | Feature flags, pilot, legacy drain and rollback | Existing project paths unaffected; live evidence recorded |

Keep changes in existing `apps/backend`, `packages/engine`, `packages/execution`, `apps/cli`, `apps/desktop`, `apps/web` and generated `packages/api-client` boundaries. Regenerate API client on schema changes. Do not remove legacy readers before drain and rollback gates pass.

## 13. Acceptance and release gates

- RT-01: ordinary discussion uses no sandbox; file work allocates lazily.
- RT-02: project-free create/resume/stop works without creating a project.
- RT-03: cross-user/workspace and revoked repository access fail before effects.
- RT-04: unsupported engine/model/mode/location is rejected explicitly.
- RT-05: personal credentials never appear in sandbox logs or another user's run.
- RT-06: Manual/Auto caps and mandatory human gates survive reconnect and retry.
- RT-07: duplicate input/effect/publication requests do not duplicate changes.
- RT-08: worker loss and uncertain PR recover from durable evidence.
- RT-09: Stop during approval, command and helper execution cancels the tree; no late effects.
- RT-10: local offline never triggers cloud fallback; unsupported sandbox fails closed.
- RT-11: helper limits, shared budget and write isolation enforced under concurrency.
- RT-12: replay and polling preserve ordered events and truthful outcomes.
- RT-13: project handoff exposes only selected authorized evidence.
- RT-14: real paid-model and target-host tests recorded separately from mocks; project-linked regression and rollback pass.

## 14. Open decisions, limitations and references

Decide public assistant naming, exact adapter registry and versions, canonical logical run ID mapping, whether and when to consolidate persistence, capability matrix, retention and distributed quota implementation after tracing source. No new runtime, model provider or infrastructure vendor selected. This is a proposed specification, not an implementation or security certification. Reviewed current staging head, ACP rollout plan, admission and capability modules, plus previously inspected README, architecture and models. Did not inspect every adapter, run live tests or verify deployed configuration. No repository modifications.

Pinned sources (all at the verified staging commit):

- [README](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md)
- [One-agent ACP plan](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/plans/one-agent-acp.md)
- [Architecture guide (historical inconsistencies noted)](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/architecture.md)
- [Coding admission](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/admission.py)
- [Coding capabilities](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/capabilities.py)
- [Coding models](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/backend/src/dotrix_backend/modules/execution/coding/models.py)