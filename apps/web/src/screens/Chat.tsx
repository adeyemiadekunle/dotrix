import { ActionButton } from "@dotrix/ui/components/action-button";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { ChatMessage } from "@dotrix/ui/components/chat/chat-message";
import { ChatTypingIndicator } from "@dotrix/ui/components/chat/chat-typing-indicator";
import { SelectField } from "@dotrix/ui/components/select";
import {
  ChangeCard,
  ChatComposer,
  ChatComposerInput,
  ChatLayout,
  ChatMessageList,
  ChatSendButton,
  ComplexSelector,
  DesignButton,
  InlineCode,
  LimitNotice,
  chatInitLabel,
  chatPromptReceipt,
  useAtPicker,
} from "../shared/conversation";
// dotrix's workspace Chat: conversations grouped by project (and
// "General"), a new chat with project, agent, and model; replies with what the agent did
// and the changes it proposes; and a card for each of Kai's sessions started from a conversation, linking to it in Codes.
// Conversations and sessions come from the API (TanStack Query); projects, people, and issues still from the store.
// URL: ?thread=ID&project=KEY (or &across=1), ?project=KEY (new chat), ?q=, ?agent=. Older ?session= and ?tab=coding links open in Codes.
import { Fragment, useEffect, useMemo, useRef, useState } from "react";

import {
  isActive,
  modelName,
  runTitle,
  useContinueRun,
  useCompactThread,
  useRunSteps,
  useModels,
  useChatRuntimeOptions,
  useRunStream,
  useSendMessage,
  useChatInputs,
  useSubmitChatInput,
  useCancelChatInput,
  useStopRun,
  useThread,
  useThreadPlans,
  useWorkspaceThreads,
  wasStopped,
  WORK_MODES,
  MODE_ICONS,
  APPROVAL_MODES,
  type AgentId,
  type ApprovalMode,
  type ChatRuntime,
  type Plan,
  type Run,
  type RunStreamState,
  type WorkMode,
} from "@/lib/agent";
import {
  useCodingSession,
  useCodingSessions,
  useDecideCoding,
  useRecoverCoding,
  useRevertCoding,
  statusLabel,
  useStopCoding,
  type CodingSession,
} from "@/lib/coding";
import { useCrossConversations, useCrossStream, useCrossThread, useSendCross, useStopCross } from "@/lib/conversations";
import type { Scope } from "@/lib/issues";
import { approvalModes, defaultApproval } from "../core/can";
import { Ic } from "../core/icons";
import { go, useRoute } from "../core/nav";
import { ago, greeting } from "../core/utils";
import { isLive, live } from "../data/live";
import { D, S, canSee, me, proj, projByKey, render } from "../data/store";
import { useAgents, useProjects } from "../data/lists";
import { Markdown } from "@/components/markdown";
import { PublishChatOutcome, RunApprovals } from "../features/chat";
import { PIcon } from "../ui/helpers";
import { moodOf } from "../core/presence";
import { Face } from "../ui/face";
import { toast } from "../ui/toast";
import { CODING_AGENT, CODING_TOOLS } from "../core/team";
import { ComposerModel, LineCounts, SAMPLE_COMPOSER_MODELS, STATUS, openCoding } from "../features/coding";
import { useConversationTasks, useReviewRuns, type SpecialistTask } from "@/lib/team";
import {
  ApprovalPick,
  ChainOfThought,
  Message,
  Pending,
  Pick,
  PlanSteps,
  Queue,
  Reasoning,
  RunFailure,
  SessionHeader,
  SessionTabs,
  Subagents,
  TraceList,
  copyText,
  type Msg,
} from "../shared/conversation";
import { Trace, TraceIcon, TraceLine, TraceTitle } from "@dotrix/ui/components/trace";

const WAITING: CodingSession["status"][] = ["awaiting_approval", "changes_ready"];

const agentName = (h: string) =>
  CODING_TOOLS.some((tool) => tool.id === h || tool.id === `agent:${h}`) ? CODING_AGENT.name : (D().agents.find((a) => a.handle === h)?.name ?? h);
const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());
/** An agent as the store names it: the project manager is "auto". */
const handleOf = (a: string | null | undefined) => (!a || a === "project-manager" || a === "pm" ? "auto" : a);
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

// What fx does, under its composer.

function open(search: string) {
  go("chat", {}, { search });
}

/* ---------- the list ---------- */

/** A conversation in the list: one in a project, or one across projects. */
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

