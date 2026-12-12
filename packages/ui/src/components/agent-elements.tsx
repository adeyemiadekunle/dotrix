"use client";

import * as React from "react";
import {
  AlertCircleIcon,
  ArrowUpRightIcon,
  BrainIcon,
  CheckCircle2Icon,
  ChevronRightIcon,
  CircleIcon,
  CompassIcon,
  ExternalLinkIcon,
  FileTextIcon,
  FlaskConicalIcon,
  GitCommitHorizontalIcon,
  GlobeIcon,
  ListChecksIcon,
  ListOrderedIcon,
  Loader2Icon,
  PieChartIcon,
  TerminalIcon,
} from "lucide-react";

import { Button } from "@dotrix/ui/components/button";
import { Popover, PopoverPopup, PopoverTrigger } from "@dotrix/ui/components/chat/ui/popover";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@dotrix/ui/components/collapsible";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@dotrix/ui/components/hover-card";
import { Marker, MarkerContent, MarkerIcon } from "@dotrix/ui/components/marker";
import { SelectField } from "@dotrix/ui/components/select";
import {
  Trace,
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceDescription,
  TraceIcon,
  TraceLine,
  TraceTitle,
  type TraceStatus,
} from "@dotrix/ui/components/trace";
import { cn } from "@dotrix/ui/lib/utils";

/* ---------- 1. PlanCard ---------- */

export interface PlanTaskStep {
  title: string;
  detail?: string;
  note?: string;
}

export interface PlanCardProps {
  title: string;
  version: number;
  summary: string;
  steps: readonly PlanTaskStep[];
  acceptanceCriteria?: readonly string[];
  openQuestions?: readonly string[];
  followUpQuestion?: string;
  latest?: boolean;
  busy?: boolean;
  onBuild?: () => void;
  className?: string;
}

/** Inline versioned Agent plan with tasks, criteria, open questions, and optional follow-up question. */
function PlanCard({ title, version, summary, steps, acceptanceCriteria, openQuestions, followUpQuestion, className }: PlanCardProps) {
  return (
    <section
      role="group"
      aria-label={`Plan version ${version}`}
      data-slot="plan-card"
      className={cn("flex flex-col gap-3 text-sm text-[var(--text)]", className)}
    >
      <div className="flex flex-wrap items-baseline gap-2">
        <b className="min-w-0 text-[15px] font-semibold text-[var(--text)]">{title}</b>
        <span className="font-mono text-xs text-[var(--text-3)]">v{version}</span>
      </div>

      <p className="m-0 leading-relaxed text-[var(--text-2)]">{summary}</p>

      {steps.length > 0 && (
        <Trace>
          <TraceCollapsible defaultOpen>
            <TraceCollapsibleTrigger>
              <TraceLine>
                <TraceIcon>
                  <ListChecksIcon />
                </TraceIcon>
                <TraceTitle>
                  {steps.length} {steps.length === 1 ? "task" : "tasks"}
                </TraceTitle>
              </TraceLine>
            </TraceCollapsibleTrigger>
            <TraceCollapsibleContent>
              <Trace role="list" aria-label="Plan tasks">
                {steps.map((step, i) => {
                  const row = (
                    <TraceLine role={step.detail ? undefined : "listitem"}>
                      <TraceIcon className="font-mono text-xs text-[var(--text-3)]">{i + 1}.</TraceIcon>
                      <TraceTitle className="whitespace-normal">{step.title}</TraceTitle>
                      {step.note && <TraceDescription>{step.note}</TraceDescription>}
                    </TraceLine>
                  );
                  return step.detail ? (
                    <TraceCollapsible key={i} role="listitem">
                      <TraceCollapsibleTrigger>{row}</TraceCollapsibleTrigger>
                      <TraceCollapsibleContent className="text-xs">{step.detail}</TraceCollapsibleContent>
                    </TraceCollapsible>
                  ) : (
                    <div key={i}>{row}</div>
                  );
                })}
              </Trace>
            </TraceCollapsibleContent>
          </TraceCollapsible>
        </Trace>
      )}

      {acceptanceCriteria && acceptanceCriteria.length > 0 && (
        <Trace>
          <TraceCollapsible defaultOpen>
            <TraceCollapsibleTrigger>
              <TraceLine>
                <TraceIcon>
                  <CheckCircle2Icon />
                </TraceIcon>
                <TraceTitle>Acceptance criteria</TraceTitle>
                <TraceDescription>{acceptanceCriteria.length}</TraceDescription>
              </TraceLine>
            </TraceCollapsibleTrigger>
            <TraceCollapsibleContent>
              <Trace role="list" aria-label="Acceptance criteria">
                {acceptanceCriteria.map((item, idx) => (
                  <TraceLine key={idx} role="listitem">
                    <TraceIcon>
                      <CircleIcon className="size-3" />
                    </TraceIcon>
                    <TraceTitle className="whitespace-normal">{item}</TraceTitle>
                  </TraceLine>
                ))}
              </Trace>
            </TraceCollapsibleContent>
          </TraceCollapsible>
        </Trace>
      )}

      {openQuestions && openQuestions.length > 0 && (
        <Trace>
          <TraceCollapsible>
            <TraceCollapsibleTrigger>
              <TraceLine>
                <TraceIcon>
                  <AlertCircleIcon />
                </TraceIcon>
                <TraceTitle>Open questions</TraceTitle>
                <TraceDescription>{openQuestions.length}</TraceDescription>
              </TraceLine>
            </TraceCollapsibleTrigger>
            <TraceCollapsibleContent>
              <Trace role="list" aria-label="Open questions">
                {openQuestions.map((q, idx) => (
                  <TraceLine key={idx} role="listitem">
                    <TraceIcon>
                      <CircleIcon className="size-3" />
                    </TraceIcon>
                    <TraceTitle className="whitespace-normal">{q}</TraceTitle>
                  </TraceLine>
                ))}
              </Trace>
            </TraceCollapsibleContent>
          </TraceCollapsible>
        </Trace>
      )}

      {followUpQuestion && <p className="m-0 pt-1 leading-relaxed text-[var(--text)]">{followUpQuestion}</p>}
    </section>
  );
}

