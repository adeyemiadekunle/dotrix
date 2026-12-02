# Development & Pre-Production Releases

Dotrix uses a two-branch release model—you do **not** need a separate `dev` branch:

- **`dotrix`**: `staging` is the integration and pre-production branch; `main` is production (`release-flow.yml` enforces that PRs into `main` only come from `staging`).
- **`kai-runtime`**: `staging` is the pre-production integration branch and `main` is canonical; dev prereleases default to `staging` and publish under npm's `dev` dist-tag without touching `latest`.

---

## 1. Cut a `kai-runtime` dev package (optional)

When testing changes to `kai-runtime` (libfx or the `fx` CLI) before cutting a stable `-kai.<n>` release:

```bash
gh workflow run publish-dev-libfx.yml \
  --repo adeyemiadekunle/kai-runtime \
  -f ref=staging \
  -f publish=true
```

- Auto-generates a version like `0.0.17-kai.0-dev.20261202.<sha7>` (or pass `-f version=...`).
- Publishes `@kunemi-group/kai`, `@kunemi-group/kai-<platform>`, and `@kunemi-group/kai-cli-*` to GitHub Packages under **`--tag dev`** (never overwrites `latest`).
- To test it in Dotrix, pin that exact dev version in `dotrix` on a feature branch or `stage`, then revert or bump to the stable `-kai.<n>` version before merging to `main`.

---

## 2. Cut a `dotrix` staging prerelease from `staging`

```bash
gh workflow run dev-release.yml \
  --repo adeyemiadekunle/dotrix \
  --ref staging \
  -f component=all \
  -f publish_prerelease=true \
  -f publish_coding_image=true
```

What this produces without touching production:
- **GitHub Prerelease (`staging-YYYYMMDD-<sha7>`):** marked `--prerelease --latest=false` so production Desktop auto-updaters (`latest.yml`) are unaffected.
- **Staging Desktop & CLI binaries:** built via `desktop.yml` with `staging: true` and attached to the prerelease.
- **Staging Coding Image:** pushed as `$CODING_IMAGE:staging` and `$CODING_IMAGE:staging-sha-<sha>` when `publish_coding_image=true`.

---

## 3. Test end-to-end before production

1. **Hosted dev container:** Deploy `stage` to your dev/staging container and point `DOTRIX_CODING_IMAGE` to `$CODING_IMAGE:dev` (if testing coding image changes).
2. **CLI against dev:**
   ```bash
   dotrix login --api https://<your-dev-api-host>
   dotrix chat
   ```
3. **Desktop against dev:** Download the installer from the `dev-YYYYMMDD-<sha7>` GitHub Prerelease and sign in to your dev environment.
4. **Promote to production:** Once verified, open a `stage` → `main` PR (with any `python scripts/release.py bump X.Y.Z --component ...` bumps ready), merge to `main`, and `release.yml` publishes the production tags.