/** Kai's session, inline in the conversation it was started from: its latest turn, and what you can do about it. */
function SessionCard({ cs }: { cs: CodingSession }) {
  const ws = wsId();
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: cs.project_id } : undefined), [ws, cs.project_id]);
  const turns = useCodingSession(scope, cs.session_id).data ?? [];
  const latest = turns.at(-1);
  const decide = useDecideCoding(scope, cs.issue_key);
  const stop = useStopCoding(scope, cs.issue_key);
  const recover = useRecoverCoding(scope, cs.issue_key);
  const revert = useRevertCoding(scope, cs.issue_key, defaultApproval());
  const [label0, c] = STATUS[cs.status];
  const label = latest ? statusLabel(latest) : label0;
  const files = latest?.files_changed ?? [];
  const ready = latest?.status === "changes_ready";
  return (
    <div className="change" role="group" aria-label={`Kai on ${cs.issue_key}`} style={{ margin: "4px 0 12px" }}>
      <div className="change-h">
        <Ic n="code" s={14} />
        <b style={{ fontWeight: 500 }}>
          {CODING_AGENT.name} · <span className="mono">{cs.issue_key}</span> {cs.title || cs.issue_title}
        </b>
        <span className="sp" />
        <span className={`badge ${c}`}>{label}</span>
      </div>
      <div className="change-b row muted" style={{ gap: 10, flexWrap: "wrap", fontSize: 12.5 }}>
        <span>
          Turn {cs.turns} · {ago(ms(cs.updated_at))}
        </span>
        {cs.branch && (
          <span className="row" style={{ gap: 4 }}>
            <Ic n="git-branch" s={12} />
            <InlineCode>{cs.branch}</InlineCode>
          </span>
        )}
        {cs.pr_url && cs.pr_number && (
          <a href={cs.pr_url} target="_blank" rel="noreferrer" style={{ color: "var(--acc)" }}>
            PR #{cs.pr_number}
          </a>
        )}
        {files.length > 0 && latest && (
          <span className="row" style={{ gap: 6 }}>
            {files.length} file{files.length === 1 ? "" : "s"} changed
            <LineCounts files={files} onClick={() => openCoding(`session=${cs.session_id}&turn=${latest.id}&panel=changes`)} tip="Open the changes in Code" />
          </span>
        )}
      </div>
      {/* Each turn here: what Kai was asked (the conversation's own messages to it), and what it said back. */}
      {turns.some((t) => t.note || t.summary || t.error) && (
        <div className="change-b" style={{ display: "flex", flexDirection: "column", gap: 8, fontSize: 13 }} aria-label="Turns">
          {turns.map((t) => (
            <div key={t.id}>
              {t.note && (
                <div className="muted">
                  <b style={{ fontWeight: 500 }}>Turn {t.turn}:</b> {t.note}
                </div>
              )}
              {t.summary && <Markdown>{t.summary}</Markdown>}
              {t.error && <div style={{ color: "var(--red)" }}>{t.error}</div>}
            </div>
          ))}
        </div>
      )}
      <div className="change-f row" style={{ gap: 6 }}>
        {latest?.can_decide && (
          <>
            <ActionButton className="btn btn-sm btn-ghost" disabled={decide.isPending} onClick={() => decide.mutate({ runId: latest.id, decision: "reject" })}>
              {ready ? "Discard changes" : "Reject"}
            </ActionButton>
            <ActionButton
              className="btn btn-sm btn-primary"
              disabled={decide.isPending}
              onClick={() => decide.mutate({ runId: latest.id, decision: "approve" })}
            >
              {ready ? "Accept and push" : "Approve"}
            </ActionButton>
          </>
        )}
        {latest?.can_revert && (
          <ActionButton className="btn btn-sm btn-ghost" disabled={revert.isPending} onClick={() => revert.mutate(latest.id)}>
            Revert this turn
          </ActionButton>
        )}
        {latest?.can_stop && (
          <ActionButton className="btn btn-sm btn-secondary" disabled={stop.isPending} onClick={() => stop.mutate(latest.id)}>
            Stop
          </ActionButton>
        )}
        {latest?.can_recover && (
          <ActionButton className="btn btn-sm btn-secondary" disabled={recover.isPending} onClick={() => recover.mutate({ runId: latest.id, action: "check" })}>
            Check and recover
          </ActionButton>
        )}
        <span className="sp" />
        <ActionButton className="btn btn-sm btn-ghost" onClick={() => openCoding(`session=${cs.session_id}`)}>
          Open in Code
          <Ic n="arrow-right" s={12} />
        </ActionButton>
      </div>
    </div>
  );
}

/* ---------- a conversation ---------- */

