# 11 — Kunl UI and Navigation

**Status:** Proposed UX specification · **Date:** 2026-12-09  
**Baseline:** Dotrix `staging`, commit `452a3108eabc2308874d4938cc3673d46720da97`  
**Companions:** 05 Code PRD, 06 Projects PRD, 07 Platform Architecture, 08 Domain Model, 09 Runtime, 10 Security.  
**Scope:** Web and Electron interaction contracts; CLI remains a complementary execution interface. Not a visual redesign approval.

## 1. Experience decision

One application shell, two product experiences, one account and workspace selector. Code is session-first; Projects is coordination-first. Switching is navigation, not a runtime migration or permission grant. Preserve existing project routes and shared UI components. Do not create a hidden project for Code. Start with the authorized GitHub repository vertical slice; expose local and scratch only when their release gates pass.

## 2. Current source baseline

| Source | Observed behavior | Proposed change |
|---|---|---|
| `apps/web/lib/navigation.tsx` | TanStack Router wrapper, real anchor links, query-string support | Retain link semantics and history |
| `apps/web/src/screens/Onboarding.tsx` | Workspace selection, saved project IDs, project/GitHub steps, email verification, model readiness query | Add product intent before project creation; preserve saved progress |
| `apps/web/src/features/onboarding/components/ProjectSetupSteps.tsx` | Three project starts, project key validation, existing project recovery, Team gating | Reuse Projects setup unchanged where possible |
| `apps/web/lib/coding.ts` (05 baseline) | Workspace list; project-scoped session operations | Add workspace session routes and scope-safe cache keys |
| `packages/ui` (07 baseline) | Shared UI and chat components | Reuse primitives and work panel patterns |

Current onboarding finishes at Project Chat if model access reports ready, otherwise Overview. The proposed Projects-first default is Overview, with an explicit Chat action; this is a change to be reviewed, not existing behavior. Existing source uses Dotrix branding; avoid a mass rename of internal identifiers in this UX slice. Existing agent labels differ across older docs; confirm rendered labels before changing them.

## 3. Information architecture

```mermaid
flowchart TD
  A[Account and workspace shell] --> B[Code]
  A --> C[Projects]
  A --> D[Shared account settings and Inbox]
  B --> E[New session]
  B --> F[Sessions]
  B --> G[Repositories]
  C --> H[Project directory]
  C --> I[My Tasks]
  H --> J[Overview / Board / List / Backlog]
  H --> K[Chat / Knowledge / Activity]
  H --> L[Project Codes]
  F --> M[Session detail and work panel]
  M --> N[Track in project: explicit publication P1]
  N --> J
```

| Navigation scope | Proposed items |
|---|---|
| Global shell | Workspace selector, Code / Projects switch, Inbox, account menu, authorized search |
| Code | New session, Sessions, Repositories; active session list |
| Projects | My Tasks, project directory, selected project navigation |
| Project | Existing Overview, Board, List, backlog, epics, Knowledge, Chat, Activity, Codes; preserve existing labels/routes where present |
| Account | Personal model connections, preferences, runner management where supported |
| Workspace administration | Existing membership, policies, integrations and usage controls according to role |

Do not expose a separate task board in Code. A project-scoped coding session remains accessible through its original project link; a workspace-owned private session is not automatically listed in a shared project.

## 4. Routes and navigation contracts

These paths are proposals, not verified route registrations. Keep legacy URLs functioning throughout rollout.

| Proposed URL | Purpose |
|---|---|
| `/w/:workspace/code` | Code landing and recent sessions |
| `/w/:workspace/code/new` | New session setup |
| `/w/:workspace/code/s/:sessionId` | Private session detail |
| `/w/:workspace/code/repositories` | Authorized repository selection and management |
| `/w/:workspace/projects` | Project directory |
| `/w/:workspace/p/:projectKey/overview` | Existing project overview pattern |
| `/w/:workspace/p/:projectKey/board?issue=KEY-4` | Existing deep-link pattern from navigation source |

Route loader must resolve authorized workspace and resource before rendering data. Invalid or inaccessible resources use a non-disclosing unavailable state. Preserve browser back/forward, opening in a new tab, refresh, copyable URLs and saved onboarding state. Explicit deep links and invitations override saved landing preference. Never put secrets, prompts or private summaries in URLs. Cache keys include workspace and resource scope; clear private caches on logout or account change. Switching workspace clears selected resource and rechecks access; switching product within the same workspace leaves active execution intact.

## 5. Onboarding

