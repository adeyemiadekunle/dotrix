// Legacy Chat links: project threads open in project Chat, while general threads remain readable.
import { useEffect } from "react";
import { ActionButton } from "@dotrix/ui/components/action-button";

import { useWorkspaceThreads } from "@/lib/agent";
import { useCodingSessions, type CodingSession } from "@/lib/coding";
import { useCrossConversations } from "@/lib/conversations";
import { useOneAgentAcp } from "../core/features";
import { go, useRoute } from "../core/nav";
import { ago } from "../core/utils";
import { isLive, live } from "../data/live";
import { D, S, proj, projByKey, render } from "../data/store";
import { ConversationView, DemoConversation } from "../features/chat";
import { Pending, SessionTabs, copyText } from "../shared/conversation";

const WAITING: CodingSession["status"][] = ["awaiting_approval", "changes_ready"];
const MISSING_THREAD = "This conversation isn't here: it was deleted, or isn't one you can see.";
const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());
const wsId = () => live.ws?.id;

function open(search: string) {
  go("chat", {}, { search });
}

interface Row {
  id: string;
  title: string;
  at: number;
  projectId: string | null;
  projectKey: string | null;
  projectKeys: string[];
  waiting: boolean;
}

function useRows(ws: string | undefined) {
  const own = useWorkspaceThreads(isLive() ? ws : undefined);
  const cross = useCrossConversations(isLive() ? ws : undefined);
  const rows: Row[] = !isLive()
    ? D().threads.map((thread) => ({
        id: thread.id,
        title: thread.title,
        at: thread.at,
        projectId: thread.project,
        projectKey: thread.project ? (proj(thread.project)?.key ?? null) : null,
        projectKeys: (thread.projects ?? []).flatMap((id) => proj(id)?.key ?? []),
        waiting: thread.messages.some((message) => message.changes?.some((change) => change.status === "pending")),
      }))
    : [
        ...(own.data ?? []).map((t) => ({
          id: t.thread_id,
          title: t.title,
          at: ms(t.updated_at),
          projectId: t.project_id,
          projectKey: t.project_key,
          projectKeys: [],
          waiting: t.waiting,
        })),
        ...(cross.data ?? []).map((c) => ({
          id: c.thread_id,
          title: c.title,
          at: ms(c.updated_at),
          projectId: null,
          projectKey: null,
          projectKeys: c.project_keys,
          waiting: false,
        })),
      ];
  return {
    rows,
    loaded: !isLive() || (own.isFetched && cross.isFetched),
    failed: isLive() && (own.isError || cross.isError),
    retry: () => {
      void own.refetch();
      void cross.refetch();
    },
  };
}

const threadSearch = (r: Pick<Row, "id" | "projectKey">) => (r.projectKey ? `thread=${r.id}&project=${r.projectKey}` : `thread=${r.id}&across=1`);

function ThreadRow({ row, on, onPick }: { row: Row; on: boolean; onPick: () => void }) {
  return (
    <ActionButton
      className={`sitem ${on ? "on" : ""}`}
      style={{ height: "auto", padding: "6px 8px", alignItems: "flex-start" }}
      aria-label={`${row.title} · ${ago(row.at)}`}
      onClick={() => {
        onPick();
        open(threadSearch(row));
      }}
    >
      <span style={{ flex: 1, minWidth: 0, textAlign: "left" }}>
        <span className="trunc" style={{ display: "block", fontWeight: on ? 500 : 400 }}>
          {row.title}
        </span>
        <span className="faint" style={{ fontSize: 11.5 }}>
          {row.projectId ? `${proj(row.projectId)?.name ?? row.projectKey} · ` : row.projectKeys.length > 0 && `${row.projectKeys.join(", ")} · `}
          {ago(row.at)}
        </span>
      </span>
      {row.waiting && <span className="sdot" style={{ background: "var(--amber)", marginTop: 6 }} aria-label="Waiting for a decision" />}
    </ActionButton>
  );
}

