// Corner notices (after Orbit's): only what needs a person, with the action in the notice. An
// agent's changes waiting for approval, a plan to steer, a coding turn waiting to start or with
// checked changes to push. On every workspace page, show one approval at a time above the
// desktop launcher or composer, or above page content on phones. Home also shows blocked work when nothing needs approval. Dismissal
// hides the notice, not the decision in the notification bell or Inbox. Desktop system
// notifications use the same actions.
import { useEffect, useRef, useState } from "react";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Popover, PopoverPopup, PopoverTrigger } from "@dotrix/ui/components/chat/ui/popover";

import { canApplyAgentApproval } from "../core/can";
import { continueLimited, decideChange, decideCoding } from "../core/agents";
import { desktopNotify } from "../core/desktop";
import { useOneAgentAcp } from "../core/features";
import { Ic } from "../core/icons";
import { go, useRoute } from "../core/nav";
import { waitingChanges } from "../core/presence";
import { CODING_AGENT, CODING_TOOLS } from "../core/team";
import { D, S, demoRuntime, render, task } from "../data/store";
import { codingRunDecided, codingSessionDecided, isLive, live, runChangesDecided } from "../data/live";
import { useNotifs, useProjects } from "../data/lists";
import type { Notif } from "../data/types";
import { Face } from "../ui/face";
import { toast } from "../ui/toast";
import { useWorkspaceApprovals } from "../../lib/agent";
import { useCodingRun } from "../../lib/coding";
import { useLiveNotifications } from "../../lib/workspace-data";

interface Notice {
  key: string;
  at: number;
  c: string;
  name: string;
  projectId?: string;
  threadId?: string;
  approvalId?: string;
  activityId?: string;
  title: string;
  text: string;
  mood: "needs" | "blocked";
  act?: { label: string; run: () => void };
  /** A real workspace's coding turn waiting for approval: decided here. */
  coding?: { workspaceId: string; projectId: string; runId: string };
  /** A real workspace's agent run paused on changes: decided here. */
  changes?: { workspaceId: string; projectId: string; runId: string; approvalId?: string };
  /** A real workspace's Kai session waiting on you (its waiting turn is found when you decide). */
  session?: { projectId: string; sessionId: string };
  /** The sample's approve and reject. */
  decide?: { approve: () => void; reject: () => void };
  open: () => void;
}

