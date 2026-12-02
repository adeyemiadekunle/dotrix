import { Textarea as DesignTextarea } from "@dotrix/ui/components/textarea";
import { SelectionInput } from "@dotrix/ui/components/selection-input";
import { Input as DesignInput } from "@dotrix/ui/components/input";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
// Settings: a left nav of sections, each a set of rows.
// dotrix adds the agents' sections (owners and admins): Agents, Rules and skills, Automations,
// GitHub, What members can do, Audit log; and Devices and tokens (the CLI) under Security.
import { useState } from "react";

import { openPop, setPref } from "../core/actions";
import { ACTION_OF } from "../core/agents";
import { allowed, canInvite, type Perm } from "../core/can";
import { teams, personal, tasksLabel } from "../core/features";
import { Ic, WsLogo } from "../core/icons";
import { confirmDlg, invite, promptDlg, restoreProject } from "../core/more";
import { go, useRoute } from "../core/nav";
import { storageLine } from "../core/storage";
import { ago, dOff, fmtDate, uid } from "../core/utils";
import { useBuiltinTeam } from "@/lib/team";

import {
  agentCatalog,
  apiHandle,
  agentDetail,
  agentReset,
  agentSaved,
  fieldsOf,
  githubRepos,
  githubStatus,
  installGitHub,
  installationRemoved,
  myAgentSaved,
  myAgents,
  myDefaultModelSaved,
  myCodingToolSaved,
  myCodeMode,
  myCodeModeSaved,
  myKeyRemoved,
  myKeySaved,
  myModels,
  models,
  repoConnected,
  ruleSaved,
  rules,
  skillSaved,
  unattendedPaused,
  approvalCap,
  skills,
  cloudEnvironment,
  codingSecrets,
  sandboxNetwork,
  sandboxNetworkSaved,
  useApi,
  workspaceRenamed,
  workspaceStorage,
  type AgentFields,
} from "../data/account";
import { automationAdded, automationRemoved, automationToggled, isLive, live, reloadAgents } from "../data/live";
import { D, S, mutate, proj, render, visibleProjects, who } from "../data/store";
import { useAgents, useAudit, useAutomations, useMembers, useProjects } from "../data/lists";
import { SHORTCUTS } from "../overlays/Modals";
import { SharedSecrets } from "../components/SharedSecrets";
import { CodingWorkersSettings } from "../components/CodingWorkersSettings";
import { EditEnvironment, networkSummary } from "../components/EditEnvironment";
import { Av, Empty, PIcon } from "../ui/helpers";
import { toast } from "../ui/toast";
import { PermsTable } from "./Members";
import { moodOf } from "../core/presence";
import { Face } from "../ui/face";
import {
  ACCENTS,
  BrowserSettingsPage,
  LiveNotifs,
  LivePermissions,
  LiveSessions,
  NTog,
  P,
  PTog,
  Password,
  Profile,
  RemoteControlSettings,
  SRow,
  Seg,
  Sel,
  ThemeCards,
  Tog,
  css,
  errText,
} from "../features/settings";

const SET_NAV: [string, [string, string, string][], boolean?][] = [
  [
    "General",
    [
      ["workspace", "Workspace", "building-2"],
      ["datetime", "Date & time", "clock"],
    ],
  ],
  [
    "Workspace",
    [
      ["members", "Members", "users"],
      ["projects", "Projects", "folder-kanban"],
      ["permissions", "Permissions", "shield"],
    ],
  ],
  [
    "Agents",
    [
      ["agents", "Agents", "bot"],
      ["integrations", "Integrations", "plug"],
      ["sandbox", "Environments", "shield-check"],
      ["audit", "Audit log", "list-checks"],
    ],
    true,
  ],
  ["Notifications", [["notif-email", "Notifications", "bell"]]],
  [
    "Personal",
    [
      ["profile", "Profile", "user"],
      ["my-models", "Your models", "key-round"],
      ["browser", "Browser", "globe"],
      ["remote", "Remote control", "smartphone"],
      ["preferences", "Preferences", "sliders-horizontal"],
    ],
  ],
  [
    "Security",
    [
      ["password", "Password", "key-round"],
      ["sessions", "Sessions", "monitor-smartphone"],
    ],
  ],
];

/* ---------- sections ---------- */

/** Uploaded documents and task attachments against the workspace's limit; the seeded workspace shows a sample figure. */
function StorageUsage() {
  const live_ = isLive();
  const u = useApi(workspaceStorage);
  if (live_ && u.error) return <div className="hint">Storage usage didn't load.</div>;
  if (live_ && !u.data) return null;
  const line = live_ ? storageLine(u.data!.used_bytes, u.data!.limit_bytes) : storageLine(312_000_000, 1_000_000_000);
  return (
    <div className="sblock">
      <h2>Storage</h2>
      <div className="col" style={{ gap: 8, maxWidth: 440 }}>
        <div className="row" style={{ gap: 8 }}>
          <span className="grow">{line.text}</span>
          {!live_ && <span className="hint">Sample data</span>}
        </div>
        {line.ratio !== null && (
          <div
            className={`prog ${line.tone === "full" ? "red" : line.tone === "warn" ? "amber" : ""}`}
            style={css({ "--p": line.ratio, flex: "none", width: "100%" })}
            role="progressbar"
            aria-label="Storage used"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(line.ratio * 100)}
          >
            <i />
          </div>
        )}
        {line.note && (
          <span className="hint" style={{ color: "var(--red)" }}>
            {line.note}
          </span>
        )}
      </div>
    </div>
  );
}

function Workspace() {
  const d = D();
  const [name, setName] = useState(d.ws.name);
  const [url, setUrl] = useState(d.ws.url);
  const saveWs = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return toast("Give the workspace a name", { kind: "err" });
    if (isLive()) {
      const was = d.ws.name;
      mutate(() => (d.ws.name = name.trim()));
      workspaceRenamed(name.trim())
        .then(() => toast("Workspace saved"))
        .catch((er: unknown) => {
          mutate(() => (d.ws.name = was));
          setName(was);
          toast(`The workspace didn't save: ${errText(er)}`, { kind: "err" });
        });
      return;
    }
    mutate(() => Object.assign(d.ws, { name: name.trim(), url: url.trim() }));
    toast("Workspace saved");
  };
  return (
    <>
      <form onSubmit={saveWs}>
        <div className="sblock" style={{ marginTop: 0 }}>
          <div className="row" style={{ gap: 14, marginBottom: 18 }}>
            <WsLogo w={d.ws} px={52} />
            <div>
              <div className="label" style={{ marginBottom: 6 }}>
                Workspace icon
              </div>
              <div className="swatches">
                {(
                  [
                    ["#2F2E2A", "Charcoal"],
                    ["#5A67D8", "Indigo"],
                    ["#3B82C4", "Blue"],
                    ["#23918A", "Teal"],
                    ["#C54B78", "Rose"],
                    ["#C48A1E", "Amber"],
                  ] as const
                ).map(([c, label]) => (
                  <ActionButton
                    key={c}
                    type="button"
                    className={`sw ${d.ws.c === c ? "on" : ""}`}
                    style={css({ "--c": c, width: 22, height: 22 })}
                    onClick={() => mutate(() => (d.ws.c = c))}
                    aria-label={`Workspace color: ${label}`}
                    aria-pressed={d.ws.c === c}
                  />
                ))}
              </div>
            </div>
          </div>
          <div className="col" style={{ gap: 14, maxWidth: 440 }}>
            <div className="field">
              <label className="label" htmlFor="ws-name">
                Workspace name
              </label>
              <DesignInput aria-label="Workspace name" className="input" id="ws-name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="field">
              <label className="label" htmlFor="ws-url">
                Workspace URL
              </label>
              <div className="row" style={{ gap: 0 }}>
                <span
                  className="input"
                  style={{
                    width: "auto",
                    background: "var(--surface-2)",
                    borderRight: 0,
                    borderRadius: "6px 0 0 6px",
                    display: "flex",
                    alignItems: "center",
                    color: "var(--text-2)",
                  }}
                >
                  dotrix.app/w/
                </span>
                <DesignInput
                  aria-label="Workspace URL"
                  className="input"
                  id="ws-url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  style={{ borderRadius: "0 6px 6px 0" }}
                  disabled={isLive()}
                />
              </div>
              <span className="hint">{isLive() ? "The address is fixed when the workspace is created." : "Changing the URL will break existing links."}</span>
            </div>
            <div>
              <ActionButton className="btn btn-primary" type="submit">
                Save changes
              </ActionButton>
            </div>
          </div>
        </div>
      </form>
      <StorageUsage />
      {d.ws.kind === "personal" && teams() && (
        <div className="sblock">
          <h2>Work with a team</h2>
          <SRow t="Create a Team workspace" d="Keep this workspace personal. Manage projects and assign tasks in a separate Team workspace.">
            {isLive() ? (
              <a className="btn btn-secondary" href="/onboarding?mode=project&team=1">
                Create Team workspace
              </a>
            ) : (
              <ActionButton className="btn btn-secondary" onClick={() => toast("Sample workspace setup is read-only")}>
                Create Team workspace
              </ActionButton>
            )}
          </SRow>
        </div>
      )}
      <div className="sblock">
        <h2 style={{ color: "var(--red)" }}>Danger zone</h2>
        <SRow t="Delete workspace" d="Permanently delete this workspace, its projects, tasks, documents, and files. This cannot be undone.">
          <ActionButton
            className="btn btn-danger-ghost"
            style={{ border: "1px solid color-mix(in srgb,var(--red) 35%,transparent)" }}
            data-agent-confirm="Deletes the workspace and all of its data"
            onClick={() => toast("Deleting a workspace isn't available yet", { kind: "info" })}
          >
            Delete workspace
          </ActionButton>
        </SRow>
      </div>
    </>
  );
}

