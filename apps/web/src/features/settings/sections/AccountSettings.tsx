import { ActionButton } from "@dotrix/ui/components/action-button";
import { Input as DesignInput } from "@dotrix/ui/components/input";
import { SelectField } from "@dotrix/ui/components/select";
import { SelectionInput } from "@dotrix/ui/components/selection-input";
import { type ReactNode, useState } from "react";

import { ApiError, api, unwrap } from "@/lib/api";
import { copy } from "../../../core/actions";
import { Ic } from "../../../core/icons";
import { promptDlg } from "../../../core/more";
import { go } from "../../../core/nav";
import { ago, fmtDate } from "../../../core/utils";
import {
  GRANTABLE,
  linkGitHub,
  memberPermissionsSaved,
  notifSettings,
  notifSettingsSaved,
  otherSessionsSignedOut,
  passwordChanged,
  passwordResetRequested,
  profileSaved,
  sessionSignedOut,
  sessions,
  signInMethods,
  tokenCreated,
  tokenRevoked,
  tokens,
  unlinkGitHub,
  useApi,
  type NotifSettings,
} from "../../../data/account";
import { isLive, live } from "../../../data/live";
import { D, me, mutate, S, save } from "../../../data/store";
import { Av } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";
import { SRow, StrengthMeter, Tog, css, errText, strength } from "../primitives";

export function Profile() {
  const [name, setName] = useState(S.prefs.name);
  const [title, setTitle] = useState(S.prefs.title);
  const [resending, setResending] = useState(false);
  const methods = useApi(signInMethods);
  const meProfile = useApi(() => unwrap(api.GET("/v1/me")));
  const emailVerified = !isLive() || meProfile.data?.email_verified !== false;
  const err = !name.trim() ? "Enter your name" : "";
  const gh = methods.data?.accounts.find((a) => a.provider === "github");
  const keep = () => {
    mutate(() => Object.assign(me()!, { name: name.trim(), title }));
    S.prefs.name = name.trim();
    S.prefs.title = title;
    save();
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (err) return;
        if (isLive())
          return void profileSaved(name.trim(), title.trim())
            .then(() => (keep(), toast("Profile saved")))
            .catch((er: unknown) => toast(`Your profile didn't save: ${errText(er)}`, { kind: "err" }));
        keep();
        toast("Profile saved");
      }}
      className="col"
      style={{ gap: 16, maxWidth: 440 }}
    >
      <div className="row" style={{ gap: 14 }}>
        <Av id={D().me} cls="xl" tip={false} />
        <div>
          <div className="label" style={{ marginBottom: 6 }}>
            Avatar color
          </div>
          <div className="swatches">
            {(
              [
                ["#5A67D8", "Indigo"],
                ["#C54B78", "Rose"],
                ["#3B82C4", "Blue"],
                ["#23918A", "Teal"],
                ["#C48A1E", "Amber"],
                ["#8662C9", "Violet"],
              ] as const
            ).map(([c, label]) => (
              <ActionButton
                key={c}
                type="button"
                className={`sw ${me()!.c === c ? "on" : ""}`}
                style={css({ "--c": c, width: 22, height: 22 })}
                onClick={() => mutate(() => (me()!.c = c))}
                aria-label={`Avatar color: ${label}`}
                aria-pressed={me()!.c === c}
              />
            ))}
          </div>
        </div>
      </div>
      <div className="field">
        <label className="label" htmlFor="pf-name">
          Full name
        </label>
        <DesignInput aria-label="Full name" className={`input ${err ? "is-error" : ""}`} id="pf-name" value={name} onChange={(e) => setName(e.target.value)} />
        {err && (
          <span className="err">
            <Ic n="circle-alert" s={12} />
            {err}
          </span>
        )}
      </div>
      <div className="field">
        <label className="label" htmlFor="pf-title">
          What you do
        </label>
        <DesignInput aria-label="What you do" className="input" id="pf-title" value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="field">
        <label className="label" htmlFor="pf-email">
          Email
        </label>
        <DesignInput aria-label="Email" className="input" id="pf-email" value={me()!.email} disabled />
        {emailVerified ? (
          <span className="hint">Verified.</span>
        ) : (
          <span className="hint row" style={{ gap: 8, flexWrap: "wrap" }}>
            <span>Not verified yet. Confirm your email to protect your account.</span>
            <ActionButton
              type="button"
              className="link"
              disabled={resending}
              onClick={() => {
                setResending(true);
                void unwrap(api.POST("/v1/auth/verify-email/resend"))
                  .then(() => toast("Verification email sent"))
                  .catch((er: unknown) => toast(`Couldn't send verification email: ${errText(er)}`, { kind: "err" }))
                  .finally(() => setResending(false));
              }}
            >
              {resending ? "Sending…" : "Resend verification email"}
            </ActionButton>
          </span>
        )}
      </div>
      <div className="sblock" style={{ marginTop: 4 }}>
        <h2>Sign-in methods</h2>
        <SRow t="Password" d={!isLive() || methods.data?.password ? "Set" : "Not set"}>
          <ActionButton type="button" className="btn btn-secondary btn-sm" onClick={() => go("settings", { sec: "password" })}>
            {!isLive() || methods.data?.password ? "Change" : "Set one"}
          </ActionButton>
        </SRow>
        <SRow
          t={
            <span className="row" style={{ gap: 6 }}>
              <Ic n="github" s={14} />
              GitHub
            </span>
          }
          d={gh ? `Linked${gh.login ? ` as ${gh.login}` : ""}` : "Not linked"}
        >
          {gh ? (
            <ActionButton
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() =>
                unlinkGitHub()
                  .then(() => (methods.reload(), toast("GitHub unlinked")))
                  .catch((er: unknown) => toast(`GitHub stays linked: ${errText(er)}`, { kind: "err", ms: 6000 }))
              }
            >
              Unlink
            </ActionButton>
          ) : (
            <ActionButton
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => (isLive() ? linkGitHub() : toast("Linking opens GitHub", { kind: "info" }))}
            >
              Link
            </ActionButton>
          )}
        </SRow>
      </div>
      <div>
        <ActionButton className="btn btn-primary" type="submit">
          Save profile
        </ActionButton>
      </div>
    </form>
  );
}

