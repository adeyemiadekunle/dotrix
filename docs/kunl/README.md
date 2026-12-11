# Kunl engineering specifications

Status: historical specifications with active implementation; consult document 19 for current decisions and progress. Baseline: Dotrix staging `452a3108eabc2308874d4938cc3673d46720da97`. One platform, two experiences, no hidden projects.

## Current implementation priorities

Start with [19 — Delivery priorities and remaining implementation](19-kunl-delivery-priorities.md). Its product and runtime decisions supersede conflicting historical guidance. Both experiences target Web, Desktop and CLI; Kai identity and fork are being retired; official fx is the intended single runtime. Runtime migration is active. Official fx is opt-in for hosted validation while the cutover gates are open.

## Reading order

- [01-kunl-project-management-inventory](01-kunl-project-management-inventory.md)
- [02-kunl-code-and-projects-build-plan](02-kunl-code-and-projects-build-plan.md)
- [03-kunl-critical-review-and-competitive-analysis](03-kunl-critical-review-and-competitive-analysis.md)
- [04-kunl-product-strategy](04-kunl-product-strategy.md)
- [05-kunl-code-prd](05-kunl-code-prd.md)
- [06-kunl-projects-prd](06-kunl-projects-prd.md)
- [07-kunl-platform-architecture](07-kunl-platform-architecture.md)
- [08-kunl-database-and-domain-model](08-kunl-database-and-domain-model.md)
- [09-kunl-agent-runtime-architecture](09-kunl-agent-runtime-architecture.md)
- [10-kunl-security-and-governance](10-kunl-security-and-governance.md)
- [11-kunl-ui-and-navigation](11-kunl-ui-and-navigation.md)
- [12-kunl-infrastructure-and-costs](12-kunl-infrastructure-and-costs.md)
- [13-kunl-implementation-roadmap](13-kunl-implementation-roadmap.md)
- [14-kunl-testing-and-release-gates](14-kunl-testing-and-release-gates.md)

- [15-kunl-identity-migration](15-kunl-identity-migration.md)
- [16-desktop-installer-migration](16-desktop-installer-migration.md)
- [17-namespace-migration](17-namespace-migration.md)
- [18-upstream-fx-migration](18-upstream-fx-migration.md)
- [19-kunl-delivery-priorities](19-kunl-delivery-priorities.md)

## Implementation entry point

Read [consistency review](CONSISTENCY-REVIEW.md), [engineering backlog](BACKLOG.md) and [M0 checklist](M0.md). Start with E01; do not migrate until R0 is approved. Documents 13 and 14 govern sequencing and release evidence; 08–10 govern data, runtime and security constraints. Conditional source support is not a launch promise. All commercial numbers and schedules are hypotheses.
