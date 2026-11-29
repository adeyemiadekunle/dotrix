---
name: codebase-overhaul
description: >-
  Full-stack codebase consolidation, extreme build/runtime speedup, safe dead-code
  pruning, bug-history-to-property-test conversion, and formal invariant verification
  with counterexample fixing. Use when asked to unify shared UI/components, make
  apps/builds dramatically faster, delete dead code without breaking anything, turn
  past bugs into property tests, or prove/falsify implicit system invariants.
---

# Codebase Overhaul

Execute a disciplined, measurement-backed overhaul across five pillars: **UI consolidation**, **build/runtime acceleration**, **safe dead-code pruning**, **bug-to-property-test conversion**, and **formal invariant proofs & counterexample fixes**.

Follow the target repository's `AGENTS.md` / `CLAUDE.md`, CI workflows, and monorepo boundary rules at every step.

## Operating Rules

1. **Measure before and after.** Capture baseline build times, bundler plugin timings, module counts, and chunk sizes before editing. Never claim speedups without observed numbers.
2. **Respect package boundaries.** Never introduce app-to-app imports. Shared UI/components belong in the designated shared UI package via public exports.
3. **Never delete blindly.** Prove unreachability via transitive import analysis + dead-code tooling (`knip` or equivalent) + full typecheck/build verification across all apps and SSR/test entries.
4. **Never break lockfiles or CI gates.** Whenever removing unused dependencies, sync the lockfile and verify `--frozen-lockfile` and the repo's exact CI dead-code/boundary checks.
5. **Prove or fix every invariant.** When an implicit invariant fails, fix the root cause in production code and lock both the counterexample and general property into permanent tests.

## Workflow

### Phase 1 — Recon & Baseline

1. Read `AGENTS.md`, `CLAUDE.md`, root manifests, and `.github/workflows/` to identify exact CI gates (typecheck, lint, format, boundary checks, dead-code checks, lockfile policy, unit tests).
2. Run and record baseline metrics:
   - Production build wall-clock time, plugin timing breakdown, transformed module count, and initial JS/CSS chunk sizes (raw + gzip) for each app.
   - Git bug history (`git log --oneline -n 60 --grep="fix\|bug\|security\|bypass\|guard\|edge"`) to seed property tests.
   - Workspace dependency & dead-code scan (`knip` or equivalent).

### Phase 2 — Consolidate Shared UI & Components

1. Inventory duplicated UI primitives, icons/brand marks, avatars, utilities, and styles across all frontend apps.
2. Move canonical implementations into the shared UI package (e.g., `packages/ui`) with clean public exports.
3. Update every app to import from the shared package; keep app-local wrappers thin only if app-specific defaults are required.
4. Verify CSS cascade/layer ordering (e.g. `@layer` rules with Tailwind CSS) so shared styles do not conflict with framework resets.

### Phase 3 — Accelerate Builds & Runtime

Work strictly in descending order of measured cost (see [references/checklists.md](./references/checklists.md) for detailed tactics):

1. **Eliminate barrel module explosions** (e.g., icon libraries importing 2,000+ modules): rewrite barrel imports to direct subpath imports using a bundler transform plugin with a native/Rust `filter`.
2. **Eliminate bundler plugin overhead**: replace per-token `fs.existsSync()` loops with a single `readdirSync` `Set` + cache, make file reads concurrent (`Promise.all`), and add `resolveId`/`load`/`transform` `filter` patterns so hooks fire only on matching modules.
3. **Replace monolithic runtime assets**: swap full-bundle highlighters/WASM/grammar packs (e.g., full `shiki` + Oniguruma WASM) for core + JS engine + lazy-loaded languages.
4. **Scope CSS scanning**: add `source(none)` to Tailwind CSS v4 imports when explicit `@source` roots exist; remove CSS build plugins from pure-CSS apps.
5. **Code-split initial bundles**: lazy-load heavy secondary routes (`React.lazy` + `<Suspense>`) and configure explicit vendor chunk groups to shrink initial JS load.

### Phase 4 — Prune Dead Code & Unused Dependencies Safely

1. Build a transitive reachability map starting from every app entry, SSR entry, config file, and test file (account for subpath exports and dynamic imports).
2. Delete unreachable source files and stale dead-code ignore entries.
3. Run typechecks across **all** packages and apps immediately; restore any file still referenced via subpath or dynamic import.
4. Run the repo's dead-code tool (e.g. `pnpm knip`) to identify newly orphaned dependencies; remove them from `package.json`, update the lockfile, and verify `pnpm install --frozen-lockfile`.

### Phase 5 — Bug-History Property Tests & Formal Invariant Proofs

Consult [references/checklists.md](./references/checklists.md) for the full invariant & counterexample catalog.

1. **Identify critical state machines, policies, guards, schedulers, and parsers** across backend, engine, and frontend.
2. **Exhaustively prove finite-state invariants** over their full Cartesian state space (e.g., approval/permission lattices: reflexivity, symmetry, associativity, monotonicity, dominant fail-closed states; resource-share allocators: boundedness, conservation, monotonicity).
3. **Write seeded property tests** for infinite domains (round-trip serializer/parser identity, idempotence, preorder reflexivity/transitivity, DAG topological bijection & cycle rejection, open-redirect origin preservation, multi-encoding secret-leak detection).
4. **Actively hunt counterexamples** against security and correctness boundaries:
   - Host/IP validators (octal/hex/shorthand IPv4, IPv6, trailing dots, non-canonical digests).
   - Path guards (backslashes, leading `/`, `./`, `..` traversal, case-insensitive filesystems).
   - Env/command wrappers (interpreter/loader injection vars, missing `--` option terminator).
   - JS/TS key-value parsers (`Object.prototype` keys like `toString`, `constructor`, `__proto__`; whitespace/quote round-trips).
5. Fix every counterexample found in production code and verify all existing + new tests pass.

### Phase 6 — Full Verification & Reporting

Run and observe exit code `0` for every applicable check before finishing:

- [ ] Lockfile integrity (`pnpm install --frozen-lockfile` / equivalent)
- [ ] Workspace boundary checks
- [ ] Dead-code CI gate (`knip` / equivalent)
- [ ] Typechecks across every package and app
- [ ] Linters & formatters on all modified/created files
- [ ] Existing unit tests + all new property tests and exhaustive proofs
- [ ] Re-timed production builds for every app

Report a concise summary with a **Before vs. After** metrics table, list of deleted files/deps, every fixed counterexample, and exact verification commands run.
