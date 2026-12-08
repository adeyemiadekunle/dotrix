import { useQueryClient } from "@tanstack/react-query";
import { repositoryLinkHint } from "../../repositories";
import {
  APPROVAL_MODES,
  ONE_AGENT_WORK_MODES,
  WORK_MODES,
  MODE_ICONS,
  isActive,
  modelName,
  runTitle,
  useCancelChatInput,
  useChatInputs,
  useCompactThread,
  useContinueRun,
  useModels,
  useRunSteps,
  useRunStream,
  useSendMessage,
  useStopRun,
  useSubmitChatInput,
  useThread,
  useThreadPlans,
  wasStopped,
  type ApprovalMode,
  type ChatCodingLocation,
  type Plan,
  type Run,
  type RunStreamState,
  type WorkMode,
} from "@/lib/agent";
import { useCodingSessions, type CodingSession } from "@/lib/coding";
import { useCrossStream, useCrossThread, useSendCross, useStopCross } from "@/lib/conversations";
import type { Scope } from "@/lib/issues";
import { mergeToolActivity, type ToolActivity, type ToolActivityStatus } from "@/lib/runStream";
import { isSwarmTrigger, stripSwarmTrigger } from "@/lib/swarm";
import { useConversationTasks, useReviewRuns } from "@/lib/team";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { ChatMessage } from "@dotrix/ui/components/chat/chat-message";
import { ChatTypingIndicator } from "@dotrix/ui/components/chat/chat-typing-indicator";
import { SelectField } from "@dotrix/ui/components/select";
import { Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceIcon, TraceLine, TraceTitle } from "@dotrix/ui/components/trace";
import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { approvalModes, defaultApproval } from "../../../core/can";
import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { go } from "../../../core/nav";
import { moodOf } from "../../../core/presence";
import { CODING_AGENT, CODING_TOOLS } from "../../../core/team";
import { useAgents } from "../../../data/lists";
import { live } from "../../../data/live";
import { D, S, proj } from "../../../data/store";
import {
  ApprovalPick,
  ChainOfThought,
  ChangeCard,
  ChatComposer,
  ChatComposerInput,
  ChatLayout,
  ChatMessageList,
  ChatSendButton,
  ComplexSelector,
  DesignButton,
  LimitNotice,
  Message,
  Pending,
  PlanSteps,
  Queue,
  Reasoning,
  RunFailure,
  ProjectReplyAuthor,
  SessionHeader,
  Subagents,
  TraceList,
  chatInitLabel,
  chatPromptReceipt,
  copyText,
  useAtPicker,
  type Msg,
} from "../../../shared/conversation";
import { Face } from "../../../ui/face";
import { PIcon } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";
import { ComposerModel, EffortPick, EmbeddedCodingRunCard, SAMPLE_COMPOSER_MODELS, type CodingView, type ModelEffort } from "../../coding";
import { ChatEnvironmentPicker } from "./ChatEnvironmentPicker";
import { PublishChatOutcome } from "./PublishChatOutcome";
import { RunApprovals } from "./RunApprovals";
import { threadCodingAnchor, threadRunAnchor } from "./ThreadAgentsPanel";

const MISSING_THREAD = "This conversation isn't here: it was deleted, or isn't one you can see.";
const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());
const wsId = () => live.ws?.id;

/** An agent as the store names it: the project manager is "auto". */
const handleOf = (a: string | null | undefined) => (!a || a === "project-manager" || a === "pm" ? "auto" : a);

const agentName = (h: string) =>
  CODING_TOOLS.some((tool) => tool.id === h || tool.id === `agent:${h}`) ? CODING_AGENT.name : (D().agents.find((a) => a.handle === h)?.name ?? h);