/** An agent's contract in a real workspace: loaded from the API, saved as a new version. */
function LiveAgent({ handle }: { handle: string }) {
  const { items: agents } = useAgents();
  const a = useApi(() => agentDetail(handle), [handle]);
  const cat = useApi(agentCatalog);
  const ms = useApi(models);
  const [f, setF] = useState<AgentFields | null>(null);
  const [busy, setBusy] = useState(false);
  const owner = live.ws?.role === "owner";
  const back = () => ((S.ui.agentSel = null), render());
  if (a.error) return <div className="alert danger">{a.error}</div>;
  if (!a.data || !cat.data) return <div className="faint">Loading…</div>;
  const ag = a.data;
  const v = f ?? fieldsOf(ag);
  const set = (patch: Partial<AgentFields>) => setF({ ...v, ...patch });
  const look = agents.find((x) => x.handle === handle);
  const save = () => {
    if (!v.instructions.trim()) return toast("Give the agent instructions", { kind: "err" });
    setBusy(true);
    agentSaved(handle, v, ag.version ?? null)
      .then(async (r) => {
        toast(`Saved as version ${r.version ?? 1}`);
        setF(null);
        a.reload();
        await reloadAgents();
      })
      .catch((e: unknown) => toast(`${v.name} didn't save: ${errText(e)}`, { kind: "err", ms: 6000 }))
      .finally(() => setBusy(false));
  };
  const reset = () =>
    confirmDlg({
      title: `Reset ${ag.name} to its default?`,
      body: "Additional guidance and configuration return to the built-in defaults. Version history is kept.",
      ok: "Reset to default",
      icon: "rotate-ccw",
      run: () => {
        agentReset(handle)
          .then(async () => {
            toast("Reset to default");
            setF(null);
            await reloadAgents();
            a.reload();
          })
          .catch((e: unknown) => toast(`It didn't change: ${errText(e)}`, { kind: "err" }));
      },
    });
  const toggleTool = (id: string) => set({ tools: v.tools.includes(id) ? v.tools.filter((t) => t !== id) : [...v.tools, id] });
  return (
    <>
      <ActionButton className="btn btn-sm btn-ghost" onClick={back} style={{ margin: "-4px 0 12px -8px" }}>
        <Ic n="arrow-left" s={14} />
        All agents
      </ActionButton>
      <div className="row" style={{ gap: 12, marginBottom: 16 }}>
        <Face c={look?.c ?? "#57544E"} size={36} mood={moodOf(handle)} />
        <div className="grow" style={{ minWidth: 0 }}>
          <h2 style={{ margin: 0, fontSize: 17, fontWeight: 600 }}>
            {ag.name}{" "}
            <span className="faint mono" style={{ fontSize: 12, fontWeight: 400 }}>
              @{handle}
            </span>
          </h2>
          <div className="muted">{ag.description}</div>
        </div>
        <span className="badge">Built-in</span>
        {ag.source === "customised" && <span className="badge">Customised</span>}
        {ag.version != null && <span className="badge mono">v{ag.version}</span>}
      </div>
      <SRow t="Name">
        <DesignInput className="input" style={{ width: 220 }} value={v.name} readOnly aria-label="Name" />
      </SRow>
      <SRow t="Description">
        <DesignInput className="input" style={{ width: 320 }} value={v.description} readOnly aria-label="Description" />
      </SRow>
      {handle === "coding-agent" ? (
        <SRow t="Coding tool and model">
          <ActionButton className="btn btn-secondary" onClick={() => go("settings", { sec: "my-models" })}>
            Your models
          </ActionButton>
        </SRow>
      ) : (
        <SRow t="Model">
          <SelectField
            style={{ width: "auto", minWidth: 180, maxWidth: "100%" }}
            value={v.model ?? ""}
            onValueChange={(value) => set({ model: value || null })}
            aria-label="Model"
            options={[
              { value: "", label: "Project or conversation default" },
              ...(ms.data ?? []).map((m) => ({ value: m.id, label: m.name })),
              ...(v.model && !(ms.data ?? []).some((m) => m.id === v.model) ? [{ value: v.model, label: v.model }] : []),
            ]}
          />
        </SRow>
      )}
      {handle !== "coding-agent" && (
        <>
          <SRow t="Token budget">
            <DesignInput
              className="input"
              inputMode="numeric"
              style={{ width: 140 }}
              value={v.budget_tokens ?? ""}
              onChange={(e) => {
                const n = Number.parseInt(e.target.value.replace(/\D/g, ""), 10);
                set({ budget_tokens: Number.isFinite(n) ? n : null });
              }}
              aria-label="Token budget"
            />
          </SRow>
          <div className="sblock">
            <h2>Tools</h2>
            {cat.data.tools
              .filter((tool) => ag.available_tools.includes(tool.id))
              .map((t) => (
                <SRow key={t.id} t={t.label} d={t.description}>
                  <Tog on={v.tools.includes(t.id)} set={() => toggleTool(t.id)} label={t.label} />
                </SRow>
              ))}
          </div>
          <div className="sblock">
            <h2>Without asking</h2>
            {live.ws?.unattended_paused && (
              <div className="alert warn" style={{ marginBottom: 8 }}>
                Paused — all changes require approval until resumed.
              </div>
            )}
            {cat.data.tools
              .filter((t) => t.actions.length && v.tools.includes(t.id))
              .flatMap((t) => t.actions.map((act) => [t, act] as const))
              .map(([t, act]) => {
                const rule = v.autonomy?.[act] ?? "ask";
                const risky = !cat.data!.low_risk_actions.includes(act);
                return (
                  <SRow key={act} t={t.label} d={rule === "allow" && risky ? "Changes go through without anyone approving them." : undefined}>
                    <SelectField
                      style={{ width: "auto", minWidth: 140, maxWidth: "100%" }}
                      value={rule}
                      onValueChange={(value) => set({ autonomy: { ...v.autonomy, [act]: value as "allow" | "ask" | "block" } })}
                      aria-label={`${t.label} without asking`}
                      options={[
                        { value: "ask", label: "Ask first" },
                        { value: "allow", label: "Allow", disabled: !owner },
                        { value: "block", label: "Block" },
                      ]}
                    />
                  </SRow>
                );
              })}
            {!owner && (
              <p className="faint" style={{ fontSize: 12.5 }}>
                Only owners can allow an action, or save a version that allows more than comments and links.
              </p>
            )}
          </div>
        </>
      )}
      <div className="sblock">
        <h2>Built-in instructions</h2>
        <DesignTextarea className="textarea" rows={6} value={ag.instructions} readOnly aria-label="Built-in instructions" />
        <h2>Additional instructions</h2>
        <DesignTextarea
          className="textarea"
          rows={10}
          value={v.additional_instructions ?? ""}
          onChange={(e) => set({ additional_instructions: e.target.value })}
          style={{ marginTop: 10 }}
          aria-label="Additional instructions"
        />
        <div className="row" style={{ marginTop: 10, gap: 6 }}>
          <ActionButton className="btn btn-primary" onClick={save} disabled={busy || !f}>
            Save
          </ActionButton>
          {f && (
            <ActionButton className="btn btn-ghost" onClick={() => setF(null)}>
              Discard
            </ActionButton>
          )}
          <span className="sp" />
          {ag.source === "customised" && (
            <ActionButton className="btn btn-secondary" onClick={reset}>
              Reset to default
            </ActionButton>
          )}
        </div>
      </div>
    </>
  );
}

