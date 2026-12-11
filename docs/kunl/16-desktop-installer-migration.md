# Desktop installer migration

The manual Windows upgrade and rollback rehearsal passed. The installer identity change still requires signed-in and automatic update verification. Tracks #479.

## Existing contract

The Windows NSIS package uses appId app.dotrix.desktop, productName and executableName dotrix, per-user installation, shortcutName dotrix, and dotrix-version-windows-x64-setup artifacts. Bundled CLI resources remain under dotrix. The updater reads GitHub releases from adeyemiadekunle/dotrix. Staging uses a separate dotrix-staging profile. Preserve these contracts until upgrade evidence is available.

## Migration gates

1. Record the actual released installer version, hash, signature, install path, userData path, credential storage and updater metadata on a disposable Windows test machine.
2. Install the released version, sign in using a test account, create a local checkout binding and record non-secret profile state.
3. Build a candidate with display branding changes only. Verify installation over the old version, one installed application, profile continuity, sign-in, local runner and checkout access.
4. Verify updater discovery, download, restart, and installation from the old version using an isolated test release channel. Do not publish test builds to the production feed.
5. Test uninstall and reinstall, shortcut behavior, and recovery using a backed-up disposable profile. Do not assume downgrade compatibility.
6. Only after evidence is reviewed, propose installer productName and shortcut changes separately. Keep appId, executable, resource paths and update feed stable unless a dedicated migration proves compatibility.

## Acceptance evidence

Record old and candidate versions, OS, artifact hashes, test outcomes and redacted logs. Never copy credentials into evidence. A failed profile, updater or runner check blocks cutover. The automated baseline test guards package metadata but cannot establish real-machine upgrade compatibility.

## Rollback

Do not release an unverified candidate. If a test upgrade fails, stop rollout, preserve the test profile and restore the test machine snapshot. A production recovery plan must be validated before publishing any identity-changing installer.

## Windows rehearsal evidence

The December 11, 2026 [Windows rehearsal](https://github.com/adeyemiadekunle/dotrix/actions/runs/48891221099/job/150358050406) installed the released [v0.4.0 Windows x64 build](https://github.com/adeyemiadekunle/dotrix/releases/tag/v0.4.0) and replaced it in place with the 0.4.0 candidate from commit `e40cc8e0`. The runner reported Windows build 26100. The runner verified the released installer's SHA-256 against its published digest. It checked the executable and shortcut, the single per-user uninstall registration, the changed application payload, and the candidate's installed `kunl --help`.

Both unsigned installers used the same Electron profile, `%APPDATA%\@dotrix\desktop`, and the candidate retained a synthetic marker. The rehearsal then removed the candidate using its uninstaller, reinstalled the released payload, and reopened the profile restored from backup.

The released installer SHA-256 was `4d65364d83a7a7b601a945dff3c806c5c0c9d15c86a52832957b18d664a379c8`. The candidate SHA-256 was `455d5490731d2e39a96954b1bf84c250162994f042eb05406b4ae8e6af356863`.

Dispatch **Desktop and CLI builds** with `installer_rehearsal=true`, `artifact=desktop`, staging disabled, and an empty release tag to repeat the artifact-only run on a disposable GitHub-hosted Windows runner. Sign-in and Credential Manager continuity, an existing checkout binding, and versioned automatic update through an isolated feed remain open release gates.
