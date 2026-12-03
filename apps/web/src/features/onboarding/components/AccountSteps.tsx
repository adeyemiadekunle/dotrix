import type { Schemas } from "@/lib/api";

import { extractVerifyToken } from "../types";
import { Frame, Head } from "./OnboardingChrome";

export function SignedOutScreen() {
  return (
    <Frame art="workspace" center>
      <Head title="Set up Dotrix" sub="Sign in or create an account to save your first project." />
      <div className="onb2-acts">
        <a href={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} className="btn btn-ghost onb2-btn">
          Sign in
        </a>
        <a className="btn btn-primary onb2-btn" href={`/signup?next=${encodeURIComponent(location.pathname + location.search)}`}>
          Create an account
        </a>
      </div>
    </Frame>
  );
}

export function WrongRoleWorkspaceScreen({ workspace, ownSetupHref }: { workspace: Schemas["WorkspaceWithRole"]; ownSetupHref: string }) {
  return (
    <Frame art="workspace" center>
      <Head
        title="Open your team workspace"
        sub={`You already belong to ${workspace.name}. Only owners and admins create projects; you can use the projects shared with you.`}
      />
      <div className="onb2-acts">
        <a className="btn btn-ghost onb2-btn" href={ownSetupHref}>
          Set up a project in your own workspace
        </a>
        <a className="btn btn-primary onb2-btn" href={`/w/${workspace.slug}`}>
          Open workspace
        </a>
      </div>
    </Frame>
  );
}

export function VerifyEmailScreen({
  email,
  verifyInput,
  setVerifyInput,
  verifySent,
  error,
  busy,
  onVerify,
  onResend,
  onUseDifferentAccount,
}: {
  email?: string;
  verifyInput: string;
  setVerifyInput: (value: string) => void;
  verifySent: boolean;
  error: string;
  busy: boolean;
  onVerify: (token: string) => void;
  onResend: () => void;
  onUseDifferentAccount: () => void;
}) {
  return (
    <Frame art="workspace" center>
      <form
        className="onb2-form"
        onSubmit={(event) => {
          event.preventDefault();
          const token = extractVerifyToken(verifyInput);
          if (!token) return;
          onVerify(token);
        }}
      >
        <Head
          title="Verify your email"
          sub={`We sent a verification link to ${email ?? "your email"}. Open the link in your inbox, or paste the verification link or token below to continue setup.`}
        />
        <fieldset disabled={busy} className="onb2-fields">
          <label className="field">
            Verification token or link
            <input
              className="input onb2-input mono"
              value={verifyInput}
              onChange={(event) => setVerifyInput(event.target.value)}
              aria-label="Verification token or link"
              placeholder="Paste token or /verify-email?token=…"
              autoComplete="one-time-code"
              spellCheck={false}
              required
            />
          </label>
        </fieldset>
        {verifySent && <p role="status">Sent a new verification email to {email}.</p>}
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        <div className="onb2-acts onb2-acts-wrap">
          <button type="button" className="btn btn-secondary onb2-btn" disabled={busy} onClick={onResend}>
            Resend verification email
          </button>
          <button type="submit" className="btn btn-primary onb2-btn" disabled={busy || !verifyInput.trim()}>
            {busy ? "Verifying…" : "Verify and continue"}
          </button>
        </div>
      </form>
      <button type="button" className="link onb2-later" disabled={busy} onClick={onUseDifferentAccount}>
        Use a different account
      </button>
    </Frame>
  );
}

export function WorkspaceStep({
  needsWorkspaceChoice,
  busy,
  typedName,
  setDisplayName,
  chosenKind,
  setWorkspaceKind,
  teamName,
  setTeamName,
  orgs,
  summaryWorkspace,
  workspacesFetching,
  ownSetupHref,
  onChooseWorkspace,
  onContinueSummary,
  onRefresh,
}: {
  needsWorkspaceChoice: boolean;
  busy: boolean;
  typedName: string;
  setDisplayName: (value: string) => void;
  chosenKind: "personal" | "team";
  setWorkspaceKind: (kind: "personal" | "team") => void;
  teamName: string;
  setTeamName: (value: string) => void;
  orgs: boolean;
  summaryWorkspace?: Schemas["WorkspaceWithRole"];
  workspacesFetching: boolean;
  ownSetupHref: string;
  onChooseWorkspace: (kind: "personal" | "team", rename: boolean) => void;
  onContinueSummary: (summary: Schemas["WorkspaceWithRole"]) => void;
  onRefresh: () => void;
}) {
  if (needsWorkspaceChoice) {
    return (
      <form
        className="onb2-form"
        onSubmit={(event) => {
          event.preventDefault();
          onChooseWorkspace(chosenKind, true);
        }}
      >
        <Head title="Set up your profile" sub="Choose how you'll appear in Dotrix." />
        <fieldset disabled={busy} className="onb2-fields">
          <label className="field">
            Your name
            <span className="onb2-name">
              <span className="onb2-avatar" aria-hidden>
                {(typedName.trim()[0] ?? "?").toUpperCase()}
              </span>
              <input
                className="input onb2-input"
                value={typedName}
                onChange={(event) => setDisplayName(event.target.value)}
                aria-label="Your name"
                maxLength={100}
                autoComplete="name"
                required
              />
            </span>
          </label>
          {chosenKind === "team" ? (
            <label className="field">
              Team name
              <input
                className="input onb2-input"
                value={teamName}
                onChange={(event) => setTeamName(event.target.value)}
                aria-label="Team name"
                maxLength={100}
                autoComplete="organization"
                required
                autoFocus
              />
              <span className="onb2-hint">
                Collaborate with your team.{" "}
                <button type="button" className="link" onClick={() => setWorkspaceKind("personal")}>
                  Just me
                </button>
              </span>
            </label>
          ) : (
            <p className="onb2-hint">
              Private workspace.
              {orgs && (
                <>
                  {" "}
                  <button type="button" className="link" onClick={() => setWorkspaceKind("team")}>
                    Setting up for a team?
                  </button>
                </>
              )}
            </p>
          )}
        </fieldset>
        <div className="onb2-acts">
          <button type="button" className="btn btn-ghost onb2-btn" disabled={busy} onClick={() => onChooseWorkspace("personal", false)}>
            Skip
          </button>
          <button className="btn btn-primary onb2-btn" type="submit" disabled={busy || !typedName.trim() || (chosenKind === "team" && !teamName.trim())}>
            Continue
          </button>
        </div>
      </form>
    );
  }
  if (summaryWorkspace) {
    return (
      <>
        <Head
          title="Your workspace is saved"
          sub={`${summaryWorkspace.name} · ${summaryWorkspace.kind === "team" ? "Team" : "Personal"}. Continue to your first project.`}
        />
        <div className="onb2-acts">
          <button className="btn btn-primary onb2-btn" disabled={busy} onClick={() => onContinueSummary(summaryWorkspace)}>
            Continue
          </button>
        </div>
      </>
    );
  }
  return (
    <>
      <Head
        title="Your workspace is saved"
        sub={workspacesFetching ? "Loading the saved workspace…" : "The saved workspace isn't available right now. Refresh it, or use your own workspace."}
      />
      <div className="onb2-acts">
        <a className="btn btn-ghost onb2-btn" href={ownSetupHref}>
          Use my own workspace
        </a>
        <button className="btn btn-primary onb2-btn" disabled={workspacesFetching} onClick={onRefresh}>
          Refresh
        </button>
      </div>
    </>
  );
}
