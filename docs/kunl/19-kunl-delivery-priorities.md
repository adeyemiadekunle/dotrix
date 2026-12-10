# 19 — Kunl delivery priorities and remaining implementation

Status: current planning decisions; implementation status snapshot, 10 December 2026.
Baseline: staging `ea80c224286d25ebfe92c9e69df02c6dcc8f6cca`.
This document supersedes conflicting product/runtime decisions in historical specifications 01–18; it does not replace their detailed requirements or assert implementation.

## Product decisions

One platform, one account/workspace model, two experiences, three interfaces. Kunl Code and Kunl Projects are intended on Web, Desktop and CLI. Both use the shared backend, database, authorization, session lifecycle and execution contracts. Signup intent is a navigation preference; invitations and deep links take precedence. Code must not create a hidden project.

Retire Kai as both public agent identity and maintained fork. Official fx is the intended single active agent runtime; preserve multiple BYOK model providers. OpenCode, Claude Code and Codex remain retired as execution engines. Historical IDs, stored records, migrations and compatibility readers are not to be blindly renamed/deleted. No new named agent identity is required.

The runtime migration is deferred for now, not cancelled. Existing approved runtime paths remain unchanged; no new reliance on fork-specific features. No cutover, archival, private package deletion, or weakening of controls without document 18's gates. R2 migration stays suspended.

## Current evidence

| Work | Status |
|---|---|
| Engineering specifications 01–14 | Present in staging |
| Display rebranding | #480–484 merged into staging |
| Brand consistency guard | #485 merged to feature branch, not staging; recover/test if absent |
| Installer compatibility baseline | #486 merged; actual upgrade rehearsal outstanding |
| Namespace preparation | #488 merged; coordinated renames outstanding |
| Runtime migration spec and artifact resolver | #490–491 merged |
| Hosted upstream ACP candidate | #492 open; four platform smoke checks passed at 57318350; full CI blocked |
| Selective CI | #489 open; private package failures |
| CLI alias distribution | #487 open; desktop validation incomplete |
| M0 contract trace and R0 | Partial discovery only; complete trace and review outstanding |
| Standalone project-free Code and six-client/product journeys | Not certified; implement and validate against current source |

#492 still depends on private Kai SDK and binary packages. Python/E2E reported HTTP 403 billing limit; Unix packaging failed fetching private packages. The smoke matrix passing is not a full cutover certification. #492's description reports real hosted ACP and local helper tests; local helper tests use the existing fork, not upstream. No production deployment is asserted.

## Work queue while runtime migration is deferred

| Order | Work item | Deliverable and acceptance | Dependency |
|---|---|---|---|
| 1 | E01 / #467: finish M0 | Actual schema and migration map; trace project-ID authority/context/routing; ownership provenance; existing Projects baseline; approved ADR and R0 | Read-only trace can start now |
| 2 | E08 / #474: protect Projects | Record manual board, task, knowledge, invitation, restricted role, approval and deep-link regression coverage; document missing tests | Starts with E01 |
| 3 | E06 / #472: shared client UX inventory | Map Web/Desktop/CLI navigation, commands, onboarding, session lists, work panels and cache; reusable components and accessible states; identify gaps for both experiences | Inventory now; working session UI after E04–05 |
| 4 | E00 / #479: finish identity preparation | Recover #485 guard if missing; inventory remaining public Kai/old product labels, distinguish historical identifiers; plan compatible removals and namespace steps | Keep changes independent of runtime and installer contracts |
| 5 | E02 / #468: additive schema | Workspace/requester-owned session and repository binding; verified backfill, quarantine ambiguity, restore rehearsal, compatible readers | R0 approval |
| 6 | E03 / #469: shared authority | Workspace membership, requester ownership, current source rights, approval binding, revocation checks; negative tests | E01–02; R1/R2 |
| 7 | E04 / #470: project-free vertical slice | One authorized GitHub repo, private session, follow-up, diff/checks, approvals, no shadow project; existing project paths reuse same services | E02–03; verified execution path |
| 8 | E05 / #471: reliability | Durable events, reconnect, Stop, lease fencing, external-effect reconciliation, usage and budget reservations | E04; design alongside E03 |
| 9 | E06: implement both experiences | Shared preference/switching, session lifecycle, onboarding, deep links and evidence across Web/Desktop/CLI; no duplicated execution | E04–05 |
| 10 | E07 / #473: local and scratch | Real OS isolation, authorized local claim, no cloud fallback; private scratch retention/no remote publication | E03–05; supported runtime/environment |
| 11 | E09 / #475: project handoff | Explicit selected evidence, same-workspace authorization, existing issue or explicit new task, idempotent receipt; private history preserved | E04, E06, E08 |
| 12 | E10 / #476: operations | Metering, invoice reconciliation, backup/restore, live provider matrix, deployment/rollback, SLO and retention decisions | Starts with E01; gates affected live release |
| 13 | E11 / #477: pilot | 8/10 supported Code completions, 4/5 team handoffs, zero observed scope/privacy regressions; directional targets | R0–R8 applicable gates |
| 14 | E12 / #478: expansion | Prioritize measured demand after pilot; no broad marketplace, custom editor or second platform in initial scope | R9 decision |

