# Kunl Code — Product requirements document

**Status:** Proposed for review | **Date:** 9 December 2026  
**Repository:** [Dotrix staging](https://github.com/adeyemiadekunle/dotrix/tree/staging)  
**Verified staging HEAD:** [452a3108eabc2308874d4938cc3673d46720da97](https://github.com/adeyemiadekunle/dotrix/commit/452a3108eabc2308874d4938cc3673d46720da97), 8 December 2026.  
**Companions:** Documents 01–04 (inventory, build plan, competitive analysis, product strategy).  
**Scope:** Product requirements, not an approved schema migration or implementation.

## 1. Product summary

Kunl Code is the session-first Agentic Development Environment (ADE) within Kunl. Developers can direct coding agents, inspect changes and checks, and continue work without creating a project or issue. Kunl Projects remains the coordination experience. Both use the same account, workspace, backend, database, authorization and execution infrastructure.

**Promise:** Start coding now. Add a project when coordination matters.

The MVP is an evolution of existing Codes, not a new IDE or execution engine. Its first vertical slice is an authorized GitHub repository in a supported environment, from session creation through a reviewable diff, Stop and recovery. Local-folder and scratch workflows are target capabilities, but must pass their own release gates.

## 2. Evidence and current baseline

The staging branch was queried directly via GitHub; main was not used. Selected client code and repository documentation were inspected. Documented behavior is not proof of live deployment or complete backend coverage.

| Capability | Staging evidence | Product action |
|---|---|---|
| Workspace-wide session listing | `useCodingSessions` calls workspace-level GET | Reuse; verify requester visibility |
| Session creation | `useStartCoding` uses project-scoped POST even without an issue | Extend canonical lifecycle to workspace scope |
| Session detail, streaming and follow-ups | Project-scoped client routes | Extend all lifecycle operations, not just creation |
| Stop, decision, revert and recovery | Existing client mutations | Preserve semantics and scope checks |
| Workspace conversations | Client explicitly describes read-only conversations | Do not treat as writable coding |
| Agent engines | README documents fx/Kai, Claude Code, Codex, OpenCode where configured | Reuse existing adapters; validate supported combinations |
| Work panel | README documents Changes, Files, Terminal, Self-review for Project Chat | Assess reuse in Code; no claim of full standalone parity |
| Local/cloud execution | README documents desktop/CLI and Docker Cloud/OpenShell | Verify actual supported environments |
| BYOK and approvals | README and product contract | Preserve personal credentials and policy ceilings |
| Parallel helpers | README documents optional bounded ACP subagents, flag off by default | Defer expansion; do not equate with parallel independent Code sessions |
| Publication | Existing private-to-shared selected content pattern, J05 | Adapt for explicit Code-to-project evidence |

The current README and older product contract differ in agent/persona terminology. The HEAD commit mentions Nova naming, while Codes and the runtime still use Kai terminology in the README. Do not introduce new agent identities or assume a global rename; resolve actual UI labels during implementation.

## 3. Goals, non-goals and audience

**Goals:** remove mandatory project setup; preserve durable sessions and review evidence; support verified agent/model/environment combinations; retain security and approval boundaries; make project adoption optional.

**Primary user:** independent developer with Git experience and an authorized repository. Secondary users are existing Dotrix users and small engineering teams. Initial pilot is Personal workspace first; Team functionality remains gated by existing configuration.

**Non-goals:** full IDE replacement, separate database/backend, new task system, new foundation model, universal adapter parity, arbitrary mid-run harness switching, cross-workspace handoff, expanded autonomous swarms, two-way external issue synchronization. No subscription reuse or provider compatibility promise without validation.

## 4. Product journeys

### J-C01 — First coding session (P0)

Sign in → Start coding → select authorized repository and base branch → choose compatible model and environment → submit request → inspect progress and approvals → review diff and checks → continue or publish through existing controls. No project or issue is created implicitly. Missing model credentials or repository access produces an actionable setup state, not a failed hidden run.

### J-C02 — Resume and recover (P0)

Open history after refresh, sign-in or reconnect. Restore the same session identity, selected environment, run status and evidence. If a publish outcome is uncertain, reconcile against GitHub before retrying. A stopped run remains stopped; a new turn is explicit.

### J-C03 — Switch experience (P0)

Code and Projects remain available in navigation. Switching does not restart work, alter privileges or change subscription. Invitations and existing deep links retain destinations. Existing project coding remains functional.

### J-C04 — Local folder and scratch (conditional P0 release gates)

Select an explicitly authorized local folder through a supported desktop/runner path, or create a private scratch workspace on demand. Local never silently falls back to cloud. Scratch has no remote publication until an explicit authorized binding is established. Do not advertise either journey until verified on the actual supported build.

### J-C05 — Track in project (P1)

Select a permitted destination in the same workspace, preview and edit a summary and permitted branch/commit/PR/check references, then confirm. Link an existing issue or explicitly create a task. Source transcript and diagnostics remain private. Retry returns the same publication receipt; no automatic coding, merge or issue closure.

## 5. Functional requirements

P0 is the core release gate; P1 follows the vertical slice; P2 is deferred discovery. IDs are stable for tests and implementation tickets.

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| KC-01 | P0 | Code-first onboarding | Start coding bypasses project setup; saved workspace reused; invitation routing unchanged |
| KC-02 | P0 | Private workspace-owned session | Create/list/open without project or issue; requester and workspace ownership checked server-side; no shadow project |
| KC-03 | P0 | Authorized repository binding | Select permitted repo and committed base; revoked access blocks admission/publication; no model execution on failed base fetch |
| KC-04 | P0 | Agent/model selection | Only verified compatible combinations offered; personal BYOK; no colleague/server key fallback; clear unavailable state |
| KC-05 | P0 | Environment selection | Display actual Local/Cloud location; explicit Local offline waits or fails clearly; no silent fallback |
| KC-06 | P0 | Session composer | Submit bounded request, show admission and active status; reuse supported plan/build and follow-up behavior; no automatic run on signup |
| KC-07 | P0 | Durable history | Refresh/reconnect restores same IDs, turns and evidence; pagination and empty states do not expose other users' sessions |
| KC-08 | P0 | Live progress | Stream updates with polling/reconnect fallback; stale connection shown; no false success |
| KC-09 | P0 | Reviewable changes | Show changed files and diff tied to run/base; checks display actual outcome or not run; review is not independent human certification |
| KC-10 | P0 | Approval controls | Existing Manual/Accept edits/Auto policy ceilings enforced; canonical activity and approval IDs; duplicate decisions safe; protected actions remain gated |
| KC-11 | P0 | Stop | Cancel active/queued work and pending approvals; verify no later unauthorized publication; preserve truthful terminal state |
| KC-12 | P0 | Recovery and retry | Worker restart and uncertain GitHub result reconciled without duplicate side effects; retry idempotent |
| KC-13 | P0 | Branch and PR publication | Explicit authorized publication; recheck repo and branch; no default-branch push; human merge; sandbox has no GitHub token |
| KC-14 | P0 | Usage and errors | Show provider limits, missing credentials, execution failure and budget exhaustion; preserve existing metering and notification paths |
| KC-15 | P0 | Existing project compatibility | Issue-launched and project-scoped coding, links, approvals and history pass regression tests |
| KC-16 | Conditional | Local folder | Verify runner identity, folder consent, isolation, reconnect and no cloud fallback on supported OS |
| KC-17 | Conditional | Scratch | Lazy allocation; private diff/patch; no remote push without explicit binding; cleanup verified |
| KC-18 | P1 | Evidence handoff | Same-workspace authorized destination, editable preview, idempotent receipt, no private transcript or secret exposure |
| KC-19 | P1 | Session organization | Search/filter own sessions; rename/archive semantics defined without losing audit history |
| KC-20 | P2 | Parallel independent sessions | Separate worktrees and resource admission; conflicts and cancellation tested before enabling |
| KC-21 | P2 | Expanded adapters and tooling | Capability gap and demand justify new integration; compatibility, policy enforcement and provider terms verified |

## 6. UX and navigation

Proposed Code navigation: New session, Sessions, Repositories; shared Account/Your models, Settings, usage and workspace switcher. Agents, Environments and Reviews may become separate destinations only if usage warrants them. Keep Projects navigation and existing URLs compatible.

Session screen: header with repo/base, environment, model/agent and status; conversation and composer; review/work panel for diff, files, supported terminal/check output and self-review; approvals and Stop visible during active work. Existing panels should be reused where their contracts permit. Distinguish loading, empty, offline, denied, queued, awaiting approval, running, changes ready, stopped, failed and recovery-required states. Do not use fabricated demo history in live accounts.

Accessibility: keyboard navigation, labelled controls, focus restoration, status announcements without excessive streaming chatter, readable diffs with non-color indicators, responsive layouts. Verify web and supported desktop; phone review/approval behavior is a test target, not a parity claim.

## 7. Platform and engineering boundaries

| Existing location | Proposed work |
|---|---|
| `apps/backend/` | Trace session/run/repo ownership, authorization, worker admission and publication; extend canonical service |
| `apps/web/lib/coding.ts` | Remove mandatory project assumption from standalone lifecycle, links, cache keys and streams while preserving compatibility |
| `apps/web/lib/conversations.ts` | Preserve read-only workspace conversation contract unless separately approved |
| `apps/web/src/features/` | Reuse Code UI, add navigation and first-run flow |
| `packages/engine/` | Reuse runtime and tool contracts; enforce scope-specific capabilities |
| `packages/execution/` | Reuse adapters, sandbox admission, checkpoint/recovery and telemetry |
| `apps/desktop/`, `apps/cli/` | Verify runner authorization and local lifecycle |
| `packages/api-client/` | Regenerate OpenAPI and typed client after approved API changes |
| `packages/ui/` | Reuse shared chat and design primitives |
| `infra/` | Verify environment flags, sandbox availability and resource admission |

Conceptual model: workspace + requester own a private Code session; session references an authorized source binding and canonical runs; optional project/issue association supplies context, never authority. Published evidence is a separate permission-checked record. Exact table names, migrations and route signatures remain for documents 07–09 after backend contract tracing. Existing project routes may delegate to the same service; no second execution loop or shadow project.

## 8. Security, privacy and non-functional requirements

- Enforce workspace membership, requester ownership, destination access and repo authorization at trusted backend boundaries, including stream subscriptions and worker admission. Cache keys must not leak data across workspaces or users.
- Treat repository content, tool output and model suggestions as untrusted data. Mandatory permission decisions must be deterministic. Unsupported harness policy capabilities fail closed rather than silently weaken controls.
- Preserve protected-path rules, human merge/closure, encrypted personal credentials and existing audit semantics. Keep secrets out of transcripts, logs and published evidence. Recheck authorization before external side effects.
- Isolate worktrees/sandboxes, constrain execution and resource budgets, clean up after cancellation and expiry. No unconfined production fallback. Verify actual isolation per OS/provider.
- Keep canonical session/run IDs and idempotency receipts across reconnect, retry and worker failure. Define retention/deletion and artifact cleanup before public launch; do not promise indefinite history.
- Measure admission latency, time to first diff, reconnect recovery, cancellation latency, failure rate and infrastructure cost. Set numerical SLOs after baseline measurement rather than inventing production guarantees.
- Preserve BYOK and separate provider charges from platform compute. Meter execution time, storage and applicable resource use; validate limits and user-facing disclosures before paid launch.

## 9. Acceptance and release gates

| Gate | Required evidence |
|---|---|
| G1 Contract trace | Document canonical models, ownership, dependencies and compatibility; review migration/rollback plan |
| G2 Vertical slice | Authorized GitHub repo, project-free create/resume, bounded change, diff/checks, approval and Stop |
| G3 Authorization | Cross-user/workspace and restricted-project denial; revoked repo access; stream and artifact isolation |
| G4 Reliability | Duplicate create/decision/publication, worker restart, network reconnect, uncertain PR, Stop during approval |
| G5 Regression | Existing project-first journeys J01–J08 and issue coding; invitation and deep-link behavior |
| G6 Live verification | Exact staging build, real GitHub App, supported paid-model calls and actual cloud sandbox; distinguish simulated tests |
| G7 Local/scratch | Separate supported OS/runner and scratch tests; no silent fallback or remote publish from scratch |
| G8 Pilot | Small cohort evidence, no unresolved critical scope/privacy defects; release owner approves supported matrix |

Record commit, environment, feature flags, provider/harness, test type and outcome. Synthetic coverage is not live integration certification. Feature flags and rollback must preserve existing data and drain active sessions; never discard history to roll back.

## 10. Metrics and pilot

Use the document 02/04 directional pilot: five solo and five small-team developers, same small bug-fix task, compare project-free with project-first. Proposed targets: at least 8/10 finish the supported Code path without help; at least 4/5 team participants hand off reviewable evidence; zero scope/privacy regressions. Measure median time from setup to reviewable diff, abandonment, recovery, check completion, repeat use, handoff choice and cost per completed session. Separate provider and infrastructure cost. Collect minimal consented telemetry without raw private prompts or diffs. Small sample is directional, not statistical proof.

## 11. Delivery order and dependencies

1. Trace contracts and write regression tests before migration.
2. Implement one workspace-scoped private session against an already-authorized repo, with lifecycle and evidence.
3. Validate authorization, Stop, recovery and live provider/GitHub paths.
4. Introduce Code-first navigation/onboarding and preserve project routes.
5. Validate local/scratch variants before advertising them.
6. Add explicit project handoff, pilot, and refine based on measured results.
7. Consider expanded adapters, parallel sessions and advanced governance only after core adoption.

Dependencies: existing GitHub App permissions, personal model credentials, supported runtime/runner, worker and database migrations, sandbox admission, feature flags, generated client and regression suite. Follow repository release convention: branch from staging, PR to staging, update Unreleased changelog for behavioral changes; no direct main changes.

## 12. Open decisions and limitations

- Choose canonical session/run contract and repository binding after backend tracing; do not assume nullable project ID alone is sufficient.
- Resolve Nova/Kai naming and Code/Codes navigation labels from actual UI and product direction.
- Decide retention, archive/delete semantics, supported local OS matrix, quotas and pricing after evidence.
- Verify whether each existing adapter can enforce required policies and expose sufficient evidence; defer unsupported combinations.
- Team access remains conditional on feature flags and authorization tests; no enterprise promise.

This PRD selects an authorized GitHub repo as first vertical slice, Personal-first pilot and explicit evidence publication as proposed defaults consistent with documents 02–04. No repository changes, application execution, exhaustive backend audit or live integration tests were performed. Exact schema and API design are intentionally deferred. Competitor claims are inherited from companion strategy, not freshly benchmarked.

## 13. Source anchors

All repository anchors below use the verified staging commit rather than main.

- [README and monorepo layout](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md)
- [Coding client: creation, lifecycle, stream and recovery](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts)
- [Workspace conversations client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/conversations.ts)
- [Product contract and delivered journeys](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/docs/product.md)
- Companion documents 01–04; particularly 02 for release sequencing and 04 for positioning and pilot strategy.

**Next:** 06 — Kunl Projects PRD, preserving existing project management behavior while defining the integration contract with Code.