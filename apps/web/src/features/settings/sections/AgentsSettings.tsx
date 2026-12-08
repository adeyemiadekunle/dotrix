import { ActionButton } from "@dotrix/ui/components/action-button";
import { Input as DesignInput } from "@dotrix/ui/components/input";
import { PasswordInput } from "@dotrix/ui/components/password-input";
import { SelectField } from "@dotrix/ui/components/select";
import { SelectionInput } from "@dotrix/ui/components/selection-input";
import { Textarea as DesignTextarea } from "@dotrix/ui/components/textarea";
import { useState } from "react";

import { useBuiltinTeam } from "@/lib/team";
import { ACTION_OF } from "../../../core/agents";
import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { confirmDlg, promptDlg } from "../../../core/more";
import { go } from "../../../core/nav";
import { moodOf } from "../../../core/presence";
import { ago, uid } from "../../../core/utils";
import {
  agentCatalog,
  agentDetail,
  agentReset,
  agentSaved,
  apiHandle,
  approvalCap,
  fieldsOf,
  models,
  myAgentSaved,
  myAgents,
  myCodeMode,
  myCodeModeSaved,
  myDefaultModelSaved,
  myKeyRemoved,
  myKeySaved,
  myModels,
  ruleSaved,
  rules,
  skillSaved,
  skills,
  unattendedPaused,
  useApi,
  type AgentFields,
} from "../../../data/account";
import { useAgents, useAutomations } from "../../../data/lists";
import { automationAdded, automationRemoved, automationToggled, isLive, live, reloadAgents } from "../../../data/live";
import { D, S, mutate, proj, render, visibleProjects, who } from "../../../data/store";
import { Face } from "../../../ui/face";
import { Empty } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";
import { SRow, Tog, css, errText } from "../primitives";

const RETIRED_ROLE_HANDLES = new Set(["product", "architecture", "research", "reviewer", "docs", "coding-agent"]);