/* ---------- 2. SteerBar ---------- */

export type SteerDeliveryMode = "queue" | "steer";

export interface SteerBarProps {
  mode: SteerDeliveryMode;
  onModeChange: (mode: SteerDeliveryMode) => void;
  onSubmit: (message: string, mode: SteerDeliveryMode) => void;
  awaitingApproval?: boolean;
  busy?: boolean;
  placeholder?: string;
  className?: string;
}

/** Active-turn delivery control allowing users to steer the current turn or queue follow-ups. */
function SteerBar({ mode, onModeChange, onSubmit, awaitingApproval = false, busy = false, placeholder, className }: SteerBarProps) {
  const [draft, setDraft] = React.useState("");
  const activeMode: SteerDeliveryMode = awaitingApproval ? "queue" : mode;
  const options = [{ value: "queue", label: "Queue after this turn" }, ...(!awaitingApproval ? [{ value: "steer", label: "Steer this turn" }] : [])];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed || busy) return;
    onSubmit(trimmed, activeMode);
    setDraft("");
  };

  return (
    <form
      onSubmit={handleSubmit}
      data-slot="steer-bar"
      aria-label="Steer or queue active turn"
      className={cn("flex flex-col gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-2.5", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-2)]">
          <CompassIcon className="size-3.5 text-[var(--acc)]" />
          Agent is running
        </span>
        <div className="w-[185px]">
          <SelectField size="sm" aria-label="Delivery mode" value={activeMode} onValueChange={(v) => onModeChange(v as SteerDeliveryMode)} options={options} />
        </div>
      </div>

      <div className="flex items-center gap-2">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          disabled={busy}
          placeholder={placeholder ?? (activeMode === "steer" ? "Redirect current turn…" : "Queue follow-up message…")}
          aria-label="Turn guidance message"
          className="h-8 min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2.5 text-xs text-[var(--text)] outline-none focus-visible:border-[var(--acc)]"
        />
        <Button type="submit" size="sm" variant={activeMode === "steer" ? "contrast" : "secondary"} disabled={busy || !draft.trim()}>
          {activeMode === "steer" ? "Steer" : "Queue"}
        </Button>
      </div>
    </form>
  );
}