/** One message as Chat draws it: what someone asked, or an agent's reply. */
/** A run as two messages: what was asked, and the agent's reply (as it's written, while it works). */
function RunMessages({ run, projectId, scope, stream }: { run: Run; projectId: string | null; scope: Scope | undefined; stream: RunStreamState | null }) {
  const cont = useContinueRun(scope);
  const limited = run.error_kind === "model_limit";
  const interrupted = run.status === "failed" && run.error_kind === "interrupted";
  const failed = ["failed", "cancelled", "blocked"].includes(run.status) && !limited;
  const text = stream ? stream.text : (run.reply ?? "");
  const reply: Msg = {
    id: `${run.id}-reply`,
    role: "agent",
    by: handleOf(run.agent),
    at: ms(run.finished_at ?? run.updated_at),
    // A failure is said as one, not as the agent's words (the provider's message can be anything: a quota, a refusal).
    text: failed ? (wasStopped(run) ? "Stopped." : "") : text,
    tokens: (run.input_tokens ?? 0) + (run.output_tokens ?? 0) || undefined,
  };
  const shows = !stream || stream.text;
  const broke = failed && !wasStopped(run);
  return (
    <>
      {run.source !== "coding_outcome" && (
        <Message
          m={{ id: run.id, role: "user", by: run.requested_by_id ?? D().me, at: ms(run.created_at), text: run.message || runTitle(run) }}
          projectId={projectId}
          tag={WORK_MODES.find(([v]) => v === run.work_mode)?.[1]}
          receipt={chatPromptReceipt(run.status, agentName(handleOf(run.agent)), {
            started: Boolean(run.reply || run.model_calls || run.input_tokens || run.approvals?.length),
          })}
        />
      )}
      {shows && (reply.text || run.approvals?.length || limited || broke) ? (
        <Message
          m={reply}
          projectId={projectId}
          sources={stream ? undefined : run.sources}
          usage={
            stream
              ? undefined
              : {
                  input: run.input_tokens,
                  cached: run.cached_input_tokens,
                  output: run.output_tokens,
                  calls: run.model_calls,
                  complete: run.usage_complete,
                  model: run.model ? modelName(run.model) : null,
                  mine: run.requested_by_id === D().me,
                }
          }
        >
          {stream && stream.activity && (
            <Trace className="agent-trace" aria-live="polite">
              <TraceLine status="running">
                <TraceIcon>
                  <Ic n="spinner-gap" cls="animate-spin" />
                </TraceIcon>
                <TraceTitle>{stream.activity}</TraceTitle>
              </TraceLine>
            </Trace>
          )}
          {broke && <RunFailure who={agentName(handleOf(run.agent))} message={run.error} />}
          {scope && !stream && run.status === "completed" && run.requested_by_id === D().me && !!run.reply && (
            <PublishChatOutcome scope={scope} runId={run.id} reply={run.reply} />
          )}
          {projectId && <RunApprovals run={run} scope={scope} />}
          {projectId && !stream && <RunSteps scope={scope} runId={run.id} />}
          {limited && projectId && (
            <LimitNotice
              said={run.error ?? undefined}
              resetsAt={run.resumes_at ? ms(run.resumes_at) : null}
              whenReset={run.continue_at_reset}
              onContinue={(whenReset) => cont.mutate({ runId: run.id, whenReset })}
            />
          )}
          {interrupted && projectId && run.requested_by_id === D().me && (
            <div className="row" style={{ gap: 8, marginTop: 8 }}>
              <span className="muted" style={{ fontSize: 12.5 }}>
                It goes on from where it stopped; any change it repeats waits for your approval.
              </span>
              <ActionButton className="btn btn-sm btn-secondary" disabled={cont.isPending} onClick={() => cont.mutate({ runId: run.id, whenReset: false })}>
                <Ic n="play" s={12} />
                Continue
              </ActionButton>
            </div>
          )}
        </Message>
      ) : null}
    </>
  );
}

/** What the agents did for a reply (kept after the run): a Subagent line each, folded until asked for. */
function SpecialistTasks({ tasks, scope }: { tasks: SpecialistTask[]; scope: Scope | undefined }) {
  return <Subagents tasks={tasks} approval={(task) => <TaskApproval scope={scope} id={task.id} />} />;
}

function TaskApproval({ scope, id }: { scope: Scope | undefined; id: string }) {
  const run = useReviewRuns(scope, [id])[0];
  return run ? <RunApprovals run={run} scope={scope} /> : null;
}

/** A reply's steps and what its model thought, kept after the run: loaded when first opened. */
function RunSteps({ scope, runId }: { scope: Scope | undefined; runId: string }) {
  const [open, setOpen] = useState(false);
  const steps = useRunSteps(scope, runId, open);
  return (
    <div className="agent-trace-steps">
      <ChainOfThought
        title="Steps"
        steps={steps.data?.steps ?? []}
        thinking={steps.data?.thinking || undefined}
        loading={steps.isLoading}
        onOpenChange={setOpen}
      />
    </div>
  );
}

/** A version of the conversation's plan; the latest can be built (a Build message naming its version). */
function PlanCard({ plan, latest, busy, onBuild }: { plan: Plan; latest: boolean; busy: boolean; onBuild: () => void }) {
  return (
    <div className="change" role="group" aria-label={`Plan version ${plan.version}`} style={{ margin: "4px 0 12px" }}>
      <div className="change-h">
        <Ic n="list-checks" s={14} />
        <b style={{ fontWeight: 500 }}>{plan.title}</b>
        <span className="badge">Plan v{plan.version}</span>
      </div>
      <div className="agent-plan-body">
        <p style={{ margin: 0 }}>{plan.summary}</p>
        <PlanSteps
          title={`${plan.tasks.length} task${plan.tasks.length === 1 ? "" : "s"}`}
          steps={plan.tasks.map((t) => ({
            title: t.title,
            detail: t.detail || undefined,
            note: t.depends_on.length ? `after ${t.depends_on.join(", ")}` : undefined,
          }))}
        />
        {plan.execution && (
          <details>
            <summary>
              Implementation details · {plan.execution.repository} · {plan.execution.base_sha.slice(0, 8)}
            </summary>
            <TraceList title="Constraints" items={plan.execution.constraints ?? []} icon="question" />
            <TraceList title="Out of scope" items={plan.execution.exclusions ?? []} icon="question" />
            {plan.execution.tasks.map((task) => (
              <div key={task.key}>
                <p>
                  <b>
                    Task {task.task_number}: {task.key}
                  </b>
                </p>
                <TraceList title="Owned paths" items={task.owned_paths} icon="file" />
                <p>{task.instructions}</p>
                <TraceList title="Verification" items={(task.checks ?? []).map((check) => `${check.command} — ${check.expected}`)} icon="check-square" />
                <TraceList title="Stop conditions" items={task.stop_conditions} icon="question" />
              </div>
            ))}
          </details>
        )}
        <TraceList title="Acceptance criteria" items={plan.acceptance_criteria} icon="check-square" />
        <TraceList title="Open questions" items={plan.open_questions} icon="question" />
      </div>
      {latest && (
        <div className="change-f">
          <span className="faint" style={{ fontSize: 12 }}>
            Building asks for your approval before anything changes, and Kai's coding before it starts.
          </span>
          <span className="sp" />
          <ActionButton className="btn btn-sm btn-primary" disabled={busy} onClick={onBuild}>
            <Ic n="hammer" s={12} />
            Build this plan
          </ActionButton>
        </div>
      )}
    </div>
  );
}

