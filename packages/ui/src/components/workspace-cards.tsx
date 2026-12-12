"use client";

import * as React from "react";
import {
  AlertTriangleIcon,
  CheckCircle2Icon,
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  Code2Icon,
  FileCode2Icon,
  FolderTreeIcon,
  GitBranchIcon,
  GitCompareIcon,
  GlobeIcon,
  LinkIcon,
  Loader2Icon,
  MessageSquareIcon,
  PlusIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  SquareTerminalIcon,
  WorkflowIcon,
  XIcon,
} from "lucide-react";

import { Badge } from "@dotrix/ui/components/badge";
import { Button } from "@dotrix/ui/components/button";
import { Popover, PopoverPopup, PopoverTrigger } from "@dotrix/ui/components/chat/ui/popover";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@dotrix/ui/components/collapsible";
import { Input } from "@dotrix/ui/components/input";
import { cn } from "@dotrix/ui/lib/utils";

/* ---------- 1. EmbeddedCodingRunCard ---------- */

export interface CodingRunFileStat {
  path: string;
  added: number;
  removed: number;
}

export interface EmbeddedCodingRunCardProps {
  title: string;
  issueKey?: string;
  status: "running" | "changes_ready" | "pr_opened" | "awaiting_approval" | "failed";
  turnCount: number;
  updatedLabel: string;
  model?: string;
  branch?: string;
  prNumber?: number;
  prUrl?: string;
  files: readonly CodingRunFileStat[];
  inspected?: boolean;
  onInspectPane?: (pane: "changes" | "files" | "terminal" | "review" | "browser", filePath?: string) => void;
  className?: string;
}

const RUN_STATUS_META: Record<EmbeddedCodingRunCardProps["status"], { label: string; variant: "brand" | "success" | "warning" | "danger" | "secondary" }> = {
  running: { label: "Running", variant: "brand" },
  changes_ready: { label: "Changes ready", variant: "success" },
  pr_opened: { label: "PR opened", variant: "success" },
  awaiting_approval: { label: "Awaiting approval", variant: "warning" },
  failed: { label: "Failed", variant: "danger" },
};