/* ---------- 3. Queue ---------- */

export interface QueueEntry {
  id: string;
  kind: SteerDeliveryMode;
  message: string;
  status: "waiting" | "sending" | "delivered" | "rejected";
  statusLabel: string;
  error?: string | null;
  cancelling?: boolean;
}

export interface QueueProps {
  entries: readonly QueueEntry[];
  onCancel?: (id: string) => void;
  className?: string;
}

/** Collapsible queue showing pending and steering messages submitted during an active turn. */
function Queue({ entries, onCancel, className }: QueueProps) {
  if (!entries.length) return null;
  const steeringCount = entries.filter((e) => e.kind === "steer").length;
  const queuedCount = entries.length - steeringCount;
  const title = [queuedCount && `${queuedCount} queued`, steeringCount && `${steeringCount} steering`].filter(Boolean).join(", ");

  return (
    <Trace data-slot="queue" className={cn("rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-2.5", className)}>
      <TraceCollapsible defaultOpen>
        <TraceCollapsibleTrigger>
          <TraceLine>
            <TraceIcon>
              <ListOrderedIcon />
            </TraceIcon>
            <TraceTitle>{title}</TraceTitle>
          </TraceLine>
        </TraceCollapsibleTrigger>
        <TraceCollapsibleContent>
          <div role="list" aria-label="Queued and steering" className="flex flex-col gap-2">
            {entries.map((entry) => {
              const status: TraceStatus | undefined = entry.status === "rejected" ? "error" : entry.status === "sending" ? "running" : undefined;
              return (
                <div key={entry.id} role="listitem" className="flex flex-col gap-1 rounded-md border border-[var(--border)] bg-[var(--surface)] px-2.5 py-2">
                  <div className="flex items-center gap-2">
                    <TraceLine status={status} className="min-w-0 flex-1 text-xs">
                      <TraceIcon>
                        {status === "running" ? (
                          <Loader2Icon className="animate-spin motion-reduce:animate-none" />
                        ) : entry.status === "rejected" ? (
                          <AlertCircleIcon />
                        ) : entry.kind === "steer" ? (
                          <CompassIcon />
                        ) : (
                          <CircleIcon />
                        )}
                      </TraceIcon>
                      <TraceTitle title={entry.message}>{entry.message}</TraceTitle>
                      <TraceDescription>
                        {entry.kind === "queue" ? "Queued" : "Steering"} · {entry.statusLabel}
                      </TraceDescription>
                    </TraceLine>
                    {onCancel && entry.status === "waiting" && (
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        className="h-6 px-2 text-xs"
                        disabled={entry.cancelling}
                        onClick={() => onCancel(entry.id)}
                      >
                        Cancel
                      </Button>
                    )}
                  </div>
                  {entry.error && <span className="text-xs text-[var(--red)]">{entry.error}</span>}
                </div>
              );
            })}
          </div>
        </TraceCollapsibleContent>
      </TraceCollapsible>
    </Trace>
  );
}

/* ---------- 4. Reasoning ---------- */

export interface ReasoningProps {
  text: string;
  live?: boolean;
  seconds?: number;
  className?: string;
}

/** Collapsible reasoning trace line ("Thinking" while streaming, "Thought" once settled). */
function Reasoning({ text, live = false, seconds, className }: ReasoningProps) {
  const [open, setOpen] = React.useState<boolean>();
  const shown = live && text.length > 600 ? `…${text.slice(-600)}` : text;

  const line = (
    <TraceLine status={live ? "running" : undefined}>
      <TraceIcon>{live ? <Loader2Icon className="animate-spin motion-reduce:animate-none" /> : <BrainIcon />}</TraceIcon>
      <TraceTitle>{live ? "Thinking" : "Thought"}</TraceTitle>
      {seconds !== undefined && <TraceDescription>{seconds}s</TraceDescription>}
    </TraceLine>
  );

  if (!text) return <Trace className={className}>{line}</Trace>;
  return (
    <Trace className={className}>
      <TraceCollapsible open={open ?? live} onOpenChange={setOpen}>
        <TraceCollapsibleTrigger aria-label={live ? "Thinking" : "Thought"}>{line}</TraceCollapsibleTrigger>
        <TraceCollapsibleContent className="whitespace-pre-wrap text-xs">{shown}</TraceCollapsibleContent>
      </TraceCollapsible>
    </Trace>
  );
}