function Agents() {
  const [guidance, setGuidance] = useState<Record<string, string>>({});
  const [kaiGuidance, setKaiGuidance] = useState("");
  const { items: agents } = useAgents();
  const roster = useBuiltinTeam(isLive() ? live.ws?.id : undefined);
  const sel = agents.find((a) => a.handle === S.ui.agentSel);
  if (isLive() && (sel || S.ui.agentSel === "coding-agent")) return <LiveAgent key={S.ui.agentSel} handle={S.ui.agentSel!} />;
  if (!isLive() && S.ui.agentSel === "coding-agent")
    return (
      <>
        <ActionButton className="btn btn-sm btn-ghost" onClick={() => ((S.ui.agentSel = null), render())}>
          <Ic n="arrow-left" s={14} />
          All agents
        </ActionButton>
        <h2>
          Kai <span className="badge">Built-in</span>
          {kaiGuidance && <span className="badge">Customised</span>}
        </h2>
        <p className="muted">Implements instructed work through Nova in Build mode.</p>
        <SRow t="Coding tool and model" d="Kai uses your coding preferences and credentials.">
          <ActionButton className="btn btn-secondary" onClick={() => go("settings", { sec: "my-models" })}>
            Your models
          </ActionButton>
        </SRow>
        <div className="sblock">
          <h2>Built-in instructions</h2>
          <DesignTextarea
            className="textarea"
            readOnly
            value="You are Kai, the built-in coding agent. Work only on the instructed change."
            aria-label="Built-in instructions"
          />
          <h2>Additional instructions</h2>
          <DesignTextarea
            className="textarea"
            value={guidance["coding-agent"] ?? kaiGuidance}
            onChange={(event) => setGuidance({ ...guidance, "coding-agent": event.target.value })}
            aria-label="Additional instructions"
          />
          <div className="row" style={{ marginTop: 10, gap: 6 }}>
            <ActionButton
              className="btn btn-primary"
              onClick={() => {
                setKaiGuidance(guidance["coding-agent"] ?? kaiGuidance);
                toast("Saved as a new version");
              }}
            >
              Save
            </ActionButton>
            {kaiGuidance && (
              <ActionButton
                className="btn btn-secondary"
                onClick={() => {
                  setKaiGuidance("");
                  setGuidance({ ...guidance, "coding-agent": "" });
                  toast("Reset to default");
                }}
              >
                Reset to default
              </ActionButton>
            )}
          </div>
        </div>
      </>
    );
  if (sel)
    return (
      <>
        <ActionButton className="btn btn-sm btn-ghost" onClick={() => ((S.ui.agentSel = null), render())} style={{ margin: "-4px 0 12px -8px" }}>
          <Ic n="arrow-left" s={14} />
          All agents
        </ActionButton>
        <div className="row" style={{ gap: 12, marginBottom: 16 }}>
          <Face c={sel.c} size={36} />
          <div>
            <h2 style={{ margin: 0, fontSize: 17, fontWeight: 600 }}>
              {sel.name}{" "}
              <span className="muted" style={{ fontSize: 13, fontWeight: 400 }}>
                {sel.role}
              </span>{" "}
              <span className="faint mono" style={{ fontSize: 12, fontWeight: 400 }}>
                @{sel.handle}
              </span>
            </h2>
            <div className="muted">{sel.desc}</div>
          </div>
          <span className="sp" />
          <span className="badge">Built-in</span>
          {sel.customised && <span className="badge">Customised</span>}
        </div>
        <SRow t="Model">
          <SelectField
            style={{ width: "auto", minWidth: 180, maxWidth: "100%" }}
            value={sel.model ?? ""}
            aria-label="Model"
            onValueChange={(value) => mutate(() => ((sel.model = value || undefined), (sel.customised = true)))}
            options={[
              { value: "", label: "Project default" },
              ...["Gemini 3.8 Flash", "Claude Sonnet 5.5", "Claude Opus 5.5", "GPT-5.5"].map((m) => ({ value: m, label: m })),
            ]}
          />
        </SRow>
        <SRow t="Tools">
          <span className="row" style={{ gap: 4, flexWrap: "wrap", justifyContent: "flex-end" }}>
            {sel.tools.map((t) => (
              <span key={t} className="badge mono">
                {t}
              </span>
            ))}
          </span>
        </SRow>
        <div className="sblock">
          <h2>Without asking</h2>
          {Object.values(ACTION_OF).map(([act, what]) => (
            <SRow key={act} t={what[0]!.toUpperCase() + what.slice(1)}>
              <SelectField
                style={{ width: "auto", minWidth: 140, maxWidth: "100%" }}
                value={sel.allows?.includes(act) ? "allow" : "ask"}
                onValueChange={(value) =>
                  mutate(
                    () => (
                      (sel.allows = value === "allow" ? [...(sel.allows ?? []), act] : (sel.allows ?? []).filter((x) => x !== act)),
                      (sel.customised = sel.builtIn || undefined)
                    ),
                  )
                }
                aria-label={`${what} without asking`}
                options={[
                  { value: "ask", label: "Ask first" },
                  { value: "allow", label: "Allow" },
                ]}
              />
            </SRow>
          ))}
        </div>
        <div className="sblock">
          <h2>Built-in instructions</h2>
          <DesignTextarea
            className="textarea"
            rows={3}
            readOnly
            value={`You are ${sel.name}, the ${sel.role.toLowerCase()} agent. ${sel.desc}`}
            aria-label="Built-in instructions"
          />
          <h2>Additional instructions</h2>
          <DesignTextarea
            className="textarea"
            rows={6}
            value={guidance[sel.handle] ?? sel.additionalInstructions ?? ""}
            onChange={(event) => setGuidance({ ...guidance, [sel.handle]: event.target.value })}
            style={{ marginTop: 10 }}
            aria-label="Additional instructions"
          />
          <div className="row" style={{ marginTop: 10, gap: 6 }}>
            <ActionButton
              className="btn btn-primary"
              onClick={() => (
                mutate(() => {
                  sel.customised = true;
                  sel.additionalInstructions = guidance[sel.handle] ?? sel.additionalInstructions ?? "";
                }),
                toast("Saved as a new version")
              )}
            >
              Save
            </ActionButton>
            {sel.customised && (
              <ActionButton
                className="btn btn-secondary"
                onClick={() => {
                  mutate(() => {
                    sel.customised = false;
                    sel.model = undefined;
                    sel.additionalInstructions = "";
                  });
                  setGuidance({ ...guidance, [sel.handle]: "" });
                  toast("Reset to default");
                }}
              >
                Reset to default
              </ActionButton>
            )}
          </div>
        </div>
      </>
    );
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <span className="muted" style={{ fontSize: 13 }}>
          {agents.length + 1} built-in agents · {D().ws.kind === "team" ? "Tools for Chat and Codes" : "Nova leads your agent team"}
        </span>
      </div>
      <UnattendedPause />
      <div className="panel" style={{ overflow: "hidden" }}>
        {agents.map((a) => (
          <div
            key={a.handle}
            className="mini"
            style={{ minHeight: 52 }}
            role="button"
            tabIndex={0}
            onClick={() => ((S.ui.agentSel = a.handle), render())}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                S.ui.agentSel = a.handle;
                render();
              }
            }}
          >
            <Face c={a.c} size={26} mood={moodOf(a.handle)} />
            <div className="grow" style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 500 }}>
                {a.name}{" "}
                <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>
                  {a.role}
                </span>{" "}
                <span className="faint mono" style={{ fontSize: 11.5, fontWeight: 400 }}>
                  @{a.handle}
                </span>
              </div>
              <div className="faint trunc" style={{ fontSize: 12 }}>
                {a.desc}
              </div>
            </div>
            <span className="badge">Built-in</span>
            {a.customised && <span className="badge">Customised</span>}
            <Ic n="chevron-right" s={14} />
          </div>
        ))}
        <div
          className="mini"
          style={{ minHeight: 52 }}
          role="button"
          tabIndex={0}
          onClick={() => ((S.ui.agentSel = "coding-agent"), render())}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              S.ui.agentSel = "coding-agent";
              render();
            }
          }}
        >
          <Face c="var(--acc)" size={26} mood={moodOf("agent:coding-agent")} />
          <div className="grow">
            <b>Kai</b> <span className="muted">Coding</span>
            <div className="faint">Implements instructed work through Nova in Build mode.</div>
          </div>
          <span className="badge">Built-in</span>
          {(roster.data?.find((agent) => agent.handle === "coding-agent")?.customised || kaiGuidance) && <span className="badge">Customised</span>}
          <Ic n="chevron-right" s={14} />
        </div>
      </div>
    </>
  );
}

/** The workspace's switch for every agent's changes without approval: owners and admins pause, owners resume. */
function UnattendedPause() {
  const [demo, setDemo] = useState(false);
  const role = isLive() ? live.ws?.role : "owner";
  if (role !== "owner" && role !== "admin") return null;
  const paused = isLive() ? !!live.ws?.unattended_paused : demo;
  return (
    <div className="panel" style={{ padding: "4px 14px", marginBottom: 12 }}>
      <SRow t="Pause changes without approval" d={paused ? "All agent changes require approval." : undefined}>
        <Tog
          on={paused}
          set={(on) => (isLive() ? void unattendedPaused(on) : setDemo(on))}
          label="Pause changes without approval"
          disabled={paused && role !== "owner"}
        />
      </SRow>
      <ApprovalCap role={role} />
    </div>
  );
}

const CAPS: [string, string, string][] = [
  ["manual", "Manual", "Approve every change."],
  ["accept_edits", "Accept edits", "Auto-approve requested edits."],
  ["auto", "Auto", "Auto-approve edits and checkpoints."],
];

/** The highest approval mode people may work in (only those who may approve agent changes go above Manual). */
function ApprovalCap({ role }: { role: string | undefined }) {
  const [demo, setDemo] = useState("manual");
  const cap = isLive() ? (live.ws?.approval_mode_cap ?? "manual") : demo;
  const paused = isLive() && !!live.ws?.unattended_paused;
  const at = CAPS.findIndex(([v]) => v === cap);
  return (
    <SRow t="Highest approval mode" d={paused ? "Paused (Manual only)." : CAPS[Math.max(at, 0)][2]}>
      <SelectField
        aria-label="Highest approval mode"
        style={{ width: "auto", minWidth: 180, maxWidth: "100%" }}
        value={cap}
        disabled={paused}
        onValueChange={(v) => (isLive() ? void approvalCap(v as "manual" | "accept_edits" | "auto") : setDemo(v))}
        options={CAPS.map(([v, l], i) => ({ value: v, label: l, disabled: role !== "owner" && i > at }))}
      />
    </SRow>
  );
}

/* ---------- Your personal model keys ---------- */

interface KeyLook {
  provider: string;
  label: string;
  connected: boolean;
  last4?: string | null;
  updated_at?: string | null;
  limit_reached_at?: string | null;
  limit_message?: string | null;
}

/** A provider's key: connected or not, its limit if reached, and Connect / Replace / Remove. */
function KeyRow({ k, canEdit, onSave, onRemove }: { k: KeyLook; canEdit: boolean; onSave: (key: string) => Promise<unknown>; onRemove: () => void }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const state = k.connected ? `Connected · key ending ${k.last4}${k.updated_at ? ` · added ${ago(Date.parse(k.updated_at))}` : ""}` : "Not connected";
  const save = () => {
    if (!value.trim()) return;
    setBusy(true);
    onSave(value.trim())
      .then(() => (setEditing(false), setValue("")))
      .finally(() => setBusy(false));
  };
  return (
    <div className="srow-wrap">
      <SRow t={k.label} d={state}>
        {canEdit && !editing && (
          <span className="row" style={{ gap: 6 }}>
            {k.connected && (
              <ActionButton className="btn btn-sm btn-ghost" onClick={onRemove}>
                Remove
              </ActionButton>
            )}
            <ActionButton className="btn btn-sm btn-secondary" onClick={() => setEditing(true)}>
              {k.connected ? "Replace" : "Connect"}
            </ActionButton>
          </span>
        )}
      </SRow>
      {editing && (
        <div className="row" style={{ gap: 6, marginTop: 6 }}>
          <DesignInput
            className="input"
            type="password"
            autoComplete="off"
            placeholder={`${k.label} API key`}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && save()}
            aria-label={`${k.label} API key`}
            autoFocus
            style={{ flex: 1 }}
          />
          <ActionButton className="btn btn-sm btn-ghost" onClick={() => (setEditing(false), setValue(""))}>
            Cancel
          </ActionButton>
          <ActionButton className="btn btn-sm btn-primary" onClick={save} disabled={busy || !value.trim()}>
            Save key
          </ActionButton>
        </div>
      )}
      {k.limit_reached_at && (
        <div className="alert warn" style={{ marginTop: 6 }}>
          <Ic n="triangle-alert" s={15} />
          <div>
            <b>Limit reached {ago(Date.parse(k.limit_reached_at))}.</b> {k.limit_message}
          </div>
        </div>
      )}
    </div>
  );
}