export function LiveAgent({ handle }: { handle: string }) {
  const { items: agents } = useAgents();
  const a = useApi(() => agentDetail(handle), [handle]);
  const cat = useApi(agentCatalog);
  const ms = useApi(models);
  const [f, setF] = useState<AgentFields | null>(null);
  const [busy, setBusy] = useState(false);
  const readOnly = useOneAgentAcp() && RETIRED_ROLE_HANDLES.has(handle);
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
        {readOnly && <span className="badge">Read-only</span>}
        {ag.source === "customised" && <span className="badge">Customised</span>}
        {ag.version != null && <span className="badge mono">v{ag.version}</span>}
      </div>
      <SRow t="Name">
        <span className="muted">{v.name}</span>
      </SRow>
      <SRow t="Description">
        <span className="muted" style={{ textAlign: "right", maxWidth: 420 }}>
          {v.description}
        </span>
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
            style={{ width: 240, maxWidth: "100%" }}
            value={v.model ?? ""}
            disabled={readOnly}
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
          <SRow t="Token budget per run">
            <DesignInput
              className="input"
              inputMode="numeric"
              style={{ width: 240, maxWidth: "100%" }}
              value={v.budget_tokens ?? ""}
              placeholder="No limit"
              disabled={readOnly}
              onChange={(e) => {
                const n = Number.parseInt(e.target.value.replace(/\D/g, ""), 10);
                set({ budget_tokens: Number.isFinite(n) ? n : null });
              }}
              aria-label="Token budget per run"
            />
          </SRow>
          <div className="sblock">
            <h2>Tools</h2>
            {cat.data.tools
              .filter((tool) => ag.available_tools.includes(tool.id))
              .map((t) => (
                <SRow key={t.id} t={t.label} d={t.description}>
                  <Tog on={v.tools.includes(t.id)} set={() => toggleTool(t.id)} label={t.label} disabled={readOnly} />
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
                      style={{ width: 240, maxWidth: "100%" }}
                      value={rule}
                      disabled={readOnly}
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
        <pre
          aria-label="Built-in instructions"
          className="muted"
          style={{
            margin: "8px 0 0",
            padding: "10px 12px",
            borderRadius: 6,
            background: "var(--surface-2)",
            border: "1px solid var(--border)",
            whiteSpace: "pre-wrap",
            fontFamily: "var(--mono)",
            fontSize: 12,
            lineHeight: 1.5,
            maxHeight: 180,
            overflowY: "auto",
          }}
        >
          {ag.instructions}
        </pre>
        <h2 style={{ marginTop: 20 }}>Additional instructions</h2>
        <DesignTextarea
          className="textarea"
          rows={10}
          value={v.additional_instructions ?? ""}
          readOnly={readOnly}
          onChange={(e) => set({ additional_instructions: e.target.value })}
          style={{ marginTop: 10 }}
          aria-label="Additional instructions"
        />
        {!readOnly && (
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
        )}
      </div>
    </>
  );
}

export function Agents() {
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
            <b>Kai</b>{" "}
            <span className="muted" style={{ fontSize: 12, fontWeight: 400 }}>
              Coding
            </span>{" "}
            <span className="faint mono" style={{ fontSize: 11.5, fontWeight: 400 }}>
              @coding-agent
            </span>
            <div className="faint">Implements instructed coding work.</div>
          </div>
          <span className="badge">Built-in</span>
          {(roster.data?.find((agent) => agent.handle === "coding-agent")?.customised || kaiGuidance) && <span className="badge">Customised</span>}
          <Ic n="chevron-right" s={14} />
        </div>
      </div>
    </>
  );
}

/** Shared approval policy rows: pause toggle and highest approval mode cap. */
function ApprovalRows({ role }: { role: string | undefined }) {
  const [demo, setDemo] = useState(false);
  const paused = isLive() ? !!live.ws?.unattended_paused : demo;
  return (
    <>
      <SRow t="Pause changes without approval" d={paused ? "All changes require approval." : undefined}>
        <Tog
          on={paused}
          set={(on) => (isLive() ? void unattendedPaused(on) : setDemo(on))}
          label="Pause changes without approval"
          disabled={paused && role !== "owner"}
        />
      </SRow>
      <ApprovalCap role={role} />
    </>
  );
}

/** Standalone Settings → Approvals view under One-Agent ACP. */
export function Approvals() {
  const role = isLive() ? live.ws?.role : "owner";
  return (
    <div className="sblock" style={{ marginTop: 0 }}>
      <h2>Approval policy</h2>
      {role === "owner" || role === "admin" ? (
        <ApprovalRows role={role} />
      ) : (
        <Empty icon="lock" title="Owners and admins only" text="Only workspace owners and admins can change approval policy." cls="sm" />
      )}
    </div>
  );
}

/** The workspace's switch for every agent's changes without approval: owners and admins pause, owners resume. */
function UnattendedPause() {
  const role = isLive() ? live.ws?.role : "owner";
  if (role !== "owner" && role !== "admin") return null;
  return (
    <div className="sblock" style={{ marginTop: 0, marginBottom: 14 }}>
      <h2>Approval policy</h2>
      <div className="panel" style={{ padding: "4px 14px" }}>
        <ApprovalRows role={role} />
      </div>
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
  const statusClass = k.limit_reached_at ? "warn" : k.connected ? "connected" : "idle";
  return (
    <div className={`srow-wrap model-key-card${k.connected ? " is-connected" : ""}${k.limit_reached_at ? " is-warn" : ""}${editing ? " is-editing" : ""}`}>
      <div className="model-key-top">
        <div className="model-key-meta">
          <div className="model-key-title">
            <span className={`model-key-dot ${statusClass}`} aria-hidden="true" />
            <span className="model-key-name">{k.label}</span>
          </div>
          <div className="model-key-state">{state}</div>
        </div>
        {canEdit && !editing && (
          <span className="row model-key-acts">
            {k.connected && (
              <ActionButton className="btn btn-sm btn-ghost" onClick={onRemove}>
                Remove
              </ActionButton>
            )}
            <ActionButton className="btn btn-sm btn-outline" onClick={() => setEditing(true)}>
              {k.connected ? "Replace" : "Connect"}
            </ActionButton>
          </span>
        )}
      </div>
      {editing && (
        <div className="model-key-edit">
          <div className="model-key-input">
            <PasswordInput
              className="input"
              autoComplete="off"
              placeholder={`${k.label} API key`}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && save()}
              aria-label={`${k.label} API key`}
              autoFocus
            />
          </div>
          <ActionButton className="btn btn-sm btn-ghost" onClick={() => (setEditing(false), setValue(""))}>
            Cancel
          </ActionButton>
          <ActionButton className="btn btn-sm btn-primary" onClick={save} disabled={busy || !value.trim()}>
            Save key
          </ActionButton>
        </div>
      )}
      {k.limit_reached_at && (
        <div className="alert warn" style={{ marginTop: 8 }}>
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

export function CodeModeSettings() {
  const loaded = useApi(myCodeMode);
  const [sample, setSample] = useState(true);
  const [saving, setSaving] = useState(false);
  const data = isLive() ? loaded.data : { enabled: sample, available: true };
  if (loaded.error) return <div className="alert danger">{loaded.error}</div>;
  if (!data) return <div className="faint">Loading Code Mode…</div>;
  return (
    <SRow
      t={
        <span className="row" style={{ gap: 8 }}>
          <span>Code Mode</span>
          {data.available && <span className="badge">Experimental</span>}
        </span>
      }
      d={data.available ? undefined : "Not enabled on this server."}
    >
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

const SUPPORTED_PROVIDERS = new Set(["anthropic", "openai", "google_genai", "google", "nvidia"]);

export function MyModels() {
  const oneAgent = useOneAgentAcp();
  const [demoModel, setDemoModel] = useState<string | null>(null);
  const demo = {
    keys: DEMO_KEYS.map((k) => ({ ...k, connected: false, last4: null, limit_reached_at: null })),
    default_model: demoModel,
    models: DEMO_MODELS,
  };
  const loaded = useApi<{
    keys: KeyLook[];
    default_model?: string | null;
    models: string[];
  }>(myModels);
  const data = isLive() ? loaded : { ...loaded, data: demo };
  if (data.error) return <div className="alert danger">{data.error}</div>;
  if (!data.data) return <div className="faint">Loading…</div>;
  const d = data.data;
  const byConnected = (a: KeyLook, b: KeyLook) => Number(b.connected) - Number(a.connected);
  const primaryKeys = d.keys.filter((k) => SUPPORTED_PROVIDERS.has(k.provider)).sort(byConnected);
  const extraKeys = d.keys.filter((k) => !SUPPORTED_PROVIDERS.has(k.provider)).sort(byConnected);
  const connectedCount = d.keys.filter((k) => k.connected).length;
  const noModels = (isLive() && connectedCount === 0) || d.models.length === 0;
  const save = (p: Promise<unknown>, ok: string) =>
    p.then(() => (toast(ok), data.reload())).catch((e: unknown) => toast(errText(e), { kind: "err", ms: 6000 }));
  const renderKey = (k: KeyLook) => (
    <KeyRow
      key={k.provider}
      k={k}
      canEdit={isLive()}
      onSave={(v) => (isLive() ? save(myKeySaved(k.provider, v), `Your ${k.label} key is saved`) : Promise.resolve(toast(`Your ${k.label} key is saved`)))}
      onRemove={() => (isLive() ? void save(myKeyRemoved(k.provider), `Your ${k.label} key is removed`) : toast(`Your ${k.label} key is removed`))}
    />
  );
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <div className="my-models-head">
          <h2>Your keys</h2>
          <span className={`badge${connectedCount > 0 ? " is-active" : ""}`}>{connectedCount} connected</span>
        </div>
        {!isLive() && <p className="hint">Sample settings · Sign in to connect your own model keys.</p>}
        <div className="my-models-grid">{primaryKeys.map(renderKey)}</div>
        {extraKeys.length > 0 && (
          <div className="my-models-more">
            <h3 className="my-models-subhead">More providers</h3>
            <div className="my-models-grid">{extraKeys.map(renderKey)}</div>
          </div>
        )}
      </div>
      <div className="sblock">
        <h2>Your default model</h2>
        <SRow t="New conversations and coding sessions" d={noModels ? "Connect a key to choose a default model." : undefined}>
          <SelectField
            style={{ width: "auto", minWidth: 220, maxWidth: "100%" }}
            value={d.default_model ?? ""}
            disabled={noModels}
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
        <h2>{oneAgent ? "Agent preferences" : "Personal agent overrides"}</h2>
        <SRow t={oneAgent ? "Personal Agent preferences" : "Personal agent overrides"}>
          <ActionButton className="btn btn-outline btn-sm" onClick={() => go("settings", { sec: "my-agents" })}>
            Manage
          </ActionButton>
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
  readOnly = false,
  onSave,
}: {
  a: { handle: string; name: string; desc: string };
  pref?: { instructions: string; model?: string | null };
  models: string[];
  readOnly?: boolean;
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
        {readOnly && (
          <span className="pill" style={{ marginLeft: 8, fontSize: 11 }}>
            Read-only
          </span>
        )}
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
        disabled={readOnly}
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
            disabled={readOnly}
            options={[{ value: "", label: "As the workspace set it" }, ...models.map((m) => ({ value: m, label: m.split(":")[1] ?? m }))]}
          />
        )}
        <span className="faint" style={{ fontSize: 12 }}>
          {text.length}/2000
        </span>
        <span className="sp" />
        {!readOnly && (
          <ActionButton
            className="btn btn-primary btn-sm"
            disabled={!changed || busy}
            onClick={() => (setBusy(true), void onSave(text, model || null).finally(() => setBusy(false)))}
          >
            Save
          </ActionButton>
        )}
      </div>
    </div>
  );
}

export function MyAgents() {
  const oneAgent = useOneAgentAcp();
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
          readOnly={oneAgent && RETIRED_ROLE_HANDLES.has(apiHandle(a.handle))}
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
  const acpOn = useOneAgentAcp();
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Rules for every project</h2>
        <VersionedText title="Rules" content={base?.content ?? ""} version={base?.version ?? 0} save={(t, b) => saveRule(t, b)} />
      </div>
      {acpOn ? (
        <div className="sblock">
          <h2>Skills</h2>
          <SRow t="Workspace skills">
            <ActionButton className="btn btn-secondary btn-sm" onClick={() => go("skills")}>
              Open Skills
            </ActionButton>
          </SRow>
        </div>
      ) : (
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
      )}
    </>
  );
}

export const Rules = () => (isLive() ? <LiveRules /> : <SeedRules />);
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

export function Automations() {
  const { items: automations } = useAutomations();
  const acpOn = useOneAgentAcp();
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
                    {acpOn ? "Agent" : (who(a.agent)?.name ?? a.agent)} · {a.trigger} · {p?.name}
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
          <Empty icon="zap" title="No automations" text="" cls="sm" />
        )}
      </div>
      <div className="sblock">
        <h2>Presets</h2>
        {(acpOn
          ? ([
              ["Keep documents current", "Keep documents current", "After approved changes, Agent proposes current-state and roadmap updates."],
              ["Flag stale documents", "Flag stale documents", "Weekly, lists documents that may be out of date."],
              ["Triage new bugs", "Triage new tasks", "When a task is created, Agent checks for duplicates and fills in fields."],
            ] as const)
          : ([
              ["Keep documents current", "Keep documents current", "After approved changes, Documentation proposes current-state and roadmap updates."],
              ["Flag stale documents", "Flag stale documents", "Weekly, lists documents that may be out of date."],
              ["Triage new bugs", "Triage new bugs", "When an issue is created, Nova checks for duplicates and fills in the fields."],
            ] as const)
        ).map(([presetKey, label, d]) => {
          const on = automations.some((x) => x.name === presetKey || x.name === label);
          return (
            <SRow key={presetKey} t={label} d={d}>
              <Tog
                on={on}
                label={`Turn ${label} on`}
                set={(v) => {
                  if (v) {
                    if (isLive()) {
                      void automationAdded(visibleProjects()[0]!.id, presetKey);
                      return;
                    }
                    mutate(() =>
                      D().automations.push({
                        id: uid("am"),
                        project: visibleProjects()[0]!.id,
                        name: presetKey,
                        agent: presetKey.startsWith("Triage") ? "auto" : "documentation",
                        trigger: presetKey.startsWith("Triage") ? "When a task is created" : "Weekly, Monday 08:00",
                        enabled: true,
                      }),
                    );
                    toast(`Added “${label}”`);
                    return;
                  }
                  const existing = D().automations.filter((x) => x.name === presetKey || x.name === label);
                  if (isLive()) existing.forEach((x) => automationRemoved(x));
                  mutate(() => (D().automations = D().automations.filter((x) => x.name !== presetKey && x.name !== label)));
                  toast(`Removed “${label}”`);
                }}
              />
            </SRow>
          );
        })}
      </div>
    </>
  );
}
