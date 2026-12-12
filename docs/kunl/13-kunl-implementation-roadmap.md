# 13 — Kunl Implementation Roadmap

> **Current decision update (10 December 2026):** [Document 19](19-kunl-delivery-priorities.md) supersedes conflicting runtime, agent identity and client-scope decisions below. Kunl Code and Kunl Projects target Web, Desktop and CLI. Kai identity and fork are retired in the target architecture; official fx is the sole intended execution runtime, with multiple BYOK providers. OpenCode, Claude Code and Codex are not active engine targets. Runtime cutover is deferred; historical implementation statements remain tied to their original baseline.

**Status:** Proposed engineering plan | 9 December 2026  
**Baseline:** Dotrix `staging`, commit `452a3108eabc2308874d4938cc3673d46720da97` (the pinned baseline of documents 01–12; not freshly checked for this document).  
**Scope:** Kunl Code, Kunl Projects and shared platform. No implementation is claimed.

## 1. Delivery decision

Extend the existing modular monorepo, FastAPI backend, PostgreSQL database, worker and runtime adapters. Preserve project workflows and private history. Deliver standalone Code through an additive workspace/requester-scoped contract, not a shadow project or second execution loop. Signup preference is navigation, not an entitlement or separate account. Existing project routes remain compatible.

P0 is the first supported Code experience and Projects regression protection. P1 is explicit project handoff and measured pilot. Local and scratch are conditional P0 for advertising those capabilities, not prerequisites to an internal GitHub-only slice. P2 is expansion after evidence. All dates below are illustrative planning assumptions, not commitments.

## 2. Work breakdown and dependencies

| Epic | Priority | Deliverable | Depends on | Suggested owner role |
|---|---|---|---|---|
| E01 | P0 | Contract trace and regression baseline | None | Backend + QA |
| E02 | P0 | Additive ownership and repository binding migration | E01 | Backend/data |
| E03 | P0 | Shared authorization, approval and publication boundary | E01, E02 | Backend/security |
| E04 | P0 | Project-free GitHub session lifecycle | E02, E03 | Runtime/backend |
| E05 | P0 | Durable execution, Stop, recovery and metering | E04; design alongside E03 | Runtime/infra |
| E06 | P0 | Code shell, navigation and onboarding | E04, E05 | Frontend |
| E07 | Conditional P0 | Local and scratch source parity | E03–E05 | Desktop/CLI/runtime |
| E08 | P0 | Projects compatibility | Starts E01; gate E02–E07 | Frontend/backend/QA |
| E09 | P1 | Track in project | E04, E06, E08 | Backend/frontend |
| E10 | P0/P1 | Deployment, security and cost validation | Starts E01; gate all advertised paths | Infra/security |
| E11 | P1 | Pilot and commercial decision | E06, E08–E10; E07 if advertised | Product/QA |
| E12 | P2 | Expansion and legacy contraction | E11 and separate approval | Platform |

```mermaid
flowchart TD
 A[E01 Contract trace] --> B[E02 Additive schema]
 B --> C[E03 Authorization]
 C --> D[E04 GitHub vertical slice]
 D --> E[E05 Reliability and metering]
 E --> F[E06 Code UX]
 E --> G[E07 Local and scratch]
 A --> H[E08 Projects regression throughout]
 F --> I[E09 Evidence handoff]
 H --> I
 A --> J[E10 Infrastructure and security throughout]
 I --> K[E11 Pilot]
 J --> K
 G -. required if advertised .-> K
 K --> L[E12 Expansion]
```

## 3. Milestone schedule

Illustrative 12-week planning window for a small cross-functional team with parallel capacity. A solo maintainer should estimate separately after E01; do not interpret these windows as a solo delivery forecast. Gates override dates.

| Window | Milestone | Exit evidence |
|---|---|---|
| W1–2 | M0: baseline and contracts | Source map, migration rehearsal plan, existing journey tests, risk register |
| W3–4 | M1: data and authority | Additive schema, deterministic backfill, compatible readers, authorization tests |
| W5–6 | M2: internal vertical slice | Real authorized GitHub repo, bounded change, diff/checks, approval, Stop and recovery; no project created |
| W7–8 | M3: Code UX | New/resume session, switching, signup preference, deep links, existing Projects journeys |
| W8–10 | M4: conditional source parity and handoff | Local/scratch evidence where supported; selected project evidence with idempotent receipt |
| W10–11 | M5: operational readiness | Provider matrix, isolation, cost reconciliation, restore and rollback rehearsal |
| W12 | M6: limited pilot decision | Recorded cohort outcomes, zero scope/privacy regressions, explicit go/no-go |

