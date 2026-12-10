# Kunl identity migration

Status: proposed; display changes in PR #480, tracking issue #479. Technical migrations require separate review after M0 (#467).

| Surface | Existing contract | Migration gate |
| --- | --- | --- |
| Desktop | `app.dotrix.desktop`, product and executable `dotrix`, NSIS shortcut, artifact names, GitHub update feed | Test upgrade from released installer, preserve profile and credentials, verify update and uninstall |
| CLI | Distribution `dotrix`, module `dotrix_cli`, both command entry points proposed | Install wheel and test both commands on supported platforms; standalone bundles need separate verification |
| JavaScript | Private workspace packages including `@dotrix/ui` and `@dotrix/desktop` | Atomic imports, workspace dependencies, lockfile and build filters; verify all consumers |
| Python | `dotrix-engine`, `dotrix-execution`, `dotrix-backend`, `dotrix` and root workspace | Update package metadata, imports, uv lock, entry points, lint configuration and deployment commands together; preserve persisted references |
| Configuration | `DOTRIX_*`, `.dotrix`, existing storage and runner identities | Explicit compatibility aliases, deterministic precedence, no credential duplication; migration and rollback tests |
| Domains and repository | Existing URLs, OAuth callbacks and release feed | Verify ownership, redirects, callbacks, cookies and updater compatibility before cutover |

## Sequence

1. Finish and validate display branding; do not bypass CI.
2. Complete M0 dependency inventory and approve identity ADR.
3. Add compatibility tests for CLI and desktop upgrades before changing distribution identifiers.
4. Centralize display constants per language without coupling runtime identifiers to branding.
5. Migrate package namespaces in coordinated changes with regenerated lockfiles.
6. Migrate configuration and infrastructure only after compatibility and rollback evidence.

No database rename, installer identity change, repository rename or domain cutover is authorized by this document. Preserve existing legal operator details until verified. No release or migration test results are claimed.