/** Older links to a coding session or a new one (`?session=`, `?tab=coding`) open in Codes. */
function ToCoding({ search }: { search: URLSearchParams }) {
  const query = new URLSearchParams(search);
  if (query.get("tab") === "coding") {
    query.delete("tab");
    if (!query.has("session")) query.set("new", "1");
  }
  const to = query.toString();
  useEffect(() => go("codes", {}, { search: to, replace: true }), [to]);
  return null;
}

export function Chat() {
  const { search } = useRoute();
  if (search.has("session") || search.get("tab") === "coding") return <ToCoding search={search} />;
  return <Conversations search={search} />;
}

function Conversations({ search }: { search: URLSearchParams }) {
  const ws = wsId();
  const oneAgent = useOneAgentAcp();
  const projectKey = search.get("project");
  const across = search.get("across") === "1";
  const threadId = search.get("thread");
  const q = S.ui.chatQ.toLowerCase();
  const { rows, loaded, failed, retry } = useRows(ws);
  const allSessions = useCodingSessions(ws).data ?? [];
  const row = rows.find((r) => r.id === threadId);
  const projectTarget = row?.projectKey ?? (projectKey && projByKey(projectKey)?.key) ?? null;
  const projectQuery = new URLSearchParams(search);
  projectQuery.delete("project");
  projectQuery.delete("new");
  projectQuery.delete("across");
  const targetSearch = projectQuery.toString();
  useEffect(() => {
    if (projectTarget) go("project", { id: projectTarget }, { search: targetSearch, replace: true });
  }, [projectTarget, targetSearch]);
  if (projectTarget) return null;

  // A conversation just started isn't listed yet: its address says where it is.
  const thread =
    threadId && (row || across || projectKey)
      ? { id: threadId, projectId: row ? row.projectId : across ? null : (projByKey(projectKey!)?.id ?? null), title: row?.title ?? "" }
      : null;
  // Conversations waiting on a decision, Kai's in them included.
  const waitingIn = new Set(allSessions.filter((c) => c.thread_id && WAITING.includes(c.status)).map((c) => c.thread_id));
  const threads = rows.map((r) => (waitingIn.has(r.id) ? { ...r, waiting: true } : r)).sort((a, b) => b.at - a.at);
  const matches = threads.filter((r) => !q || r.title.toLowerCase().includes(q));
  return (
    <div className="page flush session-page">
      <SessionTabs
        area="chat"
        activeId={threadId}
        tabs={threads.map((r) => ({ id: r.id, title: r.title, waiting: r.waiting, onSelect: () => open(threadSearch(r)) }))}
        copyLink={() => copyText(location.href)}
        query={S.ui.chatQ}
        setQuery={(next) => ((S.ui.chatQ = next), render())}
      >
        {(close) => (
          <nav className="chat-list" aria-label="Conversations">
            {matches.length ? (
              matches.map((t) => <ThreadRow key={t.id} row={t} on={threadId === t.id} onPick={close} />)
            ) : (
              <p className="session-list-empty">{q ? "No conversation matches." : loaded ? "No conversations yet" : "Loading…"}</p>
            )}
          </nav>
        )}
      </SessionTabs>
      <section className="chat-main">
        {!isLive() && threadId ? (
          <DemoConversation key={threadId} id={threadId} />
        ) : threadId ? (
          thread ? (
            <ConversationView key={thread.id} id={thread.id} projectId={thread.projectId} readOnly />
          ) : failed ? (
            <Pending text="The conversation couldn't be loaded." onRetry={retry} />
          ) : (
            <Pending text={loaded ? MISSING_THREAD : "Loading the conversation…"} loading={!loaded} />
          )
        ) : (
          <Pending
            text={oneAgent ? "Past conversations. Open a project to start a chat." : "Past conversations. Open a project to brief Nova."}
            back={["Open projects", () => go("projects")]}
          />
        )}
      </section>
    </div>
  );
}