Orders 1–4 and operational inventory can proceed in parallel without runtime changes. Schema changes require R0; execution-dependent work may be developed with clearly labelled test doubles, but real-path acceptance, release and merge still require applicable checks. Do not bypass billing-blocked CI or claim unsupported features.

## Six product/client acceptance matrix

| Experience | Web | Desktop | CLI |
|---|---|---|---|
| Code | Private session entry, source/model/environment, history, live events, diff/checks, approval, Stop | Same shared lifecycle with explicit supported local/cloud choices and reconnect | Create/list/open/follow up, inspect evidence, approve/reject, Stop; meaningful exit status |
| Projects | Existing board/list/tasks/knowledge/chat/issue coding; authorized handoff | Preserve equivalent supported project workflows and shared session state | Project/task/knowledge and issue-linked coding operations through shared contracts; explicit scope and authorization |

The matrix is a target, not evidence of feature parity. CLI need not replicate visual panels; expose equivalent operations where supported. Record supported source/environment and OS per cell; unsupported combinations fail explicitly. Test switching without duplicate records or privilege changes, current authority, private data isolation, evidence provenance and recovery. Keep existing Projects workflows functional without AI credentials. Reuse packages/ui and generated API client; do not build a separate backend or runtime for each interface.

## Deferred runtime and CI workstream

Resume #492 by migrating private binary distribution and embedded SDK consumers, preserving isolation, host policy, budgets, approvals and session recovery. Verify actual upstream behavior for hosted, local and cloud paths, including six-client/product coverage; do not assume upstream supports fork-only settings. Preserve compatibility for historical sessions until drain and tested rollback. Retire public Kai labels with compatible internal IDs. Rebase #489 onto validated staging, then #487; preserve selective CI and both command aliases. Complete installer upgrade and namespace migration as separately reviewed work, not prerequisites for M0. Never merge red required checks merely to progress. Do not archive the fork until acceptance and owner approval.

## Immediate implementation ticket

E01 / #467 — finish contract trace. Inspect actual current models and migration bodies, map all project-ID dependencies through API, worker, runner, approvals, publication, cache and deletion, verify ownership and ambiguity, capture current regression baseline (blocked tests explicitly labelled), then produce the ownership/API ADR, schema diagram, dependency map, risk register and prioritized PR list. Obtain R0 review before any schema migration. No hidden project, no new runtime, no destructive rename.

## Evidence and maintenance

Read BACKLOG.md, M0.md, documents 07–14 and 15–18 with this decision update. Historical baseline claims remain historical. Recheck staging and PR status before work. No owners or dates assigned; no new GitHub issues required until existing epics are reconciled. All PRs target staging. Report actual tests and deployment separately; update this document and backlog after milestones.