function Composer({
  placeholder,
  onSend,
  agent,
  setAgent,
  model,
  setModel,
  models,
  autoFocus,
  initial = "",
  context,
  contexts,
  setContext,
  mode,
  setMode,
  approval,
  setApproval,
  runtime,
  setRuntime,
  onStop,
  stopDisabled = false,
  modeOptions = WORK_MODES,
  disabled = false,
  draftOnly = false,
}: {
  placeholder: string;
  onSend: (text: string, agent: string) => unknown;
  agent: string;
  setAgent?: (a: string) => void;
  model?: string;
  setModel?: (m: string) => void;
  models?: [string, string][];
  autoFocus?: boolean;
  initial?: string;
  context?: string;
  contexts?: [string, string][];
  setContext?: (v: string) => void;
  mode?: WorkMode;
  setMode?: (m: WorkMode) => void;
  approval?: ApprovalMode;
  setApproval?: (m: ApprovalMode) => void;
  runtime?: ChatRuntime;
  setRuntime?: (runtime: ChatRuntime) => void;
  onStop?: () => void;
  stopDisabled?: boolean;
  modeOptions?: typeof WORK_MODES;
  disabled?: boolean;
  draftOnly?: boolean;
}) {
  const approvals = APPROVAL_MODES.filter(([v]) => approvalModes().includes(v));
  const [text, setText] = useState(initial);
  const [submitting, setSubmitting] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const atPicker = useAtPicker({
    text,
    setText,
    ref,
    projects: contexts,
    project: context,
    onProject: setContext,
    modes: setMode ? modeOptions : undefined,
    mode,
    onMode: setMode,
  });
  const a = useAgents().items.find((x) => x.handle === agent);
  // "+" offers the work modes (projects already live in the context card and @-mentions); Nova always answers.
  const choices = useMemo(
    () => (setMode ? modeOptions.map(([id, label]) => ({ id: `mode:${id}`, label, auxiliaryData: { group: "Modes" } })) : []),
    [setMode, modeOptions],
  );
  const choose = (id: string) => {
    if (id.startsWith("mode:")) setMode?.(id.slice(5) as WorkMode);
    return "";
  };
  const hasRuntimeRow = Boolean(runtime && (setRuntime || runtime === "fx"));
  const hasAgentChip = Boolean(agent !== "auto" && a && setAgent);
  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);
  const send = async () => {
    const q = text.trim();
    if (!q || S.ui.offline || disabled || draftOnly || submitting) return;
    setSubmitting(true);
    try {
      await onSend(q, agent);
      setAgent?.("auto");
      setText("");
      atPicker.close();
    } catch {
      // The mutation reports the error; keep the person's draft for retry.
    } finally {
      setSubmitting(false);
    }
  };
  return (
    <div className="dotrix-composer-wrap">
      {atPicker.menu}
      <ChatComposer
        onSubmit={() => {
          void send();
        }}
        value={text}
        isDisabled={disabled || submitting}
        input={
          <ChatComposerInput
            textareaRef={ref}
            value={text}
            onChange={(event) => atPicker.onChange(event.currentTarget)}
            placeholder={placeholder}
            label="Message"
            pasteAsToken={false}
            hasHistory={false}
            onKeyDown={(event) => {
              if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229 && atPicker.onKeyDown(event)) return;
              // Enter sends through Dotrix's own path, which clears only
              // after the server accepts the message, retaining failed drafts.
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {
                event.preventDefault();
                void send();
              }
            }}
            status={submitting ? "sending" : disabled ? "waiting" : "ready"}
            isDisabled={submitting || disabled}
            onSubmit={() => {
              void send();
            }}
          />
        }
        footerActions={
          <div className="cmp-footer-left">
            <ComplexSelector
              label="Chat options"
              isLabelHidden
              value=""
              placement="above"
              alignment="start"
              renderTrigger={(triggerProps) => (
                <DesignButton
                  {...triggerProps}
                  role="button"
                  label="Chat options"
                  className="cmp-plus-btn"
                  variant="ghost"
                  size="sm"
                  isIconOnly
                  icon={<Ic n="plus" s={16} />}
                />
              )}
            >
              {(_value, _change, close) => (
                <div className="composer-options-menu">
                  {choices.map((choice, index) => {
                    const selected = choice.id === `mode:${mode}`;
                    const groupChanged = index === 0 || choices[index - 1]?.auxiliaryData.group !== choice.auxiliaryData.group;
                    return (
                      <Fragment key={choice.id}>
                        {groupChanged && index > 0 && <div className="composer-menu-sep" />}
                        {groupChanged && <span className="composer-menu-heading">{choice.auxiliaryData.group}</span>}
                        <DesignButton
                          label={
                            <>
                              <span>{choice.label}</span>
                              {selected && <Ic n="check" s={14} cls="composer-menu-check" />}
                            </>
                          }
                          variant="ghost"
                          className="composer-menu-option"
                          icon={<Ic n={MODE_ICONS[choice.id.slice(5) as WorkMode]} s={15} />}
                          aria-pressed={selected}
                          onClick={() => {
                            choose(choice.id);
                            close();
                            ref.current?.focus();
                          }}
                        />
                      </Fragment>
                    );
                  })}
                  {choices.length === 0 && (
                    <span className="composer-menu-note">{contexts ? "Choose a project above to pick a work mode" : "General chat"}</span>
                  )}
                  {hasRuntimeRow && (
                    <>
                      <div className="composer-menu-sep" />
                      {setRuntime ? (
                        <div className="composer-menu-row">
                          <span className="composer-menu-row-label">Runtime</span>
                          <Pick
                            plain
                            value={runtime!}
                            onChange={(v) => setRuntime(v as ChatRuntime)}
                            options={[
                              ["deepagents", "Standard"],
                              ["fx", "fx"],
                            ]}
                            label="Chat runtime"
                          />
                        </div>
                      ) : (
                        runtime === "fx" && (
                          <div className="composer-menu-row">
                            <span className="composer-menu-row-label">Runtime</span>
                            <span data-tip="This conversation runs on fx">fx</span>
                          </div>
                        )
                      )}
                    </>
                  )}
                  {hasAgentChip && a && setAgent && (
                    <>
                      <div className="composer-menu-sep" />
                      <button className="cmp-chip" onClick={() => setAgent("auto")} aria-label={`Remove request to involve ${a.name}`}>
                        Involve {a.name} <Ic n="x" s={10} />
                      </button>
                    </>
                  )}
                </div>
              )}
            </ComplexSelector>
            {mode && (
              <span
                className={`cmp-status-badge ${mode === "build" || mode === "plan" ? "accent" : ""}`}
                aria-label={`Work mode: ${WORK_MODES.find(([v]) => v === mode)?.[1] ?? mode}`}
                data-tip="Work mode"
              >
                <Ic n={MODE_ICONS[mode]} s={12} />
                <span>{WORK_MODES.find(([v]) => v === mode)?.[1] ?? mode}</span>
              </span>
            )}
            {mode &&
              approval &&
              (setApproval && approvals.length > 1 ? (
                <ApprovalPick value={approval} onChange={setApproval} options={approvals} />
              ) : (
                <span
                  className={`cmp-status-badge ${approval === "auto" ? "amber" : ""}`}
                  aria-label={`Approval mode: ${APPROVAL_MODES.find(([v]) => v === approval)?.[1] ?? approval}`}
                  data-tip="Approvals"
                >
                  <Ic n="shield-check" s={12} />
                  <span>{APPROVAL_MODES.find(([v]) => v === approval)?.[1] ?? approval}</span>
                </span>
              ))}
            {runtime === "fx" && (
              <span className="cmp-status-badge mono" aria-label="Runtime: fx" data-tip="Chat runtime">
                fx
              </span>
            )}
          </div>
        }
        sendActions={<ComposerModel model={model} models={models} onChange={setModel} empty={setModel ? "No models connected" : "Model not recorded"} />}
        sendButton={
          <>
            {(!onStop || text.trim()) && (
              <ChatSendButton
                onSend={() => {
                  void send();
                }}
                status={submitting ? "sending" : disabled ? "waiting" : "ready"}
                isDisabled={!text.trim() || S.ui.offline || disabled || draftOnly || submitting}
              />
            )}
            {onStop && <ChatSendButton isStopShown onStop={onStop} isDisabled={stopDisabled} aria-label="Stop run" />}
          </>
        }
      />
    </div>
  );
}