const DEMO_KEYS: KeyLook[] = [
  { provider: "anthropic", label: "Anthropic", connected: true, last4: "7Qa2", limit_reached_at: null, limit_message: null },
  { provider: "openai", label: "OpenAI", connected: false },
  {
    provider: "google_genai",
    label: "Google",
    connected: true,
    last4: "kP0e",
    limit_reached_at: new Date(Date.now() - 3_600_000 * 2).toISOString(),
    limit_message: "429 RESOURCE_EXHAUSTED: quota exceeded for requests per day.",
  },
];
const DEMO_MODELS = ["Claude Opus 5.5", "Claude Sonnet 5.5", "Claude Haiku 5.5", "Gemini 3.8 Flash"];

/* ---------- Personal: your own keys and model, your touches to the agents ---------- */

function CodeModeSettings() {
  const loaded = useApi(myCodeMode);
  const [sample, setSample] = useState(true);
  const [saving, setSaving] = useState(false);
  const data = isLive() ? loaded.data : { enabled: sample, available: true };
  if (loaded.error) return <div className="alert danger">{loaded.error}</div>;
  if (!data) return <div className="faint">Loading Code Mode…</div>;
  return (
    <SRow t="Code Mode" d={data.available ? "Experimental." : "Not enabled on this server."}>
      <Tog
        label="Code Mode"
        on={data.available && data.enabled}
        disabled={saving || !data.available}
        set={(enabled) => {
          if (!isLive()) {
            setSample(enabled);
            return;
          }
          setSaving(true);
          void myCodeModeSaved(enabled)
            .then(() => {
              toast("Code Mode preference saved");
              loaded.reload();
            })
            .catch((error: unknown) => toast(errText(error), { kind: "err" }))
            .finally(() => setSaving(false));
        }}
      />
    </SRow>
  );
}

function MyModels() {
  const [demoModel, setDemoModel] = useState<string | null>(null);
  const [demoTool, setDemoTool] = useState<"codex" | "claude-code" | "opencode" | "fx" | "antigravity" | null>("codex");
  const demo = {
    keys: DEMO_KEYS.map((k) => ({ ...k, connected: false, last4: null, limit_reached_at: null })),
    default_model: demoModel,
    default_coding_tool: demoTool,
    models: DEMO_MODELS,
  };
  const loaded = useApi<{
    keys: KeyLook[];
    default_model?: string | null;
    default_coding_tool?: "codex" | "claude-code" | "opencode" | "fx" | "antigravity" | null;
    models: string[];
  }>(myModels);
  const data = isLive() ? loaded : { ...loaded, data: demo };
  if (data.error) return <div className="alert danger">{data.error}</div>;
  if (!data.data) return <div className="faint">Loading…</div>;
  const d = data.data;
  const save = (p: Promise<unknown>, ok: string) =>
    p.then(() => (toast(ok), data.reload())).catch((e: unknown) => toast(errText(e), { kind: "err", ms: 6000 }));
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Your keys</h2>
        {!isLive() && <p className="hint">Sample settings · Sign in to connect your own model keys.</p>}
        {d.keys.map((k) => (
          <KeyRow
            key={k.provider}
            k={k}
            canEdit={isLive()}
            onSave={(v) =>
              isLive() ? save(myKeySaved(k.provider, v), `Your ${k.label} key is saved`) : Promise.resolve(toast(`Your ${k.label} key is saved`))
            }
            onRemove={() => (isLive() ? void save(myKeyRemoved(k.provider), `Your ${k.label} key is removed`) : toast(`Your ${k.label} key is removed`))}
          />
        ))}
      </div>
      <div className="sblock">
        <h2>Your default model</h2>
        <SRow t="New conversations and coding sessions">
          <SelectField
            style={{ width: "auto", minWidth: 220, maxWidth: "100%" }}
            value={d.default_model ?? ""}
            onValueChange={(value) => {
              if (isLive()) void save(myDefaultModelSaved(value || null), "Default model saved");
              else {
                setDemoModel(value || null);
                toast("Default model saved");
              }
            }}
            aria-label="Your default model"
            options={[{ value: "", label: "Each project's model" }, ...d.models.map((m) => ({ value: m, label: m.split(":")[1] ?? m }))]}
          />
        </SRow>
      </div>
      <div className="sblock">
        <h2>Kai&apos;s coding engine</h2>
        <SRow t="Preferred engine">
          <SelectField
            style={{ width: "auto", minWidth: 220, maxWidth: "100%" }}
            aria-label="Kai's coding engine"
            value={d.default_coding_tool ?? ""}
            onValueChange={(value) => {
              const tool = value as "codex" | "claude-code" | "opencode" | "fx" | "antigravity" | "";
              if (isLive()) void save(myCodingToolSaved(tool || null), "Coding engine saved");
              else {
                setDemoTool(tool || null);
                toast("Coding engine saved");
              }
            }}
            options={[
              { value: "", label: "Auto · follows the model" },
              { value: "codex", label: "Codex · OpenAI" },
              { value: "claude-code", label: "Claude Code · Anthropic" },
              { value: "opencode", label: "OpenCode · any connected provider" },
              { value: "fx", label: "fx · OpenAI-compatible providers" },
              { value: "antigravity", label: "Antigravity · Google" },
            ]}
          />
        </SRow>
      </div>
    </>
  );
}

/** One agent's personal touches: instructions and a model, saved for you only. */
function MyAgentRow({
  a,
  pref,
  models,
  onSave,
}: {
  a: { handle: string; name: string; desc: string };
  pref?: { instructions: string; model?: string | null };
  models: string[];
  onSave: (instructions: string, model: string | null) => Promise<unknown>;
}) {
  const [text, setText] = useState(pref?.instructions ?? "");
  const [model, setModel] = useState(pref?.model ?? "");
  const [busy, setBusy] = useState(false);
  const changed = text !== (pref?.instructions ?? "") || model !== (pref?.model ?? "");
  return (
    <div className="sblock">
      <h2>
        {a.name}{" "}
        <span className="faint mono" style={{ fontSize: 12, fontWeight: 400 }}>
          @{a.handle}
        </span>
      </h2>
      <p className="muted" style={{ fontSize: 13 }}>
        {a.desc}
      </p>
      <DesignTextarea
        className="textarea"
        rows={3}
        maxLength={2000}
        placeholder="How you like it to work: tone, format, what to focus on"
        value={text}
        onChange={(e) => setText(e.target.value)}
        aria-label={`How you like ${a.name} to work`}
      />
      <div className="row" style={{ gap: 8, marginTop: 8 }}>
        {a.handle === "coding-agent" ? (
          <ActionButton className="btn btn-secondary btn-sm" onClick={() => go("settings", { sec: "my-models" })}>
            Coding tool and model
          </ActionButton>
        ) : (
          <SelectField
            style={{ width: "auto", minWidth: 200, maxWidth: "100%" }}
            value={model}
            onValueChange={setModel}
            aria-label={`${a.name}'s model for you`}
            options={[{ value: "", label: "As the workspace set it" }, ...models.map((m) => ({ value: m, label: m.split(":")[1] ?? m }))]}
          />
        )}
        <span className="faint" style={{ fontSize: 12 }}>
          {text.length}/2000
        </span>
        <span className="sp" />
        <ActionButton
          className="btn btn-primary btn-sm"
          disabled={!changed || busy}
          onClick={() => (setBusy(true), void onSave(text, model || null).finally(() => setBusy(false)))}
        >
          Save
        </ActionButton>
      </div>
    </div>
  );
}

function MyAgents() {
  const agents = [...useAgents().items, { handle: "coding-agent", name: "Kai", desc: "Implements your instructed coding work." }];
  const prefs = useApi(isLive() ? myAgents : async () => [] as { handle: string; instructions: string; model?: string | null }[]);
  const ms = useApi(isLive() ? models : async () => DEMO_MODELS.map((m) => ({ id: m })));
  if (prefs.error) return <div className="alert danger">{prefs.error}</div>;
  if (!prefs.data || !ms.data) return <div className="faint">Loading…</div>;
  return (
    <>
      {agents.map((a) => (
        <MyAgentRow
          key={a.handle}
          a={a}
          pref={prefs.data!.find((p) => p.handle === apiHandle(a.handle))}
          models={ms.data!.map((m) => m.id)}
          onSave={(text, model) =>
            isLive()
              ? myAgentSaved(a.handle, text, model)
                  .then(() => (toast(`${a.name} saved for you`), prefs.reload()))
                  .catch((e: unknown) => toast(`${a.name} didn't save: ${errText(e)}`, { kind: "err", ms: 6000 }))
              : Promise.resolve(toast(`${a.name} saved for you`))
          }
        />
      ))}
    </>
  );
}

/** One workspace rule or skill: edited in place, saved as a new version over the one it was based on. */
function VersionedText({
  title,
  content,
  version,
  save,
  rows = 7,
}: {
  title: string;
  content: string;
  version: number;
  save: (text: string, base: number) => Promise<{ version: number }>;
  rows?: number;
}) {
  const [text, setText] = useState(content);
  const [ver, setVer] = useState(version);
  const [busy, setBusy] = useState(false);
  const changed = text !== content;
  return (
    <>
      <DesignTextarea
        className="textarea mono"
        rows={rows}
        value={text}
        onChange={(e) => setText(e.target.value)}
        style={{ fontSize: 12.5 }}
        aria-label={title}
      />
      <div className="row" style={{ marginTop: 10, gap: 6 }}>
        <ActionButton
          className="btn btn-primary"
          disabled={busy || !changed}
          onClick={() => {
            setBusy(true);
            save(text, ver)
              .then((r) => {
                setVer(r.version);
                toast(`${title} saved (v${r.version})`);
              })
              .catch((e: unknown) => toast(`${title} didn't save: ${errText(e)}`, { kind: "err", ms: 6000 }))
              .finally(() => setBusy(false));
          }}
        >
          Save
        </ActionButton>
        {ver > 0 && (
          <span className="faint mono" style={{ fontSize: 12 }}>
            v{ver}
          </span>
        )}
      </div>
    </>
  );
}