```mermaid
flowchart TD
  A[Sign in / verify email] --> B[Existing invite or deep link?]
  B -->|Yes| C[Authorized destination]
  B -->|No| D[Select or resume workspace]
  D --> E[Start coding or Set up a project]
  E -->|Code| F[Code landing]
  E -->|Projects| G[Existing project setup]
  F --> H[Choose authorized repo]
  H --> I[Compatible model and environment]
  I --> J[First explicit request]
  G --> K[Saved project and Overview]
```

Suggested copy: **Start coding** — Work with an AI coding agent in a repository without setting up a project. **Set up a project** — Organize requirements, tasks, knowledge and delivery. Both options remain available later. Save preference only after explicit selection; default for returning users without a preference is their existing authorized landing route. No model invocation or sandbox allocation on selection. Reuse existing email verification, Personal workspace default, Team feature flag and saved workspace choice. Do not ask for project name/key on Code path. Existing project creation retries must not duplicate projects. A user can leave Code setup incomplete and manage Projects manually.

## 6. Code landing and session creation

Landing: primary New session action; recent private sessions with title, source, environment, status and last activity; empty state with a real setup action, not fabricated demo data. P1 pin/archive/search only after lifecycle parity. Repository picker lists authorized sources, not arbitrary remote URLs treated as credentials. Show repository identity and base branch; distinguish connection from verified admission. Show model/provider and harness compatibility; configure personal credentials inline via existing settings, never display secret values. Environment selection is explicit and pinned at admission. Unsupported combinations are disabled with a reason. A disconnected local runner offers reconnect, not silent cloud execution. Scratch and local source choices remain gated.

## 7. Session workspace and work panel

Desktop layout proposal (schematic, not pixel specification):

```text
+---------------------------------------------------------------+
| Workspace | Code / Projects | Inbox | Account                 |
+--------------+---------------------------+--------------------+
| New session  | Repo / branch / env       | Work panel         |
| Sessions     | Session title / status    | Changes | Files    |
| Repositories | Conversation              | Terminal | Review  |
|              | Tool activity (collapsed) | Selected evidence  |
| Recent       | Approval when required    |                    |
| sessions     | Composer / model / Stop   |                    |
+--------------+---------------------------+--------------------+
```

Reuse existing composer and chat kit; do not introduce another message renderer. Keep conversation primary and work panel optional. Show selected model, harness where relevant, environment and source identity without exposing credentials. Display streaming status, queued input, accepted steering versus executed action, and explicit Stop. Discuss/Plan/Build/Review controls only where supported by the chosen runtime; explain unavailable modes. No implicit model or harness switching during a run.

| Panel | Contract |
|---|---|
| Changes | Exact diff or patch revision, changed paths, review state; distinguish pending from published |
| Files | Authorized workspace file tree; no arbitrary host filesystem access |
| Terminal | Bounded execution output, command status and exit code; no implied interactive shell unless supported |
| Review | Findings and exact-revision checks; distinguish agent self-review from independent CI and human review |

Use existing panel naming after source verification. Preserve selection across reconnect when still authorized. Never infer success from assistant prose. Unavailable artifacts show a reason and retry only when safe.

## 8. Projects experience and handoff

Retain existing board/list, issue detail, knowledge, graph, project chat and activity workflows. Manual project work is independent of model or repository readiness. Project Chat remains contextual; project Codes retain existing issue and project links. A Code session may be tracked in a project through P1 explicit handoff, not by changing its ownership.

Handoff dialog: choose permitted same-workspace destination; choose existing issue or explicitly create a task; preview/edit selected summary and allowed repository evidence; show exactly what becomes shared; confirm once; return receipt and link. Source transcript, private logs, model usage and runner details stay private. Reject incompatible repository/destination or revoked rights. Retry uncertain submission with the same idempotency identity; never create duplicate tasks. No automatic merge, issue closure or new run. Destination members see published evidence only.

## 9. State and approval interaction

| State | UI behavior |
|---|---|
| Loading | Skeleton/status; avoid showing previous workspace data |
| Empty | Explain next action; no fake sessions |
| Queued / running | Live status, permitted Stop, reconnect indicator |
| Awaiting approval | Inline exact action, scope, consequences and Approve/Reject; same canonical decision in Inbox |
| Changes ready | Review diff and checks; publication is separate |
| Stopping | Await confirmed cancellation; do not claim stopped prematurely |
| Stopped / rejected | Terminal outcome; explicit new turn only |
| Failed / blocked | Reason, safe recovery or setup action |
| Recovery required | Reconcile external evidence before retrying publication |
| Offline | Mark stale evidence, disable unsafe writes, reconnect and replay |
| Access revoked | Remove private content and controls; no automatic re-admission |