export function Password() {
  const [cur, setCur] = useState("");
  const [pw, setPw] = useState("");
  const [conf, setConf] = useState("");
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const methods = useApi(signInMethods);
  // Signed in with an email link or GitHub only: a first password needs no current one.
  const hasPassword = !isLive() || methods.data?.password !== false;
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const er: Record<string, string> = {};
    if (hasPassword && !cur) er.cur = "Enter your current password";
    if (pw.length < 10 || strength(pw) < 3) er.pw = "Use at least 10 characters with a number or symbol";
    if (pw !== conf) er.conf = "Passwords don't match";
    setErrs(er);
    if (Object.keys(er).length) return;
    const finish = () => {
      setDone(true);
      setCur("");
      setPw("");
      setConf("");
    };
    if (!isLive()) return finish();
    setBusy(true);
    passwordChanged(hasPassword ? cur : null, pw)
      .then(() => (finish(), methods.reload()))
      .catch((x: unknown) => {
        const wrong = x instanceof ApiError && Boolean(x.problem?.type?.endsWith("/wrong_password"));
        setErrs(wrong ? { cur: "That isn't your current password" } : { pw: errText(x) });
      })
      .finally(() => setBusy(false));
  };
  const forgot = () => {
    if (!isLive()) return toast("We've emailed you a link", { kind: "info" });
    passwordResetRequested(me()!.email)
      .then(() => toast(`We've emailed a link to ${me()!.email}`, { kind: "info" }))
      .catch((x: unknown) => toast(`The link wasn't sent: ${errText(x)}`, { kind: "err" }));
  };
  const Err = ({ k }: { k: string }) =>
    errs[k] ? (
      <span className="err">
        <Ic n="circle-alert" s={12} />
        {errs[k]}
      </span>
    ) : null;
  return (
    <>
      {done && (
        <div className="alert ok" style={{ marginBottom: 14 }}>
          <Ic n="circle-check" s={15} />
          <span>Password updated. Your other browsers and apps were signed out.</span>
        </div>
      )}
      <form onSubmit={submit} className="col" style={{ gap: 14, maxWidth: 400 }}>
        {hasPassword && (
          <div className="field">
            <label className="label" htmlFor="pw-cur">
              Current password
            </label>
            <DesignInput
              aria-label="Current password"
              type="password"
              className={`input ${errs.cur ? "is-error" : ""}`}
              id="pw-cur"
              autoComplete="current-password"
              value={cur}
              onChange={(e) => setCur(e.target.value)}
            />
            <Err k="cur" />
          </div>
        )}
        <div className="field">
          <label className="label" htmlFor="pw-new">
            New password
          </label>
          <DesignInput
            aria-label="New password"
            type="password"
            className={`input ${errs.pw ? "is-error" : ""}`}
            id="pw-new"
            autoComplete="new-password"
            value={pw}
            onChange={(e) => setPw(e.target.value)}
          />
          <StrengthMeter pw={pw} />
          {errs.pw ? <Err k="pw" /> : <span className="hint">At least 10 characters with a number or symbol.</span>}
        </div>
        <div className="field">
          <label className="label" htmlFor="pw-conf">
            Confirm new password
          </label>
          <DesignInput
            aria-label="Confirm new password"
            type="password"
            className={`input ${errs.conf ? "is-error" : ""}`}
            id="pw-conf"
            autoComplete="new-password"
            value={conf}
            onChange={(e) => setConf(e.target.value)}
          />
          <Err k="conf" />
        </div>
        <div>
          <ActionButton className="btn btn-primary" type="submit" disabled={busy}>
            {hasPassword ? "Update password" : "Set password"}
          </ActionButton>
        </div>
        <ActionButton type="button" className="btn btn-ghost btn-sm" style={{ alignSelf: "flex-start", marginLeft: -8 }} onClick={forgot}>
          Forgot it? Email me a link
        </ActionButton>
      </form>
    </>
  );
}

