# Desktop installer migration

Status: compatibility baseline, not an approved installer cutover. Tracks #479.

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

No upgrade or release test has been executed by this document.
