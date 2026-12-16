import { useCodingSessions } from "@/lib/coding";
import { usePrivateCodingSessions } from "@/lib/privateCoding";

import { Ic } from "../core/icons";
import { go, useRoute } from "../core/nav";
import { isLive, live } from "../data/live";
import { D, demoRuntime } from "../data/store";
import { openCoding } from "../features/coding";

export function CodeSidebarNav({ collapsed, unreadInbox, onNavigate }: { collapsed: boolean; unreadInbox: number; onNavigate: () => void }) {
  const { search } = useRoute();
  const wsId = isLive() ? live.ws?.id : undefined;
  const userId = isLive() ? D().me : undefined;
  const sessionId = search.get("session");
  const privateId = search.get("private");
  const isNew = search.get("new") === "1";

  const sessionsQ = useCodingSessions(wsId);
  const privateQ = usePrivateCodingSessions(userId, wsId);
  const projectSessions = (isLive() ? (sessionsQ.data ?? []) : (demoRuntime()?.codingSessions(D()) ?? [])).filter(
    (s) => !s.archived || s.session_id === sessionId,
  );
  const privateSessions = isLive() ? (privateQ.data ?? []) : [];

  const openSession = (query: string) => {
    openCoding(query);
    onNavigate();
  };

  return (
    <>
      <button
        type="button"
        className={`sitem ${isNew ? "on" : ""}`}
        onClick={() => (isLive() ? openSession("new=1") : (go("codes"), onNavigate()))}
        data-tip={collapsed ? "New session" : undefined}
        data-tip-pos="right"
        aria-label={collapsed ? "New session" : undefined}
      >
        <Ic n="plus" s={16} />
        <span className="trunc">New session</span>
      </button>
      <button
        type="button"
        className="sitem"
        onClick={() => {
          go("inbox");
          onNavigate();
        }}
        data-tip={collapsed ? "Inbox" : undefined}
        data-tip-pos="right"
        aria-label={collapsed ? "Inbox" : undefined}
      >
        <Ic n="inbox" s={16} />
        <span className="trunc">Inbox</span>
        {unreadInbox ? <span className="ct dotc">{unreadInbox}</span> : null}
      </button>

      {!collapsed && (
        <div className="sgroup">
          <div className="sgroup-h">
            <span>Sessions</span>
          </div>
          {privateSessions.map((p) => {
            const active = privateId === p.session_id;
            return (
              <button
                key={p.session_id}
                type="button"
                className={`sitem ${active ? "on" : ""}`}
                aria-current={active ? "page" : undefined}
                onClick={() => openSession(`private=${p.session_id}`)}
              >
                <Ic n="terminal" s={15} />
                <span className="trunc">{p.title || `Repo #${p.github_repo_id}`}</span>
                <span className="ct">Private</span>
              </button>
            );
          })}
          {projectSessions.map((s) => {
            const active = sessionId === s.session_id;
            const waiting = s.status === "awaiting_approval" || s.status === "changes_ready";
            return (
              <button
                key={s.session_id}
                type="button"
                className={`sitem ${active ? "on" : ""}`}
                aria-current={active ? "page" : undefined}
                onClick={() => openSession(`session=${s.session_id}`)}
              >
                <Ic n="git-branch" s={15} />
                <span className="trunc">{s.title || s.issue_key || s.session_id.slice(0, 8)}</span>
                {waiting && <span className="ct dotc">!</span>}
              </button>
            );
          })}
          {privateSessions.length === 0 && projectSessions.length === 0 && (
            <p className="faint" style={{ fontSize: 12, padding: "4px 10px", margin: 0 }}>
              No sessions yet
            </p>
          )}
        </div>
      )}
    </>
  );
}