function Conversation({ id, projectId }: { id: string; projectId: string | null }) {
  const { items: agents } = useAgents();
  const ws = wsId();
  const p = proj(projectId ?? "");
  const scope = useMemo(() => (ws && projectId ? { workspaceId: ws, projectId } : undefined), [ws, projectId]);
  const own = useThread(scope, projectId ? id : null);
  const cross = useCrossThread(ws, projectId ? null : id);
  const runs = (projectId ? own.data : cross.data) ?? [];
  const last = runs.at(-1);
  const lastUser = runs.filter((run) => run.source === "user").at(-1);
  const fxRun = projectId ? own.data?.filter((run) => run.source === "user").at(-1) : undefined;
  const fxPreview = fxRun?.chat_runtime === "fx";
  const delegated = useConversationTasks(scope, runs);
  const working = runs.find((run) => isActive(run) && run.status !== "waiting_dependency");
  const active = Boolean(working);
  const ownStream = useRunStream(scope, working?.id ?? "", Boolean(projectId) && active);
  const crossStream = useCrossStream(ws, working?.id ?? "", !projectId && active);
  const stream = projectId ? ownStream : crossStream;
  const send = useSendMessage(scope);
  const compact = useCompactThread(scope);
  const models = useModels(ws).data ?? [];
  const sendCross = useSendCross(ws);
  const stop = useStopRun(scope);
  const stopCross = useStopCross(ws);
  const chatInputs = useChatInputs(scope, id).data ?? [];
  const submitInput = useSubmitChatInput(scope, id);
  const cancelInput = useCancelChatInput(scope, id);
  const [inputKind, setInputKind] = useState<"queue" | "steer">("queue");
  const awaitingApproval = runs.some((run) => run.status === "awaiting_approval");
  const inputBusy = Boolean(projectId) && (active || awaitingApproval);
  const retryInput = useRef<{ signature: string; client_id: string } | null>(null);
  const agent = "auto";
  // How you're working: what you picked, else how the conversation was going, else Discuss.
  const [pickedMode, setMode] = useState<WorkMode | null>(null);
  const mode = pickedMode ?? lastUser?.work_mode ?? "discuss";
  // How much goes through without waiting: what you picked, else how the conversation was going (if you still may), else the default.
  const [pickedApproval, setApproval] = useState<ApprovalMode | null>(null);
  const lastApproval = lastUser?.approval_mode && approvalModes().includes(lastUser.approval_mode) ? lastUser.approval_mode : null;
  const approval = pickedApproval ?? lastApproval ?? defaultApproval();
  const plans = useThreadPlans(scope, projectId ? id : null, runs.filter((r) => !isActive(r)).length).data ?? [];
  // Kai's sessions started from this conversation, each after the message that started it.
  const coded = (useCodingSessions(ws, Boolean(projectId)).data ?? []).filter((c) => c.thread_id === id);
  const anchorOf = (c: CodingSession) => runs.filter((r) => ms(r.created_at) <= ms(c.started_at)).at(-1)?.id ?? last?.id;
  const latestPlan = plans.at(-1);
  const currentModel = last?.conversation_model ?? last?.model ?? undefined;
  const runCompact = async (opts?: { model?: string; instructions?: string }) => {
    if (!projectId || !p || active || awaitingApproval || compact.isPending) return;
    try {
      const next = await compact.mutateAsync({ threadId: id, model: opts?.model ?? null, instructions: opts?.instructions ?? null });
      toast(opts?.model ? `Switched model to ${modelName(opts.model)}` : "Compacted conversation", { kind: "info" });
      go("chat", { thread: next.thread_id, project: p.key });
    } catch (error) {
      toast(error instanceof Error ? error.message : "Couldn't compact this conversation", { kind: "err" });
    }
  };
  const say = (message: string, m: WorkMode = mode) => {
    const trimmed = message.trim();
    if (projectId && /^\/compact(?:\s|$)/i.test(trimmed)) {
      const focus = trimmed.replace(/^\/compact\s*/i, "").trim();
      return runCompact({ instructions: focus || undefined });
    }
    if (inputBusy) {
      const kind = awaitingApproval ? "queue" : inputKind;
      const retry = retryInput.current;
      const signature = JSON.stringify([id, projectId, message, kind, m, approval]);
      const client_id = retry?.signature === signature ? retry.client_id : crypto.randomUUID();
      retryInput.current = { signature, client_id };
      return submitInput.mutateAsync({ message, kind, client_id, work_mode: m, approval_mode: approval }).then((queued) => {
        retryInput.current = null;
        // The turn had just finished: this is a new message, not a follow-up.
        if (!queued) return send.mutateAsync({ message, threadId: id, agent, workMode: m, approvalMode: approval }).then(() => {});
      });
    }
    return projectId
      ? send.mutateAsync({ message, threadId: id, agent, workMode: m, approvalMode: approval })
      : sendCross.mutateAsync({ message, thread_id: id, agent });
  };
  const build = (plan: Plan) => {
    setMode("build");
    send.mutate({
      message: `Build plan version ${plan.version}: ${plan.title}`,
      threadId: id,
      agent,
      workMode: "build",
      approvalMode: approval,
      planId: plan.id,
    });
  };
  const halt = () => working && (projectId ? stop.mutate(working.id) : stopCross.mutate(working.id));
  const about = [...new Set(runs.flatMap((r) => r.project_ids ?? []))].map((pid) => proj(pid)?.name).filter(Boolean);
  // The address named a project (or "across"), so the list wasn't needed to open it; the runs say if it exists.
  const query = projectId ? own : cross;
  if (query.isLoading) return <Pending text="Loading the conversation…" loading />;
  if (query.isError && !query.data) return <Pending text="The conversation couldn't be loaded." onRetry={() => void query.refetch()} />;
  if (query.isSuccess && runs.length === 0) return <Pending text={MISSING_THREAD} />;
  return (
    <div className="conv">
      <div className="conv-main">
        <SessionHeader className="cs-meta">
          {p ? (
            <button className="pillbtn" onClick={() => go("project", { id: p.key, tab: "overview" })}>
              <PIcon p={p} s={12} />
              {p.name}
            </button>
          ) : (
            <span className="pillbtn">
              <Ic n="layers" s={13} />
              {about.join(", ") || "General"}
            </span>
          )}
          <span className="sp" />
          {projectId && (
            <ActionButton
              className="btn btn-xs btn-ghost"
              disabled={active || awaitingApproval || compact.isPending}
              onClick={() => void runCompact()}
              aria-label="Compact conversation"
              data-tip="Compact conversation into a fresh continuation thread"
            >
              <Ic n="list-checks" s={13} />
              {compact.isPending ? "Compacting…" : "Compact"}
            </ActionButton>
          )}
          <ActionButton className="ibtn ibtn-sm" onClick={() => copyText(location.href)} aria-label="Copy link to conversation" data-tip="Copy link">
            <Ic n="link" s={14} />
          </ActionButton>
          <span className="chat-faces hide-m" aria-label="Agents in this conversation">
            {[...new Set(runs.map((r) => handleOf(r.agent)))].map((h) => {
              const ag = agents.find((x) => x.handle === h);
              return ag ? (
                <span key={h} data-tip={`${ag.name} · ${ag.role}`}>
                  <Face c={ag.c} size={20} mood={moodOf(h)} />
                </span>
              ) : null;
            })}
          </span>
        </SessionHeader>
        <ChatLayout
          className="dotrix-chat-layout"
          density={S.prefs.density === "compact" ? "compact" : "balanced"}
          composer={
            <div className="chat-input">
              {inputBusy && (
                <div className="chat-delivery-row">
                  <label htmlFor="chat-delivery-kind">Send as</label>
                  <SelectField
                    id="chat-delivery-kind"
                    size="sm"
                    className="chat-delivery-select"
                    aria-label="Delivery action"
                    value={awaitingApproval ? "queue" : inputKind}
                    onValueChange={(value) => setInputKind(value as "queue" | "steer")}
                    options={[{ value: "queue", label: "Queue after this turn" }, ...(!awaitingApproval ? [{ value: "steer", label: "Steer this turn" }] : [])]}
                  />
                </div>
              )}
              <Queue
                entries={chatInputs
                  .filter(
                    (item) =>
                      item.status === "pending" ||
                      item.status === "sending" ||
                      item.status === "rejected" ||
                      (item.status === "accepted" && item.run_id === working?.id),
                  )
                  .slice(0, 20)
                  .reverse()
                  .map((item) => ({
                    id: item.id,
                    kind: item.kind,
                    message: item.message,
                    status: item.status,
                    error: item.error,
                    said:
                      item.status === "accepted"
                        ? item.kind === "steer"
                          ? "Accepted for the next safe point"
                          : "Queued after this turn"
                        : item.status === "rejected"
                          ? "Not delivered"
                          : item.status === "sending"
                            ? "Sending…"
                            : "Waiting to send",
                    onCancel: item.status === "pending" ? () => cancelInput.mutate(item.id) : undefined,
                    cancelling: cancelInput.isPending,
                  }))}
              />
              <Composer
                placeholder="Ask Nova, or type /compact or @ to pick a mode"
                agent={agent}
                model={currentModel}
                models={projectId ? models.map((m) => [m.id, m.name] as [string, string]) : undefined}
                setModel={
                  projectId && !active && !awaitingApproval && !compact.isPending
                    ? (nextModel) => {
                        if (nextModel && nextModel !== currentModel) void runCompact({ model: nextModel });
                      }
                    : undefined
                }
                context={p?.name ?? "General"}
                onSend={(q) => say(q)}
                mode={projectId ? mode : undefined}
                setMode={projectId ? setMode : undefined}
                modeOptions={WORK_MODES}
                runtime={fxPreview ? "fx" : undefined}
                approval={projectId ? approval : undefined}
                setApproval={projectId ? setApproval : undefined}
                onStop={active ? halt : undefined}
                stopDisabled={stop.isPending || stopCross.isPending}
                autoFocus
              />
            </div>
          }
        >
          <ChatMessageList followKey={last?.id}>
            <div className="chat-col">
              {runs.length === 0 && (own.isLoading || cross.isLoading || send.isPending || sendCross.isPending) && (
                <div className="row muted" style={{ gap: 8, padding: "12px 0", fontSize: 13 }} role="status" aria-live="polite">
                  <Ic n="spinner-gap" s={14} cls="animate-spin" />
                  <span>
                    {chatInitLabel({
                      loading: projectId ? own.isLoading : cross.isLoading,
                      submitting: send.isPending || sendCross.isPending,
                      queued: false,
                      hasRuns: false,
                    })}
                  </span>
                </div>
              )}
              {runs.map((r) => (
                <div key={r.id}>
                  <RunMessages run={r} projectId={projectId} scope={scope} stream={r.id === last?.id && active ? stream : null} />
                  <SpecialistTasks tasks={delegated.filter((task) => task.parent_run_id === r.id)} scope={scope} />
                  {plans
                    .filter((pl) => pl.run_id === r.id)
                    .map((pl) => (
                      <PlanCard key={pl.id} plan={pl} latest={pl.id === latestPlan?.id} busy={active} onBuild={() => build(pl)} />
                    ))}
                  {coded
                    .filter((c) => anchorOf(c) === r.id)
                    .map((c) => (
                      <SessionCard key={c.session_id} cs={c} />
                    ))}
                </div>
              ))}
              {active && !stream.text && (
                <ChatMessage
                  side="incoming"
                  bubble={false}
                  className="chat-msg"
                  author={agentName(agent)}
                  avatar={<Face c={agents.find((a) => a.handle === agent)?.c ?? "#E0A92E"} size={24} mood="working" />}
                >
                  {stream.activity ? (
                    <Trace className="agent-trace" aria-live="polite">
                      <TraceLine status="running">
                        <TraceIcon>
                          <Ic n="spinner-gap" cls="animate-spin" />
                        </TraceIcon>
                        <TraceTitle>{stream.activity}</TraceTitle>
                      </TraceLine>
                    </Trace>
                  ) : (
                    <ChatTypingIndicator
                      label={
                        chatInitLabel({
                          loading: false,
                          submitting: send.isPending || sendCross.isPending,
                          queued: working?.status === "queued",
                          hasRuns: runs.length > 0,
                        }) ?? `${agentName(agent)} is thinking…`
                      }
                    />
                  )}
                  {stream.thinking && <Reasoning text={stream.thinking} live />}
                </ChatMessage>
              )}
              {active && stream.connection !== "live" && (
                <div className="row" style={{ gap: 6, marginTop: 6 }} role="status" aria-live="polite">
                  <span className={`badge ${stream.connection === "offline" ? "red" : "amber"}`}>
                    <Ic
                      n={stream.connection === "offline" ? "wifi-off" : "spinner-gap"}
                      s={11}
                      cls={stream.connection === "reconnecting" ? "animate-spin" : undefined}
                    />
                    {stream.connection === "offline" ? "Offline" : "Reconnecting…"}
                  </span>
                </div>
              )}
            </div>
          </ChatMessageList>
        </ChatLayout>
      </div>
    </div>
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
          <Composer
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

/* ---------- a new coding session ---------- */

const MISSING_THREAD = "This conversation isn't here: it was deleted, or isn't one you can see.";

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

function DemoConversation({ id }: { id: string }) {
  const thread = D().threads.find((item) => item.id === id);
  const [mode, setMode] = useState<WorkMode>("discuss");
  const [approval, setApproval] = useState<ApprovalMode>(defaultApproval());
  const modelOptions = useMemo(
    () =>
      [...(thread?.model && !SAMPLE_COMPOSER_MODELS.includes(thread.model) ? [thread.model] : []), ...SAMPLE_COMPOSER_MODELS].map((item): [string, string] => [
        item,
        modelName(item),
      ]),
    [thread?.model],
  );
  const [chosenModel, setModel] = useState<string>(thread?.model ?? SAMPLE_COMPOSER_MODELS[0] ?? "");
  if (!thread) return <Pending text="This sample conversation is no longer available." />;
  const p = proj(thread.project ?? "");
  return (
    <div className="conv">
      <div className="conv-main">
        <SessionHeader className="cs-meta">
          {p ? (
            <button className="pillbtn" onClick={() => go("project", { id: p.key, tab: "overview" })}>
              <PIcon p={p} s={12} />
              {p.name}
            </button>
          ) : (
            <span className="pillbtn">
              <Ic n="layers" s={13} />
              General
            </span>
          )}
        </SessionHeader>
        <ChatLayout
          className="dotrix-chat-layout"
          density={S.prefs.density === "compact" ? "compact" : "balanced"}
          composer={
            <div className="chat-input">
              <Composer
                placeholder="Draft a reply"
                agent="auto"
                model={chosenModel}
                setModel={setModel}
                models={modelOptions}
                context={p?.name ?? "General"}
                mode={mode}
                setMode={setMode}
                modeOptions={WORK_MODES}
                approval={approval}
                setApproval={setApproval}
                onSend={() => {}}
                draftOnly
              />
            </div>
          }
        >
          <ChatMessageList>
            <div className="chat-col">
              <p className="muted">
                Sample conversation · <a href="/login">Sign in to work with Nova.</a>
              </p>
              {thread.messages.map((message) => (
                <Message key={message.id} m={message} projectId={thread.project}>
                  {message.changes?.map((change) => (
                    <ChangeCard key={change.id} ch={change} />
                  ))}
                  {message.limit && (
                    <LimitNotice
                      said={`${message.limit.provider}: rate limit reached`}
                      resetsAt={message.limit.resetsAt}
                      onContinue={() => toast("Sign in to continue conversations")}
                    />
                  )}
                </Message>
              ))}
            </div>
          </ChatMessageList>
        </ChatLayout>
      </div>
    </div>
  );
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
            <Conversation key={thread.id} id={thread.id} projectId={thread.projectId} />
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
