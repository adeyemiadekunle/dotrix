import {
  WORK_MODES,
  modelName,
  useChatRuntimeOptions,
  useModels,
  useSendMessage,
  useThreadUnifiedRuns,
  useWorkspaceThreads,
  type AgentId,
  type ApprovalMode,
  type ChatRuntime,
  type WorkMode,
} from "@/lib/agent";
import { useCodingSessions, type CodingSession } from "@/lib/coding";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useMemo, useRef, useState } from "react";

import { defaultApproval } from "../../../core/can";
import { desktopBrowser } from "../../../core/desktop";
import { Ic } from "../../../core/icons";
import { go, useRoute } from "../../../core/nav";
import { CODING_AGENT } from "../../../core/team";
import { isLive, live } from "../../../data/live";
import { D } from "../../../data/store";
import type { Project } from "../../../data/types";
import { Pending } from "../../../shared/conversation";
import {
  CODING_VIEWS,
  CodingPanes,
  EmbeddedCodingRunCard,
  InlineCodingLauncher,
  SAMPLE_COMPOSER_MODELS,
  codingPaneType,
  newCodingPane,
  useActivePane,
  type CodingPaneId,
  type CodingView,
} from "../../coding";
import { ConversationComposer, ConversationView, DemoConversation } from "./ConversationView";

const PROJECT_SUGGESTIONS = [
  ["sparkles", "Summarise the project"],
  ["history", "What changed since yesterday?"],
  ["compass", "What should we build next?"],
  ["list-tree", "Turn the requirements into stories"],
];

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : 0);

const paneList = (value: string | null, catalog: typeof CODING_VIEWS): CodingPaneId[] =>
  (value ?? "")
    .split(",")
    .map((v) => (v === "coding" ? "changes" : v))
    .filter((v): v is CodingPaneId => /^(changes|files|terminal|review|browser)$|^(terminal|browser)-[1-9]\d{0,5}$/.test(v))
    .filter((v) => catalog.some((item) => item.id === codingPaneType(v)))
    .filter((v, i, all) => all.indexOf(v) === i);