/** Compact Agent coding-run card embedded directly inside a chat conversation timeline. */
function EmbeddedCodingRunCard({
  title,
  issueKey,
  status,
  turnCount,
  updatedLabel,
  model,
  branch,
  prNumber,
  prUrl,
  files,
  inspected = false,
  onInspectPane,
  className,
}: EmbeddedCodingRunCardProps) {
  const statusMeta = RUN_STATUS_META[status];
  const paneActions: { id: "changes" | "files" | "terminal" | "review" | "browser"; label: string; icon: React.ReactNode }[] = [
    { id: "changes", label: "Changes", icon: <GitCompareIcon className="size-3.5" /> },
    { id: "files", label: "Files", icon: <FolderTreeIcon className="size-3.5" /> },
    { id: "terminal", label: "Terminal", icon: <SquareTerminalIcon className="size-3.5" /> },
    { id: "review", label: "Review", icon: <ShieldCheckIcon className="size-3.5" /> },
    { id: "browser", label: "Browser", icon: <GlobeIcon className="size-3.5" /> },
  ];

  return (
    <article
      role="group"
      aria-label={`Agent on ${issueKey || title}`}
      data-slot="embedded-coding-run-card"
      className={cn(
        "overflow-hidden rounded-lg border bg-[var(--surface)] transition-colors",
        inspected ? "border-[var(--acc)]" : "border-[var(--border)]",
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border)] bg-[var(--surface-2)] px-3.5 py-2.5">
        <Code2Icon className="size-4 text-[var(--acc)]" />
        <b className="min-w-0 flex-1 truncate text-sm font-medium text-[var(--text)]">
          Agent · {issueKey && <span className="mr-1.5 font-mono text-[var(--text-2)]">{issueKey}</span>}
          {title}
        </b>
        <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3.5 py-2.5 text-xs text-[var(--text-3)]">
        <span>
          Turn {turnCount} · {updatedLabel}
        </span>
        {model && <span>{model}</span>}
        {branch && (
          <span className="inline-flex items-center gap-1 font-mono text-[var(--text-2)]">
            <GitBranchIcon className="size-3" />
            {branch}
          </span>
        )}
        {prUrl && prNumber && (
          <a href={prUrl} target="_blank" rel="noreferrer" className="font-medium text-[var(--acc)] hover:underline">
            PR #{prNumber}
          </a>
        )}
      </div>

      {files.length > 0 && (
        <div className="flex flex-col border-t border-[var(--border)]">
          {files.slice(0, 5).map((file) => (
            <button
              key={file.path}
              type="button"
              onClick={() => onInspectPane?.("files", file.path)}
              className="flex items-center gap-2 border-b border-[var(--divider)] px-3.5 py-1.5 text-left font-mono text-xs text-[var(--text)] last:border-b-0 hover:bg-[var(--surface-2)]"
            >
              <FileCode2Icon className="size-3.5 shrink-0 text-[var(--text-3)]" />
              <span className="min-w-0 flex-1 truncate">{file.path}</span>
              <span className="text-[var(--green)]">+{file.added}</span>
              <span className="text-[var(--red)]">-{file.removed}</span>
            </button>
          ))}
        </div>
      )}

      {onInspectPane && (
        <div className="flex flex-wrap items-center gap-1 border-t border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5">
          {paneActions.map((pane) => (
            <Button key={pane.id} type="button" size="sm" variant="ghost" className="h-7 gap-1.5 px-2 text-xs" onClick={() => onInspectPane(pane.id)}>
              {pane.icon}
              <span>{pane.label}</span>
            </Button>
          ))}
        </div>
      )}
    </article>
  );
}

/* ---------- 2. BackgroundTasks ---------- */

export interface BackgroundTaskCheck {
  command: string;
  exitCode: number | null;
  output?: string;
}

export interface BackgroundTaskItem {
  key: string;
  status: "running" | "verifying" | "completed" | "failed";
  ownedPaths: readonly string[];
  /** Command being executed by this background process (e.g. `pnpm vitest run`). */
  command?: string;
  /** Captured stdout/stderr result of the background process. */
  output?: string;
  attempt?: number;
  checks?: readonly BackgroundTaskCheck[];
}

export interface BackgroundTasksProps {
  tasks: readonly BackgroundTaskItem[];
  /** Start with the background tasks drawer expanded. */
  defaultOpen?: boolean;
  /** Optional handler to send stdin input to an active running background task. */
  onSendInput?: (taskKey: string, input: string) => void;
  className?: string;
}