M4 and M5 can slip independently; keep unsupported sources hidden and do not waive gates. Pilot can be narrowed to a supported GitHub-only environment, explicitly labelled.

## 4. M0 — Contract trace and baseline

- E01.1 Inventory actual SQLAlchemy models, Alembic heads and upgrade/downgrade bodies. Inspect `coding_sessions`, `coding_runs`, `coding_inputs`, `connected_repos`, `coding_runners`, agent approvals, scratch and thread repo workspaces, commands and audit events.
- E01.2 Trace every project-ID dependency through API, services, worker dispatch, leases, local claims, approval decisions, secrets, notification links, publication, cache keys, search and deletion. Classify as authority, optional context or legacy routing.
- E01.3 Map current session/run ownership from authoritative provenance; identify ambiguous legacy rows and cascading deletions. Do not infer ownership from project owner.
- E01.4 Record current Projects J01–J08 and J-P01–J-P07 coverage; capture synthetic baseline results and separately label real-provider results. Inventory active legacy sessions, automations and feature flags.
- E01.5 Confirm deployed staging SHA, current provider matrix, GitHub App grants, sandbox SKU, invoices and production/staging configuration. Record discrepancies with the pinned baseline.

Exit: reviewed dependency map, actual schema diagram, test baseline, agreed API and ownership ADR, prioritized defects and estimates. No schema migration until approved.

## 5. M1 — Data and authority

E02: introduce workspace-scoped repository identity/binding and explicit requester/session ownership using additive migrations. Decide exact table names after trace. Keep existing project links and APIs; backfill only verified provenance. Reconcile counts, duplicates, orphan rows and cross-tenant mismatches. Validate constraints and indexes after reconciliation. Test fresh install and upgrade from staging with representative anonymized fixtures; rehearse backup/restore and lock duration.

E03: centralize scope resolution for standalone and project routes. Workspace membership, requester ownership, current repository grant and capability policy are required; project association never grants authority. Recheck before dispatch, tool effects, approval, recovery and publication. Deny unsupported operations; preserve protected paths, CI-sensitive human acceptance, host-controlled GitHub tokens and human merge/closure. Bind approvals to action, scope and evidence revision; invalidate stale or cancelled decisions. Ensure private runs do not leak through search, notifications or audit views.

Exit: no cross-user/workspace access, no unauthorized repo admission, revocation enforced, compatible old clients/workers, verified migration recovery. Regenerate `packages/api-client/openapi.json` and `src/schema.ts` with `pnpm openapi` after contract changes.

## 6. M2 — First working vertical slice

E04.1 Add feature-gated workspace-level create/list/open/resume routes for a private Code session. Existing project endpoints adapt to the same service. Start with one already-authorized GitHub repository and supported runtime/environment; no hidden project, task or issue.

E04.2 Reuse existing coding adapter, worker, events, diff and checks. Pin model, runtime, source, base commit, policy and tool capabilities. Keep personal BYOK. Display actual checked/unrun status and typed receipts; never infer success from model prose.

E05.1 Preserve canonical run/turn identity and idempotent admission. Use durable events, checkpoints, leases and fencing; recover uncertain external writes by reconciliation, not blind retries. Stop cancels queued and active work and invalidates unresolved approvals. Confirm cancellation before reporting stopped.

E05.2 Record sandbox time, provider usage where available, budget reservations and cleanup. Enforce concurrent limits and release unused reservations. Keep secrets and content out of operational telemetry.

Exit demonstration: create a project-free session, make a small authorized change, show diff and checks, approve or reject, resume after refresh, stop another turn, recover from worker restart, and verify no hidden project or duplicated external effect. Existing issue-launched coding still works. Use real sandbox/provider/GitHub evidence for live claims.

## 7. M3 — Product experience

