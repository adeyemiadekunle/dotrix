import { Markdown } from "@/components/markdown";
import { modelName } from "@/lib/agent";
import {
  codingDraftHref,
  isActive as isOpenTurn,
  statusLabel,
  useCancelCodingInput,
  useCodingAvailability,
  useCodingInputs,
  useCodingLive,
  useCodingSession,
  useCodingSessionStream,
  useDecideCoding,
  useFollowUp,
  useRecoverCoding,
  useRevertCoding,
  useSendCodingInput,
  useStopCoding,
  type CodingRun,
  type CodingSession,
} from "@/lib/coding";
import type { Scope } from "@/lib/issues";
import { useReviewRunQueries } from "@/lib/team";
import { ActionButton } from "@kunl/ui/components/action-button";
import { ChatMessage } from "@kunl/ui/components/chat/chat-message";
import { ChatTranscriptReply } from "@kunl/ui/components/chat/chat-transcript-reply";
import { SelectField } from "@kunl/ui/components/select";
import { Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceIcon, TraceLine, TraceTitle } from "@kunl/ui/components/trace";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";

import { openTask } from "../../../core/actions";
import { defaultApproval } from "../../../core/can";
import { desktopBrowser, useBrowserSettings } from "../../../core/desktop";
import { oneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { go, useRoute } from "../../../core/nav";
import { CODING_AGENT } from "../../../core/team";
import { extractTurnPlan } from "../../../core/turnPlan";
import { ago } from "../../../core/utils";
import { skillRegistry, useApi } from "../../../data/account";
import { isLive, live } from "../../../data/live";
import { D, S, proj, who } from "../../../data/store";
import {
  ChatComposer,
  ChatLayout,
  ChatMessageList,
  ChatSendButton,
  Checkpoint,
  CiSensitiveNote,
  CodingOptions,
  ContextUsage,
  InlineCode,
  Lightbox,
  PlanSteps,
  Queue,
  SessionHeader,
  ToolCalls,
  TraceList,
  codeInitLabel,
  codePromptReceipt,
  copyText,
} from "../../../shared/conversation";
import { Av } from "../../../ui/helpers";
import { useStoredText } from "../../../ui/splitter";
import { BackgroundTasks, KaiBackground } from "./BackgroundTasks";
import {
  CommandMenu,
  EffortPick,
  SLASH_COMMANDS,
  WorkerChip,
  codingSlashSkills,
  matchingCommands,
  typedTrigger,
  withoutTrigger,
  type WorkerName,
} from "./CodingCommands";
import { SessionDetails, modeName } from "./SessionDetails";
import { BUSY, ComposerModel, STATUS } from "./SessionShared";
import { CODING_VIEWS, CodingPanes, codingPaneType, newCodingPane, useActivePane, type CodingPaneId, type CodingView } from "./SidePanel";
import { TurnPlan } from "./TurnPlan";

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());
const fileOf = (f: Record<string, unknown>) => String(f.path ?? f.file ?? f.name ?? "");

/** A turn's lines added and removed, from its changed files. */
const lineCounts = (files: Record<string, unknown>[]) =>
  files.reduce<[number, number]>((sum, f) => [sum[0] + (Number(f.added) || 0), sum[1] + (Number(f.removed) || 0)], [0, 0]);

/** Lines added and removed, as Claude Code shows them; a button when it opens the changes. */
export function LineCounts({ files, onClick, tip }: { files: Record<string, unknown>[]; onClick?: () => void; tip?: string }) {
  const [added, removed] = lineCounts(files);
  const body = (
    <>
      <span style={{ color: "var(--green)" }}>+{added}</span> <span style={{ color: "var(--red)" }}>−{removed}</span>
    </>
  );
  return onClick ? (
    <button className="pillbtn mono line-counts" onClick={onClick} data-tip={tip} aria-label={`${added} lines added, ${removed} removed. ${tip ?? ""}`.trim()}>
      {body}
    </button>
  ) : (
    <span className="mono line-counts">{body}</span>
  );
}

/** Text with the paths it names (from `paths`) as buttons that open them. */
function PathLinks({ text, paths, onPath }: { text: string; paths: string[]; onPath: (path: string) => void }) {
  const found = paths.filter((path) => path && text.includes(path)).sort((a, b) => b.length - a.length);
  if (!found.length) return <>{text}</>;
  const pattern = new RegExp(`(${found.map((path) => path.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`);
  return (
    <>
      {text.split(pattern).map((part, i) =>
        found.includes(part) ? (
          <button key={i} className="path-link mono" onClick={() => onPath(part)} data-tip="Open in Files">
            {part}
          </button>
        ) : (
          part
        ),
      )}
    </>
  );
}

/** CI on the turn's commit: passed, or failed with Juno's look at the logs and "Ask Kai to fix" (a follow-up turn). */
function CiCard({ turn, scope, canFix, onFix }: { turn: CodingRun; scope: Scope | undefined; canFix: boolean; onFix: (message: string) => void }) {
  const [look] = useReviewRunQueries(scope, turn.ci_review_run_id ? [turn.ci_review_run_id] : []);
  const run = look?.data;
  const reply = run?.reply?.trim() ?? "";
  if (turn.ci_state === "passed") {
    return (
      <div className="row muted" style={{ gap: 6, fontSize: 12.5 }}>
        <Ic n="circle-check" s={13} />
        CI passed on {turn.commit_sha?.slice(0, 7)}
      </div>
    );
  }
  const fix = () =>
    onFix(
      `CI failed on PR #${turn.pr_number} at ${turn.commit_sha?.slice(0, 7)}. Fix it on this branch.` +
        (reply ? `\n\nJuno looked at the failed jobs' logs (its analysis, as evidence):\n\n${reply.slice(0, 4000)}` : ""),
    );
  return (
    <div className="change" role="group" aria-label="CI failed">
      <div className="change-h">
        <Ic n="circle-x" s={14} />
        <b style={{ fontWeight: 500 }}>CI failed on {turn.commit_sha?.slice(0, 7)}</b>
        <span className="sp" />
        {turn.ci_review_posted_url && (
          <a href={turn.ci_review_posted_url} target="_blank" rel="noreferrer" style={{ color: "var(--acc)", fontSize: 12 }}>
            On the PR
          </a>
        )}
      </div>
      <div className="change-b" style={{ fontSize: 13 }}>
        {!turn.ci_review_run_id ? (
          <span className="muted">Juno will look at the failed jobs.</span>
        ) : !run || run.status === "queued" || run.status === "running" ? (
          <span className="muted">Juno is reading the failed jobs' logs…</span>
        ) : reply ? (
          <Markdown>{reply}</Markdown>
        ) : (
          <span className="muted">Juno didn't say what failed; open the PR's checks.</span>
        )}
      </div>
      <div className="change-f">
        <span className="faint" style={{ fontSize: 12 }}>
          A follow-up turn on the same branch, approved like the first.
        </span>
        <span className="sp" />
        <ActionButton className="btn btn-sm btn-primary" disabled={!canFix} onClick={fix}>
          <Ic n="wrench" s={13} />
          Ask {CODING_AGENT.name} to fix
        </ActionButton>
      </div>
    </div>
  );
}