export function LiveNotifs({ sec }: { sec: string }) {
  const r = useApi(notifSettings);
  const [cur, setCur] = useState<NotifSettings | null>(null);
  if (r.error) return <div className="alert danger">{r.error}</div>;
  const v = cur ?? r.data;
  if (!v) return <div className="faint">Loading…</div>;
  const put = (patch: Partial<NotifSettings>) => {
    const next = { ...v, ...patch };
    setCur(next);
    notifSettingsSaved(next)
      .then((x) => setCur(x))
      .catch((e: unknown) => {
        setCur(v);
        toast(`Your notification settings didn't save: ${errText(e)}`, { kind: "err" });
      });
  };
  const T = (k: "mention" | "assigned" | "watching" | "finding" | "decided" | "stale" | "coding", label: string) => (
    <Tog on={v[k]} set={(on) => put({ [k]: on })} label={label} />
  );
  const always = (what: string) => <Tog on set={() => toast(`${what} always come through`, { kind: "info" })} label={what} />;
  switch (sec) {
    case "notif-email":
      return (
        <SRow t="Email me">
          <SelectField
            style={{ width: "auto", minWidth: 180, maxWidth: "100%" }}
            value={v.email}
            onValueChange={(value) => put({ email: value as NotifSettings["email"] })}
            aria-label="Email me"
            options={[
              { value: "immediately", label: "As it happens" },
              { value: "daily", label: "Daily digest" },
              { value: "off", label: "Never" },
            ]}
          />
        </SRow>
      );
    case "notif-mentions":
      return <SRow t="@mentions in comments and chat">{T("mention", "Mentions")}</SRow>;
    case "notif-assign":
      return (
        <>
          <SRow t="When I'm assigned a task">{T("assigned", "Assignments")}</SRow>
          <SRow t="When I'm watching a task and it changes">{T("watching", "Watching")}</SRow>
        </>
      );
    default:
      return (
        <>
          <SRow t="Changes waiting for approval" d="Always on">
            {always("Approvals")}
          </SRow>
          <SRow t="Plans to steer">{always("Checkpoints")}</SRow>
          <SRow t="Findings">{T("finding", "Findings")}</SRow>
          <SRow t="Decisions on my requests">{T("decided", "Decisions")}</SRow>
          <SRow t="Kai's turns">{T("coding", "Coding turns")}</SRow>
          <SRow t="Wiki pages out of date">{T("stale", "Out-of-date pages")}</SRow>
        </>
      );
  }
}

