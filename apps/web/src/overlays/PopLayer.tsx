// Popovers: one floating menu at a
// time (S.ui.pop), placed under what opened it and kept on screen; Escape or a click outside
// closes it. Picks apply to a task, or to the open New task form ("__form").
import { useEffect, useLayoutEffect, useRef, type CSSProperties, type ReactNode } from "react";

import { changeSubtasks, closePop, setPref, setProjectStatus, setRole } from "../core/actions";
import { allowed, canInvite, canManageIssues } from "../core/can";
import { GUIDE_URL, ISSUES_URL, LABELS, PRIOS, PSTAT, STATUSES, TYPES, type ProjectStatusId } from "../core/constants";
import { personal, teams } from "../core/features";
import { Ic, WsLogo } from "../core/icons";
import { go } from "../core/nav";
import { invite, newProject, newTask, resetDemo, shortcuts, signOut, switchWs, toggleOffline } from "../core/more";
import { CODING_AGENT, CODING_TOOLS } from "../core/team";
import { MOD, TODAY, dOff, fmtDate } from "../core/utils";
import { isLive } from "../data/live";
import { D, S, logAct as logActSub, me, mem, mutate, people, proj, task } from "../data/store";
import type { Task } from "../data/types";
import { SessionMenu } from "../features/coding";
import { Mi, Sep } from "../shared/menu";
import { openPaletteSoon } from "../shell/Shell";
import { FIELDS, viewChange, viewOf } from "../shell/viewEngine";
import { Av, PrIcon, StIcon } from "../ui/helpers";
import type { CodingSession } from "@/lib/coding";

import { MiniCal, PopList, TCOLS, setField, target, type P } from "./popovers/primitives";
import { BulkMenu, CtxMenu, DepsMenu, FilterBuilder, MoveToProject, react } from "./popovers/TaskMenus";

const css = (o: Record<string, string | number>) => o as CSSProperties;

