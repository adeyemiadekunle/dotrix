import {
  ONE_AGENT_WORK_MODES,
  WORK_MODES,
  isActive,
  modelName,
  useModels,
  useProjectSuggestions,
  useSendMessage,
  useThread,
  useThreadUnifiedRuns,
  useWorkspaceThreads,
  type AgentId,
  type ApprovalMode,
  type ChatCodingLocation,
  type WorkMode,
} from "@/lib/agent";
import { useCodingSessions, type CodingSession } from "@/lib/coding";
import { isSwarmActive, isSwarmTrigger, useThreadSwarm } from "@/lib/swarm";
import { ActionButton } from "@kunl/ui/components/action-button";
import { AgentIcon } from "@kunl/ui/components/brand";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@kunl/ui/components/dialog";
import { Input } from "@kunl/ui/components/input";
import { Popover, PopoverPopup, PopoverTrigger } from "@kunl/ui/components/chat/ui/popover";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { allowed, defaultApproval } from "../../../core/can";
import { desktopBrowser } from "../../../core/desktop";
import { useOneAgentAcp, useSwarmEnabled } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { go, useRoute } from "../../../core/nav";
import { CODING_AGENT } from "../../../core/team";
import { ago } from "../../../core/utils";
import { isLive, live } from "../../../data/live";
import { D } from "../../../data/store";
import type { Project } from "../../../data/types";
import { Pending } from "../../../shared/conversation";
import {
  CODING_VIEWS,
  SWARM_PANE_ITEM,
  CodingPanes,
  EmbeddedCodingRunCard,
  SAMPLE_COMPOSER_MODELS,
  SAMPLE_EFFORTS,
  Session,
  codingPaneType,
  newCodingPane,
  useActivePane,
  type CodingPaneId,
  type CodingView,
} from "../../coding";
import { ChatEnvironmentPicker } from "./ChatEnvironmentPicker";
import { ConversationComposer, ConversationView, DemoConversation } from "./ConversationView";
import { ScratchWorkPanel } from "./ScratchWorkPanel";
import { ThreadAgentsPanel, threadCodingAnchor, threadRunAnchor, type ThreadRun } from "./ThreadAgentsPanel";

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : 0);

const paneList = (value: string | null, catalog: { id: CodingView }[]): CodingPaneId[] =>
  (value ?? "")
    .split(",")
    .map((v) => (v === "coding" ? "changes" : v))
    .filter((v): v is CodingPaneId => /^(changes|files|terminal|review|swarm|browser)$|^(terminal|browser)-[1-9]\d{0,5}$/.test(v))
    .filter((v) => catalog.some((item) => item.id === codingPaneType(v)))
    .filter((v, i, all) => all.indexOf(v) === i);