/** A run as two messages: what was asked, and the agent's reply (as it's written, while it works). */
function RunMessages({
  run,
  projectId,
  scope,
  stream,
  readOnly = false,
  codeLayout = false,
  oneAgent = false,
  dockApprovals = false,
}: {
  run: Run;
  projectId: string | null;
  scope: Scope | undefined;
  stream: RunStreamState | null;
  readOnly?: boolean;
  codeLayout?: boolean;
  oneAgent?: boolean;
  dockApprovals?: boolean;
}) {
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
  const hasApprovals = run.approvals?.some((approval) => !dockApprovals || approval.status !== "pending");
  const broke = failed && !wasStopped(run);
  const publication =
    !readOnly && scope && !stream && run.status === "completed" && run.requested_by_id === D().me && !!run.reply ? (
      <PublishChatOutcome scope={scope} runId={run.id} reply={run.reply} compact={codeLayout} />
    ) : null;
  return (
    <>
      {run.source !== "coding_outcome" && (
        <Message
          m={{ id: run.id, role: "user", by: run.requested_by_id ?? D().me, at: ms(run.created_at), text: run.message || runTitle(run) }}
          projectId={projectId}
          codeLayout={codeLayout}
          tag={oneAgent ? (run.work_mode === "plan" ? "Plan" : undefined) : WORK_MODES.find(([v]) => v === run.work_mode)?.[1]}
          receipt={chatPromptReceipt(run.status, oneAgent ? "Agent" : agentName(handleOf(run.agent)), {
            started: Boolean(run.reply || run.model_calls || run.input_tokens || run.approvals?.length),
          })}
        />
      )}
      {shows && (reply.text || (!oneAgent && hasApprovals) || limited || broke) ? (
        <Message
          m={reply}
          codeLayout={codeLayout}
          hideRole={oneAgent}
          oneAgent={oneAgent}
          footerActions={!oneAgent && codeLayout ? publication : undefined}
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
          {!oneAgent && stream && stream.activity && (
            <Trace className="agent-trace" aria-live="polite">
              <TraceLine status="running">
                <TraceIcon>
                  <Ic n="spinner-gap" cls="animate-spin" />
                </TraceIcon>
                <TraceTitle>{stream.activity}</TraceTitle>
              </TraceLine>
            </Trace>
          )}
          {broke && <RunFailure who={oneAgent ? "Agent" : agentName(handleOf(run.agent))} message={run.error} />}
          {!oneAgent && !codeLayout && publication}
          {projectId && !(oneAgent && dockApprovals) && <RunApprovals run={run} scope={scope} show={dockApprovals ? "decided" : "all"} />}
          {!oneAgent && !codeLayout && projectId && !stream && run.has_trace && <RunSteps scope={scope} run={run} />}
          {!readOnly && limited && projectId && (
            <LimitNotice
              said={run.error ?? undefined}
              resetsAt={run.resumes_at ? ms(run.resumes_at) : null}
              whenReset={run.continue_at_reset}
              onContinue={(whenReset) => cont.mutate({ runId: run.id, whenReset })}
            />
          )}
          {!readOnly && interrupted && projectId && run.requested_by_id === D().me && (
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

function TaskApproval({ scope, id }: { scope: Scope | undefined; id: string }) {
  const run = useReviewRuns(scope, [id])[0];
  if (!run)
    return (
      <p className="muted" role="status">
        Loading the specialist approval…
      </p>
    );
  const pending = (run.approvals ?? []).filter((approval) => approval.status === "pending");
  if (!pending.length) return <p className="muted">This approval is no longer pending.</p>;
  return <RunApprovals run={run} scope={scope} show="pending" />;
}

/** A reply's steps and what its model thought, kept after the run: loaded when first opened. */
const TOOL_STATUS: Record<ToolActivityStatus, string> = {
  running: "Running",
  awaiting_approval: "Waiting for approval",
  completed: "Completed",
  rejected: "Rejected",
  failed: "Failed",
};

function RunSteps({
  scope,
  run,
  grouped = false,
  oneAgent = false,
  recent = false,
  stream = null,
  liveTools = [],
}: {
  scope: Scope | undefined;
  run: Run;
  grouped?: boolean;
  oneAgent?: boolean;
  recent?: boolean;
  stream?: RunStreamState | null;
  liveTools?: ToolActivity[];
}) {
  const [open, setOpen] = useState(false);
  const steps = useRunSteps(scope, run.id, open || (recent && !stream && run.has_trace));
  const labels = steps.data?.steps.filter(Boolean) ?? [];
  const tools = grouped || oneAgent ? mergeToolActivity(steps.data?.tools ?? [], liveTools) : [];
  const activity =
    grouped || oneAgent
      ? labels
          .reduce<{ label: string; count: number }[]>((groups, label) => {
            const previous = groups.at(-1);
            if (previous?.label === label) previous.count++;
            else groups.push({ label, count: 1 });
            return groups;
          }, [])
          .map(({ label, count }) => (count > 1 ? `${label} · ${count} times` : label))
      : labels;
  if (oneAgent) {
    const running = Boolean(stream) && isActive(run);
    const hasContent = Boolean(tools.length || activity.length || steps.data?.thinking || (!stream && run.has_trace));
    if (!hasContent) return null;
    const summary = running
      ? stream?.activity || tools.at(-1)?.label || "Working…"
      : tools.length
        ? `${tools.length} tool ${tools.length === 1 ? "call" : "calls"}`
        : activity.length
          ? `${activity.length} step${activity.length === 1 ? "" : "s"}`
          : "Activity";
    return (
      <Trace className="agent-trace">
        <TraceCollapsible open={open} onOpenChange={setOpen}>
          <TraceCollapsibleTrigger>
            <TraceLine status={running ? "running" : undefined}>
              <TraceIcon>{running ? <Ic n="spinner-gap" cls="animate-spin" /> : <Ic n="list-checks" />}</TraceIcon>
              <TraceTitle>{summary}</TraceTitle>
            </TraceLine>
          </TraceCollapsibleTrigger>
          <TraceCollapsibleContent>
            {steps.data?.thinking ? <Reasoning text={steps.data.thinking} /> : null}
            {tools.length > 0 ? (
              <Trace role="list" aria-label="Tool activity">
                {tools.map((tool) => {
                  const interrupted =
                    (tool.status === "running" || tool.status === "awaiting_approval") && ["failed", "cancelled", "blocked"].includes(run.status);
                  const status = interrupted ? "Interrupted" : TOOL_STATUS[tool.status];
                  return (
                    <TraceLine
                      key={tool.tool_call_id}
                      data-tool-call-id={tool.tool_call_id}
                      role="listitem"
                      status={!interrupted && tool.status === "running" ? "running" : undefined}
                    >
                      <TraceIcon>
                        <Ic n={tool.status === "completed" ? "check" : tool.status === "failed" ? "warning-circle" : "list-checks"} />
                      </TraceIcon>
                      <TraceTitle>{tool.label}</TraceTitle>
                      <span className="faint" role="status">
                        {status}
                      </span>
                    </TraceLine>
                  );
                })}
              </Trace>
            ) : activity.length > 0 ? (
              <Trace role="list" aria-label="Steps">
                {activity.map((step, i) => (
                  <TraceLine key={i} role="listitem">
                    <TraceIcon>
                      <Ic n="check-circle" />
                    </TraceIcon>
                    <TraceTitle title={step}>{step}</TraceTitle>
                  </TraceLine>
                ))}
              </Trace>
            ) : steps.isLoading ? (
              <p className="muted">Loading…</p>
            ) : null}
          </TraceCollapsibleContent>
        </TraceCollapsible>
      </Trace>
    );
  }
  const showDetails = !stream && run.has_trace && (labels.length || steps.data?.thinking || !steps.data || (!recent && tools.length));
  return (
    <>
      {tools.length > 0 && (recent || open) && (
        <Trace className="agent-trace" role="list" aria-label="Tool activity">
          {tools.map((tool) => {
            const interrupted = (tool.status === "running" || tool.status === "awaiting_approval") && ["failed", "cancelled", "blocked"].includes(run.status);
            const status = interrupted ? "Interrupted" : TOOL_STATUS[tool.status];
            return (
              <TraceLine
                key={tool.tool_call_id}
                data-tool-call-id={tool.tool_call_id}
                role="listitem"
                status={!interrupted && tool.status === "running" ? "running" : undefined}
              >
                <TraceIcon>
                  <Ic n={tool.status === "completed" ? "check" : tool.status === "failed" ? "warning-circle" : "list-checks"} />
                </TraceIcon>
                <TraceTitle>{tool.label}</TraceTitle>
                <span className="faint" role="status">
                  {status}
                </span>
              </TraceLine>
            );
          })}
        </Trace>
      )}
      {!!showDetails && (
        <div className="agent-trace-steps">
          <ChainOfThought
            title={grouped ? "Activity" : "Steps"}
            steps={activity}
            thinking={steps.data?.thinking || undefined}
            loading={steps.isLoading}
            empty={steps.isError ? "Couldn’t load steps" : !recent && tools.length ? "Tool activity shown above" : undefined}
            onOpenChange={setOpen}
          />
          {open && steps.isError && (
            <ActionButton className="btn btn-xs btn-ghost" onClick={() => void steps.refetch()}>
              Retry loading steps
            </ActionButton>
          )}
        </div>
      )}
    </>
  );
}

/** A version of the conversation's plan; the latest can be built (a Build message naming its version). */
function PlanCard({ plan, latest, busy, onBuild }: { plan: Plan; latest: boolean; busy: boolean; onBuild: () => void }) {
  const oneAgent = useOneAgentAcp();
  return (
    <div className="agent-plan-inline" role="group" aria-label={`Plan version ${plan.version}`}>
      <div className="agent-plan-head">
        <span className="agent-plan-title">{plan.title}</span>
        <span className="agent-plan-ver mono">v{plan.version}</span>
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
        <div className="agent-plan-foot">
          <span className="faint" style={{ fontSize: 12 }}>
            {oneAgent
              ? "Building asks for your approval before anything changes."
              : "Building asks for your approval before anything changes, and Kai's coding before it starts."}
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

function RepoConnectionHint({ name, onOpen }: { name: string; onOpen: () => void }) {
  return (
    <div className="project-repo-suggestion">
      <ActionButton className="btn btn-secondary btn-sm project-repo-button" aria-label={`Link repo: ${name}`} title={name} onClick={onOpen}>
        <Ic n="github" s={14} />
        Link repo
      </ActionButton>
    </div>
  );
}

export function ConversationComposer({
  placeholder,
  onSend,
  agent,
  setAgent,
  model,
  setModel,
  models,
  effort,
  effortLevels,
  setEffort,
  autoFocus,
  initial = "",
  context,
  contexts,
  setContext,
  mode,
  setMode,
  approval,
  setApproval,
  onStop,
  stopDisabled = false,
  modeOptions = WORK_MODES,
  oneAgent = false,
  disabled = false,
  draftOnly = false,
  codeLayout = false,
  environmentPicker,
  draftActions,
  suggestions,
  onRepositoryLink,
  swarmAvailable = false,
  onSwarmStart,
}: {
  placeholder: string;
  onSend: (text: string, agent: string) => unknown;
  agent: string;
  setAgent?: (a: string) => void;
  model?: string;
  setModel?: (m: string) => void;
  models?: [string, string][];
  effort?: string | null;
  effortLevels?: ModelEffort | null;
  setEffort?: (value: string | null) => void;
  autoFocus?: boolean;
  initial?: string;
  context?: string;
  contexts?: [string, string][];
  setContext?: (v: string) => void;
  mode?: WorkMode;
  setMode?: (m: WorkMode) => void;
  approval?: ApprovalMode;
  setApproval?: (m: ApprovalMode) => void;
  onStop?: () => void;
  stopDisabled?: boolean;
  modeOptions?: typeof WORK_MODES;
  oneAgent?: boolean;
  disabled?: boolean;
  draftOnly?: boolean;
  codeLayout?: boolean;
  environmentPicker?: ReactNode;
  draftActions?: ReactNode;
  suggestions?: string[];
  onRepositoryLink?: (name: string) => void;
  swarmAvailable?: boolean;
  onSwarmStart?: () => void;
}) {
  const approvals = APPROVAL_MODES.filter(([v]) => approvalModes().includes(v));
  const [text, setText] = useState(initial);
  const [slashDismissed, setSlashDismissed] = useState(false);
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
  const hasAgentChip = Boolean(agent !== "auto" && a && setAgent);
  const swarmSelected = swarmAvailable && isSwarmTrigger(text);
  const slashOpen = swarmAvailable && !disabled && !draftOnly && !slashDismissed && /^\/[a-z]*$/i.test(text) && "/swarm".startsWith(text.toLowerCase());
  const insertSwarmCommand = () => {
    setSlashDismissed(true);
    const rest = /^\/[a-z]*$/i.test(text.trim()) ? "" : stripSwarmTrigger(text);
    setText(swarmSelected ? text : `/swarm ${rest}`);
    requestAnimationFrame(() => ref.current?.focus());
  };
  const repoHint = onRepositoryLink && !disabled && !submitting && !draftOnly ? repositoryLinkHint(text) : null;
  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);
  const send = async () => {
    const q = text.trim();
    if (!q || S.ui.offline || disabled || draftOnly || submitting) return;
    setSubmitting(true);
    try {
      await onSend(q, agent);
      if (swarmAvailable && isSwarmTrigger(q)) onSwarmStart?.();
      setAgent?.("auto");
      setText("");
      setSlashDismissed(false);
      atPicker.close();
    } catch {
      // The mutation reports the error; keep the person's draft for retry.
    } finally {
      setSubmitting(false);
    }
  };
  const options = (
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
          {choices.length === 0 && !swarmAvailable && (
            <span className="composer-menu-note">{contexts ? "Choose a project above to pick a work mode" : "General chat"}</span>
          )}
          {swarmAvailable && (
            <>
              {choices.length > 0 && <div className="composer-menu-sep" />}
              <span className="composer-menu-heading">Commands</span>
              <DesignButton
                label={
                  <>
                    <span>Swarm (/swarm)</span>
                    {swarmSelected && <Ic n="check" s={14} cls="composer-menu-check" />}
                  </>
                }
                variant="ghost"
                className="composer-menu-option"
                icon={<Ic n="users" s={15} />}
                aria-pressed={swarmSelected}
                onClick={() => {
                  insertSwarmCommand();
                  close();
                }}
              />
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
  );
  return (
    <div className="dotrix-composer-wrap">
      {!!suggestions?.length && !text.trim() && !submitting && !draftOnly && (
        <div className="nova-chat-suggestions" role="region" aria-label={oneAgent ? "Suggested prompts" : "Suggested by Nova"}>
          <span>{oneAgent ? "Suggested" : "Suggested by Nova"}</span>
          <Suggestions
            className="justify-center"
            items={suggestions}
            onSelect={(prompt) => {
              setText(prompt);
              ref.current?.focus();
            }}
          />
        </div>
      )}
      {slashOpen && (
        <>
          <span className="pick-veil" aria-hidden onClick={() => setSlashDismissed(true)} />
          <div
            className="pop"
            role="listbox"
            aria-label="Commands"
            style={{ position: "absolute", bottom: "calc(100% + 4px)", left: 0, minWidth: 240, zIndex: 80, textAlign: "left" }}
          >
            <button
              type="button"
              role="option"
              aria-selected
              className="mi hl"
              style={{ width: "100%" }}
              onMouseDown={(e) => e.preventDefault()}
              onClick={insertSwarmCommand}
            >
              <Ic n="users" s={13} />
              <code className="mono">/swarm</code>
              <span className="faint" style={{ marginLeft: "auto", fontSize: 11.5 }}>
                Coordinate workers
              </span>
            </button>
          </div>
        </>
      )}
      {atPicker.menu}
      {repoHint && <RepoConnectionHint name={repoHint} onOpen={() => onRepositoryLink?.(repoHint)} />}
      {text.trim() && draftActions}
      <ChatComposer
        onSubmit={() => {
          void send();
        }}
        className={codeLayout ? "project-code-composer" : undefined}
        leadingAction={codeLayout ? options : undefined}
        value={text}
        isDisabled={disabled || submitting}
        input={
          <ChatComposerInput
            textareaRef={ref}
            value={text}
            onChange={(event) => {
              setSlashDismissed(false);
              atPicker.onChange(event.currentTarget);
            }}
            placeholder={placeholder}
            label="Message"
            pasteAsToken={false}
            hasHistory={false}
            onKeyDown={(event) => {
              if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229 && slashOpen) {
                if ((event.key === "Enter" && !event.shiftKey) || event.key === "Tab") {
                  event.preventDefault();
                  insertSwarmCommand();
                  return;
                }
                if (event.key === "Escape") {
                  event.stopPropagation();
                  setSlashDismissed(true);
                  return;
                }
              }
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
            {!codeLayout && options}
            {mode &&
              (!oneAgent ? (
                <span
                  className={`cmp-status-badge ${mode === "build" || mode === "plan" ? "accent" : ""}`}
                  aria-label={`Work mode: ${WORK_MODES.find(([v]) => v === mode)?.[1] ?? mode}`}
                  data-tip="Work mode"
                >
                  <Ic n={MODE_ICONS[mode]} s={12} />
                  <span>{WORK_MODES.find(([v]) => v === mode)?.[1] ?? mode}</span>
                </span>
              ) : mode === "plan" ? (
                setMode ? (
                  <button
                    type="button"
                    className="cmp-status-badge accent"
                    aria-label="Work mode: Plan"
                    data-tip="Exit Plan mode"
                    onClick={() => setMode("build")}
                  >
                    <Ic n={MODE_ICONS.plan} s={12} />
                    <span>Plan</span>
                    <Ic n="x" s={10} />
                  </button>
                ) : (
                  <span className="cmp-status-badge accent" aria-label="Work mode: Plan" data-tip="Work mode">
                    <Ic n={MODE_ICONS.plan} s={12} />
                    <span>Plan</span>
                  </span>
                )
              ) : null)}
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
            {swarmSelected && (
              <button
                type="button"
                className="cmp-status-badge accent"
                aria-label="Swarm mode"
                data-tip="Clear /swarm"
                onClick={() => {
                  setText(stripSwarmTrigger(text));
                  requestAnimationFrame(() => ref.current?.focus());
                }}
              >
                <Ic n="users" s={12} />
                <span>Swarm</span>
                <Ic n="x" s={10} />
              </button>
            )}
            {environmentPicker}
          </div>
        }
        sendActions={
          <>
            <EffortPick value={effort ?? null} effort={effortLevels} onChange={setEffort} />
            <ComposerModel model={model} models={models} onChange={setModel} empty={setModel ? "No models connected" : "Model not recorded"} />
          </>
        }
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

export function ConversationView({
  id,
  projectId,
  embeddedInProject = false,
  readOnly: forcedReadOnly = false,
  singleProjectThread = false,
  oneAgent,
  focusRunId,
  initialDraft,
  initialMode,
  canPickEnvironment = false,
  onInspectCoding,
  onWorkWithKai,
  kaiDialogSessionId,
  inspectedCodingSessionId = null,
  headerExtra,
  headerActions,
  participantsControl,
  betweenMessagesAndComposer,
  onRepositoryLink,
  swarmAvailable = false,
  onSwarmStart,
}: {
  id: string;
  projectId: string | null;
  embeddedInProject?: boolean;
  readOnly?: boolean;
  singleProjectThread?: boolean;
  oneAgent?: boolean;
  focusRunId?: string;
  initialDraft?: string;
  initialMode?: WorkMode;
  canPickEnvironment?: boolean;
  onInspectCoding?: (cs: CodingSession, view: CodingView, extra?: Record<string, string>) => void;
  onWorkWithKai?: (session: CodingSession) => void;
  kaiDialogSessionId?: string;
  inspectedCodingSessionId?: string | null;
  headerExtra?: ReactNode;
  headerActions?: ReactNode;
  participantsControl?: ReactNode;
  betweenMessagesAndComposer?: ReactNode;
  onRepositoryLink?: (name: string) => void;
  swarmAvailable?: boolean;
  onSwarmStart?: () => void;
}) {
  const { items: agents } = useAgents();
  const serverOneAgent = useOneAgentAcp();
  const ws = wsId();
  const p = proj(projectId ?? "");
  const scope = useMemo(() => (ws && projectId ? { workspaceId: ws, projectId } : undefined), [ws, projectId]);
  const own = useThread(scope, projectId ? id : null);
  const cross = useCrossThread(ws, projectId ? null : id);
  const runs = (projectId ? own.data : cross.data) ?? [];
  const oneAgentMode = oneAgent ?? (serverOneAgent || runs.some((r) => r.chat_runtime === "fx_acp"));
  // Deep links can open threads older than the menu's page. Archived or
  // non-interactive runs still have a readable transcript, not a composer.
  const readOnly =
    forcedReadOnly ||
    (singleProjectThread &&
      own.isSuccess &&
      !runs.some(
        (run) =>
          run.requested_by_id === D().me &&
          run.source === "user" &&
          run.kind === "chat" &&
          (run.chat_runtime === "fx" || run.chat_runtime === "fx_acp") &&
          !run.parent_run_id &&
          !run.automation_id &&
          !run.mode,
      ));
  const last = runs.at(-1);
  const lastUser = runs.filter((run) => run.source === "user").at(-1);
  const sentRepoHint = !readOnly && onRepositoryLink && lastUser ? repositoryLinkHint(lastUser.message) : null;
  const delegated = useConversationTasks(scope, runs);
  const queryClient = useQueryClient();
  const transcript = useRef<HTMLDivElement>(null);
  const focusedRun = useRef<string | null>(null);
  const focusRunReady = Boolean(focusRunId && (runs.some((run) => run.id === focusRunId) || delegated.some((task) => task.id === focusRunId)));
  useEffect(() => {
    if (!focusRunId) {
      focusedRun.current = null;
      return;
    }
    if (!focusRunReady || focusRunId === focusedRun.current) return;
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(threadRunAnchor(focusRunId));
      if (!target || !transcript.current?.contains(target)) return;
      focusedRun.current = focusRunId;
      if (target.hasAttribute("data-specialist-task")) {
        target.querySelector<HTMLButtonElement>('button[aria-expanded="false"]')?.click();
      }
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "nearest" });
    });
    return () => cancelAnimationFrame(frame);
  }, [focusRunId, focusRunReady]);
  const waitingSpecialists = delegated.filter((task) => task.status === "awaiting_approval");
  const pendingSpecialists = waitingSpecialists
    .map((task) => task.id)
    .sort()
    .join(",");
  useEffect(() => {
    if (!ws || !pendingSpecialists) return;
    // The parent can stay in waiting_children without emitting a terminal SSE event.
    void queryClient.invalidateQueries({ queryKey: ["notifications", ws] });
  }, [pendingSpecialists, queryClient, ws]);
  const working = runs.find((run) => isActive(run) && run.status !== "waiting_dependency");
  const active = Boolean(working);
  const toolRunId = working?.id ?? last?.id;
  const ownStream = useRunStream(scope, toolRunId ?? "", Boolean(projectId) && active);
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
  const dockApprovals = singleProjectThread && !readOnly;
  const waitingRuns = dockApprovals ? runs.filter((run) => run.approvals?.some((approval) => approval.status === "pending")) : [];
  const retryInput = useRef<{ signature: string; client_id: string } | null>(null);
  const agent = "auto";
  // How you're working: what you picked, else how the conversation was going, else Default/Discuss.
  const [pickedMode, setMode] = useState<WorkMode | null>(null);
  const rawMode = pickedMode ?? initialMode ?? lastUser?.work_mode ?? (oneAgentMode ? "build" : "discuss");
  const mode: WorkMode = oneAgentMode ? (rawMode === "plan" ? "plan" : "build") : rawMode;
  // How much goes through without waiting: what you picked, else how the conversation was going (if you still may), else the default.
  const [pickedApproval, setApproval] = useState<ApprovalMode | null>(null);
  const lastApproval = lastUser?.approval_mode && approvalModes().includes(lastUser.approval_mode) ? lastUser.approval_mode : null;
  const approval = pickedApproval ?? lastApproval ?? defaultApproval();
  const [pickedEnvironment, setEnvironment] = useState<ChatCodingLocation | null>(null);
  const codingLocation = canPickEnvironment
    ? (pickedEnvironment ?? runs.findLast((run) => run.source === "user" && run.requested_by_id === D().me && run.coding_location)?.coding_location ?? "auto")
    : undefined;
  const steering = inputBusy && !awaitingApproval && inputKind === "steer";
  const plans = useThreadPlans(scope, projectId ? id : null, runs.filter((r) => !isActive(r)).length).data ?? [];
  // Kai's sessions started from this conversation, each after the message that started it.
  const coded = (useCodingSessions(ws, Boolean(projectId)).data ?? []).filter((c) => c.thread_id === id);
  const anchorOf = (c: CodingSession) => runs.filter((r) => ms(r.created_at) <= ms(c.started_at)).at(-1)?.id ?? last?.id;
  const latestPlan = plans.at(-1);
  const currentModel = lastUser?.conversation_model ?? lastUser?.model ?? last?.conversation_model ?? undefined;
  const [nextModel, setNextModel] = useState<string | null>(null);
  const [nextEffort, setNextEffort] = useState<string | null>(null);
  const canSelectModel = Boolean(projectId && singleProjectThread && !readOnly && !inputBusy);
  const chosenModel = canSelectModel ? (nextModel ?? currentModel) : currentModel;
  const runCompact = async (opts?: { model?: string; instructions?: string }) => {
    if (readOnly || singleProjectThread || !projectId || !p || active || awaitingApproval || compact.isPending) return;
    try {
      const next = await compact.mutateAsync({ threadId: id, model: opts?.model ?? null, instructions: opts?.instructions ?? null });
      toast(opts?.model ? `Switched model to ${modelName(opts.model)}` : "Compacted conversation", { kind: "info" });
      if (embeddedInProject) go("project", { id: p.key, tab: "conversation" }, { search: `thread=${next.thread_id}` });
      else go("chat", { thread: next.thread_id, project: p.key });
    } catch (error) {
      toast(error instanceof Error ? error.message : "Couldn't compact this conversation", { kind: "err" });
    }
  };
  const say = (message: string, m: WorkMode = mode) => {
    const trimmed = message.trim();
    if (readOnly) return;
    if (projectId && !singleProjectThread && /^\/compact(?:\s|$)/i.test(trimmed)) {
      const focus = trimmed.replace(/^\/compact\s*/i, "").trim();
      return runCompact({ instructions: focus || undefined });
    }
    if (inputBusy) {
      const kind = awaitingApproval ? "queue" : inputKind;
      const retry = retryInput.current;
      const queuedLocation = kind === "queue" ? codingLocation : undefined;
      const signature = JSON.stringify([id, projectId, message, kind, m, approval, queuedLocation]);
      const client_id = retry?.signature === signature ? retry.client_id : crypto.randomUUID();
      retryInput.current = { signature, client_id };
      return submitInput.mutateAsync({ message, kind, client_id, work_mode: m, approval_mode: approval, coding_location: queuedLocation }).then((queued) => {
        retryInput.current = null;
        // The turn had just finished: this is a new message, not a follow-up.
        if (!queued) return send.mutateAsync({ message, threadId: id, agent, workMode: m, approvalMode: approval, codingLocation }).then(() => {});
      });
    }
    return projectId
      ? send.mutateAsync({ message, threadId: id, agent, workMode: m, approvalMode: approval, codingLocation, model: canSelectModel ? nextModel : null })
      : sendCross.mutateAsync({ message, thread_id: id, agent });
  };
  const build = (plan: Plan) => {
    if (readOnly) return;
    setMode("build");
    send.mutate({
      message: `Build plan version ${plan.version}: ${plan.title}`,
      threadId: id,
      agent,
      workMode: "build",
      approvalMode: approval,
      codingLocation,
      planId: plan.id,
      model: canSelectModel ? nextModel : null,
    });
  };
  const stoppable = working ?? (oneAgentMode ? runs.find((run) => run.status === "awaiting_approval") : undefined);
  const halt = () => stoppable && (projectId ? stop.mutate(stoppable.id) : stopCross.mutate(stoppable.id));
  const about = [...new Set(runs.flatMap((r) => r.project_ids ?? []))].map((pid) => proj(pid)?.name).filter(Boolean);
  // The address named a project (or "across"), so the list wasn't needed to open it; the runs say if it exists.
  const query = projectId ? own : cross;
  if (query.isLoading) return <Pending text="Loading the conversation…" loading />;
  if (query.isError && !query.data) return <Pending text="The conversation couldn't be loaded." onRetry={() => void query.refetch()} />;
  if (query.isSuccess && runs.length === 0) return <Pending text={MISSING_THREAD} />;
  const queueEntries = chatInputs
    .filter(
      (item) =>
        item.status === "pending" || item.status === "sending" || item.status === "rejected" || (item.status === "accepted" && item.run_id === working?.id),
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
    }));
  return (
    <div className="conv">
      <div className="conv-main">
        <SessionHeader className={singleProjectThread ? "cs-meta project-chat-toolbar" : "cs-meta"}>
          {!embeddedInProject &&
            (p ? (
              <button className="pillbtn" onClick={() => go("project", { id: p.key })}>
                <PIcon p={p} s={12} />
                {p.name}
              </button>
            ) : (
              <span className="pillbtn">
                <Ic n="layers" s={13} />
                {about.join(", ") || "General"}
              </span>
            ))}
          {headerExtra}
          <span className="sp" />
          {projectId && !readOnly && !singleProjectThread && (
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
          <ActionButton
            className="ibtn ibtn-sm"
            onClick={() => {
              const url = new URL(location.href);
              if (embeddedInProject) url.searchParams.set("thread", id);
              copyText(url.toString());
            }}
            aria-label="Copy link to conversation"
            data-tip="Copy link"
          >
            <Ic n="link" s={14} />
          </ActionButton>
          {participantsControl ??
            (!oneAgentMode ? (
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
            ) : null)}
          {headerActions}
        </SessionHeader>
        <ChatLayout
          className={singleProjectThread ? "dotrix-chat-layout project-code-chat" : "dotrix-chat-layout"}
          density={S.prefs.density === "compact" ? "compact" : "balanced"}
          composer={
            readOnly ? (
              <p className="faint chat-input" role="note">
                Past conversation · read only
              </p>
            ) : (
              <div className={singleProjectThread ? "chat-input kt-input" : "chat-input"}>
                {singleProjectThread ? (
                  (waitingRuns.length > 0 || (!oneAgentMode && waitingSpecialists.length > 0) || queueEntries.length > 0) && (
                    <div className="project-chat-dock">
                      {(waitingRuns.length > 0 || (!oneAgentMode && waitingSpecialists.length > 0)) && (
                        <section className="project-chat-approvals" aria-label="Pending decisions">
                          <div className="project-chat-approvals-title">
                            <Ic n="hand-palm" s={14} />
                            Pending decisions
                          </div>
                          {waitingRuns.map((run) => (
                            <RunApprovals key={run.id} run={run} scope={scope} show="pending" />
                          ))}
                          {!oneAgentMode &&
                            waitingSpecialists.map((task) => (
                              <div key={task.id}>
                                <div className="project-chat-approval-agent">{agentName(handleOf(task.agent))}</div>
                                <TaskApproval scope={scope} id={task.id} />
                              </div>
                            ))}
                        </section>
                      )}
                      <Queue entries={queueEntries} />
                    </div>
                  )
                ) : (
                  <Queue entries={queueEntries} />
                )}
                <ConversationComposer
                  placeholder={
                    singleProjectThread
                      ? oneAgentMode
                        ? p
                          ? `Ask about ${p.name}`
                          : "Ask about this project"
                        : "Ask Nova about this project"
                      : oneAgentMode
                        ? "Ask Agent, or type /compact"
                        : "Ask Nova, or type /compact or @ to pick a mode"
                  }
                  key={initialDraft ?? ""}
                  draftActions={
                    inputBusy && (
                      <div className="chat-delivery-row">
                        <label htmlFor="chat-delivery-kind">Send as</label>
                        <SelectField
                          id="chat-delivery-kind"
                          size="sm"
                          className="chat-delivery-select"
                          aria-label="Delivery action"
                          value={awaitingApproval ? "queue" : inputKind}
                          onValueChange={(value) => setInputKind(value as "queue" | "steer")}
                          options={[
                            { value: "queue", label: "Queue after this turn" },
                            ...(!awaitingApproval ? [{ value: "steer", label: "Steer this turn" }] : []),
                          ]}
                        />
                      </div>
                    )
                  }
                  initial={initialDraft}
                  agent={agent}
                  codeLayout={singleProjectThread}
                  model={chosenModel}
                  models={projectId ? models.map((m) => [m.id, modelName(m.id, m.name)] as [string, string]) : undefined}
                  effort={nextEffort && models.find((m) => m.id === chosenModel)?.effort?.levels.some((l) => l.name === nextEffort) ? nextEffort : null}
                  effortLevels={projectId ? models.find((m) => m.id === chosenModel)?.effort : undefined}
                  setEffort={canSelectModel ? setNextEffort : undefined}
                  setModel={
                    canSelectModel
                      ? setNextModel
                      : projectId && !singleProjectThread && !active && !awaitingApproval && !compact.isPending
                        ? (nextModel) => {
                            if (nextModel && nextModel !== currentModel) void runCompact({ model: nextModel });
                          }
                        : undefined
                  }
                  context={p?.name ?? "General"}
                  onSend={(q) => say(q)}
                  onRepositoryLink={onRepositoryLink}
                  swarmAvailable={swarmAvailable}
                  onSwarmStart={onSwarmStart}
                  mode={projectId ? mode : undefined}
                  setMode={projectId ? setMode : undefined}
                  modeOptions={oneAgentMode ? ONE_AGENT_WORK_MODES : WORK_MODES}
                  oneAgent={oneAgentMode}
                  approval={projectId ? approval : undefined}
                  setApproval={projectId ? setApproval : undefined}
                  environmentPicker={
                    scope && codingLocation ? (
                      <ChatEnvironmentPicker
                        scope={scope}
                        value={codingLocation}
                        onChange={setEnvironment}
                        disabled={steering || send.isPending || submitInput.isPending}
                      />
                    ) : undefined
                  }
                  onStop={stoppable ? halt : undefined}
                  stopDisabled={stop.isPending || stopCross.isPending}
                  autoFocus={!singleProjectThread && !focusRunId}
                />
              </div>
            )
          }
        >
          <ChatMessageList followKey={singleProjectThread ? id : last?.id}>
            <div ref={transcript} className={singleProjectThread ? "chat-col kt-col" : "chat-col"}>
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
                <div key={r.id} id={threadRunAnchor(r.id)} tabIndex={-1} className={singleProjectThread ? "thread-run-anchor kt" : "thread-run-anchor"}>
                  <RunMessages
                    run={r}
                    projectId={projectId}
                    scope={scope}
                    readOnly={readOnly}
                    codeLayout={singleProjectThread}
                    oneAgent={oneAgentMode}
                    stream={r.id === working?.id ? stream : null}
                    dockApprovals={dockApprovals}
                  />
                  {singleProjectThread && (r.has_trace || (r.id === toolRunId && stream.tools.length > 0)) && (
                    <RunSteps
                      scope={scope}
                      run={r}
                      grouped
                      oneAgent={oneAgentMode}
                      recent={r.id === toolRunId}
                      stream={r.id === working?.id ? stream : null}
                      liveTools={r.id === toolRunId ? stream.tools : undefined}
                    />
                  )}
                  {!oneAgentMode && sentRepoHint && r.id === lastUser?.id && (
                    <RepoConnectionHint name={sentRepoHint} onOpen={() => onRepositoryLink?.(sentRepoHint)} />
                  )}
                  {!oneAgentMode && (
                    <>
                      <Subagents
                        tasks={delegated.filter((task) => task.parent_run_id === r.id)}
                        approval={dockApprovals ? undefined : (task) => <TaskApproval scope={scope} id={task.id} />}
                      />
                      {plans
                        .filter((pl) => pl.run_id === r.id)
                        .map((pl) => (
                          <PlanCard key={pl.id} plan={pl} latest={!readOnly && pl.id === latestPlan?.id} busy={active} onBuild={() => build(pl)} />
                        ))}
                      {coded
                        .filter((c) => anchorOf(c) === r.id)
                        .map((c) => (
                          <div key={c.session_id} id={threadCodingAnchor(c.session_id)} tabIndex={-1} className="thread-run-anchor">
                            <EmbeddedCodingRunCard
                              cs={c}
                              onInspect={onInspectCoding}
                              onWorkWithKai={onWorkWithKai}
                              followedInDialog={kaiDialogSessionId === c.session_id}
                              inspected={inspectedCodingSessionId === c.session_id}
                            />
                          </div>
                        ))}
                    </>
                  )}
                </div>
              ))}
              {betweenMessagesAndComposer}
              {active && !stream.text && !(dockApprovals && awaitingApproval) && (
                <ChatMessage
                  side="incoming"
                  bubble={false}
                  className={singleProjectThread ? "chat-msg project-reply" : "chat-msg"}
                  author={
                    singleProjectThread ? (
                      <ProjectReplyAuthor
                        name={agentName(agent)}
                        role={oneAgentMode ? undefined : agents.find((a) => a.handle === agent)?.role}
                        color={agents.find((a) => a.handle === agent)?.c ?? "#E0A92E"}
                        working
                      />
                    ) : (
                      agentName(agent)
                    )
                  }
                  avatar={singleProjectThread ? undefined : <Face c={agents.find((a) => a.handle === agent)?.c ?? "#E0A92E"} size={24} mood="working" />}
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

export function DemoConversation({ id, embeddedInProject = false }: { id: string; embeddedInProject?: boolean }) {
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
        {!embeddedInProject && (
          <SessionHeader className="cs-meta">
            {p ? (
              <button className="pillbtn" onClick={() => go("project", { id: p.key })}>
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
        )}
        <ChatLayout
          className={embeddedInProject ? "project-code-chat" : undefined}
          density={S.prefs.density === "compact" ? "compact" : "balanced"}
          composer={
            <div className="chat-input">
              <ConversationComposer
                codeLayout={embeddedInProject}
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
                <Message key={message.id} m={message} projectId={thread.project} codeLayout={embeddedInProject}>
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