/* ---------- 5. ChainOfThought ---------- */

export interface ChainOfThoughtProps {
  steps: readonly string[];
  running?: boolean;
  thinking?: string;
  title?: string;
  defaultOpen?: boolean;
  className?: string;
}

/** Collapsible multi-step execution summary nesting optional Reasoning and step rows. */
function ChainOfThought({ steps, running = false, thinking, title, defaultOpen = false, className }: ChainOfThoughtProps) {
  const label = title ?? (running ? (steps.at(-1) ?? "Working") : `Worked through ${steps.length} ${steps.length === 1 ? "step" : "steps"}`);

  return (
    <Trace data-slot="chain-of-thought" className={className}>
      <TraceCollapsible defaultOpen={defaultOpen}>
        <TraceCollapsibleTrigger>
          <TraceLine status={running ? "running" : undefined}>
            <TraceIcon>{running ? <Loader2Icon className="animate-spin motion-reduce:animate-none" /> : <ListChecksIcon />}</TraceIcon>
            <TraceTitle>{label}</TraceTitle>
          </TraceLine>
        </TraceCollapsibleTrigger>
        <TraceCollapsibleContent>
          {thinking && <Reasoning text={thinking} className="mb-2" />}
          <Trace role="list" aria-label="Steps">
            {steps.map((step, i) => {
              const status: TraceStatus | undefined = running && i === steps.length - 1 ? "running" : undefined;
              return (
                <TraceLine key={i} role="listitem" status={status}>
                  <TraceIcon>{status === "running" ? <Loader2Icon className="animate-spin motion-reduce:animate-none" /> : <CheckCircle2Icon />}</TraceIcon>
                  <TraceTitle title={step}>{step}</TraceTitle>
                </TraceLine>
              );
            })}
          </Trace>
        </TraceCollapsibleContent>
      </TraceCollapsible>
    </Trace>
  );
}

/* ---------- 6. ToolCalls ---------- */

export interface ToolCallItem {
  id: string;
  label: string;
  summary?: string;
  output?: string;
  status?: "done" | "running" | "error";
  kind?: "command" | "test" | "read";
}

export interface ToolCallsProps {
  calls: readonly ToolCallItem[];
  className?: string;
}

/** Expandable agent tool-call trace rows pairing actions with captured output. */
function ToolCalls({ calls, className }: ToolCallsProps) {
  return (
    <Trace data-slot="tool-calls" aria-label="Tool calls" className={className}>
      {calls.map((call) => {
        const traceStatus: TraceStatus | undefined = call.status === "error" ? "error" : call.status === "running" ? "running" : undefined;
        const line = (
          <TraceLine status={traceStatus}>
            <TraceIcon>
              {traceStatus === "running" ? (
                <Loader2Icon className="animate-spin motion-reduce:animate-none" />
              ) : traceStatus === "error" ? (
                <AlertCircleIcon />
              ) : call.kind === "test" ? (
                <FlaskConicalIcon />
              ) : call.kind === "read" ? (
                <FileTextIcon />
              ) : (
                <TerminalIcon />
              )}
            </TraceIcon>
            <TraceTitle title={call.label}>{call.label}</TraceTitle>
            {call.summary && <TraceDescription>{call.summary}</TraceDescription>}
          </TraceLine>
        );

        if (!call.output) return <div key={call.id}>{line}</div>;
        return (
          <TraceCollapsible key={call.id} defaultOpen={call.status === "error"}>
            <TraceCollapsibleTrigger>{line}</TraceCollapsibleTrigger>
            <TraceCollapsibleContent>
              <pre
                className={cn(
                  "m-0 overflow-x-auto rounded-md border border-[var(--border)] bg-[var(--sunken)] p-2.5 font-mono text-[11.5px] leading-relaxed",
                  call.status === "error" ? "text-[var(--red)]" : "text-[var(--text-2)]",
                )}
              >
                {call.output}
              </pre>
            </TraceCollapsibleContent>
          </TraceCollapsible>
        );
      })}
    </Trace>
  );
}

/* ---------- 7. OutputReading ---------- */