function PopInner({ p }: { p: P }): { inner: ReactNode; cls?: string; style?: CSSProperties } | null {
  const t = target(p);
  const pick = (field: string) => (v: string) => {
    let val: string | null = v;
    if (field === "assignee" && !v) val = null;
    if (field === "recur" && v === "Does not repeat") val = null;
    if ((field === "estimate" || field === "due" || field === "start") && !v) val = null;
    S.ui.pop = null;
    const patch: Partial<Task> = { [field]: val } as Partial<Task>;
    if (field === "due" && val && p.id !== "__form" && t?.start && (t.start as string) > val) patch.start = val;
    setField(p, patch);
  };
  switch (p.type) {
    case "create":
      return {
        style: { width: 220 },
        inner: (
          <>
            <div className="mh">Create</div>
            {canManageIssues() && <Mi icon="circle-check" label="Task" onClick={() => newTask()} r={<kbd>N</kbd>} />}
            {allowed("projects:manage") && <Mi icon="folder-plus" label="Project" onClick={newProject} r={<kbd>P</kbd>} />}
            <Mi icon="message-square-plus" label="Chat with the agents" onClick={() => (closePop(), go("chat"))} />
            {canInvite() && (
              <>
                <Sep />
                <Mi icon="user-plus" label="Invite member" onClick={invite} />
              </>
            )}
          </>
        ),
      };
    case "subassignee": {
      if (!canManageIssues()) return null;
      const tk = task(p.id as string);
      const sb = tk?.subtasks[p.i as number];
      if (!sb) return null;
      return {
        inner: (
          <PopList
            p={p}
            search="Assign subtask to…"
            items={[
              { id: "", name: "Unassigned", html: <Av id={null} cls="sm" tip={false} />, on: !sb.assignee },
              ...people()
                .filter((m) => m.role !== "Guest")
                .map((m) => ({
                  id: m.id,
                  name: m.name + (m.id === D().me ? " (you)" : ""),
                  html: <Av id={m.id} cls="sm" tip={false} />,
                  on: sb.assignee === m.id,
                })),
            ]}
            onPick={(v) => {
              S.ui.pop = null;
              mutate(() => {
                changeSubtasks(tk!, (items) => items.map((x) => (x.id === sb.id ? { ...x, assignee: v || null } : x)));
                logActSub("assigned a subtask on", tk!, v ? `to ${mem(v)!.name}` : "(unassigned)");
              });
            }}
          />
        ),
      };
    }
    case "status":
      return {
        inner: (
          <PopList
            p={p}
            items={STATUSES.filter((s) => s.id !== "done" || canManageIssues()).map((s, i) => ({
              id: s.id,
              name: s.name,
              html: <StIcon st={s.id} />,
              on: t?.status === s.id,
              kbd: i + 1,
            }))}
            onPick={pick("status")}
          />
        ),
      };
    case "issue-type":
      return {
        inner: (
          <PopList p={p} items={TYPES.map((x) => ({ id: x.id, name: x.name, html: <Ic n={x.icon} s={14} />, on: t?.type === x.id }))} onPick={pick("type")} />
        ),
      };
    case "priority":
      return {
        inner: (
          <PopList
            p={p}
            items={PRIOS.map((x) => ({ id: x.id, name: x.name, html: <PrIcon p={x.id} />, on: t?.priority === x.id }))}
            onPick={pick("priority")}
          />
        ),
      };
    case "assignee":
      if (!canManageIssues()) return null;
      return {
        inner: (
          <PopList
            p={p}
            search="Assign to…"
            items={[
              { id: "", name: "Unassigned", html: <Av id={null} cls="sm" tip={false} />, on: !t?.assignee },
              ...people()
                .filter((m) => m.role !== "Guest")
                .map((m) => ({
                  id: m.id,
                  name: m.name + (m.id === D().me ? " (you)" : ""),
                  html: <Av id={m.id} cls="sm" tip={false} />,
                  on: t?.assignee === m.id,
                })),
              ...(personal() || !isLive()
                ? [
                    {
                      id: CODING_AGENT.id,
                      name: CODING_AGENT.name,
                      html: <Av id={CODING_AGENT.id} cls="sm" tip={false} />,
                      on: !!t?.assignee && CODING_TOOLS.some((c) => c.id === t.assignee),
                    },
                  ]
                : []),
            ]}
            onPick={pick("assignee")}
          />
        ),
      };
    case "labels":
      return {
        inner: (
          <PopList
            p={p}
            search="Filter labels…"
            items={LABELS.map((l) => ({
              id: l.id,
              name: l.name,
              html: <span className="pdot" style={css({ "--c": l.c })} />,
              on: (t?.labels as string[] | undefined)?.includes(l.id),
            }))}
            onPick={(v) => {
              const cur = (t?.labels as string[]) ?? [];
              setField(p, { labels: cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v] });
            }}
          />
        ),
      };
    case "project":
      return {
        inner: <MoveToProject p={p} current={t?.project as string | undefined} onPick={pick("project")} />,
      };
    case "recur":
      if (!canManageIssues()) return null;
      return {
        inner: (
          <PopList
            p={p}
            items={["Does not repeat", "Daily", "Weekly", "Every 2 weeks", "Monthly"].map((x) => ({
              id: x,
              name: x,
              html: <Ic n="repeat" s={14} />,
              on: ((t?.recur as string) || "Does not repeat") === x,
            }))}
            onPick={pick("recur")}
          />
        ),
      };
    case "estimate":
      return {
        inner: (
          <PopList
            p={p}
            items={["30m", "1h", "2h", "4h", "1d", "2d", "3d", "5d", "8d"]
              .map((x) => ({ id: x, name: x, html: <Ic n="timer" s={14} />, on: t?.estimate === x }))
              .concat([{ id: "", name: "Clear estimate", html: <Ic n="x" s={14} />, on: false }])}
            onPick={pick("estimate")}
          />
        ),
      };
    case "deps": {
      const tk = task(p.id as string)!;
      return { inner: <DepsMenu p={p} tk={tk} /> };
    }
    case "date": {
      const field = p.field as string;
      const tk = task(p.id as string);
      const val = field === "subdue" ? tk?.subtasks[p.i as number]?.due : (t?.[field] as string | null | undefined);
      const onPick = (v: string) => {
        if (field === "subdue") {
          const sb = tk!.subtasks[p.i as number]!;
          S.ui.pop = null;
          mutate(() => {
            changeSubtasks(tk!, (items) => items.map((x) => (x.id === sb.id ? { ...x, due: v || null } : x)));
            logActSub("set a subtask due date on", tk!, v ? fmtDate(v) : "(cleared)");
          });
          return;
        }
        pick(field)(v);
      };
      const quick: [string, number][] = [
        ["Today", 0],
        ["Tomorrow", 1],
        ["Next week", 7 - ((TODAY.getDay() + 6) % 7)],
        ["In 2 weeks", 14],
      ];
      return {
        style: { minWidth: 0 },
        inner: (
          <>
            <div className="row" style={{ gap: 4, padding: 4, flexWrap: "wrap" }}>
              {quick.map(([n, d]) => (
                <button key={n} className="badge" style={{ cursor: "pointer" }} onClick={() => onPick(dOff(d))}>
                  {n}
                </button>
              ))}
              {val && (
                <button className="badge" style={{ cursor: "pointer", color: "var(--red)" }} onClick={() => onPick("")}>
                  Clear
                </button>
              )}
            </div>
            <Sep />
            <MiniCal p={p} val={val} onPick={onPick} />
          </>
        ),
      };
    }
    case "pstatus": {
      const pr = proj(p.id as string)!;
      return {
        inner: (
          <PopList
            p={p}
            items={Object.entries(PSTAT).map(([k, v]) => ({
              id: k,
              name: v.name,
              html: <span className="pdot" style={css({ "--c": v.c, borderRadius: "50%" })} />,
              on: pr.status === k,
            }))}
            onPick={(v) => setProjectStatus(pr.id, v as ProjectStatusId)}
          />
        ),
      };
    }
    case "role": {
      const m = mem(p.id as string)!;
      const desc: Record<string, string> = {
        Admin: "Manage members, settings, and all projects",
        Member: "Create projects and work on tasks",
        Guest: "Only sees projects they are invited to",
      };
      return {
        style: { width: 300 },
        inner: (
          <>
            <div className="mh">Role for {m.name}</div>
            {["Admin", "Member", "Guest"].map((r) => (
              <button key={r} className="mi" onClick={() => setRole(m.id, r)} style={{ height: "auto", padding: "7px 8px", alignItems: "flex-start" }}>
                <div className="grow" style={{ whiteSpace: "normal" }}>
                  <div style={{ fontWeight: 500 }}>{r}</div>
                  <div className="faint" style={{ fontSize: 11.5 }}>
                    {desc[r]}
                  </div>
                </div>
                {m.role === r && (
                  <span className="ck">
                    <Ic n="check" s={14} />
                  </span>
                )}
              </button>
            ))}
          </>
        ),
      };
    }
    case "ws":
      return {
        style: { width: 260 },
        inner: (
          <>
            <div className="mh">Workspaces</div>
            {D().workspaces.map((w) => (
              <button key={w.id} className="mi" onClick={() => switchWs(w.id)}>
                <WsLogo w={w} px={20} />
                <span className="grow">{w.name}</span>
                <span className="faint" style={{ fontSize: 11 }}>
                  {w.plan}
                </span>
                {w.name === D().ws.name && (
                  <span className="ck">
                    <Ic n="check" s={14} />
                  </span>
                )}
              </button>
            ))}
            <Sep />
            {teams() && <Mi icon="plus" label="Create Team workspace" onClick={() => (closePop(), window.location.assign("/onboarding?team=1"))} />}
            {allowed("workspace:manage") && (
              <Mi icon="settings" label="Workspace settings" onClick={() => (closePop(), go("settings", { sec: "workspace" }))} />
            )}
            {canInvite() && <Mi icon="user-plus" label="Invite members" onClick={invite} />}
            <Sep />
            <Mi icon="log-out" label="Sign out" onClick={signOut} />
          </>
        ),
      };
    case "session": {
      // A coding session's ⋮ (Chat's Code tab).
      const cs = p.session as CodingSession | undefined;
      if (!cs) return null;
      return { style: { width: 230 }, inner: <SessionMenu cs={cs} /> };
    }
    case "user":
      return {
        style: { width: 260 },
        inner: (
          <>
            <div className="row" style={{ padding: "8px 8px 10px", gap: 10 }}>
              <Av id={D().me} cls="lg" tip={false} />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600 }}>{S.prefs.name}</div>
                <div className="faint trunc" style={{ fontSize: 12 }}>
                  {me().email}
                </div>
              </div>
            </div>
            <Sep />
            <Mi icon="user" label="View profile" onClick={() => (closePop(), go("member", { id: D().me }))} />
            <Mi icon="settings" label="Account settings" onClick={() => (closePop(), go("settings", { sec: "profile" }))} />
            <Sep />
            <div className="mh">Theme</div>
            <div style={{ padding: "2px 6px 6px" }}>
              <div className="seg" style={{ width: "100%" }}>
                {(
                  [
                    ["light", "sun", "Light"],
                    ["dark", "moon", "Dark"],
                    ["system", "monitor", "System"],
                  ] as const
                ).map(([k, i, n]) => (
                  <button key={k} className={S.prefs.theme === k ? "on" : ""} style={{ flex: 1, justifyContent: "center" }} onClick={() => setPref("theme", k)}>
                    <Ic n={i} s={13} />
                    {n}
                  </button>
                ))}
              </div>
            </div>
            <Sep />
            <Mi icon="keyboard" label="Keyboard shortcuts" onClick={shortcuts} r={<kbd>?</kbd>} />
            <Mi icon="log-out" label="Sign out" onClick={signOut} />
          </>
        ),
      };
    case "help":
      return {
        style: { width: 260 },
        inner: (
          <>
            <div className="mh">Help &amp; resources</div>
            <Mi icon="book-open" label="Getting started" onClick={() => (closePop(), window.open(GUIDE_URL, "_blank", "noopener"))} />
            <Mi icon="keyboard" label="Keyboard shortcuts" onClick={shortcuts} r={<kbd>?</kbd>} />
            <Mi icon="command" label="Command menu" onClick={() => (closePop(), openPaletteSoon())} r={<kbd>{MOD}K</kbd>} />
            <Mi icon="terminal" label="Connect the CLI" onClick={() => (closePop(), go("settings", { sec: "sessions" }))} />
            <Mi icon="bug" label="Report a problem" onClick={() => (closePop(), window.open(ISSUES_URL, "_blank", "noopener"))} />
            {!isLive() && (
              <>
                {/* The sample workspace only: a real one has nothing to reset or simulate. */}
                <Sep />
                <div className="mh">Prototype</div>
                <Mi icon={S.ui.offline ? "wifi" : "wifi-off"} label={S.ui.offline ? "Go back online" : "Simulate offline"} onClick={toggleOffline} />
                <Mi icon="rotate-ccw" label="Reset demo data" onClick={resetDemo} />
              </>
            )}
          </>
        ),
      };
    case "sort": {
      const k = p.key as string;
      const v = viewOf(k);
      return {
        style: { width: 240 },
        inner: (
          <>
            <div className="mh">Sort by</div>
            {(
              [
                ["manual", "Manual"],
                ["priority", "Priority"],
                ["due", "Due date"],
                ["start", "Start date"],
                ["title", "Title"],
                ["status", "Status"],
                ["assignee", "Assignee"],
                ["created", "Created"],
                ["updated", "Last updated"],
              ] as const
            ).map(([f, n]) => (
              <button key={f} className="mi" onClick={() => viewChange(k, (vv) => ((vv.sort = { f, dir: vv.sort.dir }), (S.ui.pop = null)))}>
                {n}
                {v.sort.f === f && (
                  <span className="ck">
                    <Ic n="check" s={14} />
                  </span>
                )}
              </button>
            ))}
            <Sep />
            <div style={{ padding: "4px 6px" }}>
              <div className="seg" style={{ width: "100%" }}>
                <button
                  className={v.sort.dir > 0 ? "on" : ""}
                  style={{ flex: 1, justifyContent: "center" }}
                  onClick={() => viewChange(k, (vv) => (vv.sort.dir = 1))}
                >
                  <Ic n="arrow-up" s={12} />
                  Ascending
                </button>
                <button
                  className={v.sort.dir < 0 ? "on" : ""}
                  style={{ flex: 1, justifyContent: "center" }}
                  onClick={() => viewChange(k, (vv) => (vv.sort.dir = -1))}
                >
                  <Ic n="arrow-down" s={12} />
                  Descending
                </button>
              </div>
            </div>
          </>
        ),
      };
    }
    case "group": {
      const k = p.key as string;
      const v = viewOf(k);
      return {
        inner: (
          <>
            <div className="mh">Group by</div>
            {(
              [
                ["status", "Status", "circle-dot"],
                ["priority", "Priority", "signal-high"],
                ["assignee", "Assignee", "user"],
                ["project", "Project", "folder"],
                ["due", "Due date", "calendar"],
                ["none", "No grouping", "minus"],
              ] as const
            ).map(([g, n, i]) => (
              <button key={g} className="mi" onClick={() => viewChange(k, (vv) => ((vv.group = g), (S.ui.pop = null)))}>
                <Ic n={i} s={15} />
                {n}
                {v.group === g && (
                  <span className="ck">
                    <Ic n="check" s={14} />
                  </span>
                )}
              </button>
            ))}
          </>
        ),
      };
    }
    case "cols": {
      const k = p.key as string;
      const v = viewOf(k);
      const list = p.list as [string, string][] | undefined;
      return {
        inner: (
          <>
            <div className="mh">Visible columns</div>
            {(list ?? TCOLS.filter((c) => c[0] !== "title")).map((c) => (
              <label key={c[0]} className="mi" style={{ cursor: "pointer" }}>
                <input
                  type="checkbox"
                  className="check"
                  checked={!v.hidden.includes(c[0])}
                  onChange={() => viewChange(k, (vv) => (vv.hidden = vv.hidden.includes(c[0]) ? vv.hidden.filter((x) => x !== c[0]) : [...vv.hidden, c[0]]))}
                />
                {c[1]}
              </label>
            ))}
            {!list && (
              <>
                <Sep />
                <Mi icon="rotate-ccw" label="Reset widths" onClick={() => viewChange(k, (vv) => (vv.colW = {}))} />
              </>
            )}
          </>
        ),
      };
    }
    case "filter":
      return { cls: "fbuild", style: { maxWidth: 560 }, inner: <FilterBuilder p={p} /> };
    case "fvals": {
      const k = p.key as string;
      const f = viewOf(k).filters[p.i as number];
      if (!f) return null;
      return {
        inner: (
          <>
            <div className="mh">
              {FIELDS[f.f]!.name} {f.op === "not" ? "is not" : "is"}
            </div>
            {FIELDS[f.f]!.opts().map((o) => (
              <label key={o.id} className="mi" style={{ cursor: "pointer" }}>
                <input
                  type="checkbox"
                  className="check"
                  checked={f.v.includes(o.id)}
                  onChange={() => viewChange(k, () => (f.v = f.v.includes(o.id) ? f.v.filter((x) => x !== o.id) : [...f.v, o.id]))}
                />
                {o.html}
                {o.name}
              </label>
            ))}
          </>
        ),
      };
    }
    case "emoji":
      return {
        style: { minWidth: 0 },
        inner: (
          <div className="row" style={{ gap: 2, padding: 2 }}>
            {["👍", "🎉", "❤️", "👀", "🚀", "✅"].map((e) => (
              <button key={e} className="ibtn" style={{ fontSize: 16 }} aria-label={`React ${e}`} onClick={() => react(p.id as string, e)}>
                {e}
              </button>
            ))}
          </div>
        ),
      };
    case "ctx":
      return { inner: <CtxMenu p={p} /> };
    case "bulk-status":
    case "bulk-priority":
      return { inner: <BulkMenu p={p} /> };
    case "bulk-assignee":
      if (!canManageIssues()) return null;
      return { inner: <BulkMenu p={p} /> };
  }
  return null;
}

