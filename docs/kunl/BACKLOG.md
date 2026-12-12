# Engineering backlog — issue-ready drafts

Target: adeyemiadekunle/dotrix, PR base staging. IDs are local planning identifiers, not GitHub issue numbers. No assigned owners or dates. Each epic is a candidate issue with child tasks; split into PR-sized issues after M0.

| Epic | Priority | Dependencies | Acceptance / gate |
|---|---|---|---|
| E01 Contract trace | P0 | None | Reviewed scope map, migration inventory, regression baseline; R0 |
| E02 Data migration | P0 | E01 | Additive bindings and ownership, reconciled backfill and restore; R1 |
| E03 Authorization | P0 | E01–02 | Negative tenancy, revocation, approval and publication tests; R2 |
| E04 Standalone lifecycle | P0 | E02–03 | Private project-free GitHub session, diff/checks, no shadow project; R3 |
| E05 Reliability | P0 | E04 | Stop, reconnect, recovery, idempotency, metering; R4 |
| E06 UI and onboarding | P0 | E04–05 | Code landing, switching, saved onboarding, deep links; R3/R5 |
| E07 Local and scratch | Conditional P0 | E03–05 | Verified isolation, no fallback, scratch no remote publication; R6 |
| E08 Projects regression | P0 | Starts E01 | Existing journeys and restricted roles pass; R5 |
| E09 Evidence handoff | P1 | E04, E06, E08 | Authorized selected evidence, idempotent receipt; R7 |
| E10 Operational readiness | P0/P1 | Starts E01 | Live matrix, restore, rollback, cost reconciliation; R8 |
| E11 Pilot | P1 | E06, E08–10; E07 if advertised | 8/10 completion, 4/5 team handoff, zero scope/privacy regressions; R9 |
| E12 Expansion | P2 | E11 | Separate approved scope and measured demand |

## Current sequencing (11 December 2026)

See [document 19](19-kunl-delivery-priorities.md) for live PR status, active runtime migration, client matrix and dependency order. [M0](M0.md) records the E01/#467 source trace and initial E08 regression baseline. E06 client inventory and E00 identity preparation can proceed independently of runtime cutover. Preserve R0 before schema changes and all applicable release gates. Existing epics are not automatically complete; reconcile evidence first.

## Issue template

Title: [Kunl E##] outcome. Include source document/requirement IDs, dependencies, user outcome, acceptance tests, security/data impact, migration and rollback, telemetry and evidence. No secrets or private user content in issue bodies. See documents 13–14 for full work breakdown and test catalogue.
