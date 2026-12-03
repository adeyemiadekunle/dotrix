// dotrix's workspace Chat: conversations grouped by project (and "General"),
// a new chat with project, agent, and model; replies with what the agent did
// and the changes it proposes; and embedded coding run cards linked to Code.
// URL: ?thread=ID&project=KEY (or &across=1), ?project=KEY (new chat), ?q=, ?agent=. Older ?session= and ?tab=coding links open in Codes.
import { useEffect, useMemo, useState } from "react";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { SelectField } from "@dotrix/ui/components/select";

import {
  WORK_MODES,
  modelName,
  useChatRuntimeOptions,
  useModels,
  useSendMessage,
  useWorkspaceThreads,
  type AgentId,
  type ApprovalMode,
  type ChatRuntime,
  type WorkMode,
} from "@/lib/agent";
import { useCodingSessions, type CodingSession } from "@/lib/coding";
import { useCrossConversations, useSendCross } from "@/lib/conversations";
import { defaultApproval } from "../core/can";
import { Ic } from "../core/icons";
import { go, useRoute } from "../core/nav";
import { ago, greeting } from "../core/utils";
import { useProjects } from "../data/lists";
import { isLive, live } from "../data/live";
import { D, S, canSee, me, proj, projByKey, render } from "../data/store";
import { ConversationComposer, ConversationView, DemoConversation } from "../features/chat";
import { SAMPLE_COMPOSER_MODELS } from "../features/coding";
import { Pending, SessionTabs, copyText } from "../shared/conversation";
import { PIcon } from "../ui/helpers";

const WAITING: CodingSession["status"][] = ["awaiting_approval", "changes_ready"];
const MISSING_THREAD = "This conversation isn't here: it was deleted, or isn't one you can see.";
const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());
const wsId = () => live.ws?.id;

const SUGGESTIONS = [
  ["sparkles", "Summarise the project"],
  ["history", "What changed since yesterday?"],
  ["compass", "What should we build next?"],
  ["list-tree", "Turn the requirements into stories"],
];
const ACROSS = [
  ["sparkles", "Help me explore an idea"],
  ["message-circle", "Help me think through a question"],
];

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