/** Primary conversation view inside a project (`Conversation` tab), embedding Kai runs with the right-side <aside> inspector. */
export function ProjectConversation({ p }: { p: Project }) {
  const { search } = useRoute();
  const ws = live.ws?.id;
  const liveMode = isLive();
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: p.id } : undefined), [ws, p.id]);

  const ownThreads = useWorkspaceThreads(liveMode ? ws : undefined, true, p.id);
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

  // Right-side <aside> inspector (Changes, Files, Terminal, Review, Browser) shared with Code.
  const hasDesktopBrowser = Boolean(desktopBrowser());
  const panesCatalog = useMemo(() => CODING_VIEWS.filter((view) => view.id !== "browser" || hasDesktopBrowser), [hasDesktopBrowser]);
  const urlCodingId = search.get("coding");
  const threadSessions = useMemo(
    () => (activeThreadId ? projectSessions.filter((s) => s.thread_id === activeThreadId) : []),
    [projectSessions, activeThreadId],
  );
  const linkedCodingActive = threadSessions.some(
    (s) =>
      ["awaiting_approval", "queued", "running", "changes_ready", "recovery_required"].includes(s.status) ||
      (s.status === "pr_opened" && s.pr_state === "open"),
  );
  const unifiedRuns = useThreadUnifiedRuns(
    liveMode && p.unifiedConversation ? scope : undefined,
    activeThreadId,
    Boolean(liveMode && p.unifiedConversation && activeThreadId),
    linkedCodingActive,
  );
  const activeEscalations = unifiedRuns.data?.active_escalations ?? [];
  const fallbackSessionId = threadSessions[0]?.session_id ?? projectSessions[0]?.session_id ?? null;
  const inspectedSession = p.unifiedConversation ? (projectSessions.find((s) => s.session_id === (urlCodingId || fallbackSessionId)) ?? null) : null;
  const panes = useMemo(
    () => (p.unifiedConversation && inspectedSession ? paneList(search.get("panel") ?? (search.has("file") ? "files" : null), panesCatalog) : []),
    [p.unifiedConversation, inspectedSession, search, panesCatalog],
  );
  const [activePane, setActivePane] = useActivePane(panes);

  const updatePanelUrl = (sessionId: string | null, nextPanes: CodingPaneId[], extra: Record<string, string> = {}) => {
    const query = new URLSearchParams(search);
    for (const key of !nextPanes.length || Object.keys(extra).length ? ["panel", "file", "line", "turn", "ref"] : ["panel"]) {
      query.delete(key);
    }
    if (nextPanes.length && sessionId) {
      query.set("coding", sessionId);
      query.set("panel", nextPanes.join(","));
    } else {
      query.delete("coding");
    }
    for (const [key, value] of Object.entries(extra)) query.set(key, value);
    go("project", { id: p.key, tab: "conversation" }, { replace: true, search: query.toString() });
  };

  const openInspect = (cs: CodingSession, view: CodingView, extra: Record<string, string> = {}) => {
    const sameSession = inspectedSession?.session_id === cs.session_id;
    const next = sameSession ? (panes.includes(view) ? panes : [...panes, view]) : [view];
    setActivePane(view);
    updatePanelUrl(cs.session_id, next, extra);
  };

  const openPane = (view: CodingView, extra: Record<string, string> = {}) => {
    if (!inspectedSession) return;
    openInspect(inspectedSession, view, extra);
  };

  const addPane = (view: CodingView) => {
    if (!inspectedSession) return;
    const id = newCodingPane(view, panes);
    setActivePane(id);
    if (!panes.includes(id)) updatePanelUrl(inspectedSession.session_id, [...panes, id]);
  };

  const closePane = (view: CodingPaneId) => {
    if (!inspectedSession) return;
    updatePanelUrl(
      inspectedSession.session_id,
      panes.filter((v) => v !== view),
    );
  };

  const closeAllPanes = () => updatePanelUrl(inspectedSession?.session_id ?? null, []);

  const sessionsRef = useRef({ projectSessions, openInspect });
  sessionsRef.current = { projectSessions, openInspect };
  useEffect(() => {
    if (!p.unifiedConversation) return;
    return desktopBrowser()?.onKai((request) => {
      const target = sessionsRef.current.projectSessions.find((s) => s.session_id === request.sessionId);
      if (target) sessionsRef.current.openInspect(target, "browser");
    });
  }, [p.unifiedConversation]);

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
            label: t.waiting ? `${t.title} · waiting` : t.title,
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

  const inspectToggle =
    p.unifiedConversation && inspectedSession ? (
      <ActionButton
        className={`cs-view cs-pane-toggle ${panes.length ? "on" : ""}`}
        onClick={() => (panes.length ? closeAllPanes() : openInspect(inspectedSession, "changes"))}
        aria-pressed={panes.length > 0}
        aria-label={panes.length ? "Hide inspection panel" : "Show inspection panel"}
        data-tip={panes.length ? "Hide panel" : "Show panel"}
      >
        <Ic n="panel-right" s={16} />
      </ActionButton>
    ) : null;

  const otherCodingSection =
    otherSessions.length > 0 ? (
      <div className="project-other-coding" style={{ marginTop: 12 }}>
        <div className="faint" style={{ fontSize: 12, marginBottom: 6 }}>
          Other coding runs in {p.name}
        </div>
        {otherSessions.map((c) => (
          <EmbeddedCodingRunCard
            key={c.session_id}
            cs={c}
            onInspect={p.unifiedConversation ? openInspect : undefined}
            inspected={panes.length > 0 && inspectedSession?.session_id === c.session_id}
          />
        ))}
      </div>
    ) : null;

  const content = !activeThreadId ? (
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
        {inspectToggle}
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
  ) : !liveMode ? (
    <div className="project-conv-shell">
      <div className="project-conv-top row" style={{ gap: 8 }}>
        {threadPicker}
      </div>
      <DemoConversation id={activeThreadId} embeddedInProject />
    </div>
  ) : (
    <div className="project-conv-shell">
      <ConversationView
        key={activeThreadId}
        id={activeThreadId}
        projectId={p.id}
        embeddedInProject
        onInspectCoding={p.unifiedConversation ? openInspect : undefined}
        inspectedCodingSessionId={panes.length > 0 ? inspectedSession?.session_id : null}
        headerExtra={
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            {threadPicker}
            {p.unifiedConversation && activeEscalations.length > 0 && (
              <span className="pill" data-testid="unified-escalation-badge">
                {activeEscalations.length === 1 ? "1 needs attention" : `${activeEscalations.length} need attention`}
              </span>
            )}
            <ActionButton className="btn btn-xs btn-ghost" onClick={() => openThread("new")}>
              <Ic n="plus" s={12} />
              New brief
            </ActionButton>
            {inspectToggle}
          </div>
        }
        betweenMessagesAndComposer={
          <>
            <InlineCodingLauncher workspaceId={ws} projectId={p.id} threadId={activeThreadId} />
            {otherCodingSection}
          </>
        }
      />
    </div>
  );

  return (
    <div className="project-conv-layout">
      <div className="project-conv-main">{content}</div>
      {p.unifiedConversation && inspectedSession && panes.length > 0 && (
        <CodingPanes
          scope={scope}
          cs={inspectedSession}
          active={activePane}
          views={panes}
          items={panesCatalog}
          onAdd={addPane}
          onSelect={setActivePane}
          onOpen={openPane}
          onClose={closePane}
          onCloseAll={closeAllPanes}
          fixLabel={`Ask ${CODING_AGENT.name} to fix`}
        />
      )}
    </div>
  );
}
