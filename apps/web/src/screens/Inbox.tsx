import { ActionButton } from "@dotrix/ui/components/action-button";
// The Inbox: what people send you (mentions, assignments, comments) and what the agents need
// (changes to approve, plans to steer, findings, decisions), with the change itself in the detail.
import { useEffect, useRef, type CSSProperties } from "react";

import { continueLimited, decideCoding } from "../core/agents";
import { ChangeCard, CiSensitiveNote, LimitNotice } from "../shared/conversation";
import { openTask } from "../core/actions";
import { useOneAgentAcp } from "../core/features";
import { Ic } from "../core/icons";
import { go, useRoute } from "../core/nav";
import { ago, dayBucket } from "../core/utils";
import { D, S, commentsOf, mutate, pColor, proj, render, task, toolName, who } from "../data/store";
import { useCodingSessions, useNotifs, useThreads } from "../data/lists";
import type { Notif, NotifType } from "../data/types";
import { isLive, live, liveCommentsOf, notifsRead } from "../data/live";
import { useCodingRun, useDecideCoding } from "../../lib/coding";
import { useIssue } from "../../lib/issues";
import { useReviewRunQueries } from "../../lib/team";
import { RunApprovals } from "../features/chat";
import { CellAssignee, CellDue, CellPrio, CellStatus, CommentBox, CommentItem } from "../features/tasks";
import { Av, CommentText, Empty } from "../ui/helpers";

import { tabKeys } from "../ui/tabs";

const css = (o: Record<string, string | number>) => o as CSSProperties;

const projOf = (n: Notif) => (n.project ? proj(n.project) : n.task ? proj(task(n.task)?.project) : null);

