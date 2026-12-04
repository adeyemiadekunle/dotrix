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
import { useCodingSessions } from "@/lib/coding";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useMemo, useState } from "react";

import { defaultApproval } from "../../../core/can";
import { Ic } from "../../../core/icons";
import { go, useRoute } from "../../../core/nav";
import { isLive, live } from "../../../data/live";
import { D } from "../../../data/store";
import type { Project } from "../../../data/types";
import { Pending } from "../../../shared/conversation";
import { EmbeddedCodingRunCard, InlineCodingLauncher, SAMPLE_COMPOSER_MODELS } from "../../coding";
import { ConversationComposer, ConversationView, DemoConversation } from "./ConversationView";

const PROJECT_SUGGESTIONS = [
  ["sparkles", "Summarise the project"],
  ["history", "What changed since yesterday?"],
  ["compass", "What should we build next?"],
  ["list-tree", "Turn the requirements into stories"],
];

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : 0);

/** Primary conversation view inside a project (`Conversation` tab), embedding Kai coding runs inline. */
export function ProjectConversation({ p }: { p: Project }) {
  const { search } = useRoute();
  const ws = live.ws?.id;
  const liveMode = isLive();
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: p.id } : undefined), [ws, p.id]);

  const ownThreads = useWorkspaceThreads(liveMode ? ws : undefined);
  const projectThreads = useMemo(
    () =>
      (ownThreads.data ?? [])
        .filter((t) => t.project_id === p.id)
        .slice()
        .sort((a, b) => ms(b.updated_at) - ms(a.updated_at)),
    [ownThreads.data, p.id],
  );
  const demoThreads = useMemo(
    () =>
      !liveMode
        ? D()
            .threads.filter((t) => t.project === p.id)
            .slice()
            .sort((a, b) => b.at - a.at)
        : [],
    [liveMode, p.id],
  );

  const urlThread = search.get("thread");
  const isNewDraft = urlThread === "new";
  const defaultThreadId = liveMode ? (projectThreads[0]?.thread_id ?? null) : (demoThreads[0]?.id ?? null);
  const [pinnedSelection, setPinnedSelection] = useState<{ projectId: string; threadId: string } | null>(null);
  const pinnedThreadId = pinnedSelection?.projectId === p.id ? pinnedSelection.threadId : null;
  const validPinnedThreadId =
    pinnedThreadId && (liveMode ? projectThreads.some((t) => t.thread_id === pinnedThreadId) : demoThreads.some((t) => t.id === pinnedThreadId))
      ? pinnedThreadId
      : null;

  useEffect(() => {
    if (urlThread || validPinnedThreadId || !defaultThreadId) return;
    setPinnedSelection({ projectId: p.id, threadId: defaultThreadId });
  }, [p.id, urlThread, validPinnedThreadId, defaultThreadId]);

  const activeThreadId = isNewDraft ? null : (urlThread ?? validPinnedThreadId ?? defaultThreadId);

  const codingSessionsData = useCodingSessions(ws, liveMode).data;
  const projectSessions = useMemo(
    () => (codingSessionsData ?? []).filter((c) => c.project_id === p.id).sort((a, b) => ms(b.updated_at) - ms(a.updated_at)),
    [codingSessionsData, p.id],
  );
  // Sessions without a thread (or attached to a different thread) stay discoverable outside the current thread.
  const otherSessions = useMemo(() => projectSessions.filter((c) => !activeThreadId || c.thread_id !== activeThreadId), [projectSessions, activeThreadId]);

  const [mode, setMode] = useState<WorkMode>("discuss");
  const [approval, setApproval] = useState<ApprovalMode>(defaultApproval());
  const [chosenModel, setModel] = useState<string | null>(null);
  const [chosenRuntime, setRuntime] = useState<ChatRuntime | null>(null);

  const models = useModels(liveMode ? ws : undefined).data ?? [];
  const runtimeOptions = useChatRuntimeOptions(liveMode ? scope : undefined).data;
  const fxModels = models.filter((m) => m.source === "personal" && runtimeOptions?.fx_providers.includes(m.provider));
  const runtime: ChatRuntime = chosenRuntime ?? (runtimeOptions?.fx_available && fxModels.length > 0 ? "fx" : "deepagents");
  const availableModels = runtime === "fx" ? fxModels : models;
  const modelOptions = liveMode
    ? availableModels.map((item): [string, string] => [item.id, modelName(item.id, item.name)])
    : SAMPLE_COMPOSER_MODELS.map((id): [string, string] => [id, modelName(id)]);
  const model = modelOptions.find(([id]) => id === chosenModel)?.[0] ?? modelOptions[0]?.[0] ?? "";
  const unavailable = liveMode && runtime === "fx" && !model;
  const send = useSendMessage(scope);

  const openThread = (threadId: string) => {
    setPinnedSelection(threadId === "new" ? null : { projectId: p.id, threadId });
    go("project", { id: p.key, tab: "conversation" }, { search: `thread=${threadId}` });
  };

  const startBrief = (text: string, agent: string) => {
    if (!liveMode || unavailable) return;
    return send
      .mutateAsync({
        message: text,
        threadId: null,
        agent: agent as AgentId,
        model: model || null,
        workMode: mode,
        approvalMode: approval,
        chatRuntime: runtime,
      })
      .then((run) => openThread(run.thread_id));
  };

  if (liveMode && !urlThread && ownThreads.isLoading) {
    return <Pending text="Loading project conversation…" loading />;
  }

  const threadPicker =
    liveMode && projectThreads.length > 0 ? (
      <SelectField
        size="sm"
        aria-label="Conversation history"
        value={activeThreadId ?? "new"}
        onValueChange={(value) => openThread(value)}
        options={[
          ...projectThreads.map((t) => ({
            value: t.thread_id,
            label: t.waiting ? `● ${t.title}` : t.title,
          })),
          { value: "new", label: "New brief…" },
        ]}
      />
    ) : !liveMode && demoThreads.length > 0 ? (
      <SelectField
        size="sm"
        aria-label="Conversation history"
        value={activeThreadId ?? "new"}
        onValueChange={(value) => openThread(value)}
        options={[...demoThreads.map((t) => ({ value: t.id, label: t.title })), { value: "new", label: "New brief…" }]}
      />
    ) : null;

  const otherCodingSection =
    otherSessions.length > 0 ? (
      <div className="project-other-coding" style={{ marginTop: 12 }}>
        <div className="faint" style={{ fontSize: 12, marginBottom: 6 }}>
          Other coding runs in {p.name}
        </div>
        {otherSessions.map((c) => (
          <EmbeddedCodingRunCard key={c.session_id} cs={c} syncUrl={Boolean(p.unifiedConversation)} allowInspect={Boolean(p.unifiedConversation)} />
        ))}
      </div>
    ) : null;

  if (!activeThreadId) {
    return (
      <div className="project-conv-shell">
        <div className="project-conv-top row" style={{ gap: 8 }}>
          {threadPicker}
          <InlineCodingLauncher workspaceId={ws} projectId={p.id} threadId={null} />
          <span className="sp" />
          {isNewDraft && (projectThreads[0] ?? demoThreads[0]) && (
            <ActionButton className="btn btn-xs btn-ghost" onClick={() => openThread(projectThreads[0]?.thread_id ?? demoThreads[0]!.id)}>
              Back to primary conversation
            </ActionButton>
          )}
        </div>
        {otherCodingSection}
        <div className="conv new-conversation">
          <div className="ns">
            <div className="ns-mid">
              <h2 className="ns-title">Brief Nova on {p.name}</h2>
            </div>
            <div className="ns-bottom">
              <Suggestions
                className="mb-3 justify-center"
                items={PROJECT_SUGGESTIONS.map(([i, s]) => ({
                  key: s!,
                  value: s!,
                  content: (
                    <>
                      <Ic n={i!} s={13} />
                      {s}
                    </>
                  ),
                }))}
                onSelect={(value) => void startBrief(value, "auto")}
                disabled={unavailable}
              />
              <ConversationComposer
                placeholder={`Ask anything about ${p.name}`}
                agent="auto"
                model={model}
                setModel={setModel}
                models={modelOptions}
                context={p.name}
                mode={mode}
                setMode={setMode}
                modeOptions={WORK_MODES}
                runtime={runtimeOptions?.fx_available ? runtime : undefined}
                setRuntime={runtimeOptions?.fx_available ? setRuntime : undefined}
                disabled={unavailable}
                approval={approval}
                setApproval={setApproval}
                onSend={startBrief}
                autoFocus
                draftOnly={!liveMode}
              />
              {unavailable && <p role="alert">Connect a compatible personal model in settings to use your model key.</p>}
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (!liveMode) {
    return (
      <div className="project-conv-shell">
        <div className="project-conv-top row" style={{ gap: 8 }}>
          {threadPicker}
        </div>
        <DemoConversation id={activeThreadId} embeddedInProject />
      </div>
    );
  }

  return (
    <div className="project-conv-shell">
      <ConversationView
        key={activeThreadId}
        id={activeThreadId}
        projectId={p.id}
        embeddedInProject
        syncCodingUrl={Boolean(p.unifiedConversation)}
        allowCodingInspect={Boolean(p.unifiedConversation)}
        headerExtra={
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            {threadPicker}
            <InlineCodingLauncher workspaceId={ws} projectId={p.id} threadId={activeThreadId} />
          </div>
        }
        betweenMessagesAndComposer={otherCodingSection}
      />
    </div>
  );
}
