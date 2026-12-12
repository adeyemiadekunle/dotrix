# Kunl Projects — Product requirements document

**Status:** Proposed for review | **Date:** 9 December 2026  
**Repository:** [Dotrix staging](https://github.com/adeyemiadekunle/dotrix/tree/staging)  
**Verified staging HEAD:** [452a3108eabc2308874d4938cc3673d46720da97](https://github.com/adeyemiadekunle/dotrix/commit/452a3108eabc2308874d4938cc3673d46720da97), 8 December 2026.  
**Companions:** Documents 01–05, particularly the project inventory and Kunl Code PRD.  
**Scope:** Product contract and acceptance requirements; not an implementation or migration approval.

## 1. Product summary

Kunl Projects is the structured engineering coordination experience within Kunl. It evolves the existing Dotrix project management product rather than replacing it. Developers can capture requirements, plan work, manage issues, maintain knowledge, direct coding agents and review delivery evidence. Kunl Code is an optional session-first entry point into the same platform.

**Promise:** Coordinate software delivery from idea to reviewed change, without losing engineering context or human control.

Projects and Code share accounts, workspaces, backend, database, model settings, runtime, execution infrastructure and approval mechanisms. Shared infrastructure does not grant shared access to private sessions.

## 2. Repository baseline

Staging HEAD was rechecked on 9 December. It matches the baseline of documents 01 and 05. The following assessment uses the previously inspected staging README, product contract and selected clients at that revision; no new full backend audit or deployment test was performed.

| Domain | Existing evidence | Product action |
|---|---|---|
| Workspace | Personal and Team models, roles, restricted projects, invitations | Preserve; Team remains feature-gated |
| Project setup | Explore idea, new codebase, existing repository | Preserve all three journeys |
| Planning | Overview, Board, List, Activity, My Tasks, backlog and epics | Reuse existing issue model and views |
| Knowledge | Versioned documents, restore/export, graph, repository coverage and cited wiki | Preserve provenance and permissions |
| Repository | GitHub App, branch/PR workflows, checks and issue snapshot import | Reuse; no second integration |
| Agent chat | Discuss, Plan, Build, Review; primary ACP runtime documented | Preserve project context and current runtime contract |
| Coding | Issue-launched and issue-free project-scoped Codes | Reuse; integrate workspace-owned Code sessions through explicit publication |
| Governance | Approval modes, audit, notifications, human merge and issue closure | Preserve policy ceilings and canonical IDs |
| Automation | Scheduled and project-event automation documented | Retain existing supported behavior; defer expansion |
| Publication | J05 private reply to selected shared content | Extend pattern for Code evidence |

Older product documentation uses specialist persona names that differ from the newer README and HEAD naming changes. Resolve actual labels against implementation; do not reintroduce retired personas. Documented behavior is not proof of production readiness.

## 3. Goals, users and non-goals

Primary users are solo developers managing structured software work. Secondary users are small engineering teams once Team availability and permissions are verified. A user can manage projects manually without model credentials or repository setup.

Goals: preserve existing workflows; reduce setup friction; connect plans to reviewed implementation evidence; maintain reliable knowledge; support optional Code adoption; protect private and restricted work.

Non-goals: rebuilding the board, separate task database, mandatory project for Code, universal external tracker synchronization, automatic merge or issue closure, enterprise portfolio management, new autonomous swarms or unrestricted transcript sharing.

## 4. Core journeys

### J-P01 — Start or resume a project (P0)

Sign in → Projects → choose Explore an idea, Start a new codebase or Connect an existing repository → save project → open Overview. Model and repository setup remain optional until a dependent action is requested. Saved IDs survive refresh and GitHub redirects. Invitations bypass the experience choice and retain their destination. No automatic model call on onboarding.

### J-P02 — Plan and organize (P0)

Create requirements and decisions in Knowledge, optionally use Discuss or Plan, review a plan, explicitly create issues, prioritize in backlog and assign permitted owners. Board and List reflect the same issue state. Manual work remains available when provider or runner is offline.

### J-P03 — Understand an existing repository (P0 regression)

Connect authorized GitHub repository → inventory → cited wiki → human review and correction → confirm the exact evidence revision. Stale citations, changed goals or known newer commits invalidate confirmation. This is not proof of complete understanding or approval to implement.

### J-P04 — Issue to reviewed change (P0)

Open issue → inspect scope and acceptance criteria → Start coding → select supported model/environment → approve as required → inspect diff, checks and PR → human merge and explicit issue update. Preserve existing Codes links and recovery. A failed check or agent review never becomes a human review certificate.

### J-P05 — Track a private Code result (P1)

From Code choose Track in project → select authorized same-workspace project and optional existing issue → preview/edit selected summary and permitted evidence → confirm → show receipt and shared destination. Creating a new issue requires explicit selection. Source session remains private. No automatic run, issue closure or merge. Future project-context turns require fresh authorization.

### J-P06 — Import GitHub backlog (P0 regression)

Preview and select existing issues from connected repository; recheck source revisions and access; import atomically with stable source identity. Preserve one-time snapshot semantics, not continuous synchronization. Retries must not recreate deleted imported tasks or overwrite subsequent local edits.

### J-P07 — Collaborate (conditional release)

When Team is enabled, invite a member to the intended workspace/project, assign work within authorized scope and share reviewed evidence. Restricted project access must apply to search, notifications, links, graph, exports and coding. Existing Team data remains intact when feature availability is disabled.

## 5. Functional requirements

P0 = preserve or deliver core release behavior; P1 = integration after the first Code vertical slice; Conditional = advertise only after environment/feature validation; P2 = deferred discovery. IDs are stable for engineering and testing.

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| KP-01 | P0 | Projects entry and onboarding | All three existing setup intentions remain available; no duplicate workspace/project on retry; Code choice creates no project |
| KP-02 | P0 | Workspace membership | Server checks membership and project permissions on every operation; invitations retain destination |
| KP-03 | P0 | Project overview and readiness | Saved requester-specific readiness; no external calls or writes from readiness display; manual work not blocked |
| KP-04 | P0 | Issue lifecycle | Create, view, update and assign through existing model; human closure retained; unauthorized mutation denied |
| KP-05 | P0 | Board, List and backlog | Same issue identity and state across views; refresh and concurrent edits do not silently lose updates |
| KP-06 | P0 | My Tasks and search | Only authorized results; restricted items excluded from counts, previews and deep links |
| KP-07 | P0 | Knowledge documents | Existing version history, restore/export and permissions preserved; changes maintain provenance |
| KP-08 | P0 | Graph and coverage | Existing relationships and stale evidence indicators retained; inaccessible nodes do not leak through edges |
| KP-09 | P0 | Repository binding | Verify GitHub installation and selected repository; distinguish saved connection from live admission |
| KP-10 | P0 | Repository baseline review | Confirm exact revision; stale or missing evidence invalidates confirmation |
| KP-11 | P0 | GitHub issue import | Human-selected snapshot; revision/access recheck; atomic batch; stable IDs and tombstones; no two-way sync |
| KP-12 | P0 | Project Chat | Existing supported Discuss/Plan/Build/Review paths remain; project context authorized per request; cross-project conversations read-only |
| KP-13 | P0 | Plan-to-build | Explicit user action starts supported coding; retain plan revision and link to resulting run |
| KP-14 | P0 | Issue-to-Code | Existing project/issue launch works; no duplicate run or issue; canonical run identity retained |
| KP-15 | P0 | Review and delivery evidence | Diff, commit, PR and checks reflect actual outcomes; human merge and closure; uncertain publication reconciled |
| KP-16 | P0 | Approvals and Stop | Existing policy ceilings, canonical approval/activity IDs, cancellation and recovery preserved |
| KP-17 | P0 | Private-to-shared publication | Preview selected content; destination access/version rechecked; no private transcript links; idempotent receipt |
| KP-18 | P0 | Notifications and audit | Authorized recipients only; approval surfaces agree; audit records retain actor, scope and outcome |
| KP-19 | P0 | Experience switching | Code/Projects navigation changes neither active runs nor privileges; existing links remain valid |
| KP-20 | P1 | Code evidence handoff | Same-workspace permitted destination; repo compatibility checked; selected summary and permitted references only; retry returns same receipt |
| KP-21 | P1 | Evidence traceability | Shared issue/project shows approved evidence with source revision and publication time; inaccessible external refs handled safely |
| KP-22 | Conditional | Team collaboration | Flag enabled and role/restricted-project matrix verified; assignment, invitations and revocation tested |
| KP-23 | Conditional | Existing automations | Preserve configured schedule/event behavior; enforce current authorization, budgets and approvals; no duplicate side effects |
| KP-24 | P2 | Advanced coordination | Discover demand for reporting and external tracker integrations; no implementation commitment |

## 6. UX and navigation

Proposed Projects navigation: Overview, Projects, My Tasks, and project-specific Board, List, Knowledge, Activity and Chat. Keep existing routes and affordances until migration is verified. Code remains a top-level experience, not a new account type. Settings, workspace switcher, model credentials and notification surfaces remain shared.

Project Overview should communicate goal, readiness and next action without forcing a coding workflow. Board/List support manual coordination; issue detail links to plans, authorized documents and reviewed coding evidence. Distinguish empty, loading, denied, stale, offline and failed states. Show actual evidence rather than fabricated live history. Team-only controls appear only when supported and authorized.

## 7. Platform and integration boundaries

| Repository area | Responsibility and proposed work |
|---|---|
| `apps/web` | Preserve project routes, views and onboarding; add experience switch and handoff preview; verify query-cache scope |
| `apps/backend` | Reuse workspace/project/issue/knowledge authorization and services; extend publication contract and workspace-owned session integration |
| `packages/engine` | Retain project-context tools and ACP policy boundaries; do not expose project tools to private sessions without authorization |
| `packages/execution` | Preserve isolated execution, checkpoints, adapter compatibility and recovery |
| `packages/api-client` | Regenerate OpenAPI and typed client for changed contracts |
| `packages/ui` | Reuse shared chat, approval, evidence and navigation components |
| `apps/desktop`, `apps/cli` | Preserve local runner and existing project workflows; validate any new entry points |
| `apps/admin`, `infra` | Preserve content-free operational telemetry and deployment controls |

These are repository-level work areas, not verified exact implementation files. Document 07 must trace backend ownership and dependencies before choosing schema changes. Project context is optional for Code, never an authorization grant. Do not create shadow projects or duplicate canonical run/issue records. Use explicit publication records rather than moving private history. Keep project routes as compatibility paths where feasible.

## 8. Security, privacy and non-functional requirements

- Enforce workspace, requester, project, repository and action authorization server-side; recheck on publication and future turns. Deny cross-workspace handoff in v1.
- Preserve personal encrypted BYOK; no fallback to another user's or platform key. No GitHub tokens in sandboxes. No default-branch pushes; human merge and issue closure remain mandatory.
- Treat repository content, imported issues and documents as untrusted data, not policy instructions. Enforce tool and filesystem boundaries outside the model.
- Publish only explicitly selected content; exclude private transcript, diagnostics, credentials and unrelated files. Validate destination and evidence references; avoid exposing private identifiers through shared links.
- Preserve audit history, version checks, idempotency, cancellation and recovery. Recheck permissions after revocation; prevent stale approval reuse.
- Keep operator telemetry free of user content. Define retention, deletion and export contracts in the security architecture before public launch; no unverified compliance claim.
- Measure board/search latency, error rates, run recovery and notification delivery during pilot; numerical service objectives require observed baseline data.

## 9. Acceptance and release gates

| Gate | Required evidence |
|---|---|
| G-P01 Existing journeys | Regression coverage for J01–J08 in current product contract, including all onboarding paths and manual project work |
| G-P02 Authorization | Personal owner, unauthorized user, restricted member and revoked repository cases; test search, graph, export, notifications and direct API access |
| G-P03 Coding lifecycle | Existing issue launch, approval, diff, Stop, worker recovery and human merge/closure rules pass |
| G-P04 Integration | Code session without project; explicit same-workspace handoff; no private transcript exposure; duplicate request returns same receipt |
| G-P05 Live environment | Record commit, deployment, provider, GitHub App, checks and runner evidence separately from synthetic tests |
| G-P06 Team | Verify feature flag and full role matrix before advertising Team; disabled flag preserves data |
| G-P07 Migration | Existing IDs, links and history retained; migrations tested on representative data; rollback/recovery rehearsed |

Release blockers: unauthorized visibility, duplicated side effects, lost history, bypassed approvals, misleading success states or regressions in existing core project journeys. Do not treat a passing mock integration as proof of real provider or GitHub access.

## 10. Success metrics and pilot

Reuse the document 02/05 pilot: five solo and five small-team developers, comparing project-first and Code-first workflows on a small bug fix. Team participants use a verified enabled environment. Record time to reviewable diff, completion, abandonment, handoff quality, project adoption and permission regressions. Proposed directional targets: at least 8/10 complete supported Code path unaided; at least 4/5 team participants hand off reviewable evidence; zero scope/privacy regressions. These are targets, not forecasts or statistically representative findings.

For Projects additionally measure time to create a usable issue, issue-to-reviewed-change completion, manual workflow success without model credentials, stale knowledge detection, handoff retry failures and reviewer need for extra explanation. Establish baselines before setting numerical targets. Avoid collecting raw private transcripts for analytics.

## 11. Delivery order and dependencies

1. Inventory current project contracts and regression tests; trace ownership and runtime dependencies before changing models.
2. Preserve project-first flows while implementing the Code vertical slice (KC-02 through KC-15 as applicable).
3. Add experience switching and compatible onboarding; validate existing invitation and deep-link behavior.
4. Implement explicit evidence handoff (KC-18 / KP-20 / KP-21) using existing publication principles.
5. Run live solo beta checks and pilot; enable Team and automation paths only when conditional gates pass.
6. Expand reporting or integrations only after observed demand and separate product approval.

## 12. Open decisions and limitations

- Exact project-free session schema, route compatibility and migration strategy remain open for documents 07–09.
- Decide evidence publication shape, revocation behavior and external link handling after tracing existing publication contracts.
- Confirm current Team flag, automation availability, runtime naming and provider/environment support on actual deployment.
- No new pricing, enterprise features, tracker synchronization or separate database approved by this PRD.
- This is a proposed specification based on selected staging evidence and prior documents. No application execution, exhaustive backend inspection or live integration verification was performed; no repository changes were made.

## 13. Repository source references

All source links are pinned to the verified staging revision, not main.

- [README](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md) — current runtime, project features and monorepo layout.
- [Product contract](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/product.md) — J01–J08, beta scope and readiness.
- [Architecture](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/architecture.md) — invariants and approval boundaries referenced by document 01.
- [Coding client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts) — project-scoped lifecycle and workspace listing.
- [Issue client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/issues.ts) and [Knowledge client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/knowledge.ts) — source anchors from document 01.

**Next:** 07-kunl-platform-architecture.md — shared platform boundaries, ownership and service contracts.