/** What a turn ended as when it used no tools: a refused or cut-off turn didn't work on anything. */
const NO_STEPS: Partial<Record<CodingRun["status"], string>> = {
  failed: "Failed before any steps",
  stopped: "Stopped before any steps",
  recovery_required: "Interrupted before any steps",
};

/** What a turn did, in a line, as Claude Code folds its tool calls: "Read 2 files, ran 2 commands, edited 3 files". */
function stepsSummary(events: CodingRun["events"], status?: CodingRun["status"]): string {
  let read = 0,
    edited = 0,
    ran = 0,
    other = 0;
  for (const e of events) {
    if (e.kind !== "tool") continue;
    if (/^Read\b/.test(e.text)) read++;
    else if (/^(Edited|Wrote|Created|Deleted)\b/.test(e.text)) edited++;
    else if (/^Ran\b/.test(e.text)) ran++;
    else other++;
  }
  const parts = [
    read && `read ${read} file${read > 1 ? "s" : ""}`,
    ran && `ran ${ran} command${ran > 1 ? "s" : ""}`,
    edited && `edited ${edited} file${edited > 1 ? "s" : ""}`,
    other && `used ${other} other tool${other > 1 ? "s" : ""}`,
  ].filter(Boolean) as string[];
  const line = parts.join(", ");
  if (line) return line[0]!.toUpperCase() + line.slice(1);
  return (status && NO_STEPS[status]) ?? "Worked on it";
}

/** One of Kai's turns: your request on the right; then what it did folded into one line (open it for each step),
 *  its summary, and a row with copy, the time, and its changes. */
function KaiTurn({
  turn,
  issueTitle,
  busy,
  revert,
  onPath,
  onChanges,
  onShot,
  shotSrc,
  writing,
}: {
  turn: CodingRun;
  issueTitle: string;
  busy: boolean;
  revert: ReturnType<typeof useRevertCoding>;
  onPath: (path: string, turnId?: string) => void;
  onChanges: (turnId: string) => void;
  onShot: (src: string, name: string) => void;
  shotSrc: (runId: string, index: number) => string;
  writing?: string; // the message Kai is writing now, as it's written (`useCodingLive`)
}) {
  // output: under its command; background tasks: listed on their own (KaiBackground); plan: rendered by TurnPlan
  const steps = turn.events.filter((e) => e.kind !== "text" && e.kind !== "plan" && !e.kind.startsWith("output") && !e.kind.startsWith("background-"));
  const hasPlan = extractTurnPlan(turn.events).length > 0;
  const working = turn.status === "running";
  const liveText = !turn.summary
    ? working && writing?.trim()
      ? writing
      : turn.events.filter((e) => e.kind === "text" && e.text.trim()).at(-1)?.text
    : undefined;
  const replyText = turn.summary || liveText;
  const asked = turn.note || `Work on ${turn.issue_key}${issueTitle ? `: ${issueTitle}` : ""}`;
  const mine = turn.requested_by_id === D().me;
  const added = turn.files_changed.reduce((n, f) => n + Number(f.added ?? 0), 0);
  const removed = turn.files_changed.reduce((n, f) => n + Number(f.removed ?? 0), 0);
  const receipt = codePromptReceipt(turn.status, CODING_AGENT.name, {
    started: Boolean(turn.events.length || turn.summary || turn.files_changed.length || turn.commit_sha),
  });
  return (
    <div className="kt">
      <ChatMessage
        side="outgoing"
        footer={
          <div className="chat-ask-meta">
            {!mine && <span>{who(turn.requested_by_id ?? "")?.name ?? "Someone"} ·</span>}
            <time>{ago(ms(turn.created_at))}</time>
            {receipt && (
              <span className="row" style={{ gap: 3 }} aria-label={receipt.label}>
                <Ic n={receipt.read ? "check-check" : "clock"} s={12} />
                {receipt.label}
              </span>
            )}
            <ActionButton className="ibtn ibtn-xs" onClick={() => copyText(asked)} aria-label="Copy prompt" data-tip="Copy prompt">
              <Ic n="copy" s={13} />
            </ActionButton>
          </div>
        }
      >
        {asked}
      </ChatMessage>
      {(steps.length > 0 || hasPlan || replyText || turn.error) && (
        <ChatTranscriptReply
          avatar={<Av id={CODING_AGENT.id} cls="sm" tip={false} />}
          author={CODING_AGENT.name}
          bubbleProps={{ className: "md kt-markdown" }}
          beforeBody={
            steps.length > 0 || hasPlan ? (
              <>
                {hasPlan && <TurnPlan events={turn.events} running={working} />}
                {steps.length > 0 && (
                  <Trace className="agent-trace kt-trace">
                    <TraceCollapsible>
                      <TraceCollapsibleTrigger>
                        <TraceLine status={working ? "running" : undefined}>
                          <TraceIcon>{working ? <Ic n="spinner-gap" cls="animate-spin" /> : <Ic n="list-checks" />}</TraceIcon>
                          <TraceTitle>{working ? (steps.at(-1)?.text ?? "Working") : stepsSummary(turn.events, turn.status)}</TraceTitle>
                        </TraceLine>
                      </TraceCollapsibleTrigger>
                      <TraceCollapsibleContent>
                        <ToolCalls
                          events={turn.events.slice(-200)}
                          running={working}
                          onPath={(path) => onPath(path, turn.id)}
                          known={turn.files_changed.map(fileOf)}
                          render={(text) => <PathLinks text={text} paths={turn.files_changed.map(fileOf)} onPath={(path) => onPath(path, turn.id)} />}
                        />
                      </TraceCollapsibleContent>
                    </TraceCollapsible>
                  </Trace>
                )}
              </>
            ) : undefined
          }
          body={
            replyText ? (
              <Markdown
                onCode={(code) =>
                  turn.files_changed.some((f) => fileOf(f) === code.replace(/:\d+$/, "")) ? () => onPath(code.replace(/:\d+$/, ""), turn.id) : undefined
                }
              >
                {replyText}
              </Markdown>
            ) : undefined
          }
        >
          {turn.error && <div className="kt-error">{turn.error}</div>}
          {(turn.screenshots ?? []).length > 0 && (
            <div className="cs-shots" aria-label="Screenshots from the browser">
              {(turn.screenshots ?? []).map((sh) => {
                const src = shotSrc(turn.id, sh.index);
                return (
                  <button key={sh.index} className="cs-shot" onClick={() => onShot(src, sh.name)} aria-label={`Open the screenshot ${sh.name}`}>
                    <img src={src} alt={`Screenshot: ${sh.name}`} loading="lazy" />
                    <span className="faint trunc">{sh.name}</span>
                  </button>
                );
              })}
            </div>
          )}
          <div className="kt-actions">
            {turn.summary && (
              <ActionButton
                className="ibtn ibtn-xs"
                onClick={() => copyText(turn.summary ?? "")}
                aria-label={oneAgentAcp() ? "Copy reply" : "Copy Kai's reply"}
                data-tip="Copy"
              >
                <Ic n="copy" s={13} />
              </ActionButton>
            )}
            {turn.finished_at && <span className="faint">{ago(ms(turn.finished_at))}</span>}
            {mine && (
              <ContextUsage
                usage={{ input: turn.input_tokens, output: turn.output_tokens, cost: turn.cost_usd, model: turn.model ? modelName(turn.model) : null }}
              />
            )}
            {turn.files_changed.length > 0 && (
              <button className="kt-lines" onClick={() => onChanges(turn.id)} data-tip="Open these changes">
                <Ic n="git-compare" s={12} />
                {turn.files_changed.length} file{turn.files_changed.length > 1 ? "s" : ""}
                <span className="plus">+{added}</span>
                <span className="minus">−{removed}</span>
              </button>
            )}
          </div>
        </ChatTranscriptReply>
      )}
      {turn.commit_sha && (
        <Checkpoint
          label={
            <span>
              {turn.revert_of ? "Reverted" : `Turn ${turn.turn}`} · <span className="mono">{turn.commit_sha.slice(0, 7)}</span>
              {turn.branch ? <span className="faint"> on {turn.branch}</span> : null}
            </span>
          }
        >
          {turn.can_revert && !busy && (
            <button className="kt-lines" disabled={revert.isPending} onClick={() => revert.mutate(turn.id)}>
              <Ic n="undo-2" s={12} />
              Revert this turn
            </button>
          )}
        </Checkpoint>
      )}
    </div>
  );
}