function notices(liveNotifs: Notif[] | undefined, forBell = false): Notice[] {
  const out: Notice[] = [];
  // One notice per reply: a single change can be approved here, several open the conversation.
  const byMsg = new Map<string, ReturnType<typeof waitingChanges>>();
  if (!isLive()) {
    for (const w of waitingChanges()) byMsg.set(w.msg.id, [...(byMsg.get(w.msg.id) ?? []), w]);
  }
  for (const ws of byMsg.values()) {
    const w = ws[0]!;
    const a = D().agents.find((x) => x.handle === w.agent);
    if (!a) continue;
    const steer = w.ch.kind === "checkpoint";
    const one = ws.length === 1 && !steer;
    out.push({
      key: w.msg.id,
      at: w.msg.at,
      c: a.c,
      name: a.name,
      projectId: w.th.project ?? undefined,
      title: steer ? "wants you to steer its plan" : "needs your approval",
      text: ws.length > 1 ? `${ws.length} changes · ${ws.map((x) => x.ch.title).join(", ")}` : w.ch.title,
      mood: "needs",
      decide: one ? { approve: () => decideChange(w.ch.id, true), reject: () => decideChange(w.ch.id, false) } : undefined,
      open: () => (isLive() ? go("chat", {}, { search: `thread=${w.th.id}` }) : demoRuntime()?.openRequest({ thread: w.th.id })),
    });
  }
  // A real workspace's approvals arrive as notifications.
  for (const n of liveNotifs ?? D().notifs) {
    if (n.read || (forBell && n.type !== "approval" && n.type !== "checkpoint")) continue;
    if (n.type === "approval" && n.codingRun && n.project && live.ws) {
      const runId = n.codingRun;
      out.push({
        key: n.id,
        at: n.at,
        c: CODING_AGENT.c,
        name: CODING_AGENT.name,
        projectId: n.project,
        title: "needs your approval",
        text: n.snippet || n.text,
        mood: "needs",
        coding: { workspaceId: live.ws.id, projectId: n.project, runId },
        open: () => go("inbox", {}, { search: `n=${n.id}` }),
      });
      continue;
    }
    if (n.type === "limit" && n.run && n.project) {
      const a = D().agents.find((x) => x.handle === n.by);
      if (!a) continue;
      const at = { thread: n.thread, project: n.project, run: n.run, notif: n.id };
      out.push({
        key: n.id,
        at: n.at,
        c: a.c,
        name: a.name,
        title: "stopped at its model's limit",
        text: n.snippet || n.text,
        mood: "blocked",
        act: { label: "Continue", run: () => continueLimited(at, false) },
        open: () => go("inbox", {}, { search: `n=${n.id}` }),
      });
      continue;
    }
    if ((n.type === "approval" || n.type === "checkpoint") && n.by) {
      const a = D().agents.find((x) => x.handle === n.by);
      // the seeded workspace's notifications repeat its conversations' changes, shown above
      if (!a || (!isLive() && n.thread && D().threads.some((t) => t.id === n.thread))) continue;
      out.push({
        key: n.id,
        at: n.at,
        c: a.c,
        name: a.name,
        projectId: n.project,
        threadId: n.thread,
        approvalId: n.approvalId,
        activityId: n.activityId,
        title: n.type === "checkpoint" ? "wants you to steer its plan" : "needs your approval",
        text: n.snippet || n.text,
        mood: "needs",
        changes:
          n.type === "approval" && n.run && n.project && live.ws
            ? { workspaceId: live.ws.id, projectId: n.project, runId: n.run, approvalId: n.approvalId }
            : undefined,
        open: () => go("inbox", {}, { search: `n=${n.id}` }),
      });
    }
  }
  // A turn an approval notification already names is decided there, once.
  const notified = new Set((liveNotifs ?? []).filter((n) => n.type === "approval" && n.codingRun && !n.read).map((n) => `${n.project}:${n.task}`));
  for (const cs of D().coding) {
    const tool = CODING_TOOLS.find((t) => t.id === `agent:${cs.tool}`);
    const key = task(cs.task)?.key ?? "";
    const waits = cs.status === "awaiting_approval" || (isLive() && cs.status === "changes_ready");
    if (!tool || (!waits && cs.status !== "failed") || (forBell && (isLive() || !waits))) continue;
    if (waits && isLive() && notified.has(`${cs.project}:${cs.task}`)) continue;
    const open = () => (isLive() ? go("codes", {}, { search: `session=${cs.id}` }) : demoRuntime()?.openRequest({ task: cs.task }));
    out.push(
      cs.status === "failed"
        ? {
            key: `${cs.id}:failed`,
            at: cs.at,
            c: tool.c,
            name: tool.name,
            title: "couldn't finish",
            text: `${key} ${task(cs.task)?.title ?? ""}`,
            mood: "blocked",
            open,
          }
        : {
            key: cs.id,
            at: cs.at,
            c: tool.c,
            name: tool.name,
            projectId: cs.project,
            title: cs.status === "changes_ready" ? "has changes to push" : "wants to start coding",
            text: `${key} ${task(cs.task)?.title ?? ""}`,
            mood: "needs",
            ...(isLive()
              ? { session: { projectId: cs.project, sessionId: cs.id } }
              : { decide: { approve: () => decideCoding(cs, true), reject: () => decideCoding(cs, false) } }),
            open,
          },
    );
  }
  // Decisions first (an agent waits on them), then what's blocked (a limit, a failed turn); newest first in each.
  const rank = (n: Notice) => (n.mood === "needs" ? 0 : 1);
  return out.filter((n) => forBell || !S.ui.noticesShut.includes(n.key)).sort((a, b) => rank(a) - rank(b) || b.at - a.at);
}