function NewChat({
  projectKey,
  across,
  q,
  agent0,
  mode0,
}: {
  projectKey: string | null;
  across: boolean;
  q: string;
  agent0: string | null;
  mode0: string | null;
}) {
  const ws = wsId();
  const ps = useProjects().items.filter((p) => canSee(p) && (p.status !== "complete" || p.key === projectKey));
  const [pid, setPid] = useState<string>(across ? "" : (projByKey(projectKey ?? "")?.id ?? ""));
  const [agent, setAgent] = useState(agent0 ?? "auto");
  const models = useModels(ws).data ?? [];
  const [chosen, setModel] = useState<string | null>(null);
  const [mode, setMode] = useState<WorkMode>(mode0 === "plan" ? "plan" : "discuss");
  const [chosenRuntime, setRuntime] = useState<ChatRuntime | null>(null);
  const [approval, setApproval] = useState<ApprovalMode>(defaultApproval());
  const scope = useMemo(() => (ws && pid ? { workspaceId: ws, projectId: pid } : undefined), [ws, pid]);
  const runtimeOptions = useChatRuntimeOptions(scope).data;
  const fxModels = models.filter((m) => m.source === "personal" && runtimeOptions?.fx_providers.includes(m.provider));
  const runtime: ChatRuntime = !pid ? "deepagents" : (chosenRuntime ?? (runtimeOptions?.fx_available && fxModels.length > 0 ? "fx" : "deepagents"));
  const availableModels = runtime === "fx" ? fxModels : models;
  const liveChat = isLive();
  const modelOptions = liveChat
    ? availableModels.map((item): [string, string] => [item.id, modelName(item.id, item.name)])
    : SAMPLE_COMPOSER_MODELS.map((id): [string, string] => [id, modelName(id)]);
  const model = modelOptions.find(([id]) => id === chosen)?.[0] ?? modelOptions[0]?.[0] ?? "";
  const unavailable = runtime === "fx" && !model;
  const send = useSendMessage(scope);
  const sendCross = useSendCross(ws);
  const start = (text: string, a: string) => {
    if (!liveChat) return;
    const body = { agent: a as AgentId, model: model || null };
    const started = pid
      ? send
          .mutateAsync({ message: text, threadId: null, ...body, workMode: mode, approvalMode: approval, chatRuntime: runtime })
          .then((run) => `thread=${run.thread_id}&project=${proj(pid)?.key}`)
      : sendCross.mutateAsync({ message: text, thread_id: null, project_ids: [], ...body }).then((run) => `thread=${run.thread_id}&across=1`);
    started.then(open, () => {});
  };
  const sugg = pid ? SUGGESTIONS : ACROSS;
  return (
    <div className="conv new-conversation">
      <div className="ns">
        <div className="ns-mid">
          <h2 className="ns-title">
            {greeting()}, {me()?.name.split(" ")[0]}
          </h2>
          <div className="ns-source">
            <div className="ns-field">
              <SelectField
                aria-label="Chat context"
                className="w-full"
                value={pid}
                onValueChange={(value) => {
                  setPid(value);
                  if (!value) setRuntime(null);
                }}
                options={[
                  { value: "", label: "General", icon: <Ic n="layers" s={14} /> },
                  ...ps.map((p) => ({
                    value: p.id,
                    label: p.name,
                    icon: <PIcon p={p} s={14} />,
                  })),
                ]}
              />
            </div>
          </div>
        </div>
        <div className="ns-bottom">
          <Suggestions
            className="mb-3 justify-center"
            items={sugg.map(([i, s]) => ({
              key: s!,
              value: s!,
              content: (
                <>
                  <Ic n={i!} s={13} />
                  {s}
                </>
              ),
            }))}
            onSelect={(value) => start(value, agent)}
            disabled={unavailable}
          />
          <ConversationComposer
            key={q}
            placeholder={pid ? `Ask anything about ${ps.find((p) => p.id === pid)?.name ?? "this project"}` : "Ask Nova anything"}
            agent={agent}
            setAgent={setAgent}
            model={model}
            setModel={setModel}
            models={modelOptions}
            context={pid}
            contexts={[...ps.map((p): [string, string] => [p.id, p.name]), ["", "General"]]}
            setContext={(value) => {
              setPid(value);
              if (!value) setRuntime(null);
            }}
            mode={mode}
            setMode={setMode}
            modeOptions={WORK_MODES}
            runtime={pid && runtimeOptions?.fx_available ? runtime : undefined}
            setRuntime={pid && runtimeOptions?.fx_available ? setRuntime : undefined}
            disabled={unavailable}
            approval={approval}
            setApproval={setApproval}
            onSend={start}
            autoFocus={Boolean(q)}
            draftOnly={!liveChat}
            initial={q}
          />
          {unavailable && <p role="alert">Connect a compatible personal model in settings to use fx.</p>}
          {!liveChat && (
            <p className="ns-sample-note faint">
              Sample preview · <a href="/login">Sign in to work with Nova.</a>
            </p>
          )}
        </div>
      </div>
    </div>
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
  const projectKey = search.get("project");
  const across = search.get("across") === "1";
  const threadId = search.get("thread");
  const q = S.ui.chatQ.toLowerCase();
  const { rows, loaded, failed, retry } = useRows(ws);
  const allSessions = useCodingSessions(ws).data ?? [];
  const row = rows.find((r) => r.id === threadId);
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
        onNew={() => open("new=1")}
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
            <ConversationView key={thread.id} id={thread.id} projectId={thread.projectId} syncCodingUrl />
          ) : failed ? (
            <Pending text="The conversation couldn't be loaded." onRetry={retry} />
          ) : (
            <Pending text={loaded ? MISSING_THREAD : "Loading the conversation…"} loading={!loaded} />
          )
        ) : (
          <NewChat
            key={`${projectKey}-${across}-${search.get("q")}`}
            projectKey={projectKey}
            across={across}
            q={search.get("q") ?? ""}
            agent0={search.get("agent")}
            mode0={search.get("mode")}
          />
        )}
      </section>
    </div>
  );
}