Approval mode is bounded by workspace policy and requester authority. UI is not the enforcement boundary. Show actual effective mode and why a human decision is required. Expired or superseded decisions cannot be reused. Avoid duplicated approval cards and contradictory notifications.

## 10. Responsive and accessibility requirements

Desktop: collapsible sidebar, central conversation, optional resizable work panel. Tablet: one primary content region with overlay or split panel where space allows. Phone: product switch and workspace selector accessible in navigation; work panel as sheet, composer reachable without obscuring approvals; no horizontal page scrolling except bounded code/diff surfaces. Local folder selection is desktop/runner-only where supported; do not imply browser access to local folders.

Target WCAG 2.2 AA as a design and test goal, not certification. Keyboard access for all actions, visible focus, meaningful names, logical focus order, modal focus return, status announcements for important state transitions (not every token), reduced motion, non-color status cues, contrast testing and zoom/reflow. Preserve screen-reader access to diff and terminal text. Test keyboard-only onboarding, session creation, approval and handoff. Use existing responsive breakpoints until design review; no arbitrary device-specific feature promises.

## 11. Shared design system and implementation

Reuse `packages/ui` and existing tokens, components, chat kit, icons, forms, dialogs and navigation wrappers. Audit actual components before adding variants. Introduce product switch, source picker, session row, effective-policy indicator and evidence preview only where existing components cannot serve. Keep domain-specific data fetching in feature modules; shared primitives must not import project or coding services. Use generated API types; regenerate OpenAPI client with `pnpm openapi` after contract changes. Maintain existing route compatibility. Brand migration (Kunl wordmark, typography, colors, naming) is separate from lifecycle refactor; no new palette or logo is specified. No new UI library required.

## 12. Delivery sequence

P0: trace router/shell/cache and existing panel components; implement additive workspace session routes behind flag; prove authorized repo session detail, streaming, diff, approvals and Stop; add Code landing and product switch; add onboarding intent and resume behavior; run Projects regressions. Conditional P0: local and scratch only after runtime gates. P1: handoff, session organization, UX pilot and accessibility remediation. Defer full editor, custom themes, separate app, broad marketplace and parallel session dashboard until evidence supports them. Do not advertise unfinished paths.

## 13. Acceptance gates

| ID | Gate |
|---|---|
| UX-01 | New Code user reaches first authorized session without project/issue creation |
| UX-02 | Returning user and invite/deep-link destination preserved |
| UX-03 | Switching product does not restart, duplicate or cancel a run |
| UX-04 | Workspace/account switch cannot reveal cached private data |
| UX-05 | Refresh/reconnect restores exact session and current evidence |
| UX-06 | Approval is consistent across inline and Inbox; stale decision rejected |
| UX-07 | Stop pending and confirmed states are distinct |
| UX-08 | Unsupported model/harness/environment clearly unavailable; no silent fallback |
| UX-09 | Diff/check evidence distinguishes exact revision and source |
| UX-10 | Projects manual workflows and existing deep links pass regression |
| UX-11 | Handoff preview matches published evidence; retries do not duplicate |
| UX-12 | Keyboard, focus, contrast, zoom and mobile reflow tested |
| UX-13 | Local/scratch controls hidden or clearly unavailable until validated |
| UX-14 | Pilot measures first-session completion, time to diff, abandonment and handoff comprehension |

Use the 05/06 pilot targets (8/10 complete unaided, 4/5 team handoffs, zero privacy regressions) as directional acceptance evidence, not statistical proof. Record browser, desktop build, runtime and staging revision for each test. Existing e2e onboarding and work-panel specs are candidates for extension; their bodies were not inspected here.

## 14. Open decisions, limitations and sources

Open: final route names, default landing for returning users, exact product-switch placement, mobile panel layout, shared search scope, branding tokens, supported desktop/browser matrix, preference persistence and accessibility audit ownership. Proposed wireframe is a textual layout, not a tested visual prototype. Source inspection covered selected frontend files and prior companion specifications, not the complete router or component library. No browser execution, accessibility audit, user testing or repository modification was performed.

Pinned source references:
- [Navigation wrapper](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/navigation.tsx)
- [Onboarding screen](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/src/screens/Onboarding.tsx)
- [Project setup components](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/src/features/onboarding/components/ProjectSetupSteps.tsx)
- [Coding client](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/apps/web/lib/coding.ts)
- [README](https://github.com/adeyemiadekunle/dotrix/blob/452a3108eabc2308874d4938cc3673d46720da97/README.md)