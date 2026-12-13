# Namespace migration

Status: active migration — non-desktop JS packages (`@kunl/*`, PR #517) and Python workspace distributions (`kunl-workspace`, `kunl-engine`, `kunl-execution`, `kunl-backend`, `kunl`) are migrated; `@dotrix/desktop` and Python import modules (`dotrix_*`) remain gated. Baseline staging 625615c7a473837074e7b06c0ed650cb53831d1d. Tracks #479.

## NPM workspace

Private packages: @dotrix/web, @dotrix/admin, @dotrix/desktop, @dotrix/site, @dotrix/design-system, @dotrix/ui and @dotrix/api-client. Target scope @kunl. Root package dotrix is private. Web depends on UI and API client; admin and design-system depend on UI.

Run `python scripts/inventory_namespaces.py` in a clean checkout. Classify references before changing them. Inventory is lexical, not a dependency graph; review generated files, ignored paths, extensionless scripts and external consumers separately.

In one coordinated change update package names, workspace dependency keys, source imports/exports, TypeScript/Vite aliases, CSS references, root filters, CI, Docker and deployment scripts, boundary checks and fixtures. Regenerate pnpm-lock.yaml with the pinned package manager. Update the desktop identity regression test only for the package name after its compatibility implications are verified; preserve installer identity. Do not rename unrelated external packages.

Gate: clean frozen install, boundary checks, typecheck, lint, builds, tests, generated API client and desktop packaging; review lockfile changes for unexpected dependency drift. Verify no active old internal scope remains. Keep historical documentation and intentional compatibility references.

## Python distribution and module migration

Current distributions: dotrix-workspace (virtual), dotrix-engine, dotrix-execution, dotrix-backend and dotrix (CLI). Proposed targets: kunl-workspace, kunl-engine, kunl-execution, kunl-backend and kunl. Existing modules dotrix_engine, dotrix_execution, dotrix_backend and dotrix_cli are a separate migration.

First audit public distribution availability and consumers. Change distribution metadata, workspace sources, uv export selectors, build/install scripts and uv.lock together. Preserve both CLI commands. Do not rename module directories in the same step; audit serialized import paths, plugin entry points, Alembic and worker entry points before module migration. Verify clean frozen sync, wheel builds, standalone CLI, backend migrations and full tests.

## Compatibility and rollback

Do not change database names, environment variables, IPC, installer IDs, credential service names, filesystem profiles, repository URLs or external registry ownership in this migration. Do not publish new packages without ownership verification. Coordinate with open CLI and installer PRs. Roll back the coordinated namespace commit and lockfile together if validation fails. No production release until clean-install and upgrade evidence is reviewed.
