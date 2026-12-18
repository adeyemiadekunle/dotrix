// Primary workspace Chat screen: supports project-scoped conversations with a project selector
// and docked work panel, while keeping legacy cross-project conversations readable.
import { useEffect, useState } from "react";
import { ActionButton } from "@kunl/ui/components/action-button";
import { SelectField } from "@kunl/ui/components/select";

import { useWorkspaceThreads } from "@/lib/agent";
import { useCodingSessions, type CodingSession } from "@/lib/coding";
import { useCrossConversations } from "@/lib/conversations";
import { allowed } from "../core/can";
import { Ic } from "../core/icons";
import { newProject } from "../core/more";
import { go, useRoute } from "../core/nav";
import { ago } from "../core/utils";
import { useProjects } from "../data/lists";
import { isLive, live } from "../data/live";
import { D, S, proj, projByKey, render } from "../data/store";
import { ConversationView, DemoConversation, ProjectConversation } from "../features/chat";
import { ProjectRepositoryDialog } from "../features/repositories";
import { Pending, SessionTabs, copyText } from "../shared/conversation";
import { Empty } from "../ui/helpers";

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
  const { items: allProjects } = useProjects();
  const activeProjects = allProjects.filter((p) => p.status !== "complete");
  const projects = activeProjects.length ? activeProjects : allProjects;
  const [repoDialog, setRepoDialog] = useState<{ projectId: string; workspaceId: string; hint: string } | null>(null);
  const projectKey = search.get("project");
  const across = search.get("across") === "1";
  const threadId = search.get("thread");
  const q = S.ui.chatQ.toLowerCase();
  const { rows, loaded, failed, retry } = useRows(ws);
  const allSessions = useCodingSessions(ws).data ?? [];
  const row = rows.find((r) => r.id === threadId);

  // Legacy cross-project / workspace-wide threads (with or without across=1, e.g. from Inbox links) stay readable in SessionTabs.
  const isLegacyThread = Boolean(threadId && !projectKey && (across || (row && !row.projectId) || (loaded && !row)));
  if (threadId && !projectKey && !across && !loaded && !row && isLive()) {
    return (
      <div className="page">
        <Pending text="Loading the conversation…" loading />
      </div>
    );
  }
  if (isLegacyThread && threadId) {
    const thread = row || across ? { id: threadId, projectId: row ? row.projectId : null, title: row?.title ?? "" } : null;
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
          {!isLive() ? (
            <DemoConversation key={threadId} id={threadId} />
          ) : thread ? (
            <ConversationView key={thread.id} id={thread.id} projectId={thread.projectId} readOnly />
          ) : failed ? (
            <Pending text="The conversation couldn't be loaded." onRetry={retry} />
          ) : (
            <Pending text={loaded ? MISSING_THREAD : "Loading the conversation…"} loading={!loaded} />
          )}
        </section>
      </div>
    );
  }

  const targetKey = projectKey ?? row?.projectKey ?? null;
  const activeProject = (targetKey ? (projByKey(targetKey) ?? projects.find((p) => p.key === targetKey || p.id === targetKey)) : undefined) ?? projects[0];

  if (!activeProject) {
    return (
      <div className="page">
        <h1 className="sr-only">Chat</h1>
        <Empty icon="messages-square" title="Start a project to chat" text="Create a project to plan, discuss, and build with Agent.">
          {allowed("projects:manage") && (
            <ActionButton className="btn btn-primary btn-sm" onClick={newProject}>
              <Ic n="plus" s={14} />
              New project
            </ActionButton>
          )}
        </Empty>
      </div>
    );
  }

  const workspaceId = isLive() && allowed("projects:manage") ? live.ws?.id : undefined;
  const openRepository = workspaceId ? (hint = "") => setRepoDialog({ projectId: activeProject.id, workspaceId, hint }) : undefined;
  const projectPicker = (
    <div className="row" style={{ gap: 4 }}>
      <SelectField
        aria-label="Project"
        size="sm"
        style={{ width: "auto", minWidth: 140, maxWidth: 220 }}
        value={activeProject.key}
        onValueChange={(nextKey) => {
          if (nextKey && nextKey !== activeProject.key) {
            go("chat", {}, { search: `project=${encodeURIComponent(nextKey)}` });
          }
        }}
        options={projects.map((p) => ({ value: p.key, label: p.name }))}
      />
      <ActionButton
        className="ibtn ibtn-sm"
        onClick={() => go("project", { id: activeProject.key, tab: "overview" })}
        data-tip={`Open ${activeProject.name}`}
        aria-label={`Open ${activeProject.name}`}
      >
        <Ic n="arrow-up-right" s={14} />
      </ActionButton>
    </div>
  );

  return (
    <div className="page flush">
      <h1 className="sr-only">Chat</h1>
      {workspaceId && repoDialog?.projectId === activeProject.id && (
        <ProjectRepositoryDialog
          key={`repo-${activeProject.id}`}
          project={activeProject}
          workspaceId={workspaceId}
          hint={repoDialog.hint}
          onClose={() => setRepoDialog(null)}
        />
      )}
      <ProjectConversation
        key={activeProject.id}
        p={activeProject}
        projectPicker={projectPicker}
        onRepositoryLink={!activeProject.repo ? openRepository : undefined}
      />
    </div>
  );
}