export function LiveSessions() {
  const r = useApi(sessions);
  const cli = useApi(tokens);
  const [made, setMade] = useState<{ name: string; token: string } | null>(null);
  if (r.error) return <div className="alert danger">{r.error}</div>;
  if (!r.data) return <div className="faint">Loading…</div>;
  const out = (id: string) =>
    sessionSignedOut(id)
      .then(() => (r.reload(), toast("Signed out")))
      .catch((e: unknown) => toast(`It wasn't signed out: ${errText(e)}`, { kind: "err" }));
  const revoke = (id: string) =>
    tokenRevoked(id)
      .then(() => (cli.reload(), setMade(null), toast("Revoked")))
      .catch((e: unknown) => toast(`It wasn't revoked: ${errText(e)}`, { kind: "err" }));
  const create = () =>
    promptDlg({
      title: "New token",
      label: "What it's for (e.g. CI)",
      value: "",
      run: (v: string) => {
        const name = v.trim();
        if (!name) return;
        tokenCreated(name, 90)
          .then((t) => (setMade({ name: t.name, token: t.token }), cli.reload()))
          .catch((e: unknown) => toast(`The token wasn't created: ${errText(e)}`, { kind: "err" }));
      },
    });
  return (
    <>
      {r.data.map((x) => (
        <SRow
          key={x.id}
          t={
            <span className="row" style={{ gap: 8 }}>
              <Ic n={x.client === "desktop" ? "monitor" : /iPhone|Android/.test(x.device) ? "smartphone" : "globe"} s={15} />
              {x.device}
              {x.current && <span className="badge green">This browser</span>}
            </span>
          }
          d={`${x.ip ? `${x.ip} · ` : ""}last used ${ago(new Date(x.last_used_at).getTime())} · signed in ${fmtDate(x.created_at.slice(0, 10), true)}`}
        >
          {!x.current && (
            <ActionButton className="btn btn-secondary btn-sm" onClick={() => void out(x.id)}>
              Sign out
            </ActionButton>
          )}
        </SRow>
      ))}
      <div style={{ marginTop: 16 }}>
        <ActionButton
          className="btn btn-danger-ghost"
          disabled={r.data.length < 2}
          data-agent-confirm="Signs out of all other active sessions"
          onClick={() =>
            otherSessionsSignedOut()
              .then(() => (r.reload(), toast("Signed out of every other browser and app")))
              .catch((e: unknown) => toast(`They weren't signed out: ${errText(e)}`, { kind: "err" }))
          }
        >
          Sign out of all other sessions
        </ActionButton>
      </div>
      <div className="sblock">
        <h2>Tokens</h2>
        <p className="muted" style={{ fontSize: 13 }}>
          Personal access tokens for{" "}
          <ActionButton
            className="btn btn-ghost btn-sm mono"
            style={{ padding: "0 4px", height: "auto" }}
            onClick={() => void copy("dotrix login", "Command copied")}
          >
            dotrix login
          </ActionButton>{" "}
          or <span className="mono">DOTRIX_TOKEN</span>. Expire after 90 days.
        </p>
        {made && (
          <div className="alert ok" style={{ marginBottom: 12 }}>
            <Ic n="key-round" s={15} />
            <div className="grow" style={{ minWidth: 0 }}>
              <b>{made.name}</b>: copy it now, it isn't shown again.
              <div className="row" style={{ gap: 6, marginTop: 6 }}>
                <code className="mono grow trunc" style={{ fontSize: 12 }}>
                  {made.token}
                </code>
                <ActionButton className="btn btn-secondary btn-sm" onClick={() => void copy(made.token, "Token copied")}>
                  Copy
                </ActionButton>
              </div>
            </div>
          </div>
        )}
        {cli.error && <div className="alert danger">{cli.error}</div>}
        {(cli.data ?? []).map((t) => (
          <SRow
            key={t.id}
            t={
              <span className="row" style={{ gap: 8 }}>
                <Ic n={/cli|dotrix/i.test(t.name) ? "terminal" : "key-round"} s={15} />
                {t.name} <span className="faint mono">({t.display_prefix}…)</span>
              </span>
            }
            d={`${t.last_used_at ? `last used ${ago(new Date(t.last_used_at).getTime())}` : "never used"} · created ${fmtDate(t.created_at.slice(0, 10), true)}${t.expires_at ? ` · expires ${fmtDate(t.expires_at.slice(0, 10), true)}` : ""}`}
          >
            <ActionButton className="btn btn-secondary btn-sm" onClick={() => void revoke(t.id)}>
              Revoke
            </ActionButton>
          </SRow>
        ))}
        {cli.data && !cli.data.length && <p className="faint">No tokens.</p>}
        <div style={{ marginTop: 12 }}>
          <ActionButton className="btn btn-secondary btn-sm" onClick={create}>
            <Ic n="plus" s={13} />
            New token
          </ActionButton>
        </div>
      </div>
    </>
  );
}

export function LivePermissions({ roleTable }: { roleTable: ReactNode }) {
  const ws = live.ws!;
  const grants = ws.member_permissions ?? [];
  const [saving, setSaving] = useState(false);

  const saveGrant = async (permission: (typeof grants)[number], enabled: boolean) => {
    setSaving(true);
    try {
      await memberPermissionsSaved(enabled ? [...grants, permission] : grants.filter((grant) => grant !== permission));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Member grants</h2>
        <p className="muted" style={{ fontSize: 13 }}>
          These grants apply to everyone with the Member role.
        </p>
        {GRANTABLE.filter(([perm]) => perm !== "agents:code").map(([perm, title, description]) => (
          <SRow key={perm} t={title} d={description}>
            <SelectionInput
              type="checkbox"
              className="toggle"
              checked={grants.includes(perm)}
              disabled={saving}
              onChange={(event) => void saveGrant(perm, event.target.checked)}
              aria-label={title}
            />
          </SRow>
        ))}
      </div>
      <div className="sblock">
        <h2>Role permissions</h2>
        <p className="muted" style={{ fontSize: 13 }}>
          To change a person’s role, open{" "}
          <button className="link" onClick={() => go("settings", { sec: "members" })}>
            Members
          </button>
          .
        </p>
        {roleTable}
      </div>
    </>
  );
}