E06.1 Reuse existing TanStack Router, shared `packages/ui`, composer, history and work panel. Add Code landing, session list/detail and repository selector. Display runtime/model, environment, progress, diff, checks, approvals and Stop. Preserve mobile sheets and keyboard navigation.

E06.2 Add Code/Projects switch to shared shell. Switching does not restart runs, change authority or create records. Preserve deep links, back/forward, query cache scoping and existing project URLs.

E06.3 Add Start coding / Set up a project preference after account/workspace setup. Invites, existing sessions and explicit deep links bypass first-run selection. Preserve saved onboarding IDs and retry semantics. Missing model or repo access must not block manual project management.

E08: run existing project creation, board/list/backlog, knowledge, GitHub import, Project Chat, issue coding, restricted project and approval regressions. Team paths remain conditional on flag and role validation. Do not rebuild the board or task system.

Exit: user can sign up, reach supported Code without project creation, resume, switch to Projects and return; no lost run state or privilege changes. WCAG 2.2 AA is a target, not certification; test keyboard, focus, announcements and responsive layouts.

## 8. M4 — Source parity and project handoff

E07 local: bind checkout to authorized requester/runner; verify supported OS sandbox and real desktop/CLI claim, cancellation and reconnect. Worktree alone is not a security boundary. Explicit Local must never silently switch to Cloud. Unsupported environments fail closed; keep local Plan restrictions until verified.

E07 scratch: lazy private workspace, no remote push or PR, explicit retention and cleanup, no sandbox for ordinary chat. Preserve private ownership and validate local-only repositories before advertising them.

E09 handoff: preview selected summary and permitted branch/commit/PR/check evidence. Link an existing issue or explicitly create a task only with destination authority. Same workspace only; validate repository compatibility and fresh permissions. Idempotent receipt, no transcript/log/secret exposure, no automatic transfer of historical session visibility. Future project-scoped turns require new authorization.

Exit: advertised source matrix passes, selected handoff is actionable by reviewer and duplicate submissions do not duplicate tasks. Unverified sources stay unavailable.

## 9. M5 — Infrastructure and security readiness

E10: retain documented Cloudflare + Railway staging and VPS/Dokploy production baseline unless evidence supports change. PostgreSQL durable state, Redis queue/live transport, object storage artifacts. Docker Cloud staging/production and OpenShell development; local runner first-class. Evaluate R2 migration separately with rollback. No automatic provider substitution.

Run paid-provider checks on advertised Anthropic/OpenAI/Google combinations and real Docker Cloud execution; verify OpenShell gateway policies and real-host local isolation. Reconcile per-run metering against invoices including orphan cleanup, pause/resume and concurrent reservations. Confirm commercial provider terms and quotas before paid rollout. Document 12's illustrative Small sandbox rate $0.14/hour as a planning input, not a fresh quote. Do not promise unlimited cloud execution.

Rehearse HTTPS/domain, migration-before-start, backup/restore, worker restart, rollback and incident response. Test credential redaction using synthetic canaries, benign prompt-injection fixtures, audit correlation and cancellation of delegated work. Five active helpers is the documented unified Project Chat cap, not a universal adapter limit. No nested delegation initially. Do not expand subagents as part of first slice.

Exit: evidence attached to exact commit/environment/provider; unresolved critical boundary failures block release. Set measured SLOs, RPO/RTO, retention and budget limits before broad rollout.

## 10. M6 — Pilot and commercial decision

Recruit five solo and five small-team developers for the same small bug-fix task. Compare project-free start against project-first path; record time to reviewable diff, completion/abandonment, reviewer ability to act, and project adoption versus GitHub/Linear. Obtain consent for research/telemetry; avoid collecting private source or transcripts unnecessarily.

Directional targets from documents 02/05: at least 8/10 complete supported Code path unaided; at least 4/5 team participants hand off reviewable evidence; zero scope/privacy regressions. These are pilot targets, not statistically representative forecasts. Track cloud cost per successful session, cancellation/recovery failures and support burden. Pricing hypotheses ($19 Pro, $29/seat Team) and cloud allowances remain unapproved until actual costs, terms and user demand are known.

