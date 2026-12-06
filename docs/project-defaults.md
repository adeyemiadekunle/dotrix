# Portable project defaults

Commit an optional `dotrix.project.json` at your repository root to propose settings that teammates can review and reuse:

```json
{
  "version": 1,
  "model": "openai:gpt-5",
  "skills": ["repo-review"],
  "verification": [["pnpm", "test"], ["pnpm", "lint"]]
}
```

- `model` uses Dotrix's `provider:model` format. It’s a preference, not proof that someone has access to the model.
- `skills` lists workspace skill IDs to review. Dotrix does not fetch, install, or enable them from the file.
- `verification` lists commands as arrays of arguments. These are suggestions only. Dotrix does not run them or change an environment from the file.

The file is strict UTF-8 JSON. Unknown fields are rejected; do not store credentials or private instructions. There is no environment/file interpolation, remote include, or parent-directory discovery. Dotrix never loads this file automatically into a run. `.dotrix/config.yaml` is still local project metadata and stays out of Git.

## Inspect and preview

```sh
dotrix config schema > dotrix-project.schema.json
dotrix config validate
dotrix config show --project . --json
dotrix config preview --project . --json
```

`schema` prints a JSON Schema you can reference from the file with a local `"$schema"` hint; Dotrix does not resolve that hint. `validate` needs no account or network. In a linked checkout, `show` reports the signed-in person's resolved default model for a **new** Nova chat without an explicit model, where it came from, the project's specialist setting, and the workspace approval cap. It does not start a run, test a provider, or show any key. Existing conversations and pinned runs can differ. `preview` additionally shows the repository's suggestions side by side, with `applied: false`. It does not change permissions, preferences, or files.

Pass `--offline` to display only local metadata and skip the API, or run from an unlinked checkout. Local metadata is not an effective hosted setting. To adopt a suggestion, change the corresponding model, skill, or environment through existing Dotrix settings after review. Use Settings → Environments for credentials, allowed network hosts, and approved scripts.
