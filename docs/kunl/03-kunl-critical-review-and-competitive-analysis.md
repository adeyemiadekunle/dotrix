# Kunl — Critical review and competitive analysis

**Date:** 9 December 2026  
**Status:** Proposed product and engineering direction  
**Repository:** [adeyemiadekunle/dotrix](https://github.com/adeyemiadekunle/dotrix)  
**Scope:** Staging README and coding/conversation clients inspected through GitHub; companion inventory and build plan dated 9 December. The repository default branch is `main`; staging was selected to match the existing planning baseline. No code was changed or executed. The current staging SHA was not independently captured.

## 1. Executive decision

Build one platform with two entry points: **Kunl Code**, a session-first agentic development environment (ADE), and **Kunl Projects**, the existing structured software development workspace. Keep one account, backend, database and authorization system. Signup selects a landing experience, not an account type. Users may switch without interrupting active work.

The immediate gap is project-free writable coding, not a new coding engine. Avoid duplicating the existing execution stack or creating hidden projects to satisfy legacy routes.

## 2. Repository evidence and reuse

| Capability | Evidence / status | Decision |
|---|---|---|
| Backend | README describes Python FastAPI, PostgreSQL, Redis and RustFS | Retain |
| Clients | Vite/React web and admin, Electron desktop, Python CLI | Extend existing clients |
| Runtime | README documents Kai `fx acp` for Project Chat and Codes adapters for Claude Code, Codex and OpenCode where configured | Reuse; verify adapter parity rather than rebuild |
| Project management | Board, List, My Tasks, knowledge, graph and automations documented | Retain in Projects |
| Work panel | Changes, Files, Terminal and Self-review documented | Reuse before adding an editor |
| Execution | Local worktrees, Docker Cloud and OpenShell documented | Verify supported environments |
| Parallelism | Bounded ACP subagents documented behind a flag | Distinguish helpers from independent concurrent sessions |
| Approval and audit | Manual, Accept edits, Auto; canonical approval/activity IDs documented | Extend scope; preserve mandatory human gates |
| Recovery | Checkpoints and uncertain GitHub publication reconciliation documented | Reuse and test |
| Standalone session | Client creation, detail, follow-up and streaming require project ID | Refactor |
| Workspace session listing | Existing workspace-level GET | Reuse; listing is not creation |
| Workspace chat | Client explicitly describes read-only private conversations | Do not treat as writable Code |

Source anchors: [staging README](https://github.com/adeyemiadekunle/dotrix/blob/staging/README.md), [coding client](https://github.com/adeyemiadekunle/dotrix/blob/staging/apps/web/lib/coding.ts), [conversation client](https://github.com/adeyemiadekunle/dotrix/blob/staging/apps/web/lib/conversations.ts). README claims are documented capabilities, not independently verified live behavior.

## 3. Competitive landscape

| Benchmark | Competitive pressure | Kunl response |
|---|---|---|
| T3 Code | Host-based multi-agent control plane, scratch threads, isolated worktrees and remote clients | Match low-friction session creation; distinguish managed execution and project evidence |
| OpenCode | Standalone coding harness and model choice | Reuse existing adapter where supported; avoid duplicating harness functionality |
| JetBrains Air | Connected individual/team agent workflows, ACP, cloud execution and organizational governance | Treat continuity and governance as competitive requirements, not unique features |
| Linear | Issue-to-code workflow benchmark identified in companion plan | Make issues optional; preserve structured coordination |
| Cursor, Codex, Claude Code, GitHub Copilot | Additional editing, delegation and repository workflow benchmarks | Validate specific capabilities in a subsequent hands-on comparison |

Current external documentation consulted: [T3 Code guide](https://t3.codes/docs), [JetBrains Air overview](https://www.jetbrains.com/help/air/about-air.html), [Air product page](https://www.jetbrains.com/air/). OpenCode and Linear are companion-plan benchmarks: [OpenCode docs](https://opencode.ai/docs/), [Linear cloud coding agent](https://linear.app/docs/linear-cloud-coding-agent). No hands-on performance or pricing comparison was conducted. In particular, Air already supports local-to-team continuity and governance, so these alone do not establish a moat.

## 4. Product strategy

Target solo developers first with a fast path to a reviewable change. Target small teams second with explicit handoff of evidence into existing issues and projects. Test whether the combination reduces coordination overhead relative to a standalone agent plus an external tracker.

Positioning hypothesis: **Start coding now. Add a project when coordination matters.**

Preserve personal BYOK as documented. Do not assume provider subscriptions are interchangeable with API keys; verify each harness's authentication and commercial terms. Meter execution and storage separately from model inference.

## 5. Proposed architecture

```mermaid
flowchart TD
  C[Kunl Code] --> A[Shared platform API]
  P[Kunl Projects] --> A
  A --> S[Session and run services]
  A --> D[Shared database and authorization]
  S --> G[Policy and approval enforcement]
  G --> H[Existing Kai and supported harness adapters]
  H --> E[Local or isolated cloud execution]
  S --> V[Private evidence]
  V -->|Explicit approved publication| P
```

This is a logical target, not a verified implementation diagram. Keep harness, model provider, execution environment and policy enforcement distinct. ACP interoperability does not guarantee identical capabilities or security semantics. Maintain a capability matrix per harness and environment. Fail closed for unsupported mandatory controls. Worktrees isolate working directories, not security privileges.

### Domain model (proposal)

- Workspace membership and requester define access boundaries.
- Repository binding is workspace-authorized; a session may instead use a local folder or scratch environment.
- Session has stable identity, owner, environment and optional project context; issue association is optional.
- Run belongs to a session and retains its original policy, identity, accounting and evidence.
- Publication links reviewed evidence to a destination project or issue without exposing private transcripts.
- Project context never grants authority by itself. Recheck membership and repository access on each privileged operation.

Do not choose exact SQL tables or migrations before tracing existing backend models and foreign keys. Avoid creating a second run identity or shadow project.

## 6. Engineering work by repository area

| Area | Proposed change |
|---|---|
| `apps/backend` | Trace coding admission, persistence, repository bindings, approval, publication and authorization. Introduce project-free scope using existing services. |
| `apps/web/lib/coding.ts` | Replace project-required scope assumptions in creation, detail, follow-up, Stop, recovery, draft URLs and streaming for standalone sessions; retain compatibility paths. |
| `apps/web/lib/conversations.ts` | Preserve read-only cross-project semantics; do not silently grant write access. |
| `apps/web/src/features/` | Session-first navigation, repository selection, history and existing work panel. |
| `packages/engine` | Preserve runtime contracts and context boundaries; review optional project tools. |
| `packages/execution` | Verify sandbox, adapter, checkpoint and worktree behavior without project metadata. |
| `apps/cli`, `apps/desktop` | Verify local admission, reconnect and explicit environment selection. |
| `packages/api-client` | Regenerate OpenAPI and TypeScript schema using `pnpm openapi` after API changes. |
| `infra`, `apps/admin` | Verify quotas, deployment flags, observability and rollback; retain private-content restrictions. |

Suggested API shape (not existing contract): workspace-level session create, detail, turns, stream and run actions. Existing project routes should delegate to the same canonical services. Scope query caches by workspace and session identity; invalidate on account/workspace changes. Preserve old deep links.

## 7. MVP and navigation

Code: New session, Sessions, repository/environment selection, changes, files, terminal output, review, approvals and Stop. Projects: existing Overview, My Tasks, Board, Knowledge and Automations. Shared: account, model keys, workspace settings and authorized membership. Keep advanced Agents and Environments pages optional until demand is demonstrated.

First vertical slice: an already-authorized GitHub repository, one bounded coding change, durable session history, diff, checks, Stop and approval. No project or issue required. Then verify local folder and scratch variants before advertising them. Scratch must not publish remotely without an explicit authorized repository binding. Never silently switch Local to Cloud.

## 8. Security and governance

Reuse existing mandatory approval and audit mechanisms. Enforce policy at trusted host/tool boundaries rather than relying on model compliance. Treat repository files, tool output and external content as untrusted context. Protect credentials; scope network and filesystem access; enforce resource limits and cancellation. Ensure no private transcript, secret, raw log or unrelated project context is exposed through handoff. Recheck access after revocation and before publication. Keep human merge and issue-closure gates. Advanced AI safety monitoring is a later research feature, not a substitute for deterministic authorization.

## 9. Delivery roadmap and release gates

| Phase | Deliverable | Gate |
|---|---|---|
| P0 contract trace | Ownership model, route and dependency map, migration/rollback plan | Existing flows covered by regression tests |
| P0 standalone slice | Workspace-owned private session against authorized repo | Create, resume, review, stop and approve without project |
| P0 environments/UI | Code entry point and validated local/cloud/scratch paths | No silent fallback; reconnect preserves identity |
| P1 handoff | Explicit evidence publication to same-workspace project/issue | Preview, authorization, idempotency, no transcript leakage |
| P1 pilot | Compare project-first and session-first workflows | Record completion, time to diff, handoff quality and privacy failures |
| P2 expansion | Additional adapters, advanced governance and tooling | Demonstrated demand and verified capability gaps |

Test cross-user/workspace access, restricted projects, revoked repository permissions, duplicate requests, worker restart, Stop during approval, concurrent worktrees, stale caches, and uncertain publication recovery. Validate actual provider and GitHub integrations on the exact deployment; distinguish simulated tests from live evidence. Follow staging PR workflow and add behavioral changes to CHANGELOG Unreleased as documented in README.

Pilot proposal: five solo and five team developers; target eight successful standalone completions, four successful team handoffs and zero privacy regressions. These are directional targets, not forecasts. Measure baseline and new path using comparable tasks; record compute cost and abandonment as well as elapsed time.

## 10. Deferred scope and open decisions

Defer a separate application/database, full IDE replacement, new task system, broad agent marketplace, cross-workspace handoff, mid-run harness switching and two-way issue synchronization. Decide after source tracing whether existing Codes or unified chat contracts should own the canonical standalone lifecycle. Confirm provider authentication, local OS isolation, cloud admission, retention/deletion, billing and team feature flags before beta. Brand migration should preserve links, package compatibility and stored data; plan separately.

## 11. Conclusion and limitations

Kunl should compete as a connected agentic software development platform, not merely an agent launcher. The strongest near-term opportunity is removing mandatory project setup while retaining the existing structured workflow. This is a hypothesis requiring user validation, not a proven market advantage.

This review inspected selected staging source and documentation, not every backend model, test, adapter or deployment. No live tests, database inspection, competitor trials or performance benchmarks were performed. Architecture, API shape, priorities and pilot targets are recommendations. No repository changes were made. Keep this document alongside the existing `01-kunl-project-management-inventory.md` and `02-kunl-code-and-projects-build-plan.md`.