/** Collapsible Agent background task tracker displaying command, live output, stdin input, and check results. */
function BackgroundTasks({ tasks, defaultOpen = false, onSendInput, className }: BackgroundTasksProps) {
  const [open, setOpen] = React.useState(defaultOpen);
  const [inputs, setInputs] = React.useState<Record<string, string>>({});
  if (!tasks.length) return null;

  const working = tasks.filter((t) => t.status === "running" || t.status === "verifying").length;
  const completed = tasks.filter((t) => t.status === "completed").length;

  return (
    <section
      aria-label="Background tasks"
      data-slot="background-tasks"
      className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full cursor-pointer items-center gap-2 bg-[var(--surface-2)] px-3 py-2 text-left text-xs text-[var(--text)] hover:bg-[var(--surface-3)]"
      >
        {open ? <ChevronDownIcon className="size-3.5 text-[var(--text-3)]" /> : <ChevronRightIcon className="size-3.5 text-[var(--text-3)]" />}
        {working > 0 ? (
          <Loader2Icon className="size-3.5 animate-spin text-[var(--acc)] motion-reduce:animate-none" />
        ) : (
          <WorkflowIcon className="size-3.5 text-[var(--text-2)]" />
        )}
        <b className="font-semibold">Background tasks</b>
        <span className="text-[var(--text-3)]">
          {completed}/{tasks.length} completed{working > 0 ? ` · ${working} working` : ""}
        </span>
      </button>

      {open && (
        <div className="flex flex-col divide-y divide-[var(--border)] border-t border-[var(--border)]">
          {tasks.map((task) => {
            const isWorking = task.status === "running" || task.status === "verifying";
            const draft = inputs[task.key] ?? "";
            return (
              <Collapsible key={task.key} defaultOpen={isWorking || Boolean(task.command || task.output)}>
                <CollapsibleTrigger className="flex w-full cursor-pointer items-center gap-2 px-3 py-2 text-left text-xs hover:bg-[var(--surface-2)] [&[data-open]_.bt-chev]:rotate-90">
                  {isWorking ? (
                    <Loader2Icon className="size-3.5 animate-spin text-[var(--acc)] motion-reduce:animate-none" />
                  ) : task.status === "completed" ? (
                    <CheckCircle2Icon className="size-3.5 text-[var(--green)]" />
                  ) : (
                    <AlertTriangleIcon className="size-3.5 text-[var(--red)]" />
                  )}
                  <span className="font-semibold text-[var(--text)]">{task.key}</span>
                  <span className="flex-1 text-[var(--text-3)] capitalize">{task.status}</span>
                  <ChevronRightIcon className="bt-chev size-3.5 text-[var(--text-3)] transition-transform" />
                </CollapsibleTrigger>
                <CollapsibleContent className="flex flex-col gap-2 bg-[var(--surface-2)] px-3 py-2.5 text-left text-xs">
                  {task.ownedPaths.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {task.ownedPaths.map((p) => (
                        <code
                          key={p}
                          className="rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--text-2)]"
                        >
                          {p}
                        </code>
                      ))}
                    </div>
                  )}
                  {(task.command || task.output) && (
                    <div className="flex flex-col gap-1.5 rounded border border-[var(--border)] bg-[var(--sunken)] p-2.5 font-mono text-[11.5px]">
                      {task.command && (
                        <div className="flex items-center gap-1.5 text-[var(--text)]">
                          <span className="select-none text-[var(--acc)]">$</span>
                          <span className="min-w-0 flex-1 break-words font-medium">{task.command}</span>
                        </div>
                      )}
                      {task.output && (
                        <pre className="m-0 overflow-x-auto whitespace-pre-wrap break-words p-0 text-left font-mono text-[11.5px] leading-relaxed text-[var(--text-2)]">
                          {task.output}
                        </pre>
                      )}
                    </div>
                  )}
                  {task.checks?.map((chk, idx) => (
                    <div key={idx} className="rounded border border-[var(--border)] bg-[var(--sunken)] p-2.5 font-mono text-[11.5px]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[var(--text)]">$ {chk.command}</span>
                        <span className={chk.exitCode === 0 ? "text-[var(--green)]" : chk.exitCode == null ? "text-[var(--text-3)]" : "text-[var(--red)]"}>
                          {chk.exitCode === 0 ? "Passed" : chk.exitCode == null ? "Unconfirmed" : `Failed (exit ${chk.exitCode})`}
                        </span>
                      </div>
                      {chk.output && <pre className="m-0 mt-1 overflow-x-auto whitespace-pre-wrap p-0 text-left text-[var(--text-3)]">{chk.output}</pre>}
                    </div>
                  ))}
                  {isWorking && onSendInput && (
                    <form
                      className="flex items-center gap-1.5"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const text = draft.trim();
                        if (!text) return;
                        onSendInput(task.key, text);
                        setInputs((prev) => ({ ...prev, [task.key]: "" }));
                      }}
                    >
                      <Input
                        value={draft}
                        onChange={(e) => setInputs((prev) => ({ ...prev, [task.key]: e.target.value }))}
                        placeholder="Send input to process…"
                        aria-label={`Send input to ${task.key}`}
                        className="h-7 flex-1 font-mono text-xs"
                      />
                      <Button type="submit" size="sm" variant="secondary" className="h-7 px-2.5 text-xs" disabled={!draft.trim()}>
                        Send
                      </Button>
                    </form>
                  )}
                </CollapsibleContent>
              </Collapsible>
            );
          })}
        </div>
      )}
    </section>
  );
}