const DOTRIX_PATH_RE =
  /(^|[\s("'`])\/dotrix\/((?:agent-rules|architecture|decisions|docs|guides|notes|research|roadmap|specs)\/[^\s)"'`]+|[A-Za-z0-9._-]+\.md\b)/g;

export function cleanNotifText(text: string): string {
  return text.replace(DOTRIX_PATH_RE, "$1$2").replace(/ {2,}/g, " ").trim();
}

export function notifActorName(n: Notif, oneAgent: boolean): string | undefined {
  if (oneAgent) {
    const isMember = n.by ? D().members.some((m) => m.id === n.by) : false;
    if (!isMember && (n.by || n.codingRun || staysUnread(n.type))) return "Agent";
  }
  return who(n.by)?.name ?? (n.codingRun ? (oneAgent ? "Agent" : "Kai") : "Agent");
}

function NotifText({ n }: { n: Notif }) {
  const oneAgent = useOneAgentAcp();
  const t = n.task ? task(n.task) : null;
  const th = !t && n.thread ? D().threads.find((x) => x.id === n.thread) : null;
  const p = projOf(n);
  if (isLive() && staysUnread(n.type)) {
    return (
      <>
        <b style={{ fontWeight: 600 }}>{notifActorName(n, oneAgent)}</b>{" "}
        <span className="muted">{n.read ? "approval resolved" : n.type === "checkpoint" ? "needs a plan decision" : "needs your approval"}</span>
      </>
    );
  }
  if (!n.by && p && !t) return <b style={{ fontWeight: 600 }}>{cleanNotifText(n.text)}</b>;
  if (!n.by && t)
    return (
      <>
        <b style={{ fontWeight: 600 }}>{t.title}</b> <span className="muted">{cleanNotifText(n.text)}</span>
      </>
    );
  const subject = t?.title ?? th?.title;
  return (
    <>
      <b style={{ fontWeight: 600 }}>{notifActorName(n, oneAgent)}</b> <span className="muted">{cleanNotifText(n.text)}</span>{" "}
      {subject && <b style={{ fontWeight: 500 }}>{subject}</b>}
    </>
  );
}
function NotifIcon({ n }: { n: Notif }) {
  if (n.by) return <Av id={n.by} cls="md" tip={false} />;
  const i = n.type === "update" && n.project ? "triangle-alert" : "clock";
  return (
    <span className="av md" style={css({ "--c": n.project ? "var(--red)" : "var(--amber)" })}>
      <Ic n={i} s={13} />
    </span>
  );
}
const TYPE_IC: Record<string, string> = {
  mention: "at-sign",
  assign: "user-plus",
  comment: "message-square",
  update: "refresh-cw",
  approval: "shield-check",
  checkpoint: "map",
  finding: "search-check",
  decided: "check-check",
  limit: "gauge",
  stale: "file-clock",
  coding: "code",
};

// A real workspace marks them read through the save (the cache); the sample edits the store.
function toggleRead(id: string) {
  const n = D().notifs.find((x) => x.id === id)!;
  // The API keeps read, not unread: marking one unread stays in this browser until the next refresh.
  if (!isLive() || n.read) mutate(() => (n.read = !n.read));
  else notifsRead([n.id]);
}
function markAllRead(types: string[]) {
  const ns = D().notifs.filter((n) => types.includes(n.type) && !n.read);
  if (isLive()) return notifsRead(ns.map((n) => n.id));
  mutate(() => ns.forEach((n) => (n.read = true)));
}
function markRead(n: Notif) {
  if (isLive()) return notifsRead([n.id]);
  mutate(() => (n.read = true));
}

function Item({ n, on, select }: { n: Notif; on: boolean; select: (id: string) => void }) {
  const p = projOf(n);
  const snippetText = n.snippet || (isLive() && staysUnread(n.type) ? n.text : "");
  const displaySnippet = n.type === "comment" || n.type === "mention" ? snippetText : cleanNotifText(snippetText);
  return (
    <div
      className="row"
      style={{
        alignItems: "flex-start",
        gap: 10,
        padding: "12px var(--gutter)",
        borderBottom: "1px solid var(--divider)",
        cursor: "pointer",
        position: "relative",
        background: on ? "var(--surface-2)" : undefined,
      }}
      onClick={() => select(n.id)}
    >
      {!n.read && (
        <span style={{ position: "absolute", left: 6, top: 22, width: 6, height: 6, borderRadius: "50%", background: "var(--acc)" }} aria-label="Unread" />
      )}
      <NotifIcon n={n} />
      <ActionButton
        className="grow rounded-xs border-0 bg-transparent p-0 text-left focus-visible:outline-2 focus-visible:outline-primary"
        style={{ fontSize: 13, lineHeight: 1.45, minWidth: 0, cursor: "pointer" }}
        onClick={(e) => {
          e.stopPropagation();
          select(n.id);
        }}
      >
        <div>
          <NotifText n={n} />
        </div>
        <div className="trunc muted" style={{ fontSize: 12.5, marginTop: 2 }}>
          <CommentText text={displaySnippet} />
        </div>
        <div className="row" style={{ gap: 6, marginTop: 5, fontSize: 11.5, color: "var(--text-3)" }}>
          <Ic n={TYPE_IC[n.type] ?? "bell"} s={11} />
          {p && (
            <>
              <span className="pdot" style={css({ "--c": pColor(p), width: 6, height: 6 })} />
              {p.name}
            </>
          )}
          <span>·</span>
          <span>{ago(n.at)}</span>
        </div>
      </ActionButton>
      {(!isLive() || !staysUnread(n.type)) && (
        <ActionButton
          className="ibtn ibtn-xs"
          onClick={(e) => {
            e.stopPropagation();
            toggleRead(n.id);
          }}
          data-tip={n.read ? "Mark as unread" : "Mark as read"}
          aria-label={`${n.read ? "Mark as unread" : "Mark as read"}: ${who(n.by)?.name ? `${who(n.by)!.name} ` : ""}${n.text}`}
        >
          <Ic n={n.read ? "mail" : "mail-open"} s={13} />
        </ActionButton>
      )}
    </div>
  );
}

function SelectPrompt({ icon, title, text }: { icon: string; title: string; text: string }) {
  return (
    <div className="fullstate">
      <div className="box">
        <div className="empty-state" style={{ padding: 0 }}>
          <div className="glyph">
            <Ic n={icon} s={20} />
          </div>
          <h2 className="es-h">{title}</h2>
          <p>{text}</p>
        </div>
      </div>
    </div>
  );
}

function TaskPreview({ n, onBack }: { n: Notif; onBack: () => void }) {
  const t = n.task ? task(n.task) : null;
  const p = projOf(n);
  // The preview's last comments come from the issue query's log — fetch it for live.
  const scope = isLive() && live.ws && t && p ? { workspaceId: live.ws.id, projectId: p.id } : undefined;
  useIssue(scope, scope ? t!.key : null);
  if (!t)
    return (
      <div style={{ padding: "24px 28px" }}>
        <ActionButton className="btn btn-sm btn-ghost" onClick={onBack} style={{ margin: "-4px 0 12px -8px" }}>
          <Ic n="arrow-left" s={14} />
          Back
        </ActionButton>
        <div className="alert danger">
          <Ic n="triangle-alert" s={16} />
          <div>
            <b>{n.text}</b>
            <div className="muted" style={{ marginTop: 2 }}>
              {n.snippet}
            </div>
          </div>
        </div>
        {p && (
          <div style={{ marginTop: 14 }}>
            <ActionButton className="btn btn-secondary" onClick={() => go("project", { id: p.key })}>
              Open project
            </ActionButton>
          </div>
        )}
      </div>
    );
  const cs = (isLive() ? liveCommentsOf(t) : commentsOf(t.id)).slice(-4);
  return (
    <>
      <div className="row" style={{ height: 46, padding: "0 16px", borderBottom: "1px solid var(--border)", gap: 8, flexShrink: 0 }}>
        <ActionButton className="ibtn ibtn-sm inbox-back" onClick={onBack} aria-label="Back">
          <Ic n="arrow-left" s={15} />
        </ActionButton>
        <span className="pdot" style={css({ "--c": pColor(p!) })} />
        <span className="muted" style={{ fontSize: 12.5 }}>
          {p?.name}
        </span>
        <span className="faint mono">{t.key}</span>
        <span className="sp" />
        <ActionButton className="btn btn-sm btn-secondary" onClick={() => openTask(t.id)}>
          <Ic n="panel-right-open" s={14} />
          Open task
        </ActionButton>
      </div>
      <div style={{ padding: "24px 28px", maxWidth: 720, width: "100%" }}>
        <h2 style={{ fontSize: "var(--fs-xl)", margin: "0 0 10px", fontWeight: 600, letterSpacing: "-.015em" }}>{t.title}</h2>
        <div className="row" style={{ flexWrap: "wrap", gap: 4, marginBottom: 18 }}>
          <CellStatus t={t} />
          <CellAssignee t={t} />
          <CellPrio t={t} />
          <CellDue t={t} />
        </div>
        <div className="eyebrow" style={{ marginBottom: 4 }}>
          Conversation
        </div>
        {cs.length ? cs.map((c) => <CommentItem key={c.id} c={c} />) : <p className="muted">{n.snippet}</p>}
        <div style={{ marginTop: 10 }}>
          <CommentBox t={t} id="inbox-reply" placeholder="Reply… use @ to mention" label="Reply" />
        </div>
      </div>
    </>
  );
}

/* ---------- What the agents need from you ---------- */

function AgentDetail({ n, onBack }: { n: Notif; onBack: () => void }) {
  const { items: threads } = useThreads();
  const { items: sessions } = useCodingSessions();
  const th = n.thread ? threads.find((t) => t.id === n.thread) : null;
  // A known coding turn must never be replaced by another session on the same task.
  const cs = sessions.find(
    (c) =>
      (n.codingSession ? c.id === n.codingSession : !n.codingRun && Boolean(n.task) && c.task === n.task) &&
      (c.status === "awaiting_approval" || n.type !== "approval"),
  );
  const t = n.task ? task(n.task) : null;
  const p = projOf(n);
  const linkedScope = n.codingRun && p && live.ws ? { workspaceId: live.ws.id, projectId: p.id } : undefined;
  const linkedRun = useCodingRun(linkedScope, n.codingRun ?? "").data;
  const agentApprovalScope =
    isLive() && staysUnread(n.type) && n.run && !n.codingRun && p && live.ws ? { workspaceId: live.ws.id, projectId: p.id } : undefined;
  const [agentApproval] = useReviewRunQueries(agentApprovalScope, agentApprovalScope && n.run && !n.read ? [n.run] : []);
  const rawPending = agentApproval?.data?.approvals?.filter((approval) => approval.status === "pending") ?? [];
  const matchedPending = n.approvalId ? rawPending.filter((approval) => approval.id === n.approvalId) : [];
  const pending = matchedPending.length > 0 ? matchedPending : rawPending;
  const changes = th?.messages.flatMap((m) => m.changes ?? []) ?? [];
  return (
    <>
      <div className="row" style={{ height: 46, padding: "0 16px", borderBottom: "1px solid var(--border)", gap: 8, flexShrink: 0 }}>
        <ActionButton className="ibtn ibtn-sm inbox-back" onClick={onBack} aria-label="Back">
          <Ic n="arrow-left" s={15} />
        </ActionButton>
        {p && (
          <>
            <span className="pdot" style={css({ "--c": pColor(p) })} />
            <span className="muted" style={{ fontSize: 12.5 }}>
              {p.name}
            </span>
          </>
        )}
        <span className="sp" />
        {isLive() && p && n.thread ? (
          <ActionButton
            className="btn btn-sm btn-secondary"
            onClick={() => {
              const search = new URLSearchParams({ thread: n.thread! });
              if (n.run && staysUnread(n.type)) search.set("focusRun", n.run);
              go("project", { id: p.key, tab: "conversation" }, { search: search.toString() });
            }}
          >
            <Ic n="message-square" s={14} />
            Open Project Chat
          </ActionButton>
        ) : th ? (
          <ActionButton className="btn btn-sm btn-secondary" onClick={() => go("chat", {}, { search: `thread=${th.id}` })}>
            <Ic n="message-square" s={14} />
            Open the conversation
          </ActionButton>
        ) : null}
        {cs && (
          <ActionButton className="btn btn-sm btn-secondary" onClick={() => openCodingFromInbox(cs.id, p?.key, linkedRun?.thread_id)}>
            <Ic n="code" s={14} />
            {p && linkedRun?.thread_id ? "Open Project Chat" : "Open the session"}
          </ActionButton>
        )}
        {n.type === "stale" && p && (
          <ActionButton className="btn btn-sm btn-secondary" onClick={() => go("project", { id: p.key, tab: "knowledge" }, { search: "view=coverage" })}>
            <Ic n="book-open" s={14} />
            Open coverage
          </ActionButton>
        )}
        {t && (
          <ActionButton className="btn btn-sm btn-ghost" onClick={() => openTask(t.id)}>
            <Ic n="panel-right-open" s={14} />
            Open task
          </ActionButton>
        )}
      </div>
      <div style={{ padding: "24px 28px", maxWidth: 760, width: "100%" }}>
        <div className="row" style={{ gap: 10, marginBottom: 6 }}>
          <NotifIcon n={n} />
          <div style={{ fontSize: 14 }}>
            <NotifText n={n} />
          </div>
        </div>
        <div className="faint" style={{ fontSize: 12, marginBottom: 16 }}>
          {ago(n.at)}
          {th && ` · in “${th.title}”`}
          {isLive() && staysUnread(n.type) && (n.snippet || n.text) && <p className="trunc">{cleanNotifText(n.snippet || n.text)}</p>}
        </div>
        {n.type === "limit" && (
          <LimitNotice
            said={n.snippet}
            resetsAt={th?.messages.findLast((m) => m.limit)?.limit?.resetsAt ?? null}
            whenReset={th?.messages.findLast((m) => m.limit)?.limit?.whenReset}
            onContinue={(w) => continueLimited({ thread: n.thread, project: n.project, run: n.run, notif: n.id }, w)}
          />
        )}
        {agentApprovalScope &&
          (n.read ? (
            <p className="muted" role="status">
              This change no longer needs approval.
            </p>
          ) : agentApproval?.data && pending.length > 0 ? (
            <RunApprovals run={{ ...agentApproval.data, approvals: pending }} scope={agentApprovalScope} />
          ) : (
            <p className="muted" role="status">
              {!agentApproval || agentApproval.isPending
                ? "Loading approval…"
                : agentApproval.isError
                  ? "This approval isn’t available."
                  : "This change no longer needs approval."}
            </p>
          ))}
        {th && n.type !== "limit" && !agentApprovalScope && (
          <>
            <div className="eyebrow" style={{ marginBottom: 2 }}>
              {n.type === "checkpoint" ? "The plan" : "Changes"}
            </div>
            {changes.length ? changes.map((c) => <ChangeCard key={c.id} ch={c} />) : <p className="muted">{n.snippet}</p>}
          </>
        )}
        {cs && t && (
          <div className="change">
            <div className="change-h">
              <Ic n="code" s={14} />
              <span className="muted">Code</span>
              <b style={{ fontWeight: 500 }}>
                {t.key} {t.title}
              </b>
            </div>
            <div className="change-b">
              <div className="muted" style={{ marginBottom: 4 }}>
                {who(cs.by)?.name} asked {toolName(cs.tool)}:
              </div>
              {cs.turns.at(-1)?.ask}
            </div>
            {cs.status === "awaiting_approval" ? (
              <div className="change-f">
                <span className="sp" />
                <ActionButton className="btn btn-sm btn-secondary" onClick={() => decideCoding(cs, false)}>
                  Reject
                </ActionButton>
                <ActionButton className="btn btn-sm btn-primary" onClick={() => decideCoding(cs, true)}>
                  <Ic n="check" s={13} />
                  Approve
                </ActionButton>
              </div>
            ) : (
              <div className="change-f">
                <span className="badge">{cs.status.replace(/_/g, " ")}</span>
              </div>
            )}
          </div>
        )}
        {!cs && n.codingRun && p && live.ws && <CodingDecision workspaceId={live.ws.id} projectId={p.id} runId={n.codingRun} />}
        {!th && !cs && !n.codingRun && !agentApprovalScope && (
          <div className="alert info">
            <Ic n={TYPE_IC[n.type] ?? "bell"} s={16} />
            <div>
              <CommentText text={n.snippet} />
              {t && (
                <div style={{ marginTop: 8 }}>
                  <ActionButton className="btn btn-sm btn-secondary" onClick={() => openTask(t.id)}>
                    Open {t.key}
                  </ActionButton>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </>
  );
}

function openCodingFromInbox(sessionId: string, projectKey?: string, threadId?: string | null) {
  if (projectKey && threadId) {
    go(
      "project",
      { id: projectKey, tab: "conversation" },
      {
        search: new URLSearchParams({ thread: threadId, coding: sessionId, panel: "changes" }).toString(),
      },
    );
  } else {
    go("codes", {}, { search: `session=${sessionId}` });
  }
}

/** A turn of Kai's a notification is about, as it is now: approve it to start, or accept its changes. */
function CodingDecision({ workspaceId, projectId, runId }: { workspaceId: string; projectId: string; runId: string }) {
  const oneAgent = useOneAgentAcp();
  const scope = { workspaceId, projectId };
  const run = useCodingRun(scope, runId);
  const decide = useDecideCoding(scope, run.data?.issue_key ?? "");
  const r = run.data;
  const projectKey = proj(projectId)?.key;
  if (run.isError) return <p className="muted">This coding turn isn't one you can see any more.</p>;
  if (!r) return <p className="muted">Loading the coding turn…</p>;
  const decision = (approve: boolean) => decide.mutate({ runId: r.id, decision: approve ? "approve" : "reject" });
  const waiting = r.status === "awaiting_approval" || r.status === "changes_ready";
  return (
    <div className="change" role="group" aria-label="Coding turn">
      <div className="change-h">
        <Ic n="code" s={14} />
        <span className="muted">Code</span>
        <b style={{ fontWeight: 500 }}>
          {r.issue_key} · turn {r.turn}
        </b>
        <span className="sp" />
        <ActionButton className="btn btn-sm btn-ghost" onClick={() => openCodingFromInbox(r.session_id, projectKey, r.thread_id)}>
          {projectKey && r.thread_id ? "Open Project Chat" : "Open the session"}
        </ActionButton>
      </div>
      {r.note && <div className="change-b">{r.note}</div>}
      {r.status === "changes_ready" && r.files_changed.length > 0 && (
        <div className="change-b mono" style={{ fontSize: 12, display: "flex", flexDirection: "column", gap: 2 }}>
          {r.files_changed.map((f) => (
            <span key={String(f.path)} className="row" style={{ gap: 8 }}>
              <span className="trunc grow">{String(f.path)}</span>
              <span style={{ color: "var(--green)" }}>+{String(f.added ?? 0)}</span>
              <span style={{ color: "var(--red)" }}>-{String(f.removed ?? 0)}</span>
            </span>
          ))}
        </div>
      )}
      {r.status === "changes_ready" && (r.ci_sensitive ?? []).length > 0 && <CiSensitiveNote files={r.ci_sensitive ?? []} />}
      <div className="change-f">
        {!waiting && <span className="badge">{r.status.replace(/_/g, " ")}</span>}
        <span className="sp" />
        {waiting && r.can_decide && (
          <>
            <ActionButton className="btn btn-sm btn-secondary" disabled={decide.isPending} onClick={() => decision(false)}>
              {r.status === "changes_ready" ? "Discard" : "Reject"}
            </ActionButton>
            <ActionButton className="btn btn-sm btn-primary" disabled={decide.isPending} onClick={() => decision(true)}>
              <Ic n="check" s={13} />
              {r.status === "changes_ready" ? "Accept and push" : oneAgent ? "Approve and start Agent" : "Approve and start Kai"}
            </ActionButton>
          </>
        )}
      </div>
    </div>
  );
}

const PEOPLE: NotifType[] = ["mention", "assign", "comment"];
const TABS: [string, string, NotifType[] | null][] = [
  ["all", "All", null],
  ["needs", "Needs you", ["approval", "checkpoint", "limit"]],
  ["mentions", "Mentions", PEOPLE],
  ["updates", "Updates", ["finding", "decided", "update", "stale", "coding"]],
];
const ALL_TYPES = TABS.flatMap(([, , ts]) => ts ?? []);
// Approvals and plans stay unread until decided.
const staysUnread = (t: NotifType) => t === "approval" || t === "checkpoint";
const typesOf = (k: string) => TABS.find(([id]) => id === k)?.[2] ?? null;
// Notifications' old ?tab= values (approval, finding, …) open the tab that holds them.
const tabOf = (k: string | null) => (k && TABS.find(([id, , ts]) => id === k || ts?.includes(k as NotifType))?.[0]) || "all";
const qs = (n: string | null, tab: string) => [n && `n=${n}`, tab !== "all" && `tab=${tab}`].filter(Boolean).join("&");

export function Inbox() {
  const { items: notifs } = useNotifs();
  const { search } = useRoute();
  const tab = tabOf(search.get("tab") || S.ui.inboxCat);
  const all = notifs.slice().sort((a, b) => b.at - a.at);
  const inTab = (n: Notif, k: string) => (typesOf(k)?.includes(n.type) ?? true) && (k !== "needs" || !n.read);
  const count = (k: string) => all.filter((n) => !n.read && inTab(n, k)).length;
  const unread = count("all");
  let ns = all.filter((n) => inTab(n, tab));
  if (S.ui.inboxUnread) ns = ns.filter((n) => !n.read);
  const autoPin = useRef<string | null>(null);
  const selId = search.get("n") || S.ui.inboxSel;
  const selRaw = notifs.find((n) => n.id === selId) || null;
  // An explicit pick survives a tab switch; a row the auto-preview pinned does not,
  // so a mention previewed in All can't linger beside the Needs you rows.
  const sel = selRaw && (search.get("n") || autoPin.current !== selRaw.id || inTab(selRaw, tab)) ? selRaw : null;
  // Desktop always shows something: the explicit pick, else the first row. Mobile still
  // waits for a tap, so the list isn't covered.
  const shown = sel ?? ns[0] ?? null;
  const shownId = shown?.id ?? null;
  // The auto-preview on desktop behaves like a click on the first row: it pins the
  // row as the selection, then marks it read — so under the Unread filter the detail
  // stays put when the row leaves `ns` instead of cascading through every unread.
  // Mobile's hidden fallback is untouched, and approvals/checkpoints stay unread.
  useEffect(() => {
    if (!sel && shown && window.matchMedia("(min-width: 901px)").matches) {
      S.ui.inboxSel = shown.id;
      autoPin.current = shown.id;
      if (!shown.read && !staysUnread(shown.type)) markRead(shown);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sel, shownId]);
  const select = (id: string) => {
    S.ui.inboxSel = id;
    const n = notifs.find((x) => x.id === id);
    if (n && !n.read && !staysUnread(n.type)) markRead(n);
    go("inbox", {}, { replace: true, search: qs(id, tab) });
  };
  const openTab = (k: string) => ((S.ui.inboxCat = k), go("inbox", {}, { replace: true, search: qs(sel?.id ?? null, k) }));
  const onBack = () => ((S.ui.inboxSel = null), go("inbox", {}, { replace: true, search: qs(null, tab) }));
  const buckets: Record<string, Notif[]> = {};
  ns.forEach((n) => (buckets[dayBucket(n.at)] ||= []).push(n));
  return (
    <div className="page flush">
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0,440px) minmax(0,1fr)", flex: 1, minHeight: 0 }} className="inbox-grid">
        <style>{`@media(min-width:901px){.inbox-back{display:none!important}}@media(max-width:900px){.inbox-grid{grid-template-columns:minmax(0,1fr)!important}.inbox-prev{display:${sel ? "flex" : "none"}!important;position:fixed;inset:0;z-index:48;background:var(--surface)}}`}</style>
        <div style={{ borderRight: "1px solid var(--border)", display: "flex", flexDirection: "column", minHeight: 0 }}>
          <div style={{ padding: "18px var(--gutter) 0" }} className="row">
            <h1 className="row" style={{ fontSize: "var(--fs-xl)", margin: 0, fontWeight: 600, letterSpacing: "-.015em", gap: 10 }}>
              Inbox {unread > 0 && <span className="badge accent">{unread}</span>}
            </h1>
            <span className="sp" />
            <div className="seg">
              {(
                [
                  [false, "All"],
                  [true, "Unread"],
                ] as const
              ).map(([k, n]) => (
                <button key={n} className={S.ui.inboxUnread === k ? "on" : ""} onClick={() => ((S.ui.inboxUnread = k), render())}>
                  {n}
                </button>
              ))}
            </div>
            <ActionButton
              className="ibtn ibtn-sm"
              onClick={() => markAllRead((typesOf(tab) ?? ALL_TYPES).filter((t) => !staysUnread(t)))}
              data-tip="Mark all as read (approvals stay until decided)"
              aria-label="Mark all as read"
            >
              <Ic n="check-check" s={15} />
            </ActionButton>
            <ActionButton
              className="ibtn ibtn-sm"
              onClick={() => go("settings", { sec: "notif-email" })}
              data-tip="Notification preferences"
              aria-label="Notification preferences"
            >
              <Ic n="settings-2" s={15} />
            </ActionButton>
          </div>
          <div className="tabs inbox-tabs" role="tablist" aria-label="Inbox categories" onKeyDown={tabKeys}>
            {TABS.map(([key, label]) => (
              <button
                key={key}
                id={`inbox-tab-${key}`}
                type="button"
                role="tab"
                aria-selected={tab === key}
                aria-controls="inbox-list"
                className={`tab ${tab === key ? "on" : ""}`}
                tabIndex={tab === key ? 0 : -1}
                onClick={() => openTab(key)}
              >
                {label}
                {count(key) > 0 && <span className="cnt">{count(key)}</span>}
              </button>
            ))}
          </div>
          <div className="inbox-list" id="inbox-list" role="tabpanel" aria-labelledby={`inbox-tab-${tab}`}>
            {ns.length ? (
              Object.entries(buckets).map(([b, list]) => (
                <div key={b}>
                  <div className="day-h" style={{ padding: "10px var(--gutter) 4px" }}>
                    {b}
                  </div>
                  {list.map((n) => (
                    <Item key={n.id} n={n} on={shown?.id === n.id} select={select} />
                  ))}
                </div>
              ))
            ) : (
              <Empty
                icon="inbox"
                title={S.ui.inboxUnread ? "No unread notifications" : tab === "needs" ? "No pending decisions" : "All caught up"}
                text=""
                cls="sm"
              >
                {S.ui.inboxUnread && (
                  <ActionButton className="btn btn-secondary btn-sm" onClick={() => ((S.ui.inboxUnread = false), render())}>
                    Show all
                  </ActionButton>
                )}
              </Empty>
            )}
          </div>
        </div>
        <div className="inbox-prev" style={{ display: "flex", flexDirection: "column", minHeight: 0, overflowY: "auto" }}>
          {shown ? (
            PEOPLE.includes(shown.type) ? (
              <TaskPreview n={shown} onBack={onBack} />
            ) : (
              <AgentDetail n={shown} onBack={onBack} />
            )
          ) : (
            <SelectPrompt icon="mail-open" title="Select a notification" text="Choose an item to view details." />
          )}
        </div>
      </div>
    </div>
  );
}