/** The panes a session can show beside it; the address keeps the open ones (`panel=changes,files`). */
const paneList = (value: string | null, PANES: typeof CODING_VIEWS): CodingPaneId[] =>
  (value ?? "")
    .split(",")
    .map((v) => (v === "coding" ? "changes" : v))
    .filter((v): v is CodingPaneId => /^(changes|files|terminal|review|browser)$|^(terminal|browser)-[1-9]\d{0,5}$/.test(v))
    .filter((v) => PANES.some((p) => p.id === codingPaneType(v)))
    .filter((v, i, all) => all.indexOf(v) === i);

export function Session({ cs, readOnly = false, inProjectDialog = false }: { cs: CodingSession; readOnly?: boolean; inProjectDialog?: boolean }) {
  const ws = live.ws?.id;
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: cs.project_id } : undefined), [ws, cs.project_id]);
  const project = proj(cs.project_id);
  const turnsQuery = useCodingSession(scope, cs.session_id);
  const turns = turnsQuery.data ?? [];
  const latest = turns.at(-1);
  const [codingMode, setCodingMode] = useState<"plan" | "build">("build");
  // The open session is followed as it happens; its turns land in the query above.
  const streamConnection = useCodingSessionStream(scope, cs.session_id, turns.some(isOpenTurn));
  const writing = useCodingLive(cs.session_id);
  const decide = useDecideCoding(scope, cs.issue_key);
  const stop = useStopCoding(scope, cs.issue_key);
  const recover = useRecoverCoding(scope, cs.issue_key);
  const revert = useRevertCoding(scope, cs.issue_key, defaultApproval());
  const follow = useFollowUp(scope, cs.session_id, cs.issue_key, defaultApproval());
  // While Kai works, a message steers the turn (when it can take one) or waits as the next turn, as in Claude Code.
  const codingInputs = useCodingInputs(scope, cs.session_id).data ?? [];
  const sendInput = useSendCodingInput(scope, cs.session_id);
  const cancelInput = useCancelCodingInput(scope, cs.session_id);
  const [pickedKind, setPickedKind] = useState<"steer" | "queue" | null>(null);
  const retryInput = useRef<{ signature: string; client_id: string } | null>(null);
  const search = useRoute().search;
  // The open panes: the address's (`panel=`, Files for a `file=` link), else the ones last open in this browser.
  const [lastPanes, setLastPanes] = useStoredText("dotrix.coding.panes", "");
  const [dialogPanes, setDialogPanes] = useState("");
  const [dialogLink, setDialogLink] = useState<Record<string, string>>({});
  const asked = inProjectDialog ? dialogPanes : search.get("panel");
  // Browser is a pane only in the desktop app, and only while it's on there (Settings → Browser).
  const browserOff = useBrowserSettings()?.enabled === false;
  const PANES = useMemo(() => CODING_VIEWS.filter((view) => view.id !== "browser" || !browserOff), [browserOff]);
  const panes = paneList(asked ?? (search.has("file") ? "files" : lastPanes), PANES);
  const setPanes = (next: CodingPaneId[], extra: Record<string, string> = {}) => {
    if (inProjectDialog) {
      setDialogPanes(next.join(","));
      if (!next.length || Object.keys(extra).length) setDialogLink(extra);
      return;
    }
    const query = new URLSearchParams(search);
    // Opening a file or a turn sets them; closing the last pane lets them go.
    for (const key of !next.length || Object.keys(extra).length ? ["panel", "file", "line", "turn", "ref"] : ["panel"]) query.delete(key);
    if (next.length) query.set("panel", next.join(","));
    for (const [key, value] of Object.entries(extra)) query.set(key, value);
    go("codes", {}, { search: query.toString(), replace: true });
    setLastPanes(next.join(","));
  };
  const [activePane, setActivePane] = useActivePane(panes);
  const openPane = (view: CodingView, extra: Record<string, string> = {}) => {
    setActivePane(view);
    setPanes(panes.includes(view) ? panes : [...panes, view], extra);
  };
  const addPane = (view: CodingView) => {
    const id = newCodingPane(view, panes);
    setActivePane(id);
    if (!panes.includes(id)) setPanes([...panes, id]);
  };
  const closePane = (view: CodingPaneId) => setPanes(panes.filter((v) => v !== view));
  const togglePane = (view: CodingView) => (panes.includes(view) ? closePane(view) : openPane(view));
  // The address always says which panes are open (the list beside the session folds for them: screens/Coding.tsx).
  useEffect(() => {
    if (!inProjectDialog && panes.length && !search.has("panel")) setPanes(panes);
  });
  // The session's details (environment, background tasks, PR, outputs, usage): a popover anchored under its button across viewports.
  const [detailsPop, setDetailsPop] = useState(false);
  const toggleDetails = () => setDetailsPop((open) => !open);
  /** A file the session changed, opened in Files (in the latest turn that changed it, or the latest). */
  const openPath = (path: string, turnId?: string) => {
    const owner = turnId ?? [...turns].reverse().find((t) => t.files_changed.some((f) => fileOf(f) === path))?.id ?? latest?.id;
    setDetailsPop(false);
    openPane("files", { file: path, ...(owner ? { turn: owner } : {}) });
  };
  const openChanges = (turnId?: string) => {
    setDetailsPop(false);
    openPane("changes", turnId ? { turn: turnId } : {});
  };
  // In the desktop app, Kai asking for its browser tab in this session opens the Browser pane (components/BrowserPane.tsx makes the tab).
  const showBrowser = useRef(openPane);
  showBrowser.current = openPane;
  useEffect(() => desktopBrowser()?.onKai((request) => request.sessionId === cs.session_id && showBrowser.current("browser")), [cs.session_id]);
  // Claude Code's shortcuts: ⌘/Ctrl+\ closes the panes, ⌘/Ctrl+Shift+D the changes, Ctrl+` the terminal.
  const keys = useRef({ panes, togglePane, setPanes });
  keys.current = { panes, togglePane, setPanes };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key === "\\" && keys.current.panes.length) {
        e.preventDefault();
        keys.current.setPanes([]);
      } else if (mod && e.shiftKey && e.key.toLowerCase() === "d") {
        e.preventDefault();
        keys.current.togglePane("changes");
      } else if (e.ctrlKey && e.key === "`") {
        e.preventDefault();
        keys.current.togglePane("terminal");
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  const t = isLive() ? { id: cs.issue_key, key: cs.issue_key } : D().tasks.find((x) => x.key === cs.issue_key);
  // People see Kai; the engine underneath (cs.agent) stays on the run and in the logs.
  const kai = CODING_AGENT.name;
  const [ask, setAsk] = useState("");
  // The next turn's effort (undefined: the session's last) and worker (from "/"), as in a new session.
  const [nextEffort, setNextEffort] = useState<string | null | undefined>(undefined);
  const [helper, setHelper] = useState<WorkerName | null>(null);
  const [cmd, setCmd] = useState<string | null>(null);
  const [cmdHl, setCmdHl] = useState(0);
  const sessionEfforts = useCodingAvailability(cs.location === "local" ? undefined : scope).data?.efforts;
  const [label0, c] = STATUS[cs.status];
  const label = latest ? statusLabel(latest) : label0;
  const busy = BUSY.includes(cs.status) || cs.state === "closed";
  // Kai is on a turn (or one waits): what you type goes to it, steering or queued, rather than as a follow-up.
  const working = cs.state !== "closed" && Boolean(latest) && BUSY.includes(latest!.status);
  const steerable = Boolean(latest?.accepts_steering);
  const inputKind: "steer" | "queue" = steerable ? (pickedKind ?? "steer") : "queue";
  // The latest turn that reached the PR: CI runs on its commit.
  const pushed = [...turns].reverse().find((t) => t.commit_sha && t.pr_number);
  // A screenshot opened large over everything; Escape or a click closes it.
  const [shot, setShot] = useState<{ src: string; name: string } | null>(null);
  // The title's menu and the panes menu (the "…"), closed by a click elsewhere or Escape.
  const [menu, setMenu] = useState<null | "title" | "panes">(null);
  useEffect(() => {
    if (!shot && !menu && !detailsPop) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (shot) return;
      setMenu(null);
      setDetailsPop(false);
    };
    const away = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      if (menu && !target.closest(".cs-menu, [data-menu]")) setMenu(null);
      if (detailsPop && !target.closest(".cs-details-pop, [data-details]")) setDetailsPop(false);
    };
    document.addEventListener("keydown", esc);
    document.addEventListener("mousedown", away);
    return () => {
      document.removeEventListener("keydown", esc);
      document.removeEventListener("mousedown", away);
    };
  }, [shot, menu, detailsPop]);
  useEffect(() => {
    setMenu(null);
    setDetailsPop(false);
  }, [cs.session_id]);
  const send = () => {
    const message = ask.trim();
    if (!message) return;
    if (working) {
      // The same message sent again (a retry) keeps its id, so it's sent once.
      const signature = JSON.stringify([cs.session_id, message, inputKind, codingMode]);
      const retry = retryInput.current;
      const client_id = retry?.signature === signature ? retry.client_id : crypto.randomUUID();
      retryInput.current = { signature, client_id };
      sendInput.mutate(
        { client_id, kind: inputKind, message, work_mode: codingMode, approval_mode: latest?.approval_mode ?? null },
        {
          onSuccess: (sent) => {
            retryInput.current = null;
            // The turn had just finished: this is a follow-up after all.
            if (!sent) follow.mutate({ message, work_mode: codingMode });
          },
        },
      );
      setAsk("");
      return;
    }
    if (busy) return;
    follow.mutate({
      message,
      work_mode: codingMode,
      ...(nextEffort !== undefined ? { effort: nextEffort ?? "default" } : {}),
      ...(helper ? { helper } : {}),
    });
    setAsk("");
    setHelper(null);
  };
  const sessionRegistry = useApi(skillRegistry, [live.ws?.id]).data;
  const sessionSkills = useMemo(() => codingSlashSkills(sessionRegistry?.items), [sessionRegistry]);
  const followCommands = cmd === null || working ? [] : matchingCommands(cmd, { noCommands: codingMode === "plan", issues: false, skills: sessionSkills });
  const runFollowCommand = (name: string) => {
    const cleaned = withoutTrigger(ask);
    setCmd(null);
    setCmdHl(0);
    const chosen = SLASH_COMMANDS.find((c) => c.cmd === name);
    if (chosen?.worker) {
      setAsk(cleaned);
      setHelper(chosen.worker);
    } else {
      setAsk(`${cleaned ? `${cleaned}\n` : ""}Use skill \`${name}\`: `);
    }
  };
  const followEffortLevels = latest?.model ? sessionEfforts?.[latest.model] : undefined;
  const followEffort = nextEffort !== undefined ? nextEffort : (latest?.effort ?? null);
  const box = useRef<HTMLTextAreaElement>(null);
  // The message box grows with what's typed, up to about eight lines.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    if (!ask) {
      el.style.height = "";
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [ask]);
  const shotSrc = (runId: string, index: number) => `/v1/workspaces/${ws}/projects/${cs.project_id}/coding/runs/${runId}/screenshots/${index}`;
  const details = (
    <SessionDetails
      scope={scope}
      cs={cs}
      turns={turns}
      onOpenFile={openPath}
      onOpenChanges={openChanges}
      onShot={(src, name) => setShot({ src, name })}
      shotSrc={shotSrc}
      onClose={() => setDetailsPop(false)}
      onRefresh={() => void turnsQuery.refetch()}
      refreshing={turnsQuery.isFetching}
    />
  );
  const detailsOn = detailsPop;
  return (
    <div className="conv">
      <div className="conv-main">
        <SessionHeader className="cs-meta">
          <div className="cs-title-wrap">
            <button
              className={`cs-title ${menu === "title" ? "on" : ""}`}
              data-menu
              onClick={() => setMenu(menu === "title" ? null : "title")}
              aria-haspopup="menu"
              aria-expanded={menu === "title"}
              aria-label="Session actions"
            >
              <span className={`badge ${c}`}>{label}</span>
              <Ic n="chevron-down" s={13} />
            </button>
            {menu === "title" && (
              <div className="pop cs-menu" role="menu" aria-label="Session">
                {t && cs.issue_key && (
                  <button role="menuitem" onClick={() => (setMenu(null), openTask(t.id))}>
                    <Ic n="circle-dot" s={14} />
                    Open {cs.issue_key}
                  </button>
                )}
                {cs.thread_id && (
                  <button role="menuitem" onClick={() => (setMenu(null), go("chat", {}, { search: `thread=${cs.thread_id}&project=${cs.project_key}` }))}>
                    <Ic n="message-square" s={14} />
                    Open the conversation it came from
                  </button>
                )}
                {cs.pr_url && (
                  <a role="menuitem" href={cs.pr_url} target="_blank" rel="noreferrer" onClick={() => setMenu(null)}>
                    <Ic n="git-pull-request" s={14} />
                    Open pull request #{cs.pr_number}
                  </a>
                )}
                <button role="menuitem" onClick={() => (setMenu(null), copyText(location.href))}>
                  <Ic n="link" s={14} />
                  Copy a link to this session
                </button>
              </div>
            )}
          </div>
          {cs.thread_id && (
            // Started from a conversation: its outcome goes back there (it stays private to whoever started it).
            <span className="cs-from" data-tip="Started from a conversation">
              <Ic n="message-square" s={13} />
            </span>
          )}
          <span className="sp" />
          {streamConnection !== "live" && (
            <span className={`badge ${streamConnection === "offline" ? "red" : "amber"}`} role="status" aria-live="polite">
              <Ic
                n={streamConnection === "offline" ? "wifi-off" : "spinner-gap"}
                s={11}
                cls={streamConnection === "reconnecting" ? "animate-spin" : undefined}
              />
              {streamConnection === "offline" ? "Offline" : "Reconnecting…"}
            </span>
          )}
          {(latest?.files_changed?.length ?? 0) > 0 && latest && (
            <LineCounts files={latest.files_changed} onClick={() => openChanges(latest.id)} tip="Open changes" />
          )}
          {pushed?.ci_state && (
            <button
              className={`pillbtn cs-ci-pill ${pushed.ci_state}`}
              onClick={() => openPane(pushed.ci_state === "failed" ? "review" : "terminal")}
              data-tip={`CI ${pushed.ci_state}`}
              aria-label={`CI ${pushed.ci_state}`}
            >
              <Ic n={pushed.ci_state === "passed" ? "circle-check" : "circle-x"} s={12} />
              CI
            </button>
          )}
          <button
            className={`cs-view ${detailsOn ? "on" : ""}`}
            data-details
            onClick={toggleDetails}
            aria-pressed={detailsOn}
            aria-label="Session details"
            data-tip={detailsOn ? undefined : "Details"}
          >
            <Ic n="list-bullets" s={16} />
          </button>
          {/* Last in the bar, where the session meets the panes: shows them (Changes first) or hides them all. */}
          <button
            className={`cs-view cs-pane-toggle ${panes.length ? "on" : ""}`}
            onClick={() => {
              setPanes(panes.length ? [] : ["changes"]);
              setMenu(null);
            }}
            aria-pressed={panes.length > 0}
            aria-label={panes.length ? "Hide the panes" : "Show the panes"}
            data-tip={panes.length ? "Hide panes" : "Show panes"}
          >
            <Ic n="square-padding-right" s={16} />
          </button>
        </SessionHeader>
        {shot && (
          <Lightbox
            isOpen
            hasZoom
            onOpenChange={(open) => {
              if (!open) setShot(null);
            }}
            media={{ src: shot.src, alt: `Screenshot: ${shot.name}`, caption: shot.name }}
          />
        )}
        {detailsPop && (
          <div className="pop cs-details-pop" role="dialog" aria-label="Session details">
            {details}
          </div>
        )}
        <ChatLayout
          className="kunl-chat-layout"
          density={S.prefs.density === "compact" ? "compact" : "balanced"}
          composer={
            cs.draft_workspace && !busy ? (
              <div className="chat-input row" style={{ gap: 8, justifyContent: "space-between" }}>
                <span className="faint">This private draft can’t take follow-ups.</span>
                {project && cs.thread_id && !inProjectDialog && (
                  <ActionButton
                    className="btn btn-sm btn-secondary"
                    onClick={() =>
                      cs.thread_id && go("chat", {}, { search: `project=${encodeURIComponent(project.key)}&thread=${encodeURIComponent(cs.thread_id)}` })
                    }
                  >
                    Back to Project Chat
                  </ActionButton>
                )}
              </div>
            ) : readOnly ? (
              <p className="faint chat-input">Past coding session · read only</p>
            ) : (
              <div className="chat-input kt-input kunl-composer-wrap">
                {latest && <KaiBackground run={latest} kai={kai} />}
                {working && (
                  <div className="chat-delivery-row">
                    <label htmlFor="coding-delivery-kind">Send as</label>
                    <SelectField
                      id="coding-delivery-kind"
                      size="sm"
                      className="chat-delivery-select"
                      aria-label="Delivery action"
                      value={inputKind}
                      onValueChange={(value) => setPickedKind(value as "steer" | "queue")}
                      options={[...(steerable ? [{ value: "steer", label: "Steer this turn" }] : []), { value: "queue", label: "Queue for the next turn" }]}
                    />
                  </div>
                )}
                <Queue
                  entries={codingInputs
                    .filter(
                      (item) =>
                        item.status === "pending" ||
                        item.status === "sending" ||
                        item.status === "rejected" ||
                        (item.status === "accepted" && item.run_id === latest?.id),
                    )
                    .slice(0, 20)
                    .reverse()
                    .map((item) => ({
                      id: item.id,
                      kind: item.kind,
                      message: item.message,
                      status: item.status,
                      error: item.note,
                      said:
                        item.status === "accepted"
                          ? `${kai} has it`
                          : item.status === "rejected"
                            ? "Not delivered"
                            : item.status === "sending"
                              ? "Sending…"
                              : item.kind === "steer"
                                ? `Waiting for ${kai}'s next step`
                                : "Waiting for this turn to end",
                      onCancel: item.status === "pending" ? () => cancelInput.mutate(item.id) : undefined,
                      cancelling: cancelInput.isPending,
                    }))}
                />
                <div className="kunl-composer-wrap" style={{ position: "relative" }}>
                  {cmd !== null && followCommands.length > 0 && (
                    <>
                      <span className="pick-veil" aria-hidden onClick={() => setCmd(null)} />
                      <CommandMenu items={followCommands} highlighted={cmdHl % followCommands.length} onHighlight={setCmdHl} onPick={runFollowCommand} />
                    </>
                  )}
                  <ChatComposer
                    value={ask}
                    isDisabled={busy && !working}
                    isStopShown={Boolean(latest?.can_stop && (latest.status === "running" || latest.status === "queued") && !ask.trim())}
                    onSubmit={send}
                    footerActions={
                      <div className="cmp-footer-left">
                        <CodingOptions
                          mode={codingMode}
                          setMode={setCodingMode}
                          local={latest?.location === "local"}
                          disabled={busy && !(working && inputKind === "queue")}
                          placement="above"
                          focusInput={() => box.current?.focus()}
                        />
                        <span className="cmp-status-badge accent" aria-label={`Coding mode: ${codingMode === "plan" ? "Plan" : "Build"}`} data-tip="Mode">
                          <Ic n={codingMode === "plan" ? "list-checks" : "hammer"} s={12} />
                          <span>{codingMode === "plan" ? "Plan" : "Build"}</span>
                        </span>
                        {latest?.approval_mode && (
                          <span
                            className={`cmp-status-badge ${latest.approval_mode === "auto" ? "amber" : ""}`}
                            aria-label={`Approval mode: ${modeName(latest.approval_mode)}`}
                            data-tip="Approvals"
                          >
                            <Ic n="shield-check" s={12} />
                            <span>{modeName(latest.approval_mode)}</span>
                          </span>
                        )}
                      </div>
                    }
                    input={
                      <textarea
                        data-kunl-control
                        className="composer-textarea"
                        ref={box}
                        rows={1}
                        placeholder={
                          cs.state === "closed"
                            ? "This session is closed"
                            : working && inputKind === "steer"
                              ? `Tell ${kai} something while it works`
                              : working
                                ? `Queue a message for ${kai}'s next turn`
                                : (latest?.questions ?? []).length
                                  ? `Answer ${kai}'s questions`
                                  : `Ask ${kai} for a follow-up on the same branch`
                        }
                        value={ask}
                        disabled={busy && !working}
                        onChange={(e) => {
                          setAsk(e.target.value);
                          const typed = typedTrigger(e.target.value.slice(0, e.target.selectionStart));
                          setCmd(typed?.kind === "command" && !working ? typed.query : null);
                          setCmdHl(0);
                        }}
                        aria-label="Follow-up"
                        onKeyDown={(e) => {
                          if (cmd !== null && followCommands.length) {
                            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                              e.preventDefault();
                              setCmdHl((cmdHl + (e.key === "ArrowDown" ? 1 : followCommands.length - 1)) % followCommands.length);
                              return;
                            }
                            if ((e.key === "Enter" && !e.metaKey && !e.ctrlKey) || e.key === "Tab") {
                              e.preventDefault();
                              runFollowCommand(followCommands[cmdHl % followCommands.length]!.cmd);
                              return;
                            }
                          }
                          if (e.key === "Escape" && cmd !== null) {
                            e.stopPropagation();
                            setCmd(null);
                            return;
                          }
                          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                            e.preventDefault();
                            send();
                          }
                        }}
                      />
                    }
                    header={helper && !working ? <WorkerChip worker={helper} onRemove={() => setHelper(null)} /> : undefined}
                    sendActions={
                      <>
                        <ComposerModel model={latest?.model} empty={cs.location === "local" ? "Model managed locally" : "Model not recorded"} />
                        {!working && cs.location !== "local" && (
                          <EffortPick value={followEffort} effort={followEffortLevels} onChange={(value) => setNextEffort(value)} />
                        )}
                      </>
                    }
                    sendButton={
                      <>
                        {latest?.can_stop && (latest.status === "running" || latest.status === "queued") && !ask.trim() ? (
                          <ChatSendButton isStopShown isDisabled={stop.isPending} onStop={() => stop.mutate(latest.id)} aria-label="Stop coding turn" />
                        ) : (
                          <ChatSendButton
                            status={sendInput.isPending || follow.isPending ? "sending" : busy && !working ? "waiting" : "ready"}
                            isDisabled={(busy && !working) || !ask.trim() || follow.isPending || sendInput.isPending}
                            onSend={send}
                          />
                        )}
                      </>
                    }
                  />
                </div>
                <div className="kt-foot">
                  <span className="sp" />
                  {cs.location !== "local" && cs.sandbox && (
                    <span
                      className={`sd-state ${cs.sandbox}`}
                      data-tip={
                        cs.sandbox === "warm"
                          ? "Sandbox ready"
                          : cs.sandbox === "asleep"
                            ? "Sandbox asleep: it wakes on the next turn"
                            : "No sandbox: the next turn starts one"
                      }
                      aria-label={`Sandbox ${cs.sandbox}`}
                    />
                  )}
                </div>
              </div>
            )
          }
        >
          <ChatMessageList followKey={latest?.id ?? cs.session_id}>
            <div className="chat-col kt-col">
              {turns.map((turn) => (
                <Fragment key={turn.id}>
                  <KaiTurn
                    turn={turn}
                    issueTitle={cs.issue_title}
                    busy={busy}
                    revert={revert}
                    onPath={openPath}
                    onChanges={openChanges}
                    onShot={(src, name) => setShot({ src, name })}
                    shotSrc={shotSrc}
                    writing={writing[turn.id]}
                  />
                  <BackgroundTasks scope={scope} run={turn} />
                </Fragment>
              ))}
              {!busy && latest && (latest.questions ?? []).length > 0 && (
                <div className="change" aria-label={`${kai}'s questions`}>
                  <div className="change-h">
                    <Ic n="question" s={14} />
                    <b style={{ fontWeight: 500 }}>{kai} has questions</b>
                  </div>
                  <div className="change-b">
                    <ol className="cs-plan-list">
                      {(latest.questions ?? []).map((question, index) => (
                        <li key={index}>{question}</li>
                      ))}
                    </ol>
                  </div>
                  {!readOnly && (
                    <div className="change-f">
                      <span className="sp" />
                      <ActionButton className="btn btn-sm btn-primary" onClick={() => box.current?.focus()}>
                        Answer
                      </ActionButton>
                    </div>
                  )}
                </div>
              )}
              {latest?.plan_result &&
                (() => {
                  const planTasks = Array.isArray(latest.plan_result.tasks) ? latest.plan_result.tasks : [];
                  const planCriteria = Array.isArray(latest.plan_result.acceptance_criteria) ? latest.plan_result.acceptance_criteria.map(String) : [];
                  const planQuestions = Array.isArray(latest.plan_result.open_questions) ? latest.plan_result.open_questions.map(String) : [];
                  return (
                    <div className="change" aria-label={oneAgentAcp() ? "Agent's saved plan" : "Kai's saved plan"}>
                      <div className="change-h">
                        <Ic n="list-checks" s={14} />
                        <b style={{ fontWeight: 500 }}>{String(latest.plan_result.title ?? "Implementation plan")}</b>
                        <span className="badge">Saved plan</span>
                      </div>
                      <div className="agent-plan-body">
                        {Boolean(latest.plan_result.summary) && <p style={{ margin: 0 }}>{String(latest.plan_result.summary)}</p>}
                        <PlanSteps
                          title={`${planTasks.length} task${planTasks.length === 1 ? "" : "s"}`}
                          steps={planTasks.map((planTask) => ({
                            title: String(planTask.title ?? ""),
                            detail: planTask.detail ? String(planTask.detail) : undefined,
                            note: Array.isArray(planTask.depends_on) && planTask.depends_on.length ? `after ${planTask.depends_on.join(", ")}` : undefined,
                          }))}
                        />
                        <TraceList title="Acceptance criteria" items={planCriteria} icon="check-square" />
                        <TraceList title="Open questions" items={planQuestions} icon="question" />
                      </div>
                      {!readOnly && (
                        <div className="change-f">
                          <span className="sp" />
                          {planTasks.length > 1 && (
                            <ActionButton
                              className="btn btn-sm btn-secondary"
                              disabled={busy || follow.isPending}
                              title="A turn for each task, in order: the next starts when one finishes, and you can cancel what's left"
                              onClick={() =>
                                follow.mutate({
                                  message: "Build the selected plan, one task at a time",
                                  work_mode: "build",
                                  source_plan_id: latest.id,
                                  step_by_step: true,
                                })
                              }
                            >
                              Build step by step
                            </ActionButton>
                          )}
                          <ActionButton
                            className="btn btn-sm btn-primary"
                            disabled={busy || follow.isPending}
                            onClick={() =>
                              follow.mutate({
                                message: "Build the selected plan",
                                work_mode: "build",
                                source_plan_id: latest.id,
                              })
                            }
                          >
                            <Ic n="hammer" s={12} />
                            Build this plan
                          </ActionButton>
                        </div>
                      )}
                    </div>
                  );
                })()}
              {latest?.status === "awaiting_approval" && (
                <div className="change">
                  <div className="change-h">
                    <Ic n="shield-check" s={14} />
                    <b style={{ fontWeight: 500 }}>Waiting for someone who may approve agent changes</b>
                  </div>
                  <div className="change-f">
                    <span className="sp" />
                    {latest.can_decide && (
                      <>
                        <ActionButton
                          className="btn btn-sm btn-secondary"
                          disabled={decide.isPending}
                          onClick={() => decide.mutate({ runId: latest.id, decision: "reject" })}
                        >
                          Reject
                        </ActionButton>
                        <ActionButton
                          className="btn btn-sm btn-primary"
                          disabled={decide.isPending}
                          onClick={() => decide.mutate({ runId: latest.id, decision: "approve" })}
                        >
                          <Ic n="check" s={13} />
                          Approve
                        </ActionButton>
                      </>
                    )}
                  </div>
                </div>
              )}
              {latest?.status === "draft_ready" && scope && (
                <div className="change-f row">
                  <span>Private draft · nothing published</span>
                  <span className="sp" />
                  <a className="btn btn-sm btn-secondary" href={codingDraftHref(scope, latest.id)}>
                    Download patch
                  </a>
                </div>
              )}
              {latest?.status === "changes_ready" && (
                <div className="change" role="group" aria-label="Changes waiting to be accepted">
                  <div className="change-h">
                    <Ic n="shield-check" s={14} />
                    <b style={{ fontWeight: 500 }}>Changes ready for review</b>
                    <span className="sp" />
                    <LineCounts files={latest.files_changed} onClick={() => openChanges(latest.id)} tip="Open the changes" />
                  </div>
                  {latest.files_changed.length > 0 && (
                    <div className="change-b mono" style={{ fontSize: 12, display: "flex", flexDirection: "column", gap: 2 }}>
                      {latest.files_changed.map((f) => (
                        <span key={fileOf(f)} className="row" style={{ gap: 8 }}>
                          <button className="path-link trunc grow" onClick={() => openPath(fileOf(f), latest.id)} data-tip="Open in Files">
                            {fileOf(f)}
                          </button>
                          <span style={{ color: "var(--green)" }}>+{String(f.added ?? 0)}</span>
                          <span style={{ color: "var(--red)" }}>-{String(f.removed ?? 0)}</span>
                        </span>
                      ))}
                    </div>
                  )}
                  {(latest.ci_sensitive ?? []).length > 0 && <CiSensitiveNote files={latest.ci_sensitive ?? []} />}
                  <div className="change-f">
                    <span className="faint" style={{ fontSize: 12 }}>
                      Pushes to {latest.branch ? <InlineCode>{latest.branch}</InlineCode> : "a new branch"}
                    </span>
                    <span className="sp" />
                    {latest.can_stop && !latest.can_decide && (
                      <ActionButton className="btn btn-sm btn-secondary" disabled={stop.isPending} onClick={() => stop.mutate(latest.id)}>
                        Discard
                      </ActionButton>
                    )}
                    {latest.can_decide && (
                      <>
                        <ActionButton
                          className="btn btn-sm btn-secondary"
                          disabled={decide.isPending}
                          onClick={() => decide.mutate({ runId: latest.id, decision: "reject" })}
                        >
                          Discard
                        </ActionButton>
                        <ActionButton
                          className="btn btn-sm btn-primary"
                          disabled={decide.isPending}
                          onClick={() => decide.mutate({ runId: latest.id, decision: "approve" })}
                        >
                          <Ic n="check" s={13} />
                          Accept and push
                        </ActionButton>
                      </>
                    )}
                  </div>
                </div>
              )}
              {pushed?.ci_state && (
                <CiCard turn={pushed} scope={scope} canFix={!readOnly && !busy && !follow.isPending} onFix={(message) => follow.mutate(message)} />
              )}
              {turns.length === 0 && (turnsQuery.isLoading || follow.isPending) && (
                <div className="row muted" style={{ gap: 8, padding: "12px 0", fontSize: 13 }} role="status" aria-live="polite">
                  <Ic n="spinner-gap" s={14} cls="animate-spin" />
                  <span>
                    {codeInitLabel({
                      loading: turnsQuery.isLoading,
                      submitting: follow.isPending,
                      queued: false,
                      hasTurns: false,
                      location: cs.location,
                    })}
                  </span>
                </div>
              )}
              {(latest?.status === "running" || latest?.status === "queued") && (
                <div className="row" style={{ gap: 8 }} role="status" aria-live="polite">
                  <span className="chat-typing">
                    <i />
                    <i />
                    <i />
                  </span>
                  <span className="muted" style={{ fontSize: 12.5 }}>
                    {codeInitLabel({
                      loading: false,
                      submitting: false,
                      queued: latest.status === "queued",
                      hasTurns: turns.length > 0,
                      location: cs.location,
                    }) ?? `${kai} is working`}
                  </span>
                </div>
              )}
              {latest?.status === "recovery_required" && (
                <div className="change" role="status">
                  <div className="change-h">
                    <Ic n="shield-check" s={14} />
                    <b style={{ fontWeight: 500 }}>This turn was cut off before it finished</b>
                  </div>
                  <div className="change-f">
                    <span className="faint" style={{ fontSize: 12 }}>
                      {latest.error || "Check GitHub to see what it published before another turn."}
                    </span>
                    <span className="sp" />
                    {latest.can_recover && (
                      <>
                        <ActionButton
                          className="btn btn-sm btn-secondary"
                          disabled={recover.isPending}
                          onClick={() => recover.mutate({ runId: latest.id, action: "discard" })}
                        >
                          Discard
                        </ActionButton>
                        <ActionButton
                          className="btn btn-sm btn-primary"
                          disabled={recover.isPending}
                          onClick={() => recover.mutate({ runId: latest.id, action: "check" })}
                        >
                          <Ic n="refresh-cw" s={12} />
                          Check and recover
                        </ActionButton>
                      </>
                    )}
                  </div>
                </div>
              )}
            </div>
          </ChatMessageList>
        </ChatLayout>
      </div>
      {panes.length > 0 && (
        <CodingPanes
          scope={scope}
          cs={cs}
          active={activePane}
          views={panes}
          linkSearch={inProjectDialog ? new URLSearchParams(dialogLink) : undefined}
          items={PANES}
          onAdd={addPane}
          onSelect={setActivePane}
          onOpen={openPane}
          onClose={closePane}
          onCloseAll={() => setPanes([])}
          onAskFix={readOnly ? undefined : setAsk}
          fixLabel={`Ask ${CODING_AGENT.name} to fix`}
        />
      )}
    </div>
  );
}