/* ---------- 3. SwarmPane ---------- */

export interface SwarmMemberItem {
  name: string;
  roleKind: "coordinator" | "worker" | "reviewer";
  model: string;
  state: "working" | "waiting" | "awaiting_approval" | "killed";
  ownedPaths?: readonly string[];
  lastSummary?: string;
}

export interface SwarmBoardMessage {
  id: string;
  seq: number;
  sender: string;
  mentions?: readonly string[];
  kind?: string;
  timeAgo: string;
  body: string;
}

export interface SwarmPaneProps {
  title: string;
  status: "active" | "completed" | "stopped";
  wakeups: number;
  maxWakeups: number;
  stallNotice?: string;
  members: readonly SwarmMemberItem[];
  messages: readonly SwarmBoardMessage[];
  onStopSwarm?: () => void;
  onKillMember?: (name: string) => void;
  className?: string;
}

const SWARM_STATE_VARIANT: Record<SwarmMemberItem["state"], "brand" | "secondary" | "warning" | "danger"> = {
  working: "brand",
  waiting: "secondary",
  awaiting_approval: "warning",
  killed: "danger",
};

/** Multi-agent Swarm roster and shared message board view. */
function SwarmPane({ title, status, wakeups, maxWakeups, stallNotice, members, messages, onStopSwarm, onKillMember, className }: SwarmPaneProps) {
  return (
    <section
      data-slot="swarm-pane"
      className={cn("flex flex-col gap-3 overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3.5", className)}
    >
      <div className="flex flex-wrap items-center gap-2">
        <strong className="min-w-0 flex-1 truncate text-sm text-[var(--text)]">{title}</strong>
        <Badge variant={status === "active" ? "brand" : "secondary"}>{status}</Badge>
        <Badge variant="outline">
          {wakeups}/{maxWakeups} wakeups
        </Badge>
        {status === "active" && onStopSwarm && (
          <Button type="button" size="sm" variant="outline" onClick={onStopSwarm}>
            Stop swarm
          </Button>
        )}
      </div>

      {stallNotice && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-md border border-[var(--border)] bg-[var(--amber-soft)] px-3 py-2 text-xs text-[var(--amber)]"
        >
          <AlertTriangleIcon className="size-3.5 shrink-0" />
          <span>{stallNotice}</span>
        </div>
      )}

      <div className="flex flex-col gap-2" aria-label="Swarm roster">
        <div className="text-xs font-semibold uppercase tracking-wide text-[var(--text-3)]">Roster ({members.length})</div>
        {members.map((m) => (
          <article key={m.name} className="flex flex-col gap-1.5 rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono font-semibold text-[var(--text)]">@{m.name}</span>
              <Badge variant="outline">{m.roleKind}</Badge>
              <span className="text-[var(--text-3)]">{m.model}</span>
              <span className="flex-1" />
              <Badge variant={SWARM_STATE_VARIANT[m.state]}>{m.state === "waiting" ? "waiting · 0 tokens" : m.state.replaceAll("_", " ")}</Badge>
              {status === "active" && m.roleKind !== "coordinator" && m.state !== "killed" && onKillMember && (
                <Button type="button" size="sm" variant="ghost" className="h-6 px-2 text-xs" onClick={() => onKillMember(m.name)}>
                  Kill
                </Button>
              )}
            </div>
            {m.ownedPaths && m.ownedPaths.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {m.ownedPaths.map((p) => (
                  <code key={p} className="rounded bg-[var(--surface)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--text-2)]">
                    {p}
                  </code>
                ))}
              </div>
            )}
            {m.lastSummary && <p className="m-0 text-[var(--text-2)]">{m.lastSummary}</p>}
          </article>
        ))}
      </div>

      <div className="flex flex-col gap-2" aria-label="Swarm board">
        <div className="text-xs font-semibold uppercase tracking-wide text-[var(--text-3)]">Board ({messages.length})</div>
        {messages.map((msg) => (
          <article key={msg.id} className="flex flex-col gap-1 rounded-md border border-[var(--border)] bg-[var(--surface)] p-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-[var(--text-3)]">#{msg.seq}</span>
              <span className="font-mono font-semibold text-[var(--text)]">@{msg.sender}</span>
              {msg.mentions?.map((target) => (
                <Badge key={target} variant="outline" className="font-mono">
                  @{target}
                </Badge>
              ))}
              {msg.kind && msg.kind !== "message" && <Badge variant="secondary">{msg.kind}</Badge>}
              <span className="flex-1" />
              <span className="text-[var(--text-3)]">{msg.timeAgo}</span>
            </div>
            <p className="m-0 leading-relaxed text-[var(--text-2)]">{msg.body}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

/* ---------- 4. ChoiceCard ---------- */

export interface ChoiceOption {
  id: string;
  label: string;
  icon?: React.ReactNode;
  group?: string;
  note?: string;
  disabled?: boolean;
}

export interface ChoiceCardProps {
  label: string;
  choices: readonly ChoiceOption[];
  selectedId: string;
  onSelect: (id: string) => void;
  className?: string;
}

/** Quick-pick option card displaying top 3 choices plus a searchable full-list popover. */
function ChoiceCard({ label, choices, selectedId, onSelect, className }: ChoiceCardProps) {
  const [open, setOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");

  const topChoices = React.useMemo(() => {
    const first = choices.slice(0, 3);
    const active = choices.find((c) => c.id === selectedId);
    return active && !first.includes(active) ? [...first.slice(0, 2), active] : first;
  }, [choices, selectedId]);

  const matches = choices.filter((c) => c.label.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div data-slot="choice-card" className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}>
      <div role="listbox" aria-label={label} className="flex flex-col divide-y divide-[var(--divider)]">
        {topChoices.map((c) => {
          const isSelected = c.id === selectedId;
          return (
            <button
              key={c.id}
              type="button"
              role="option"
              aria-selected={isSelected}
              disabled={c.disabled}
              onClick={() => onSelect(c.id)}
              className={cn(
                "flex items-center gap-2.5 px-3 py-2 text-left text-xs transition-colors hover:bg-[var(--surface-2)]",
                isSelected ? "bg-[var(--accent-soft)] font-medium text-[var(--text)]" : "text-[var(--text-2)]",
              )}
            >
              {c.icon && <span className="shrink-0 text-[var(--text-3)]">{c.icon}</span>}
              <span className="min-w-0 flex-1 truncate">{c.label}</span>
              {c.note && <span className="text-[11px] text-[var(--text-3)]">{c.note}</span>}
              {isSelected && <CheckIcon className="size-3.5 shrink-0 text-[var(--acc)]" />}
            </button>
          );
        })}
      </div>

      <div className="border-t border-[var(--border)] bg-[var(--surface-2)] px-2 py-1.5">
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger className="flex w-full items-center justify-between rounded px-2 py-1 text-xs font-medium text-[var(--text-2)] hover:bg-[var(--surface-3)] hover:text-[var(--text)]">
            <span>{label}</span>
            <ChevronDownIcon className="size-3.5" />
          </PopoverTrigger>
          <PopoverPopup align="start" sideOffset={6} className="w-72 p-2">
            <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search options…" className="mb-2 h-8 text-xs" />
            <div className="flex max-h-56 flex-col gap-0.5 overflow-y-auto" role="listbox" aria-label={label}>
              {matches.map((c) => {
                const isSelected = c.id === selectedId;
                return (
                  <button
                    key={c.id}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    disabled={c.disabled}
                    onClick={() => {
                      onSelect(c.id);
                      setOpen(false);
                      setQuery("");
                    }}
                    className={cn(
                      "flex items-center gap-2 rounded px-2 py-1.5 text-left text-xs hover:bg-[var(--surface-2)]",
                      isSelected && "bg-[var(--accent-soft)] font-medium text-[var(--text)]",
                    )}
                  >
                    {c.icon && <span className="shrink-0 text-[var(--text-3)]">{c.icon}</span>}
                    <span className="min-w-0 flex-1 truncate">{c.label}</span>
                    {c.group && <span className="text-[11px] text-[var(--text-3)]">{c.group}</span>}
                    {isSelected && <CheckIcon className="size-3.5 shrink-0 text-[var(--acc)]" />}
                  </button>
                );
              })}
              {!matches.length && <p className="px-2 py-3 text-center text-xs text-[var(--text-3)]">No matches found.</p>}
            </div>
          </PopoverPopup>
        </Popover>
      </div>
    </div>
  );
}

/* ---------- 5. ChangeCard ---------- */

export interface ChangeCardProps {
  title: string;
  kind: "edit" | "create" | "command" | "delete";
  description: string;
  preview?: string;
  status?: "pending" | "approved" | "rejected";
  onApprove?: () => void;
  onReject?: () => void;
  onSteer?: () => void;
  className?: string;
}

/** Proposed change card gated on explicit user approval in Manual or Accept-Edits modes. */
function ChangeCard({ title, kind, description, preview, status = "pending", onApprove, onReject, onSteer, className }: ChangeCardProps) {
  return (
    <section data-slot="change-card" className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}>
      <div className="flex items-center gap-2 border-b border-[var(--border)] bg-[var(--surface-2)] px-3.5 py-2 text-xs">
        <GitCompareIcon className="size-3.5 text-[var(--acc)]" />
        <b className="min-w-0 flex-1 truncate text-sm font-medium text-[var(--text)]">{title}</b>
        <Badge variant={kind === "delete" ? "danger" : "outline"} className="capitalize">
          {kind}
        </Badge>
      </div>

      <div className="flex flex-col gap-2.5 p-3.5 text-xs">
        <p className="m-0 text-[var(--text-2)]">{description}</p>
        {preview && (
          <pre className="m-0 overflow-x-auto rounded border border-[var(--border)] bg-[var(--sunken)] p-2.5 font-mono text-[11.5px] text-[var(--text)]">
            {preview}
          </pre>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border)] bg-[var(--surface-2)] px-3.5 py-2">
        {status !== "pending" ? (
          <Badge variant={status === "approved" ? "success" : "danger"} className="capitalize">
            {status}
          </Badge>
        ) : (
          <>
            {onSteer && (
              <Button type="button" size="sm" variant="ghost" onClick={onSteer}>
                Steer
              </Button>
            )}
            {onReject && (
              <Button type="button" size="sm" variant="outline" onClick={onReject}>
                <XIcon className="size-3.5" />
                Reject
              </Button>
            )}
            {onApprove && (
              <Button type="button" size="sm" variant="contrast" onClick={onApprove}>
                <CheckIcon className="size-3.5" />
                Approve
              </Button>
            )}
          </>
        )}
      </div>
    </section>
  );
}

/* ---------- 6. SessionTabs ---------- */

export interface SessionTabItem {
  id: string;
  title: string;
  waiting?: boolean;
}

export interface SessionTabsProps {
  area: "chat" | "code";
  tabs: readonly SessionTabItem[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew?: () => void;
  onCopyLink?: () => void;
  className?: string;
}

/** Recent-sessions horizontal tab bar with waiting indicator, new-session button, and searchable history menu. */
function SessionTabs({ area, tabs, activeId, onSelect, onNew, onCopyLink, className }: SessionTabsProps) {
  const [open, setOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const Icon = area === "chat" ? MessageSquareIcon : Code2Icon;
  const filtered = tabs.filter((t) => t.title.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div data-slot="session-tabs" className={cn("flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-side)] px-2 py-1", className)}>
      <div role="navigation" aria-label={area === "chat" ? "Chat tabs" : "Code tabs"} className="flex min-w-0 flex-1 items-center gap-1 overflow-hidden">
        {tabs.slice(0, 5).map((tab) => {
          const isCurrent = tab.id === activeId;
          return (
            <button
              key={tab.id}
              type="button"
              aria-current={isCurrent ? "page" : undefined}
              onClick={() => onSelect(tab.id)}
              className={cn(
                "inline-flex h-7 min-w-0 max-w-[170px] shrink cursor-pointer items-center gap-1.5 rounded-md px-2.5 text-xs transition-colors",
                isCurrent ? "bg-[var(--surface)] font-medium text-[var(--text)] shadow-xs" : "text-[var(--text-3)] hover:text-[var(--text)]",
              )}
            >
              <Icon className="size-3.5 shrink-0" />
              <span className="truncate">{tab.title}</span>
              {tab.waiting && <span aria-label="Waiting for decision" className="size-1.5 shrink-0 rounded-full bg-[var(--amber)]" />}
            </button>
          );
        })}
      </div>

      {onNew && (
        <Button type="button" size="icon" variant="ghost" className="size-7 shrink-0" aria-label={area === "chat" ? "New chat" : "New session"} onClick={onNew}>
          <PlusIcon className="size-3.5" />
        </Button>
      )}

      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger
          aria-label={area === "chat" ? "Browse conversations" : "Browse sessions"}
          className="inline-flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md text-[var(--text-3)] hover:bg-[var(--surface-3)] hover:text-[var(--text)]"
        >
          <ChevronDownIcon className="size-3.5" />
        </PopoverTrigger>
        <PopoverPopup align="end" sideOffset={6} className="w-64 p-2">
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={area === "chat" ? "Find a conversation…" : "Find a session…"}
            className="mb-2 h-8 text-xs"
          />
          <div className="flex max-h-48 flex-col gap-0.5 overflow-y-auto">
            {filtered.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  onSelect(tab.id);
                  setOpen(false);
                }}
                className={cn(
                  "flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-left text-xs hover:bg-[var(--surface-2)]",
                  tab.id === activeId && "bg-[var(--accent-soft)] font-medium text-[var(--text)]",
                )}
              >
                <Icon className="size-3.5 shrink-0 text-[var(--text-3)]" />
                <span className="min-w-0 flex-1 truncate">{tab.title}</span>
              </button>
            ))}
          </div>
          {onCopyLink && activeId && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="mt-2 w-full justify-start gap-1.5 border-t border-[var(--border)] pt-2 text-xs"
              onClick={() => {
                onCopyLink();
                setOpen(false);
              }}
            >
              <LinkIcon className="size-3.5" />
              {area === "chat" ? "Copy conversation link" : "Copy session link"}
            </Button>
          )}
        </PopoverPopup>
      </Popover>
    </div>
  );
}

