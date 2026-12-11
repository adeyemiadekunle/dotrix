# Kunl identity migration

Tracking issue #479 covers the Kunl rebrand. The first display changes landed in #480–484, the M0 dependency inventory landed in #497, and #486 established the Windows installer compatibility baseline.

| Surface | Existing contract | Migration gate |
| --- | --- | --- |
| Desktop | `app.dotrix.desktop`, product and executable `dotrix`, NSIS shortcut, artifact names, GitHub update feed | Test upgrade from released installer, preserve profile and credentials, verify update and uninstall |
| CLI | Distribution `dotrix`, module `dotrix_cli`, and the `kunl` and `dotrix` command entry points | Install wheel and test both commands on supported platforms; standalone bundles need separate verification |
| JavaScript | Private workspace packages including `@dotrix/ui` and `@dotrix/desktop` | Atomic imports, workspace dependencies, lockfile and build filters; verify all consumers |
| Python | `dotrix-engine`, `dotrix-execution`, `dotrix-backend`, `dotrix` and root workspace | Update package metadata, imports, uv lock, entry points, lint configuration and deployment commands together; preserve persisted references |
| Configuration | `DOTRIX_*`, `.dotrix`, existing storage and runner identities | Explicit compatibility aliases, deterministic precedence, no credential duplication; migration and rollback tests |
| Domains and repository | Existing URLs, OAuth callbacks and release feed | Verify ownership, redirects, callbacks, cookies and updater compatibility before cutover |

## Display names

The marketing footer and legal pages, Web project and browser copy, the demo workspace label, and new Desktop and CLI device sign-ins use the Kunl name. Marketing examples use the `kunl` command. Names already saved for workspaces and access tokens retain their stored values.

Existing demo slugs, repository and update URLs, GitHub App registration, legal operator details, keychain service, installer identity and configuration keys are covered by separate compatibility checks.

## Sequence

1. Finish and validate display branding; do not bypass CI.
2. Use the M0 dependency inventory to approve the identity ADR.
3. Add compatibility tests for CLI and desktop upgrades before changing distribution identifiers.
4. Centralize display constants per language without coupling runtime identifiers to branding.
5. Migrate package namespaces in coordinated changes with regenerated lockfiles.
6. Migrate configuration and infrastructure only after compatibility and rollback evidence.

No database rename, installer identity change, repository rename or domain cutover is authorized by this document. Preserve existing legal operator details until verified. Changing the Windows installer identity requires an upgrade and rollback rehearsal from the released installer on a disposable Windows machine.