export function PopLayer() {
  const p = S.ui.pop as P | null;
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !p) return;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    let x = p.x as number;
    let y = p.y as number;
    if (x + w > innerWidth - 8) x = Math.max(8, (x as number) + ((p.w as number) || 0) - w);
    if (y + h > innerHeight - 8) y = Math.max(8, ((p.top as number) ?? y) - 4 - h);
    el.style.left = x + "px";
    el.style.top = y + "px";
  });
  useEffect(() => {
    if (!p) return;
    const down = (e: MouseEvent) => {
      const target = e.target as Element | null;
      if (target?.closest('[data-radix-popper-content-wrapper], [data-slot="select-content"][data-open], [data-dotrix-select-listbox]')) return;
      if (document.querySelector('[data-slot="select-content"][data-open], [data-dotrix-select-listbox]')) return;
      if (ref.current && !ref.current.contains(e.target as Node)) closePop();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector('[data-slot="select-content"][data-open], [data-dotrix-select-listbox]')) closePop();
    };
    // after the click that opened it
    const t = setTimeout(() => document.addEventListener("mousedown", down), 0);
    document.addEventListener("keydown", key);
    return () => {
      clearTimeout(t);
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
    };
  }, [p]);
  if (!p) return null;
  const out = PopInner({ p });
  if (!out) return null;
  return (
    <div ref={ref} className={`pop floating enter ${out.cls ?? ""}`} role="menu" style={{ left: p.x as number, top: p.y as number, ...out.style }}>
      {out.inner}
    </div>
  );
}