/* ---------- 7. ApprovalPicker ---------- */

export type ApprovalPolicy = "manual" | "accept_edits" | "auto";
export type WorkMode = "discuss" | "plan" | "build";

export interface ApprovalPickerProps {
  workMode: WorkMode;
  onWorkModeChange: (mode: WorkMode) => void;
  approval: ApprovalPolicy;
  onApprovalChange: (policy: ApprovalPolicy) => void;
  className?: string;
}

const APPROVAL_OPTIONS: { id: ApprovalPolicy; label: string }[] = [
  { id: "manual", label: "Manual" },
  { id: "accept_edits", label: "Accept edits" },
  { id: "auto", label: "Auto" },
];

const WORK_MODE_OPTIONS: { id: WorkMode; label: string }[] = [
  { id: "discuss", label: "Discuss" },
  { id: "plan", label: "Plan" },
  { id: "build", label: "Build" },
];

/** Mode and approval-policy switcher displayed alongside the Agent prompt composer. */
function ApprovalPicker({ workMode, onWorkModeChange, approval, onApprovalChange, className }: ApprovalPickerProps) {
  return (
    <div
      data-slot="approval-picker"
      className={cn("flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2", className)}
    >
      <div className="flex items-center gap-1" role="radiogroup" aria-label="Work mode">
        {WORK_MODE_OPTIONS.map((opt) => (
          <Button
            key={opt.id}
            type="button"
            size="sm"
            role="radio"
            aria-checked={workMode === opt.id}
            variant={workMode === opt.id ? "contrast" : "ghost"}
            onClick={() => onWorkModeChange(opt.id)}
          >
            {opt.label}
          </Button>
        ))}
      </div>

      <div className="flex items-center gap-1" role="radiogroup" aria-label="Approval mode">
        {APPROVAL_OPTIONS.map((opt) => (
          <Button
            key={opt.id}
            type="button"
            size="sm"
            role="radio"
            aria-checked={approval === opt.id}
            variant={approval === opt.id ? "secondary" : "ghost"}
            onClick={() => onApprovalChange(opt.id)}
          >
            {opt.label}
          </Button>
        ))}
      </div>
    </div>
  );
}