function approvalNotices(items: Notif[] | undefined): Notice[] {
  const seen = new Set<string>();
  return notices(items, true).filter((notice) => {
    const key = notice.approvalId ?? notice.activityId ?? notice.coding?.runId ?? notice.changes?.runId ?? notice.key;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Global entry point for pending decisions. Inbox is still the complete notification history. */
export function ApprovalBell() {
  const [open, setOpen] = useState(false);
  const { items, loading } = useNotifs();
  const { items: projects } = useProjects();
  const pending = approvalNotices(items);
  const unread = items.some((notice) => !notice.read);
  const navigate = (action: () => void) => {
    setOpen(false);
    action();
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger render={<ActionButton className="ibtn approval-bell" aria-label="Notifications" />} data-tip="Notifications">
        <Ic n="bell" s={16} />
        {(pending.length > 0 || unread) && <span className="approval-bell-dot" aria-hidden="true" />}
      </PopoverTrigger>
      <PopoverPopup aria-label="Notifications" align="end" sideOffset={8} collisionPadding={8} className="approval-bell-popup">
        <header className="approval-bell-head">
          <h2>Needs you{pending.length > 0 ? ` (${pending.length})` : ""}</h2>
          <button className="btn btn-sm btn-ghost" onClick={() => navigate(() => go("inbox"))}>
            Open Inbox
          </button>
        </header>
        {loading ? (
          <p role="status">Loading approvals…</p>
        ) : pending.length === 0 ? (
          <p role="status">Nothing needs your approval.</p>
        ) : (
          <ul className="approval-bell-list">
            {pending.map((n) => {
              const project = projects.find((p) => p.id === n.projectId || p.key === n.projectId);
              const review = () => navigate(n.open);
              return (
                <li key={n.key} className="approval-bell-item">
                  {project && <span className="muted">{project.name}</span>}
                  <strong>{n.text}</strong>
                  <span className="muted">
                    {n.name} {n.title}
                  </span>
                  <div className="approval-bell-actions">
                    <button className="btn btn-sm btn-secondary" onClick={review}>
                      Review
                    </button>
                    {n.coding ? (
                      <CodingNoticeActions {...n.coding} done={() => undefined} />
                    ) : n.changes ? (
                      <ChangeNoticeActions {...n.changes} done={() => undefined} />
                    ) : n.decide ? (
                      <Decide approve={async () => (n.decide!.approve(), true)} reject={async () => (n.decide!.reject(), true)} done={() => render()} />
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </PopoverPopup>
    </Popover>
  );
}

/** Floating approval overlay; kept mounted so desktop notification deduplication survives navigation. */
export function Notices({ suppressed = false }: { suppressed?: boolean }) {
  const { route, params, search } = useRoute();
  const ref = useRef<HTMLDivElement>(null);
  const liveNotifs = useLiveNotifications(live.ws?.id, isLive());
  const { items: projects } = useProjects();
  const chatProjectKey = route === "chat" ? search.get("project") : null;
  const activeProject =
    route === "chat"
      ? chatProjectKey
        ? projects.find((p) => p.key === chatProjectKey || p.id === chatProjectKey)
        : projects.find((p) => p.status !== "complete")
      : route === "project" && params.tab === "conversation"
        ? projects.find((p) => p.key === params.id || p.id === params.id)
        : undefined;
  const oneAgent = useOneAgentAcp();
  const activeThread = search.get("thread");
  const visibleInline = (n: Notice) =>
    Boolean(oneAgent && activeProject && n.activityId && n.changes?.projectId === activeProject.id && activeThread && n.threadId === activeThread);
  const all = notices(liveNotifs);
  useSystemNotices(all, !isLive() || liveNotifs !== undefined);
  const pending = approvalNotices(liveNotifs).filter((n) => !S.ui.noticesShut.includes(n.key) && !visibleInline(n));
  // The Agents panel or inline Project Chat dock already shows the same decisions.
  const next = suppressed ? undefined : (pending[0] ?? (route === "home" ? all.find((n) => n.mood === "blocked") : undefined));
  useEffect(() => {
    const root = document.documentElement;
    const el = ref.current;
    const set = () => {
      const h = el?.offsetHeight ?? 0;
      root.style.setProperty("--notices-h", `${h ? h + 8 : 0}px`);
    };
    set();
    if (!el) return;
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => {
      ro.disconnect();
      root.style.removeProperty("--notices-h");
    };
  }, [next?.key]);
  // The Composer grows with multiline drafts. Leave room for its controls, not just its initial height.
  const noticeKey = next?.key;
  useEffect(() => {
    if (!noticeKey) return;
    const overlay = ref.current;
    const main = document.getElementById("main-content");
    if (!overlay || !main) return;
    let composer: Element | null = null;
    const set = () => {
      const rect = composer?.getBoundingClientRect();
      const clearance = rect && rect.height > 0 ? Math.max(0, window.innerHeight - rect.top + 8) : 0;
      overlay.style.setProperty("--approval-composer-clearance", `${clearance}px`);
    };
    const size = new ResizeObserver(set);
    const find = () => {
      if (composer?.isConnected) return;
      size.disconnect();
      composer = main.querySelector(".project-code-composer, .compact-composer, .cmp-box");
      if (composer) size.observe(composer);
      set();
    };
    const mount = new MutationObserver(find);
    mount.observe(main, { childList: true, subtree: true });
    window.addEventListener("resize", set);
    find();
    return () => {
      size.disconnect();
      mount.disconnect();
      window.removeEventListener("resize", set);
      overlay.style.removeProperty("--approval-composer-clearance");
    };
  }, [noticeKey, route, params.id, params.tab]);
  const list = next ? [next] : [];
  if (!list.length) return null;
  const shut = (key: string) => {
    S.ui.noticesShut = [...S.ui.noticesShut, key];
    render();
  };
  return (
    <div className="notice-slot">
      <div className="notices" ref={ref} role="region" aria-label="Waiting for you" aria-live="polite">
        {list.map((n) => (
          <div key={n.key} className={`notice ${n.mood}`}>
            <Face c={n.c} size={28} mood={n.mood} />
            <button className="notice-t" onClick={n.open}>
              <span>
                <b>{n.name}</b> {n.title}
              </span>
              <span className="notice-x">
                {[projects.find((p) => p.id === n.projectId || p.key === n.projectId)?.name, n.text].filter(Boolean).join(" · ")}
              </span>
            </button>
            {n.coding ? (
              <CodingNoticeActions {...n.coding} open={n.open} done={() => shut(n.key)} />
            ) : n.changes ? (
              <ChangeNoticeActions {...n.changes} open={n.open} done={() => shut(n.key)} />
            ) : n.session || n.decide ? (
              <Decide
                approve={async () => (n.session ? await codingSessionDecided(n.session.projectId, n.session.sessionId, true) : (n.decide!.approve(), true))}
                reject={async () => (n.session ? await codingSessionDecided(n.session.projectId, n.session.sessionId, false) : (n.decide!.reject(), true))}
                done={() => shut(n.key)}
              />
            ) : n.act ? (
              <button className="btn btn-sm btn-primary" onClick={n.act.run}>
                {n.act.label}
              </button>
            ) : (
              <button className="btn btn-sm btn-secondary" onClick={n.open}>
                Open
              </button>
            )}
            <button className="ibtn ibtn-xs" onClick={() => shut(n.key)} aria-label={`Close the notice from ${n.name}`}>
              <Ic n="x" s={13} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Reject and Approve buttons for a decision that resolves when it has gone through (or been refused). */
function Decide({
  approve,
  reject,
  done,
  approveLabel = "Approve",
  rejectLabel = "Reject",
}: {
  approve?: () => Promise<boolean>;
  reject: () => Promise<boolean>;
  done: () => void;
  approveLabel?: string;
  rejectLabel?: string;
}) {
  const [busy, setBusy] = useState(false);
  const run = (f: () => Promise<boolean>) => {
    setBusy(true);
    void f()
      .then((ok) => ok && done())
      .finally(() => setBusy(false));
  };
  return (
    <>
      <button className="btn btn-sm btn-secondary" disabled={busy} onClick={() => run(reject)}>
        {rejectLabel}
      </button>
      {approve && (
        <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => run(approve)}>
          {approveLabel}
        </button>
      )}
    </>
  );
}

/** Approve or reject a turn of Kai's that waits on you, as Inbox does: to start, or its checked changes to be pushed. */
function CodingNoticeActions({
  workspaceId,
  projectId,
  runId,
  open,
  done,
}: {
  workspaceId: string;
  projectId: string;
  runId: string;
  open?: () => void;
  done: () => void;
}) {
  const r = useCodingRun({ workspaceId, projectId }, runId).data;
  if (!r || !(r.status === "awaiting_approval" || r.status === "changes_ready") || !r.can_decide)
    return open ? (
      <button className="btn btn-sm btn-secondary" onClick={open}>
        Open
      </button>
    ) : null;
  return (
    <Decide
      approve={() => codingRunDecided(projectId, runId, true)}
      reject={() => codingRunDecided(projectId, runId, false)}
      approveLabel={r.status === "changes_ready" ? "Accept and push" : "Approve"}
      rejectLabel={r.status === "changes_ready" ? "Discard" : "Reject"}
      done={done}
    />
  );
}

/** Approve or reject an agent run's pending change (by canonical approvalId when known), as Inbox does. */
function ChangeNoticeActions({
  workspaceId,
  projectId,
  runId,
  approvalId,
  open,
  done,
}: {
  workspaceId: string;
  projectId: string;
  runId: string;
  approvalId?: string;
  open?: () => void;
  done: () => void;
}) {
  const approvals = useWorkspaceApprovals(workspaceId);
  const runPending = (approvals.data ?? []).filter((a) => a.run_id === runId && a.status === "pending");
  const pending = approvalId ? runPending.filter((a) => a.id === approvalId) : runPending;
  const invalid = !pending.length || (!approvalId && pending.length !== 1) || pending[0]?.tool === "checkpoint";
  if (invalid)
    return open ? (
      <button className="btn btn-sm btn-secondary" onClick={open}>
        Open
      </button>
    ) : null;
  return (
    <Decide
      approve={pending.every(canApplyAgentApproval) ? () => runChangesDecided(projectId, runId, true, true, approvalId) : undefined}
      reject={() => runChangesDecided(projectId, runId, false, true, approvalId)}
      done={done}
    />
  );
}

/** In the desktop app, each notice that appears while it runs becomes a system notification (what
 * already waited when it opened is on Home and in Inbox). Its click or button comes back here. */
function useSystemNotices(all: Notice[], loaded: boolean) {
  const latest = useRef(new Map<string, Notice>());
  latest.current = new Map(all.map((n) => [n.key, n]));
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    const bridge = desktopNotify();
    if (!bridge) return;
    return bridge.onAction((id, action) => {
      const n = latest.current.get(id);
      if (n) void systemAction(n, action);
    });
  }, []);
  const keys = all.map((n) => n.key).join(" ");
  useEffect(() => {
    const bridge = desktopNotify();
    if (!bridge || !loaded) return;
    if (seen.current === null) {
      seen.current = new Set(latest.current.keys());
      return;
    }
    for (const n of latest.current.values()) {
      if (seen.current.has(n.key)) continue;
      seen.current.add(n.key);
      const actions = n.act ? [n.act.label] : n.coding || n.changes || n.session || n.decide ? ["Approve", "Reject"] : [];
      void bridge.show({ id: n.key, title: `${n.name} ${n.title}`, body: n.text, actions }).catch(() => undefined);
    }
  }, [keys, loaded]);
}

/** A system notification's click opens the item; a button makes the notice's own decision, checked
 * against the API first: anything no longer simple to decide (decided elsewhere, a diff to read)
 * opens instead. */
async function systemAction(n: Notice, action: string | null) {
  if (action === null) return n.open();
  try {
    if (n.act && action === n.act.label) return n.act.run();
    const approve = action === "Approve";
    // The same decisions as the notice's buttons (they say how it went, and refetch what it changed).
    let ok: boolean;
    if (n.coding) ok = await codingRunDecided(n.coding.projectId, n.coding.runId, approve);
    else if (n.changes) {
      ok = await runChangesDecided(n.changes.projectId, n.changes.runId, approve, true);
      if (!ok) return n.open();
    } else if (n.session) ok = await codingSessionDecided(n.session.projectId, n.session.sessionId, approve);
    else if (n.decide) ok = (approve ? n.decide.approve() : n.decide.reject(), true);
    else return n.open();
    if (!ok) return;
    S.ui.noticesShut = [...S.ui.noticesShut, n.key];
    render();
  } catch (e) {
    toast(e instanceof Error && e.message ? e.message : "That didn't go through; open it to try again", { kind: "err" });
  }
}