Go: all mandatory gates pass and pilot supports expansion. Conditional go: narrow advertised matrix with explicit limitations, no critical failures. No-go: security/privacy failure, unresolved migration integrity, unsupported live path, unbounded cost or inability to stop/recover. Record decision and accountable owner.

## 11. Engineering workflow and ticket template

Branch from current `staging`; PR to staging, not main. Keep changes within existing module boundaries. Update Unreleased changelog for behavioral changes. Use small PRs with compatible migrations, tests and rollback notes. Do not rename internal packages or infrastructure as a prerequisite for the vertical slice.

Each issue: epic ID, requirement IDs (KC/KP/ARCH and document-specific gates), user outcome, source paths, dependencies, acceptance tests, security/data implications, migration/rollback, telemetry, owner and evidence link. Definition of done: reviewed code, passing relevant tests, generated client synchronized, docs updated, no unresolved critical findings, live evidence where required. A merged PR is not proof of deployed behavior.

Suggested sequencing of PRs: baseline tests → additive schema → scope resolver → compatibility routes → workspace admission → runtime lifecycle → UI → source variants → handoff → release evidence. Avoid a single migration/branding/runtime mega-PR.

## 12. Release and rollback matrix

| Gate | Required evidence | Blocking scope |
|---|---|---|
| R0 | Trace and ADR approved | All migration |
| R1 | Backfill reconciliation, restore, compatibility | New admission |
| R2 | Cross-tenant/requester/revocation and approval tests | All release |
| R3 | Real GitHub vertical slice, diff/checks and no shadow project | Code |
| R4 | Stop, recovery, idempotency and external reconciliation | Code |
| R5 | Existing project journeys and invite/deep-link regression | Shared rollout |
| R6 | Real supported local/scratch isolation and cleanup | Those sources |
| R7 | Handoff authorization, privacy and duplicate retry | Handoff |
| R8 | Metering, budgets, live providers and operational rehearsal | Advertised live/paid paths |
| R9 | Pilot results and explicit go/no-go | Expansion |

Rollback disables new admission via feature gate (name TBD), retains compatible readers and safely drains/stops active work. Preserve new rows, private evidence and audit history. Prefer forward fixes to destructive downgrades. Restore only with explicit data-loss assessment. Legacy libfx/compatibility readers remain until measured drain and separate approval. Document 14 will turn these gates into executable test specifications and evidence templates.

## 13. Risks, decisions and deferred scope

| Risk | Mitigation / decision |
|---|---|
| Hidden project dependencies | E01 trace, project-free end-to-end assertion |
| Cascading deletion or ambiguous ownership | Additive migration, quarantine, reconciliation |
| Permission drift or private evidence leakage | Central scope resolver, negative tests, explicit handoff |
| Adapter/OS mismatch | Capability matrix and per-environment verification |
| Duplicate publication or orphan sandbox | Durable receipts, reconciliation, cancellation and cleanup |
| Cost surprises | Metering, reservations, invoice checks, limited pilot |
| Legacy regression | Compatibility routes, flags, drain and rollback |
| Scope creep | Gate P2 against measured adoption |

Defer separate app/database, custom editor, broad marketplace, mid-run harness/model switching, cross-workspace handoff, two-way issue sync, replacement task system, Swarm expansion, broad rebranding and legacy deletion. Decide exact schema, API route names, feature flags, ownership retention, Team enablement, distributed concurrency, supported provider matrix, commercial terms and staffing after trace. No named assignees or firm delivery dates are assumed.

## 14. Source map and limitations

Internal basis: documents 01–02 (inventory and ordered build plan), 03–04 (strategy), 05–06 (PRDs and journeys), 07–08 (architecture and migration), 09–10 (runtime and security), 11 (UI), 12 (infrastructure and economics). The delivery sections of 05–12 and full 02 were reopened for this synthesis. Source baseline: [Dotrix pinned README](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md), [coding client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts), [one-agent ACP plan](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/plans/one-agent-acp.md). These are inherited source anchors, not a fresh repository audit. The 12-week schedule, epic breakdown and role allocation are proposed planning decisions. No capacity estimate, live tests, implementation, issue creation, deployment or repository modification was performed. Re-estimate after M0 and revalidate staging before implementation.