function LiveRules() {
  const r = useApi(rules);
  const sk = useApi(skills);
  if (r.error || sk.error) return <div className="alert danger">{r.error || sk.error}</div>;
  if (!r.data || !sk.data) return <div className="faint">Loading…</div>;
  return (
    <RulesEditor
      base={r.data.find((item) => item.handle === "base")}
      items={sk.data}
      saveRule={(text, version) => ruleSaved("base", text, version).then((saved) => (r.reload(), saved))}
      saveSkill={(name, text, version) => skillSaved(name, text, version).then((saved) => (sk.reload(), saved))}
    />
  );
}

function RulesEditor({
  base,
  items,
  saveRule,
  saveSkill,
}: {
  base: { content: string; version: number } | undefined;
  items: { name: string; description: string; content: string; version: number }[];
  saveRule: (text: string, version: number) => Promise<{ version: number }>;
  saveSkill: (name: string, text: string, version: number) => Promise<{ version: number }>;
}) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Rules for every project</h2>
        <VersionedText title="Rules" content={base?.content ?? ""} version={base?.version ?? 0} save={(t, b) => saveRule(t, b)} />
      </div>
      <div className="sblock">
        <h2>Skills</h2>
        {items.map((x) => (
          <div key={x.name}>
            <SRow
              t={
                <span className="row" style={{ gap: 6 }}>
                  <Ic n="scroll-text" s={14} />
                  <span className="mono">{x.name}</span>
                </span>
              }
              d={x.description}
            >
              <ActionButton className="btn btn-secondary btn-sm" onClick={() => setOpen(open === x.name ? null : x.name)}>
                {open === x.name ? "Close" : "Edit"}
              </ActionButton>
            </SRow>
            {open === x.name && (
              <div style={{ padding: "4px 0 14px" }}>
                <VersionedText title={x.name} content={x.content} version={x.version} rows={12} save={(t, b) => saveSkill(x.name, t, b)} />
              </div>
            )}
          </div>
        ))}
        {!items.length && <p className="faint">No workspace skills yet.</p>}
        <div style={{ marginTop: 12 }}>
          <ActionButton
            className="btn btn-secondary btn-sm"
            onClick={() =>
              promptDlg({
                title: "New skill",
                label: "Name (lowercase, with dashes)",
                value: "",
                run: (v: string) => {
                  const name = v
                    .trim()
                    .toLowerCase()
                    .replace(/[^a-z0-9]+/g, "-")
                    .replace(/^-+|-+$/g, "");
                  if (!name) return;
                  saveSkill(name, `Description: what this skill is for.\n\n1. The first step.\n2. The next.`, 0)
                    .then(() => (setOpen(name), toast(`Added ${name}: describe its steps`)))
                    .catch((e: unknown) => toast(`The skill wasn't added: ${errText(e)}`, { kind: "err" }));
                },
              })
            }
          >
            <Ic n="plus" s={13} />
            New skill
          </ActionButton>
        </div>
      </div>
    </>
  );
}

const Rules = () => (isLive() ? <LiveRules /> : <SeedRules />);
function SeedRules() {
  const [base, setBase] = useState({
    content: "- Write in plain English.\n- Link issues by key (WEB-12).\n- Never promise dates the board doesn't support.",
    version: 1,
  });
  const [items, setItems] = useState([
    {
      name: "write-an-adr",
      description: "Write an architecture decision record",
      content: "Description: Write an architecture decision record.\n\n1. Describe the decision and alternatives.\n2. Link the supporting evidence.",
      version: 1,
    },
    ...[
      ["triage-a-bug", "Triage a bug", "Reproduce the issue, identify its impact, and link evidence."],
      ["break-down-a-feature", "Break down a feature", "Define acceptance criteria and split the work into ordered tasks."],
      ["scope-a-failing-build", "Scope a failing build", "Read the failing check, identify affected files, and propose a focused fix."],
    ].map(([name, description, steps]) => ({ name: name!, description: description!, content: `Description: ${description}.\n\n${steps}`, version: 1 })),
  ]);
  return (
    <>
      <p className="muted">Sample settings. Changes last until you leave this page.</p>
      <RulesEditor
        base={base}
        items={items}
        saveRule={async (text, version) => {
          const saved = { content: text, version: version + 1 };
          setBase(saved);
          return saved;
        }}
        saveSkill={async (name, text, version) => {
          const saved = { name, description: text.split("\n")[0]!.replace(/^Description:\s*/, ""), content: text, version: version + 1 };
          setItems((current) => [...current.filter((item) => item.name !== name), saved]);
          return saved;
        }}
      />
    </>
  );
}

function Automations() {
  const { items: automations } = useAutomations();
  return (
    <>
      <div className="panel" style={{ overflow: "hidden" }}>
        {automations.length ? (
          automations.map((a) => {
            const p = proj(a.project);
            return (
              <div key={a.id} className="mini" style={{ minHeight: 56, cursor: "default", gap: 12 }}>
                <span className="ftype" style={css({ "--c": "var(--acc)" })}>
                  <Ic n="zap" s={14} />
                </span>
                <div className="grow" style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 500 }}>{a.name}</div>
                  <div className="faint trunc" style={{ fontSize: 12 }}>
                    {who(a.agent)?.name ?? a.agent} · {a.trigger} · {p?.name}
                    {a.last ? ` · last ran ${ago(a.last)}` : ""}
                  </div>
                  {a.lastError && (
                    <div className="muted" style={{ fontSize: 12 }}>
                      {a.lastError}
                    </div>
                  )}
                </div>
                <label
                  className="row faint"
                  style={{ gap: 6, fontSize: 12.5, whiteSpace: "nowrap" }}
                  title="Its runs may make the changes the agent's contract allows without approval; off: they ask"
                >
                  <SelectionInput
                    aria-label="Without approval"
                    type="checkbox"
                    checked={!!a.unattended}
                    disabled={isLive() && live.ws?.role !== "owner" && !a.unattended}
                    onChange={(e) => {
                      const on = e.target.checked;
                      if (isLive()) automationToggled({ ...a, unattended: on }, "unattended");
                      else mutate(() => (a.unattended = on));
                    }}
                  />
                  Without approval
                </label>
                <Tog
                  on={a.enabled}
                  set={(v) => {
                    if (isLive()) automationToggled({ ...a, enabled: v });
                    else mutate(() => (a.enabled = v));
                  }}
                  label={`Turn ${a.name} on`}
                />
              </div>
            );
          })
        ) : (
          <Empty icon="zap" title="No automations" text="Let agents run on a schedule or when something happens." cls="sm" />
        )}
      </div>
      <div className="sblock">
        <h2>Presets</h2>
        {[
          ["Keep documents current", "After approved changes, Documentation proposes current-state and roadmap updates."],
          ["Flag stale documents", "Weekly, lists documents that may be out of date."],
          ["Triage new bugs", "When an issue is created, Nova checks for duplicates and fills in the fields."],
        ].map(([n, d]) => {
          const on = automations.some((x) => x.name === n);
          return (
            <SRow key={n} t={n} d={d}>
              <Tog
                on={on}
                label={`Turn ${n} on`}
                set={(v) => {
                  if (v) {
                    if (isLive()) {
                      void automationAdded(visibleProjects()[0]!.id, n!);
                      return;
                    }
                    mutate(() =>
                      D().automations.push({
                        id: uid("am"),
                        project: visibleProjects()[0]!.id,
                        name: n!,
                        agent: n!.startsWith("Triage") ? "auto" : "documentation",
                        trigger: n!.startsWith("Triage") ? "When an issue is created" : "Weekly, Monday 08:00",
                        enabled: true,
                      }),
                    );
                    toast(`Added “${n}”`);
                    return;
                  }
                  const existing = D().automations.filter((x) => x.name === n);
                  if (isLive()) existing.forEach((x) => automationRemoved(x));
                  mutate(() => (D().automations = D().automations.filter((x) => x.name !== n)));
                  toast(`Removed “${n}”`);
                }}
              />
            </SRow>
          );
        })}
      </div>
    </>
  );
}

function LiveGitHub() {
  const st = useApi(githubStatus);
  const repos = useApi(githubRepos);
  const [busy, setBusy] = useState("");
  const admin = ["owner", "admin"].includes(live.ws?.role ?? "");
  if (st.error) return <div className="alert danger">{st.error}</div>;
  if (!st.data) return <div className="faint">Loading…</div>;
  const connect = (pid: string, key: string, id: string) => {
    const r = id ? ((repos.data ?? []).find((x) => `${x.installation_ref}:${x.github_repo_id}` === id) ?? null) : null;
    setBusy(key);
    repoConnected(pid, r)
      .then((made) => {
        const p = proj(pid);
        if (p) p.repo = made?.html_url ?? undefined;
        toast(r ? `${key} reads ${r.full_name}` : `${key} has no repository now`);
        repos.reload();
      })
      .catch((e: unknown) => toast(`The repository didn't change: ${errText(e)}`, { kind: "err", ms: 6000 }))
      .finally(() => setBusy(""));
  };
  return (
    <GitHubContent
      status={st.data}
      options={repos.data}
      admin={admin}
      busy={busy}
      onConnect={connect}
      onRemove={(id, login) => {
        void installationRemoved(id)
          .then(() => (st.reload(), repos.reload(), toast(`Removed ${login}`)))
          .catch((error: unknown) => toast(`It wasn't removed: ${errText(error)}`, { kind: "err" }));
      }}
      onInstall={() => installGitHub(st.data!)}
    />
  );
}