export interface ParsedTestRun {
  framework: string;
  passed: number;
  failed: number;
  skipped?: number;
  cases?: readonly { name: string; status: "passed" | "failed" | "skipped" }[];
}

export interface ParsedStackTrace {
  title: string;
  frames: readonly { label: string; path?: string; line?: number }[];
}

export interface OutputReadingProps {
  tests?: ParsedTestRun | null;
  stack?: ParsedStackTrace | null;
  onSelectPath?: (path: string, line?: number) => void;
  className?: string;
}

/** Structured reader displaying parsed test summaries and clickable stack-trace frames. */
function OutputReading({ tests, stack, onSelectPath, className }: OutputReadingProps) {
  if (!tests && !stack) return null;

  return (
    <div data-slot="output-reading" className={cn("flex flex-col gap-2.5", className)}>
      {tests && (
        <Collapsible defaultOpen={tests.failed > 0} className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3">
          <CollapsibleTrigger className="flex w-full cursor-pointer items-center gap-2 text-left text-xs font-medium text-[var(--text)] [&[data-open]_.or-chev]:rotate-90">
            <ChevronRightIcon className="or-chev size-3.5 text-[var(--text-3)] transition-transform" />
            <FlaskConicalIcon className={cn("size-3.5", tests.failed > 0 ? "text-[var(--red)]" : "text-[var(--green)]")} />
            <span>Test results</span>
            <span className="text-[var(--text-3)]">({tests.framework})</span>
            <span className="flex-1" />
            <span className="font-mono text-[var(--green)]">{tests.passed} passed</span>
            {tests.failed > 0 && <span className="font-mono text-[var(--red)]">{tests.failed} failed</span>}
            {tests.skipped ? <span className="font-mono text-[var(--text-3)]">{tests.skipped} skipped</span> : null}
          </CollapsibleTrigger>
          {tests.cases && tests.cases.length > 0 && (
            <CollapsibleContent className="mt-2.5 flex flex-col gap-1 border-t border-[var(--border)] pt-2">
              {tests.cases.map((tc, i) => (
                <div key={i} className="flex items-center gap-2 font-mono text-[11.5px]">
                  <span className={tc.status === "failed" ? "text-[var(--red)]" : tc.status === "passed" ? "text-[var(--green)]" : "text-[var(--text-3)]"}>
                    {tc.status === "failed" ? "FAIL" : tc.status === "passed" ? "PASS" : "SKIP"}
                  </span>
                  <span className="truncate text-[var(--text-2)]">{tc.name}</span>
                </div>
              ))}
            </CollapsibleContent>
          )}
        </Collapsible>
      )}

      {stack && (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--red-soft)] p-3 text-xs">
          <div className="font-mono font-semibold text-[var(--red)]">{stack.title}</div>
          <ul className="m-0 mt-2 flex list-none flex-col gap-1 p-0 font-mono text-[11.5px]">
            {stack.frames.map((frame, i) => (
              <li key={i} className="flex items-center gap-2 text-[var(--text-2)]">
                <span className="truncate">{frame.label}</span>
                {frame.path && (
                  <button
                    type="button"
                    onClick={() => onSelectPath?.(frame.path!, frame.line)}
                    className="shrink-0 cursor-pointer text-[var(--acc)] hover:underline"
                  >
                    {frame.path}
                    {frame.line ? `:${frame.line}` : ""}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/* ---------- 8 & 9. Citation & Sources ---------- */

export interface SourceItem {
  label: string;
  title: string;
  url: string;
  host: string;
  tier?: "primary" | "reputable" | "other";
  published?: string;
}

const SOURCE_TIER_LABELS: Record<NonNullable<SourceItem["tier"]>, string> = {
  primary: "Primary source",
  reputable: "Reputable source",
  other: "Other source",
};

export interface CitationProps {
  source: SourceItem;
  className?: string;
}

/** Inline citation pill opening a compact HoverCard with source host, tier, and date. */
function Citation({ source, className }: CitationProps) {
  return (
    <HoverCard>
      <HoverCardTrigger asChild>
        <a
          href={source.url}
          target="_blank"
          rel="noreferrer noopener"
          className={cn(
            "inline-flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface-2)] px-1.5 py-0.5 text-xs font-medium text-[var(--acc)] no-underline hover:bg-[var(--accent-soft)]",
            className,
          )}
        >
          <span>{source.host || source.label}</span>
          <span className="sr-only">({source.label}, opens in a new tab)</span>
        </a>
      </HoverCardTrigger>
      <HoverCardContent align="start" className="w-72 border border-[var(--border)] bg-[var(--surface)] p-3 shadow-md">
        <div className="flex flex-col gap-1.5">
          <div className="text-xs font-semibold leading-snug text-[var(--text)]">{source.title || source.url}</div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--text-3)]">
            <span className="font-mono text-[var(--text-2)]">{source.label}</span>
            <span>· {source.host}</span>
            {source.tier && <span>· {SOURCE_TIER_LABELS[source.tier]}</span>}
            {source.published && <span>· {source.published.slice(0, 10)}</span>}
          </div>
        </div>
      </HoverCardContent>
    </HoverCard>
  );
}

export interface SourcesProps {
  sources: readonly SourceItem[];
  className?: string;
}

/** Collapsible sources disclosure listing deduplicated citations referenced by an Agent reply. */
function Sources({ sources, className }: SourcesProps) {
  const unique = React.useMemo(() => sources.filter((s, idx) => sources.findIndex((o) => o.url === s.url) === idx), [sources]);
  if (!unique.length) return null;

  return (
    <Trace data-slot="sources" className={className}>
      <TraceCollapsible>
        <TraceCollapsibleTrigger>
          <TraceLine>
            <TraceIcon>
              <GlobeIcon />
            </TraceIcon>
            <TraceTitle>
              Used {unique.length} {unique.length === 1 ? "source" : "sources"}
            </TraceTitle>
          </TraceLine>
        </TraceCollapsibleTrigger>
        <TraceCollapsibleContent>
          <Trace aria-label="Sources">
            {unique.map((source) => (
              <a
                key={source.url}
                href={source.url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex max-w-full rounded-md px-1.5 py-0.5 no-underline transition-colors outline-none hover:bg-[var(--surface-2)] focus-visible:ring-2 focus-visible:ring-[var(--acc)]"
              >
                <TraceLine>
                  <TraceIcon>
                    <GlobeIcon />
                  </TraceIcon>
                  <TraceTitle>
                    <span className="mr-1.5 font-mono text-xs text-[var(--text-3)]">{source.label}</span>
                    {source.title || source.host}
                  </TraceTitle>
                  <TraceDescription>{source.host}</TraceDescription>
                  <TraceIcon>
                    <ArrowUpRightIcon />
                  </TraceIcon>
                </TraceLine>
              </a>
            ))}
          </Trace>
        </TraceCollapsibleContent>
      </TraceCollapsible>
    </Trace>
  );
}

/* ---------- 10. Checkpoint ---------- */

export interface CheckpointProps {
  label: string;
  sha?: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

/** Conversation separator highlighting a repository commit checkpoint created after a turn. */
function Checkpoint({ label, sha, actionLabel, onAction, className }: CheckpointProps) {
  return (
    <Marker variant="separator" role="separator" aria-label="Checkpoint" className={className}>
      <MarkerContent className="inline-flex items-center gap-2 text-xs">
        <MarkerIcon>
          <GitCommitHorizontalIcon />
        </MarkerIcon>
        <span className="font-medium text-[var(--text-2)]">{label}</span>
        {sha && <code className="rounded bg-[var(--surface-2)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--text-3)]">{sha}</code>}
        {actionLabel && onAction && (
          <Button type="button" size="sm" variant="ghost" className="h-6 px-2 text-xs" onClick={onAction}>
            {actionLabel}
          </Button>
        )}
      </MarkerContent>
    </Marker>
  );
}

/* ---------- 11. ContextUsage ---------- */

export interface TokenUsage {
  input: number;
  cached?: number;
  output: number;
  calls?: number;
  cost?: number;
  model?: string;
  complete?: boolean;
}

export interface ContextUsageProps {
  usage: TokenUsage;
  className?: string;
}

const formatCompactTokens = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 100_000 ? 0 : 1)}k` : String(n));

/** Interactive token count pill opening a contextual breakdown popover. */
function ContextUsage({ usage, className }: ContextUsageProps) {
  const total = usage.input + usage.output;
  if (!total) return null;
  const readPct = Math.round((usage.input / total) * 100);

  return (
    <Popover>
      <PopoverTrigger
        className={cn(
          "inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1 text-xs font-medium text-[var(--text-2)] transition-colors hover:bg-[var(--surface-2)] hover:text-[var(--text)]",
          className,
        )}
        aria-label={`${formatCompactTokens(total)} tokens: details`}
      >
        <PieChartIcon className="size-3.5 text-[var(--acc)]" />
        <span>{formatCompactTokens(total)} tokens</span>
      </PopoverTrigger>
      <PopoverPopup side="top" align="start" sideOffset={6} className="w-64 p-0">
        <div className="flex flex-col gap-2.5 p-3 text-xs">
          <div className="flex items-center justify-between font-semibold text-[var(--text)]">
            <span>Tokens</span>
            <span className="font-mono">{total.toLocaleString()}</span>
          </div>
          <div
            className="flex h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-3)]"
            role="img"
            aria-label={`${readPct}% read, ${100 - readPct}% written`}
          >
            <span className="bg-[var(--acc)]" style={{ width: `${readPct}%` }} />
          </div>
          <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1.5 text-[var(--text-2)]">
            <dt>Read</dt>
            <dd className="m-0 font-mono text-[var(--text)]">{usage.input.toLocaleString()}</dd>
            {usage.cached ? (
              <>
                <dt>Of which cached</dt>
                <dd className="m-0 font-mono text-[var(--text)]">{usage.cached.toLocaleString()}</dd>
              </>
            ) : null}
            <dt>Written</dt>
            <dd className="m-0 font-mono text-[var(--text)]">{usage.output.toLocaleString()}</dd>
            {usage.calls ? (
              <>
                <dt>Model calls</dt>
                <dd className="m-0 font-mono text-[var(--text)]">{usage.calls}</dd>
              </>
            ) : null}
            {usage.cost !== undefined && (
              <>
                <dt>Estimated cost</dt>
                <dd className="m-0 font-mono text-[var(--text)]">${usage.cost.toFixed(usage.cost < 1 ? 3 : 2)}</dd>
              </>
            )}
          </dl>
          {usage.model && <p className="m-0 text-[11px] text-[var(--text-3)]">{usage.model} · personal key</p>}
          {usage.complete === false && <p className="m-0 text-[11px] text-[var(--amber)]">Provider omitted partial usage metrics.</p>}
        </div>
      </PopoverPopup>
    </Popover>
  );
}

/* ---------- 12. RunFailure ---------- */

export interface RunFailureProps {
  author?: string;
  message?: string | null;
  onRetry?: () => void;
  className?: string;
}

/** Accessible error block surfacing an Agent turn failure without mixing it into prose. */
function RunFailure({ author = "Agent", message, onRetry, className }: RunFailureProps) {
  return (
    <div
      role="alert"
      data-slot="run-failure"
      className={cn("flex flex-col gap-2 rounded-lg border border-[var(--border)] bg-[var(--red-soft)] p-3", className)}
    >
      <div className="flex items-center justify-between gap-2">
        <Trace>
          <TraceLine status="error">
            <TraceIcon>
              <AlertCircleIcon />
            </TraceIcon>
            <TraceTitle>{author} didn&apos;t finish</TraceTitle>
          </TraceLine>
        </Trace>
        {onRetry && (
          <Button type="button" size="sm" variant="outline" onClick={onRetry}>
            Retry
          </Button>
        )}
      </div>
      {message && <p className="m-0 font-mono text-xs text-[var(--red)]">{message}</p>}
    </div>
  );
}

/* ---------- 13. Subagents ---------- */

export type SubagentStatus = "queued" | "running" | "awaiting_approval" | "completed" | "failed";

export interface SubagentStep {
  label: string;
  status?: "done" | "running" | "error";
  output?: string;
}

export interface SubagentTask {
  id: string;
  name: string;
  brief: string;
  status: SubagentStatus;
  duration?: string;
  steps?: readonly SubagentStep[];
  result?: string;
  sourcesCount?: number;
}

export interface SubagentsProps {
  tasks: readonly SubagentTask[];
  onInspectSource?: (task: SubagentTask) => void;
  className?: string;
}

function subagentHeadline(task: SubagentTask): string {
  switch (task.status) {
    case "running":
      return `Running ${task.name}`;
    case "failed":
      return `Failed to run ${task.name}`;
    case "queued":
      return `Queued ${task.name}`;
    case "awaiting_approval":
      return `Waiting to run ${task.name}`;
    default:
      return `Ran ${task.name}`;
  }
}

/** Lightweight collapsible Trace timeline for delegated subagent runs, nested tool calls, and results. */
function Subagents({ tasks, onInspectSource, className }: SubagentsProps) {
  if (!tasks.length) return null;

  return (
    <Trace data-slot="subagents" className={className}>
      {tasks.map((task) => {
        const traceStatus: TraceStatus | undefined =
          task.status === "running"
            ? "running"
            : task.status === "failed"
              ? "error"
              : task.status === "queued" || task.status === "awaiting_approval"
                ? "pending"
                : undefined;

        return (
          <TraceCollapsible key={task.id} defaultOpen={task.status === "running" || task.status === "awaiting_approval" || Boolean(task.steps?.length)}>
            <TraceCollapsibleTrigger>
              <TraceLine status={traceStatus}>
                <TraceIcon>
                  {task.status === "running" ? (
                    <Loader2Icon className="animate-spin motion-reduce:animate-none" />
                  ) : task.status === "failed" ? (
                    <AlertCircleIcon />
                  ) : task.status === "completed" ? (
                    <CheckCircle2Icon />
                  ) : (
                    <CircleIcon />
                  )}
                </TraceIcon>
                <TraceTitle>{subagentHeadline(task)}</TraceTitle>
                {task.duration && <TraceDescription>{task.duration}</TraceDescription>}
              </TraceLine>
            </TraceCollapsibleTrigger>
            <TraceCollapsibleContent className="flex flex-col gap-2.5 text-sm">
              {task.steps && task.steps.length > 0 && (
                <Trace>
                  {task.steps.map((step, idx) => {
                    const stepStatus: TraceStatus | undefined = step.status === "running" ? "running" : step.status === "error" ? "error" : undefined;
                    const stepLine = (
                      <TraceLine status={stepStatus}>
                        <TraceIcon>
                          {step.status === "running" ? (
                            <Loader2Icon className="animate-spin motion-reduce:animate-none" />
                          ) : step.status === "error" ? (
                            <AlertCircleIcon />
                          ) : (
                            <CheckCircle2Icon />
                          )}
                        </TraceIcon>
                        <TraceTitle title={step.label}>{step.label}</TraceTitle>
                      </TraceLine>
                    );
                    if (!step.output) return <div key={idx}>{stepLine}</div>;
                    return (
                      <TraceCollapsible key={idx}>
                        <TraceCollapsibleTrigger>{stepLine}</TraceCollapsibleTrigger>
                        <TraceCollapsibleContent>
                          <pre className="m-0 max-h-48 overflow-auto rounded-md border border-[var(--border)] bg-[var(--sunken)] p-2.5 font-mono text-[11.5px] leading-relaxed text-[var(--text-2)]">
                            {step.output}
                          </pre>
                        </TraceCollapsibleContent>
                      </TraceCollapsible>
                    );
                  })}
                </Trace>
              )}
              <p className="m-0 text-sm leading-relaxed text-[var(--text-3)]">{task.result || task.brief}</p>
              {task.sourcesCount ? (
                <button
                  type="button"
                  onClick={() => onInspectSource?.(task)}
                  className="inline-flex w-fit cursor-pointer items-center gap-1 rounded text-xs font-medium text-[var(--acc)] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[var(--acc)]"
                >
                  <ExternalLinkIcon className="size-3" />
                  View {task.sourcesCount} attached outputs
                </button>
              ) : null}
            </TraceCollapsibleContent>
          </TraceCollapsible>
        );
      })}
    </Trace>
  );
}

export { PlanCard, SteerBar, Queue, Reasoning, ChainOfThought, ToolCalls, OutputReading, Citation, Sources, Checkpoint, ContextUsage, RunFailure, Subagents };