/** Primary conversation view for a project, embedding coding runs with the right-side <aside> inspector. */
export function ProjectConversation({
  p,
  onRepositoryLink,
  projectPicker,
}: {
  p: Project;
  onRepositoryLink?: (name: string) => void;
  projectPicker?: ReactNode;
}) {
  const { route, search } = useRoute();
  const inSidebarChat = route === "chat";
  const ws = live.ws?.id;
  const liveMode = isLive();
  const oneAgent = useOneAgentAcp() && liveMode;
  const swarmFlag = useSwarmEnabled();
  const swarmAvailable = oneAgent && swarmFlag;
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: p.id } : undefined), [ws, p.id]);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyQuery, setHistoryQuery] = useState("");
  const ownThreads = useWorkspaceThreads(liveMode ? ws : undefined, true, p.id, liveMode ? D().me : undefined);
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
  const primaryThreadId = liveMode ? (projectThreads.find((thread) => thread.is_primary)?.thread_id ?? null) : (demoThreads.at(-1)?.id ?? null);
  const newDraft = liveMode && urlThread === "new";
  const activeThreadId = newDraft ? null : urlThread && urlThread !== "new" ? urlThread : primaryThreadId;
  const activeChat = projectThreads.find((thread) => thread.thread_id === activeThreadId);
  const canChat = liveMode && allowed("agents:chat");

  const codingSessions = useCodingSessions(ws, liveMode);
  const codingSessionsData = codingSessions.data;
  const projectSessions = useMemo(
    () => (codingSessionsData ?? []).filter((c) => c.project_id === p.id).sort((a, b) => ms(b.updated_at) - ms(a.updated_at)),
    [codingSessionsData, p.id],
  );
  // Sessions without a thread (or attached to a different thread) stay discoverable outside the current thread.
  const otherSessions = useMemo(() => projectSessions.filter((c) => !activeThreadId || c.thread_id !== activeThreadId), [projectSessions, activeThreadId]);

  // Right-side <aside> inspector (Changes, Files, Terminal, Review, Browser) shared with Code.
  const hasDesktopBrowser = Boolean(desktopBrowser());
  const urlCodingId = search.get("coding");
  const panesCatalog = useMemo(() => {
    const base = oneAgent ? CODING_VIEWS.filter((view) => view.id !== "browser") : CODING_VIEWS.filter((view) => view.id !== "browser" || hasDesktopBrowser);
    return swarmAvailable && !urlCodingId ? [...base, SWARM_PANE_ITEM] : base;
  }, [hasDesktopBrowser, oneAgent, swarmAvailable, urlCodingId]);
  const threadSessions = useMemo(
    () => (activeThreadId ? projectSessions.filter((s) => s.thread_id === activeThreadId) : []),
    [projectSessions, activeThreadId],
  );
  const linkedCodingActive = threadSessions.some(
    (s) =>
      ["awaiting_approval", "queued", "running", "changes_ready", "recovery_required"].includes(s.status) ||
      (s.status === "pr_opened" && s.pr_state === "open"),
  );
  const unifiedRuns = useThreadUnifiedRuns(liveMode ? scope : undefined, activeThreadId, Boolean(liveMode && activeThreadId && !oneAgent), linkedCodingActive);
  const [workingWithKaiId, setWorkingWithKaiId] = useState<string | null>(null);
  const kaiDialogTrigger = useRef<HTMLElement | null>(null);
  const canWorkWithKai = canChat && activeChat?.can_resume === true && allowed("agents:code");
  const workingWithKai = canWorkWithKai ? (threadSessions.find((session) => session.session_id === workingWithKaiId) ?? null) : null;
  const fallbackSessionId = threadSessions[0]?.session_id ?? null;
  const inspectedSession = projectSessions.find((s) => s.session_id === (urlCodingId || fallbackSessionId)) ?? null;
  const panes = useMemo(() => paneList(search.get("panel") ?? (search.has("file") ? "files" : null), panesCatalog), [search, panesCatalog]);
  const [activePane, setActivePane] = useActivePane(panes);

  const updatePanelUrl = (sessionId: string | null, nextPanes: CodingPaneId[], extra: Record<string, string> = {}) => {
    const query = new URLSearchParams(search);
    for (const key of !nextPanes.length || Object.keys(extra).length ? ["panel", "file", "line", "turn", "ref"] : ["panel"]) {
      query.delete(key);
    }
    if (nextPanes.length) query.set("panel", nextPanes.join(","));
    if (nextPanes.length && sessionId) query.set("coding", sessionId);
    else query.delete("coding");
    for (const [key, value] of Object.entries(extra)) query.set(key, value);
    if (inSidebarChat) {
      query.set("project", p.key);
      go("chat", {}, { replace: true, search: query.toString() });
    } else {
      go("project", { id: p.key, tab: "conversation" }, { replace: true, search: query.toString() });
    }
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
    if (view === "swarm") {
      openSwarmPane();
      return;
    }
    const id = newCodingPane(view, panes);
    setActivePane(id);
    if (!panes.includes(id)) updatePanelUrl(urlCodingId, [...panes, id]);
  };

  const closePane = (view: CodingPaneId) =>
    updatePanelUrl(
      urlCodingId,
      panes.filter((v) => v !== view),
    );
  const closeAllPanes = () => updatePanelUrl(null, []);

  const sessionsRef = useRef({ projectSessions, openInspect, dialogId: workingWithKai?.session_id });
  sessionsRef.current = { projectSessions, openInspect, dialogId: workingWithKai?.session_id };
  useEffect(() => {
    return desktopBrowser()?.onKai((request) => {
      if (sessionsRef.current.dialogId === request.sessionId) return; // The dialog owns its Browser pane.
      const target = sessionsRef.current.projectSessions.find((s) => s.session_id === request.sessionId);
      if (target) sessionsRef.current.openInspect(target, "browser");
    });
  }, []);

  const [mode, setMode] = useState<WorkMode>(() => (search.get("mode") === "build" ? "build" : search.get("mode") === "plan" ? "plan" : "discuss"));
  const effectiveMode: WorkMode = oneAgent ? (mode === "plan" ? "plan" : "build") : mode;
  const [approval, setApproval] = useState<ApprovalMode>(defaultApproval());
  const [draftEnvironment, setDraftEnvironment] = useState<{ projectId: string; value: ChatCodingLocation } | null>(null);
  const canPickEnvironment = canChat && allowed("agents:code");
  const codingLocation = canPickEnvironment ? (draftEnvironment?.projectId === p.id ? draftEnvironment.value : "cloud") : undefined;
  const [chosenModel, setModel] = useState<string | null>(null);
  const [chosenEffort, setChosenEffort] = useState<string | null>(null);

  const models = useModels(liveMode ? ws : undefined).data ?? [];
  const modelOptions = liveMode
    ? models.map((item): [string, string] => [item.id, modelName(item.id, item.name)])
    : SAMPLE_COMPOSER_MODELS.map((id): [string, string] => [id, modelName(id)]);
  const model = modelOptions.find(([id]) => id === chosenModel)?.[0] ?? modelOptions[0]?.[0] ?? "";
  const effortLevels = liveMode ? models.find((item) => item.id === model)?.effort : SAMPLE_EFFORTS[model];
  const effort = chosenEffort && effortLevels?.levels.some((l) => l.name === chosenEffort) ? chosenEffort : null;
  const send = useSendMessage(scope);
  const activeThread = useThread(liveMode && swarmAvailable ? scope : undefined, activeThreadId);
  const threadBusy = (activeThread.data ?? []).some(isActive);
  const threadSwarm = useThreadSwarm(scope, activeThreadId, Boolean(swarmAvailable && activeThreadId), threadBusy);
  const suggestionScope = canChat && model && !activeThreadId ? scope : undefined;
  const suggestions = useProjectSuggestions(suggestionScope, D().me);

  const openThread = (threadId: string, overridePanes?: CodingPaneId[]) => {
    // Keep the dock open, but never carry a previous chat’s session, turn or file into another chat.
    const query = new URLSearchParams({ thread: threadId });
    const nextPanes = overridePanes ?? panes;
    if (nextPanes.length) query.set("panel", nextPanes.join(","));
    if (inSidebarChat) {
      query.set("project", p.key);
      go("chat", {}, { search: query.toString() });
    } else {
      go("project", { id: p.key, tab: "conversation" }, { search: query.toString() });
    }
  };

  const openSwarmPane = () => {
    const next: CodingPaneId[] = panes.includes("swarm") ? panes : [...panes, "swarm"];
    setActivePane("swarm");
    updatePanelUrl(null, next);
  };

  const starting = useRef(false);
  const startBrief = async (text: string, agent: string) => {
    if (!canChat || starting.current) return;
    starting.current = true;
    try {
      const run = await send.mutateAsync({
        message: text,
        threadId: null,
        newThread: newDraft,
        agent: agent as AgentId,
        model: model || null,
        workMode: effectiveMode,
        approvalMode: approval,
        codingLocation,
      });
      setDraftEnvironment(null);
      const nextPanes = swarmAvailable && isSwarmTrigger(text) && !panes.includes("swarm") ? ([...panes, "swarm"] as CodingPaneId[]) : undefined;
      if (nextPanes) setActivePane("swarm");
      openThread(run.thread_id, nextPanes);
    } finally {
      starting.current = false;
    }
  };

  const newChat = canChat && activeThreadId && (
    <ActionButton
      className="btn btn-xs btn-ghost"
      onClick={() => {
        setMode("discuss");
        setModel(null);
        setApproval(defaultApproval());
        openThread("new");
      }}
    >
      <Ic n="plus" s={13} />
      New chat
    </ActionButton>
  );

  if (liveMode && ownThreads.isLoading) {
    return <Pending text="Loading project conversation…" loading />;
  }

  if (liveMode && ownThreads.isError && !ownThreads.data && (!urlThread || urlThread === "new")) {
    return (
      <div className="row" role="alert">
        Couldn’t load the project conversation.
        <ActionButton className="btn btn-xs btn-ghost" onClick={() => void ownThreads.refetch()}>
          Retry
        </ActionButton>
      </div>
    );
  }

  const historyItems = liveMode
    ? projectThreads.map((t) => ({ value: t.thread_id, label: t.title, updatedAt: ms(t.updated_at) }))
    : demoThreads.map((t) => ({ value: t.id, label: t.title, updatedAt: t.at }));
  const normalizedHistoryQuery = historyQuery.trim().toLowerCase();
  const visibleHistoryItems = normalizedHistoryQuery ? historyItems.filter((item) => item.label.toLowerCase().includes(normalizedHistoryQuery)) : historyItems;
  const threadHistory = (
    <Popover
      open={historyOpen}
      onOpenChange={(open) => {
        setHistoryOpen(open);
        if (!open) setHistoryQuery("");
      }}
    >
      <PopoverTrigger render={<ActionButton className="btn btn-xs btn-ghost" />}>Chat history</PopoverTrigger>
      <PopoverPopup aria-label="Chat history" align="start" className="session-tab-popup">
        {liveMode && ownThreads.isError && !ownThreads.data ? (
          <div className="session-list-empty">
            Couldn’t load chat history.
            <ActionButton className="btn btn-xs btn-ghost" onClick={() => void ownThreads.refetch()}>
              Retry
            </ActionButton>
          </div>
        ) : historyItems.length === 0 ? (
          <p className="session-list-empty">No chats in this project yet.</p>
        ) : (
          <>
            {historyItems.length > 5 && (
              <Input
                className="search-sm"
                value={historyQuery}
                onChange={(e) => setHistoryQuery(e.target.value)}
                placeholder="Search chats…"
                aria-label="Search chat history"
              />
            )}
            {visibleHistoryItems.length === 0 ? (
              <p className="session-list-empty">No matching chats.</p>
            ) : (
              <div className="chat-list">
                {visibleHistoryItems.map((item) => (
                  <ActionButton
                    key={item.value}
                    className="sitem"
                    aria-current={activeThreadId === item.value ? "page" : undefined}
                    onClick={() => {
                      setHistoryOpen(false);
                      setHistoryQuery("");
                      openThread(item.value);
                    }}
                  >
                    <span className="trunc grow">{item.label}</span>
                    {item.updatedAt > 0 && (
                      <time className="faint shrink-0" dateTime={new Date(item.updatedAt).toISOString()} title={new Date(item.updatedAt).toLocaleString()}>
                        {ago(item.updatedAt)}
                      </time>
                    )}
                  </ActionButton>
                ))}
              </div>
            )}
          </>
        )}
      </PopoverPopup>
    </Popover>
  );

  const swarmData = swarmAvailable ? threadSwarm.data : null;
  const workingWorkers = swarmData ? swarmData.members.filter((m) => m.state === "working").length : 0;
  const swarmStatusText = !swarmData
    ? null
    : isSwarmActive(swarmData)
      ? workingWorkers > 0
        ? `Swarm · ${workingWorkers} working`
        : "Swarm · active"
      : `Swarm · ${swarmData.status}`;

  const inspectorOpen = panes.length > 0;
  const inspectToggle = (
    <ActionButton
      className={`cs-view cs-pane-toggle ${inspectorOpen ? "on" : ""}`}
      onClick={() => {
        if (inspectorOpen) closeAllPanes();
        else if (inspectedSession) openInspect(inspectedSession, "changes");
        else updatePanelUrl(null, ["changes"]);
      }}
      aria-pressed={inspectorOpen}
      aria-label={inspectorOpen ? "Hide work panel" : "Show work panel"}
      data-tip={inspectorOpen ? "Hide work panel" : "Show work panel"}
    >
      <Ic n="square-padding-right" s={16} />
    </ActionButton>
  );
  const toolbarRight = (
    <>
      {swarmStatusText && (
        <ActionButton className="btn btn-xs btn-ghost swarm-toolbar-pill" onClick={openSwarmPane} aria-label="Open Swarm panel">
          <Ic n="users" s={12} />
          <span>{swarmStatusText}</span>
        </ActionButton>
      )}
      {inspectToggle}
    </>
  );

  const focusRun = (run: ThreadRun) => {
    const session = run.session_id && threadSessions.find((item) => item.session_id === run.session_id);
    const target =
      (session && document.getElementById(threadCodingAnchor(session.session_id))) ||
      document.getElementById(threadRunAnchor(run.run_id)) ||
      document.getElementById(threadRunAnchor(run.parent_run_id ?? run.run_id));
    if (target) {
      requestAnimationFrame(() => {
        if (target.hasAttribute("data-specialist-task")) {
          target.querySelector<HTMLButtonElement>('button[aria-expanded="false"]')?.click();
        }
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: "nearest" });
      });
    } else if (session) {
      // If an older coding turn isn't in the message window, its work still opens here.
      openInspect(session, "changes", { turn: run.run_id });
    }
  };
  const threadAgents = (
    <ThreadAgentsPanel
      key={activeThreadId ?? p.id}
      activity={unifiedRuns.data?.thread_id === activeThreadId ? unifiedRuns.data : undefined}
      loading={unifiedRuns.isLoading}
      failed={unifiedRuns.isError}
      onRetry={() => void unifiedRuns.refetch()}
      onSelect={focusRun}
    />
  );

  const otherCodingSection =
    otherSessions.length > 0 ? (
      <details className="project-other-coding" style={{ marginTop: 12 }}>
        <summary className="faint" style={{ fontSize: 12, marginBottom: 6 }}>
          Past coding sessions ({otherSessions.length})
        </summary>
        {otherSessions.map((c) => (
          <EmbeddedCodingRunCard
            key={c.session_id}
            cs={c}
            onInspect={openInspect}
            inspected={panes.length > 0 && inspectedSession?.session_id === c.session_id}
          />
        ))}
      </details>
    ) : null;

  const content = !activeThreadId ? (
    <div className="project-conv-shell">
      <div className="row project-chat-toolbar">
        {projectPicker}
        {threadHistory}
        <span className="sp" />
        {newChat}
        {!oneAgent && threadAgents}
        {inspectToggle}
      </div>
      {!oneAgent && otherCodingSection}
      <div className="conv new-conversation project-code-chat">
        <div className="ns">
          <div className="ns-mid">
            <AgentIcon size={42} mood="idle" />
            <h2 className="ns-title">{oneAgent ? p.name : `Brief Nova on ${p.name}`}</h2>
          </div>
          <div className="ns-bottom">
            <ConversationComposer
              codeLayout
              scope={scope}
              placeholder={`Ask Nova about ${p.name}`}
              agent="auto"
              model={model}
              setModel={setModel}
              models={modelOptions}
              effort={effort}
              effortLevels={effortLevels}
              setEffort={setChosenEffort}
              context={p.name}
              mode={effectiveMode}
              setMode={setMode}
              modeOptions={oneAgent ? ONE_AGENT_WORK_MODES : WORK_MODES}
              oneAgent={oneAgent}
              approval={approval}
              setApproval={setApproval}
              environmentPicker={
                scope && codingLocation ? (
                  <ChatEnvironmentPicker
                    scope={scope}
                    value={codingLocation}
                    onChange={(value) => setDraftEnvironment({ projectId: p.id, value })}
                    disabled={send.isPending}
                  />
                ) : undefined
              }
              onSend={startBrief}
              suggestions={suggestionScope ? suggestions.data?.prompts : undefined}
              onRepositoryLink={onRepositoryLink}
              swarmAvailable={swarmAvailable}
              draftOnly={!canChat}
              initial={search.get("q") ?? undefined}
            />
          </div>
        </div>
      </div>
    </div>
  ) : !liveMode ? (
    <div className="project-conv-shell">
      <div className="row project-chat-toolbar">
        {projectPicker}
        {threadHistory}
        <span className="sp" />
        {newChat}
        {threadAgents}
        {inspectToggle}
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
        readOnly={!canChat || activeChat?.can_resume === false || (ownThreads.isError && !ownThreads.data)}
        singleProjectThread
        oneAgent={oneAgent}
        focusRunId={search.get("focusRun") ?? undefined}
        canPickEnvironment={canPickEnvironment}
        onRepositoryLink={onRepositoryLink}
        initialDraft={search.get("q") ?? undefined}
        initialMode={search.get("mode") === "build" ? "build" : search.get("mode") === "plan" ? "plan" : undefined}
        onInspectCoding={oneAgent ? undefined : openInspect}
        kaiDialogSessionId={oneAgent ? undefined : workingWithKai?.session_id}
        onWorkWithKai={
          !oneAgent && canWorkWithKai
            ? (session) => {
                kaiDialogTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
                setWorkingWithKaiId(session.session_id);
              }
            : undefined
        }
        inspectedCodingSessionId={panes.length > 0 ? inspectedSession?.session_id : null}
        headerExtra={
          <div className="row project-chat-toolbar-start">
            {projectPicker}
            {threadHistory}
            {newChat}
          </div>
        }
        headerActions={toolbarRight}
        swarmAvailable={swarmAvailable}
        onSwarmStart={openSwarmPane}
        participantsControl={oneAgent ? undefined : threadAgents}
        betweenMessagesAndComposer={oneAgent ? undefined : otherCodingSection}
      />
    </div>
  );

  return (
    <div className="project-conv-layout">
      <div className="project-conv-main">{content}</div>
      {!oneAgent && (
        <Dialog open={!!workingWithKai} onOpenChange={(open) => !open && setWorkingWithKaiId(null)}>
          {workingWithKai && (
            <DialogContent
              className="project-kai-dialog"
              onCloseAutoFocus={(event) => {
                if (kaiDialogTrigger.current?.isConnected) {
                  event.preventDefault();
                  kaiDialogTrigger.current.focus();
                }
              }}
            >
              <DialogHeader className="project-kai-dialog-head text-left">
                <DialogTitle>Work with Kai</DialogTitle>
                <DialogDescription>{workingWithKai.title || workingWithKai.issue_title || "Coding session"}</DialogDescription>
              </DialogHeader>
              <div className="project-kai-dialog-body">
                <Session key={workingWithKai.session_id} cs={workingWithKai} inProjectDialog />
              </div>
            </DialogContent>
          )}
        </Dialog>
      )}
      {inspectorOpen &&
        (oneAgent && !urlCodingId ? (
          <ScratchWorkPanel
            scope={scope}
            threadId={activeThreadId}
            active={activePane}
            views={panes}
            swarmEnabled={swarmAvailable}
            onAdd={addPane}
            onSelect={setActivePane}
            onClose={closePane}
            onCloseAll={closeAllPanes}
          />
        ) : (
          <CodingPanes
            scope={scope}
            cs={inspectedSession}
            emptyMessage={
              codingSessions.isLoading
                ? "Loading coding sessions…"
                : codingSessions.isError
                  ? "Couldn’t load coding sessions."
                  : urlCodingId
                    ? "This session is unavailable here."
                    : undefined
            }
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
        ))}
    </div>
  );
}