type GitHubViewStatus = {
  configured: boolean;
  install_url: string | null;
  installations: { id: string; account_login: string; account_type: string; suspended: boolean; created_at: string }[];
};
function GitHubContent({
  status: s,
  options,
  admin,
  busy,
  onConnect,
  onRemove,
  onInstall,
}: {
  status: GitHubViewStatus;
  options: Awaited<ReturnType<typeof githubRepos>> | undefined;
  admin: boolean;
  busy: string;
  onConnect: (projectId: string, key: string, repo: string) => void;
  onRemove: (id: string, login: string) => void;
  onInstall: () => void;
}) {
  const { items: projects } = useProjects();
  const byProject = new Map((options ?? []).filter((repo) => repo.project_key).map((repo) => [repo.project_key!, repo]));
  if (!s.configured)
    return (
      <div className="alert info">
        <Ic n="info" s={15} />
        <span>The GitHub App isn't set up on this server yet.</span>
      </div>
    );
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Installations</h2>
        {s.installations.map((i) => (
          <SRow
            key={i.id}
            t={
              <span className="row" style={{ gap: 8 }}>
                <Ic n="github" s={15} />
                {i.account_login}
                {i.suspended && <span className="badge amber">Suspended</span>}
              </span>
            }
            d={`${i.account_type === "Organization" ? "Organisation" : "Personal account"} · added ${fmtDate(i.created_at.slice(0, 10), true)}`}
          >
            {admin && (
              <ActionButton
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  confirmDlg({
                    title: `Remove ${i.account_login}?`,
                    body: "Projects with a repository from this account lose it. The app stays installed on GitHub until you uninstall it there.",
                    ok: "Remove",
                    danger: true,
                    icon: "github",
                    run: () => {
                      onRemove(i.id, i.account_login);
                    },
                  })
                }
              >
                Remove
              </ActionButton>
            )}
          </SRow>
        ))}
        {!s.installations.length && <p className="faint">No GitHub accounts connected.</p>}
        {admin && s.install_url && (
          <div style={{ marginTop: 12 }}>
            <ActionButton className="btn btn-secondary" onClick={onInstall}>
              <Ic n="plus" s={14} />
              Add a GitHub account
            </ActionButton>
          </div>
        )}
      </div>
      <div className="sblock">
        <h2>Connected repositories</h2>
        {projects.map((p) => {
          const cur = byProject.get(p.key);
          return (
            <SRow
              key={p.id}
              t={
                <span className="row" style={{ gap: 8 }}>
                  <PIcon p={p} s={13} />
                  {p.name}
                </span>
              }
              d={cur ? <span className="mono">{cur.full_name}</span> : p.repo ? <span className="mono">{p.repo}</span> : "No repository"}
            >
              <SelectField
                style={{ width: "auto", minWidth: 200, maxWidth: "100%" }}
                value={cur ? `${cur.installation_ref}:${cur.github_repo_id}` : ""}
                disabled={!admin || busy === p.key || !options}
                onValueChange={(value) => onConnect(p.id, p.key, value)}
                aria-label={`Repository for ${p.name}`}
                options={[
                  { value: "", label: "No repository" },
                  ...(options ?? [])
                    .filter((r) => !r.project_key || r.project_key === p.key)
                    .map((r) => ({
                      value: `${r.installation_ref}:${r.github_repo_id}`,
                      label: `${r.full_name}${r.private ? " (private)" : ""}`,
                    })),
                ]}
              />
            </SRow>
          );
        })}
      </div>
    </>
  );
}

// The seeded workspace's presets (a real one reads them from the API, with what it allows).
const DEMO_PRESETS: Record<string, { label: string; hosts: string[] }> = {
  npm: { label: "npm (and pnpm, Yarn)", hosts: ["registry.npmjs.org", "registry.yarnpkg.com"] },
  pypi: { label: "PyPI (pip, uv)", hosts: ["pypi.org", "files.pythonhosted.org"] },
  go: { label: "Go modules", hosts: ["proxy.golang.org", "sum.golang.org"] },
};

function SandboxNetworkSettings() {
  const { items: projects } = useProjects();
  const [scope, setScope] = useState("");
  const loaded = useApi(() => sandboxNetwork(scope || undefined), [scope]);
  const environment = useApi(() => (scope ? cloudEnvironment(scope) : Promise.resolve(null)), [scope]);
  const secretList = useApi(() => (scope && isLive() ? codingSecrets(scope) : Promise.resolve([])), [scope]);
  const [editing, setEditing] = useState(false);
  const [presets, setPresets] = useState<string[] | null>(null);
  const [hosts, setHosts] = useState<string | null>(null);
  const [limited, setLimited] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const data = isLive()
    ? loaded.data
    : { presets: [], hosts: [], effective: [], limited: false, limit: null, outside_limit: [], available_presets: DEMO_PRESETS };
  if (isLive() && loaded.error) return <div className="alert danger">{loaded.error}</div>;
  if (!data) return <div className="faint">Loading…</div>;
  const available = data.available_presets as Record<string, { label: string; hosts: string[] }>;
  const workspace = !scope;
  const isLimited = limited ?? data.limited ?? false;
  const chosen = presets ?? data.presets;
  const typed = hosts ?? data.hosts.join("\n");
  const changed = presets !== null || hosts !== null || limited !== null;
  const reset = () => (setPresets(null), setHosts(null), setLimited(null));
  const pick = (scopeId: string) => {
    setScope(scopeId);
    setEditing(false);
    reset();
  };
  const saveLimit = () => {
    const body = isLimited ? { limited: true, presets: chosen, hosts: typed.split(/[\s,]+/).filter(Boolean) } : { limited: false, presets: [], hosts: [] };
    if (!isLive()) {
      toast("Network access saved");
      return;
    }
    setBusy(true);
    sandboxNetworkSaved(body)
      .then(() => {
        reset();
        loaded.reload();
        toast("Network access saved");
      })
      .catch((e: unknown) => toast(`It didn't save: ${errText(e)}`, { kind: "err", ms: 6000 }))
      .finally(() => setBusy(false));
  };
  const env = environment.data;
  const variableCount = Object.keys(env?.variables ?? {}).length;
  const secretCount = secretList.data?.length ?? 0;
  const setupLines = (env?.setup_script ?? "").split("\n").filter((l) => l.trim() && !l.startsWith("#!")).length;
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <SRow t="Settings for">
          <SelectField
            style={{ width: "auto", minWidth: 200, maxWidth: "100%" }}
            value={scope}
            onValueChange={pick}
            aria-label="Settings for"
            options={[{ value: "", label: "Workspace (all projects)" }, ...projects.map((p) => ({ value: p.id, label: p.name }))]}
          />
        </SRow>
      </div>
      {workspace ? (
        <>
          <div className="sblock" style={{ marginTop: 0 }}>
            <SRow t="Limit network access for all projects">
              <Tog on={isLimited} set={(on) => setLimited(on)} label="Limit network access for all projects" />
            </SRow>
          </div>
          {isLimited && (
            <>
              <div className="sblock">
                <h2>Package registries</h2>
                {Object.entries(available).map(([key, preset]) => (
                  <SRow key={key} t={preset.label} d={<span className="mono">{preset.hosts.join(", ")}</span>}>
                    <Tog on={chosen.includes(key)} set={(on) => setPresets(on ? [...chosen, key] : chosen.filter((k) => k !== key))} label={preset.label} />
                  </SRow>
                ))}
              </div>
              <div className="sblock">
                <h2>Other hosts</h2>
                <p className="faint" style={{ marginTop: 0 }}>
                  One per line (HTTPS only).
                </p>
                <DesignTextarea
                  className="textarea mono"
                  rows={5}
                  value={typed}
                  onChange={(e) => setHosts(e.target.value)}
                  placeholder="*.example.com"
                  aria-label="Other hosts"
                  style={{ maxWidth: 520 }}
                />
              </div>
            </>
          )}
          <div className="row" style={{ gap: 8, marginTop: 12 }}>
            <ActionButton className="btn btn-primary btn-sm" disabled={!changed || busy} onClick={saveLimit}>
              Save
            </ActionButton>
            {changed && (
              <ActionButton className="btn btn-secondary btn-sm" disabled={busy} onClick={reset}>
                Discard
              </ActionButton>
            )}
          </div>
          <SharedSecrets />
          <CodingWorkersSettings canEdit={allowed("workspace:manage")} />
        </>
      ) : (
        <>
          <div className="sblock">
            <h2>Environment</h2>
            {isLive() && environment.error && <div className="alert danger">{environment.error}</div>}
            <SRow t="Name" d={env?.name ?? "Project environment"} />
            <SRow t="Network access" d={networkSummary(data.presets, data.hosts, available)} />
            <SRow t="Setup script" d={setupLines ? `${setupLines} ${setupLines === 1 ? "line" : "lines"}` : "None"} />
            <SRow t="Environment variables" d={variableCount ? `${variableCount} set` : "None"} />
            <SRow t="Secrets" d={secretCount ? `${secretCount} set` : "None"} />
            {(data.outside_limit ?? []).length > 0 && (
              <div className="alert warn" style={{ margin: "8px 0" }}>
                <span>
                  Outside the workspace's limit, so not reached: <span className="mono">{(data.outside_limit ?? []).join(", ")}</span>
                </span>
              </div>
            )}
            <div className="env-edit-wrap">
              <ActionButton className="btn btn-primary env-edit-btn" onClick={() => setEditing(true)} disabled={isLive() && !environment.data}>
                Edit environment
              </ActionButton>
            </div>
            {editing && (
              <EditEnvironment
                projectId={scope}
                network={data}
                onClose={() => (setEditing(false), secretList.reload())}
                onSaved={() => (loaded.reload(), environment.reload())}
              />
            )}
          </div>
          <CodingWorkersSettings key={scope} projectId={scope} canEdit={allowed("workspace:manage")} />
        </>
      )}
    </>
  );
}