/* ---------- 8. LimitNotice ---------- */

export interface LimitNoticeProps {
  title: string;
  detail: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

/** Amber warning notice surfacing provider quotas, turn limits, or pause thresholds. */
function LimitNotice({ title, detail, actionLabel, onAction, className }: LimitNoticeProps) {
  return (
    <div
      role="status"
      data-slot="limit-notice"
      className={cn(
        "flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--amber-soft)] px-3.5 py-2.5 text-xs",
        className,
      )}
    >
      <div className="flex items-start gap-2">
        <AlertTriangleIcon className="mt-0.5 size-4 shrink-0 text-[var(--amber)]" />
        <div>
          <div className="font-semibold text-[var(--text)]">{title}</div>
          <div className="text-[var(--text-2)]">{detail}</div>
        </div>
      </div>
      {actionLabel && onAction && (
        <Button type="button" size="sm" variant="outline" onClick={onAction}>
          {actionLabel}
        </Button>
      )}
    </div>
  );
}

/* ---------- 9. CiSensitiveNote ---------- */

export interface CiSensitiveNoteProps {
  files: readonly string[];
  className?: string;
}

/** Security callout highlighting workflow or sensitive CI configuration files touched in a turn. */
function CiSensitiveNote({ files, className }: CiSensitiveNoteProps) {
  if (!files.length) return null;
  return (
    <div
      role="note"
      data-slot="ci-sensitive-note"
      className={cn("flex flex-col gap-2 rounded-lg border border-[var(--border)] bg-[var(--amber-soft)] px-3.5 py-2.5 text-xs", className)}
    >
      <div className="flex items-center gap-2 font-semibold text-[var(--text)]">
        <ShieldAlertIcon className="size-4 shrink-0 text-[var(--amber)]" />
        <span>Touches CI or workflow configuration</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {files.map((file) => (
          <code key={file} className="rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--text-2)]">
            {file}
          </code>
        ))}
      </div>
    </div>
  );
}

export { EmbeddedCodingRunCard, BackgroundTasks, SwarmPane, ChoiceCard, ChangeCard, SessionTabs, ApprovalPicker, LimitNotice, CiSensitiveNote };