function GitHub() {
  if (isLive()) return <LiveGitHub />;
  const options = visibleProjects().flatMap((project, index) =>
    project.repo
      ? [
          {
            installation_ref: "sample-github",
            github_repo_id: index + 1,
            full_name: project.repo.replace(/^https:\/\/github.com\//, ""),
            private: false,
            default_branch: "main",
            html_url: project.repo.startsWith("https://") ? project.repo : `https://github.com/${project.repo}`,
            project_key: project.key,
          },
        ]
      : [],
  );
  const sampleAction = () => toast("Sign in to connect your GitHub account. Sample connections are read-only.", { kind: "info" });
  return (
    <>
      <p className="muted">Sample GitHub connections (read-only).</p>
      <GitHubContent
        status={{
          configured: true,
          install_url: "sample",
          installations: [{ id: "sample-github", account_login: "dotrix", account_type: "Organization", suspended: false, created_at: "2026-01-01T00:00:00Z" }],
        }}
        options={options}
        admin
        busy=""
        onConnect={sampleAction}
        onRemove={sampleAction}
        onInstall={sampleAction}
      />
    </>
  );
}

function Audit() {
  const { items: audit } = useAudit();
  return (
    <div className="panel" style={{ overflowX: "auto" }}>
      <table className="perm-t" style={{ minWidth: 560 }}>
        <thead>
          <tr>
            <th style={{ paddingLeft: 14, textAlign: "left" }}>When</th>
            <th style={{ textAlign: "left" }}>Who</th>
            <th style={{ textAlign: "left" }}>Action</th>
            <th style={{ textAlign: "left" }}>On</th>
          </tr>
        </thead>
        <tbody>
          {audit.map((a) => (
            <tr key={a.id}>
              <td style={{ paddingLeft: 14, textAlign: "left" }} className="muted">
                {ago(a.at)}
              </td>
              <td style={{ textAlign: "left" }}>
                <span className="row">
                  <Av id={a.by} cls="sm" tip={false} />
                  {who(a.by)?.name}
                </span>
              </td>
              <td style={{ textAlign: "left" }} className="mono">
                {a.action}
              </td>
              <td style={{ textAlign: "left" }}>
                {a.target}
                {a.project && <span className="faint"> · {proj(a.project)?.name}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Body({ sec }: { sec: string }) {
  if (sec === "appearance" || sec === "shortcuts") sec = "preferences";
  const d = D();
  const Pr = S.prefs;
  if (isLive() && sec.startsWith("notif-")) return <LiveNotifs sec={sec} />;
  switch (sec) {
    case "workspace":
      return <Workspace />;
    case "datetime":
      return (
        <>
          <SRow t="Time zone">
            <Sel
              k="tz"
              v={Pr.tz}
              opts={[
                "(GMT-08:00) Pacific Time",
                "(GMT-07:00) Pacific Time",
                "(GMT-05:00) Eastern Time",
                "(GMT+00:00) London",
                "(GMT+01:00) Berlin",
                "(GMT+08:00) Singapore",
              ]}
            />
          </SRow>
          <SRow
            t="Date format"
            d={
              <>
                Preview: <b>{fmtDate(dOff(8))}</b>
              </>
            }
          >
            <Sel
              k="dateFmt"
              v={Pr.dateFmt}
              opts={[
                ["MMM d", "Oct 1"],
                ["d/M", "1/10"],
                ["M/d", "10/1"],
                ["yyyy-MM-dd", "2026-10-01"],
              ]}
            />
          </SRow>
          <SRow t="Start week on">
            <Sel
              k="weekStart"
              v={Pr.weekStart}
              opts={[
                ["1", "Monday"],
                ["0", "Sunday"],
                ["6", "Saturday"],
              ]}
            />
          </SRow>
          <SRow t="Time format">
            <Sel
              k="timeFmt"
              v={P().timeFmt ?? "12"}
              opts={[
                ["12", "12-hour (2:30 PM)"],
                ["24", "24-hour (14:30)"],
              ]}
            />
          </SRow>
        </>
      );
    case "members":
      return (
        <>
          <div className="row" style={{ marginBottom: 12 }}>
            {canInvite() && (
              <ActionButton className="btn btn-primary" onClick={invite}>
                <Ic n="user-plus" s={14} />
                Invite member
              </ActionButton>
            )}
            <ActionButton className="btn btn-secondary" onClick={() => go("members")}>
              Open member directory
            </ActionButton>
            {allowed("workspace:manage") && (
              <ActionButton className="btn btn-secondary" onClick={() => go("settings", { sec: "permissions" })}>
                <Ic n="shield" s={14} />
                Manage permissions
              </ActionButton>
            )}
          </div>
          <div className="panel" style={{ overflow: "hidden" }}>
            {d.members.map((m) => (
              <div key={m.id} className="mini" style={{ minHeight: 52, cursor: "default" }}>
                <Av id={m.id} cls="md" tip={false} />
                <div className="grow">
                  <div style={{ fontWeight: 500 }}>{m.name}</div>
                  <div className="faint" style={{ fontSize: 12 }}>
                    {m.email}
                  </div>
                </div>
                {m.status === "invited" && <span className="badge amber">Invited</span>}
                {m.role === "Owner" || m.id === d.me ? (
                  <span className="pillbtn">
                    {m.role === "Owner" && <Ic n="crown" s={13} />}
                    {m.role}
                  </span>
                ) : (
                  <button className="pillbtn bordered" onClick={(e) => openPop(e.currentTarget, "role", { id: m.id })}>
                    {m.role}
                    <Ic n="chevron-down" s={12} />
                  </button>
                )}
                <ActionButton className="ibtn ibtn-sm" onClick={(e) => openPop(e.currentTarget, "ctx", { ctx: "member", id: m.id })} aria-label="Options">
                  <Ic n="ellipsis" s={14} />
                </ActionButton>
              </div>
            ))}
          </div>
        </>
      );
    case "projects": {
      const arch = d.projects.filter((p) => p.archived);
      return (
        <>
          <SRow t="Default project view">
            <Sel
              k="defaultTab"
              v={P().defaultTab ?? "board"}
              opts={[
                ["board", "Board"],
                ["list", "List"],
                ["overview", "Overview"],
              ]}
            />
          </SRow>
          <SRow t="Show completed tasks on boards">
            <PTog k="showDoneBoard" />
          </SRow>
          <div className="sblock">
            <h2>Archived projects</h2>
            {arch.length ? (
              arch.map((p) => (
                <div key={p.id} className="srow">
                  <div className="row">
                    <PIcon p={p} s={14} />
                    <b style={{ fontWeight: 500 }}>{p.name}</b>
                  </div>
                  <div className="row">
                    <ActionButton className="btn btn-secondary btn-sm" onClick={() => restoreProject(p.id)}>
                      Restore
                    </ActionButton>
                  </div>
                </div>
              ))
            ) : (
              <p className="faint" style={{ padding: "12px 0" }}>
                No archived projects.
              </p>
            )}
          </div>
        </>
      );
    }
    case "permissions":
      if (isLive()) return <LivePermissions roleTable={<PermsTable />} />;
      return (
        <>
          <SRow t="Members can create projects">
            <PTog k="permCreate" />
          </SRow>
          <SRow t="Members can invite guests" d="Guests only see projects they are added to.">
            <PTog k="permGuests" />
          </SRow>
          <div className="sblock">
            <h2>What members can do with the agents</h2>
            <SRow t="Edit documents">
              <PTog k="mEditDocs" def={false} />
            </SRow>
            <SRow t="Approve agents' changes">
              <PTog k="mApprove" def={false} />
            </SRow>
            <SRow t="Start coding">
              <PTog k="mCoding" def={false} />
            </SRow>
            <SRow t="Choose the agents' model">
              <PTog k="mModel" def={false} />
            </SRow>
          </div>
          <div className="sblock">
            <h2>Role permissions</h2>
            <div style={{ marginTop: 12 }}>
              <PermsTable />
            </div>
          </div>
        </>
      );
    case "agents":
      return <Agents />;
    case "models":
      return <MyModels />;
    case "my-models":
      return <MyModels />;
    case "my-agents":
      return <MyAgents />;
    case "rules":
      return <Rules />;
    case "automations":
      return <Automations />;
    case "integrations":
    case "github":
      return (
        <>
          <div className="row" style={{ gap: 8, marginBottom: 14 }}>
            <Ic n="github" s={18} />
            <h2 style={{ margin: 0, fontSize: 16 }}>GitHub</h2>
          </div>
          <GitHub />
        </>
      );
    case "sandbox":
      return <SandboxNetworkSettings />;
    case "audit":
      return <Audit />;
    case "notif-email":
      return (
        <>
          <SRow t="Mentions">
            <NTog k="email_mention" />
          </SRow>
          <SRow t="Assignments">
            <NTog k="email_assign" />
          </SRow>
          <SRow t="Comments">
            <NTog k="email_comment" />
          </SRow>
          <SRow t="Agents' changes">
            <NTog k="email_approval" def />
          </SRow>
          <SRow t="Daily digest">
            <NTog k="email_digest" />
          </SRow>
        </>
      );
    case "notif-mentions":
      return (
        <>
          <SRow t="@mentions in comments, chat, and descriptions">
            <NTog k="mention_all" />
          </SRow>
          <SRow t="@workspace mentions">
            <NTog k="mention_ws" />
          </SRow>
        </>
      );
    case "notif-assign":
      return (
        <>
          <SRow t="When I'm assigned a task">
            <NTog k="assign_self" />
          </SRow>
          <SRow t="When my task changes status">
            <NTog k="assign_status" def />
          </SRow>
          <SRow t="When my task is overdue">
            <NTog k="assign_over" def />
          </SRow>
          <SRow t="When I'm watching a task and it changes">
            <NTog k="watching" def />
          </SRow>
        </>
      );
    case "notif-agents":
      return (
        <>
          <SRow t="Changes waiting for approval" d="Always on">
            <Tog on set={() => toast("Approvals always come through", { kind: "info" })} label="Approvals" />
          </SRow>
          <SRow t="Plans to steer">
            <Tog on set={() => toast("Checkpoints always come through", { kind: "info" })} label="Checkpoints" />
          </SRow>
          <SRow t="Findings">
            <NTog k="findings" def />
          </SRow>
          <SRow t="Decisions on my requests">
            <NTog k="decided" def />
          </SRow>
          <SRow t="Kai's turns">
            <NTog k="coding" def />
          </SRow>
        </>
      );
    case "profile":
      return <Profile />;
    case "preferences":
      return (
        <>
          <div className="gh" style={{ marginTop: 0 }}>
            Appearance
          </div>
          <div className="sblock">
            <h2>Theme</h2>
            <ThemeCards />
          </div>
          <div className="sblock">
            <h2>Accent color</h2>
            <SRow t="Accent">
              <div className="swatches" role="radiogroup" aria-label="Accent color">
                {ACCENTS.map(([k, c]) => (
                  <button
                    key={k}
                    className={`sw ${Pr.accent === k ? "on" : ""}`}
                    style={css({ "--c": c })}
                    role="radio"
                    aria-checked={Pr.accent === k}
                    onClick={() => setPref("accent", k)}
                    aria-label={k}
                    data-tip={k[0]!.toUpperCase() + k.slice(1)}
                  >
                    {Pr.accent === k && <Ic n="check" s={13} />}
                  </button>
                ))}
              </div>
            </SRow>
          </div>
          <div className="sblock">
            <h2>Density</h2>
            <SRow t="Sidebar density">
              <Seg k="side" opts={["comfortable", "compact"]} />
            </SRow>
            <SRow t="Task display">
              <Seg k="density" opts={["comfortable", "compact"]} />
            </SRow>
            <SRow t="Motion">
              <Sel
                k="motion"
                v={Pr.motion}
                opts={[
                  ["system", "Follow system"],
                  ["reduce", "Reduce motion"],
                ]}
              />
            </SRow>
          </div>
          <div className="gh">Personal defaults</div>
          <CodeModeSettings />
          <SRow t="Open on launch">
            <Sel
              k="home"
              v={Pr.home}
              opts={[
                ["home", "Home"],
                ["mytasks", tasksLabel()],
                ["inbox", "Inbox"],
                ["chat", "Chat"],
              ]}
            />
          </SRow>
          <SRow t="Open tasks in">
            <Sel
              k="openTasks"
              v={Pr.openTasks}
              opts={[
                ["drawer", "Side panel"],
                ["full", "Full page"],
              ]}
            />
          </SRow>
          <SRow t="Confirm before deleting tasks">
            <PTog k="confirmDel" />
          </SRow>
          <div className="gh">Keyboard shortcuts</div>
          {SHORTCUTS.map(([g, list]) => (
            <div key={g} className="sblock" style={{ marginTop: 18 }}>
              <h2>{g}</h2>
              {list.map(([n, k]) => (
                <div key={n} className="srow" style={{ padding: "9px 0" }}>
                  <span>{n}</span>
                  <span className="row" style={{ gap: 4 }}>
                    {k.map((x, i) => (
                      <span key={i} className="row" style={{ gap: 4 }}>
                        {i > 0 && k[0] === "G" && (
                          <span className="faint" style={{ fontSize: 11 }}>
                            then
                          </span>
                        )}
                        <kbd>{x}</kbd>
                      </span>
                    ))}
                  </span>
                </div>
              ))}
            </div>
          ))}
        </>
      );
    case "password":
      return <Password />;
    case "browser":
      return <BrowserSettingsPage />;
    case "remote":
      return <RemoteControlSettings />;
    case "sessions":
      if (isLive()) return <LiveSessions />;
      return (
        <>
          {d.sessions.map((s) => (
            <SRow
              key={s.id}
              t={
                <span className="row" style={{ gap: 8 }}>
                  <Ic n={s.dev.includes("iPhone") ? "smartphone" : "monitor"} s={15} />
                  {s.dev}
                  {s.cur && <span className="badge green">This device</span>}
                </span>
              }
              d={`${s.loc} · ${s.at}`}
            >
              {!s.cur && (
                <ActionButton
                  className="btn btn-secondary btn-sm"
                  onClick={() => (mutate(() => (d.sessions = d.sessions.filter((x) => x !== s))), toast("Signed out"))}
                >
                  Sign out
                </ActionButton>
              )}
            </SRow>
          ))}
          <div style={{ marginTop: 16 }}>
            <ActionButton
              className="btn btn-danger-ghost"
              disabled={d.sessions.length < 2}
              data-agent-confirm="Signs out of all other active sessions"
              onClick={() => (mutate(() => (d.sessions = d.sessions.filter((x) => x.cur))), toast("Signed out of all other sessions"))}
            >
              Sign out of all other sessions
            </ActionButton>
          </div>
          <div className="sblock">
            <h2>Tokens</h2>
            {[
              ["terminal", "dotrix CLI on MacBook Pro", "last used 2 hours ago · expires Jan 3"],
              ["key-round", "CI (dtx_…7f3a)", "last used yesterday · expires Dec 11"],
            ].map(([i, t, dd]) => (
              <SRow
                key={t}
                t={
                  <span className="row" style={{ gap: 8 }}>
                    <Ic n={i!} s={15} />
                    {t}
                  </span>
                }
                d={dd}
              >
                <ActionButton className="btn btn-secondary btn-sm" onClick={() => toast("Revoked")}>
                  Revoke
                </ActionButton>
              </SRow>
            ))}
          </div>
        </>
      );
  }
  return <Empty icon="file-question" title="Page not found" text="That settings page doesn't exist." />;
}

const LEADS: Record<string, string> = {
  members: `people have access to this workspace.`,
};

// Old sec ids fold into a page: Agents holds Rules and Automations, Notifications holds the
// four notif- pages, Preferences holds Appearance and Shortcuts (normalized inside Body).
const SEC_PAGE: Record<string, string> = {
  rules: "agents",
  automations: "agents",
  "notif-mentions": "notif-email",
  "notif-assign": "notif-email",
  "notif-agents": "notif-email",
  appearance: "preferences",
  shortcuts: "preferences",
};
const SEC_TABS: Record<string, [string, string][]> = {
  agents: [
    ["agents", "Agents"],
    ["rules", "Rules and skills"],
    ["automations", "Automations"],
  ],
  "notif-email": [
    ["notif-email", "Email"],
    ["notif-mentions", "Mentions"],
    ["notif-assign", "Task assignments"],
    ["notif-agents", "Agents"],
  ],
};

/** Pages only a Team workspace has. */
const TEAM_ONLY = new Set(["members", "permissions"]);

const ITEM_NEEDS: Record<string, Perm> = {
  workspace: "workspace:manage",
  permissions: "workspace:manage",
  sandbox: "workspace:manage",
};

export function Settings() {
  const { items: members } = useMembers();
  const { params } = useRoute();
  const asked = params.sec || S.ui.settings || "profile";
  const renamed = asked === "devices" ? "sessions" : asked === "models" ? "my-models" : asked === "github" ? "integrations" : asked;
  const admin = allowed("workspace:manage");
  const unavailable = (personal() && TEAM_ONLY.has(renamed)) || (renamed === "permissions" && !admin);
  const sec = unavailable ? "profile" : renamed;
  // Pages only some people may open: shown to them alone (the API refuses the rest anyway).
  const shown = (k: string) => (ITEM_NEEDS[k] ? allowed(ITEM_NEEDS[k]) : true) && !(personal() && TEAM_ONLY.has(k));
  const page = SEC_PAGE[sec] ?? sec;
  const title = SET_NAV.flatMap((g) => g[1]).find((x) => x[0] === page);
  const lead = sec === "members" ? `${members.length} ${LEADS.members}` : LEADS[page];
  const groups = SET_NAV.filter(([, items, adminOnly]) => (!adminOnly || admin) && items.some(([k]) => shown(k)));
  const openSection = (section: string) => {
    S.ui.settings = section;
    S.ui.agentSel = null;
    go("settings", { sec: section });
  };
  return (
    <div className="set">
      <div className="set-section-picker">
        <span className="label">Settings section</span>
        <SelectField
          id="settings-section"
          aria-label="Settings section"
          className="w-full"
          value={page}
          onValueChange={openSection}
          options={groups
            .map(([group, items]) => ({
              label: group,
              options: items
                .filter(([key]) => shown(key))
                .map(([key, name]) => ({
                  value: key,
                  label: name,
                })),
            }))
            .filter((g) => g.options.length > 0)}
        />
      </div>
      <nav className="set-nav" aria-label="Settings">
        {groups.map(([g, items]) => (
          <div key={g} style={{ display: "contents" }}>
            <div className="gh">{g}</div>
            {items
              .filter(([k]) => shown(k))
              .map(([k, n, i]) => (
                <button
                  key={k}
                  className={`sitem ${sec === k || page === k ? "on" : ""}`}
                  aria-current={sec === k || page === k ? "page" : undefined}
                  onClick={() => openSection(k)}
                >
                  <Ic n={i} s={15} />
                  <span>{n}</span>
                </button>
              ))}
          </div>
        ))}
      </nav>
      <div className="set-body">
        <div className="set-in" key={sec}>
          {title && (
            <>
              <h1 style={lead ? undefined : { marginBottom: 20 }}>{title[1]}</h1>
              {lead && <p className="lead">{lead}</p>}
            </>
          )}
          {SEC_TABS[page] && (
            <div className="seg" style={{ marginBottom: 14 }}>
              {SEC_TABS[page].map(([k, n]) => (
                <button key={k} className={sec === k ? "on" : ""} onClick={() => ((S.ui.settings = k), go("settings", { sec: k }))}>
                  {n}
                </button>
              ))}
            </div>
          )}
          <Body sec={sec} />
        </div>
      </div>
    </div>
  );
}
