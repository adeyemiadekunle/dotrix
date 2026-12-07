"use client";

import * as React from "react";
import { AlertTriangleIcon, CheckIcon, CopyIcon, Loader2Icon, TerminalIcon } from "lucide-react";

import { Button } from "@dotrix/ui/components/button";
import { cn } from "@dotrix/ui/lib/utils";

export interface TerminalCommandEntry {
  id: string;
  command: string;
  output: string | null;
  exitCode?: number | null;
  failed?: boolean;
  running?: boolean;
}

export interface TerminalViewProps {
  /** Executed commands and recorded outputs (rendered top to bottom). */
  entries: TerminalCommandEntry[];
  /** Target environment label displayed in the top bar (e.g. `Local worktree`). */
  targetLabel?: string;
  /** Quick preset commands shown in the shell toolbar when `onRunCommand` is set. */
  presets?: string[];
  /** Optional command submission handler enabling the interactive shell input. */
  onRunCommand?: (command: string) => void | Promise<void>;
  /** Disables interactive execution while a turn is active. */
  disabled?: boolean;
  /** Number of trailing output lines shown before displaying "Show all N lines". */
  maxPreviewLines?: number;
  className?: string;
}

const DEFAULT_PRESETS = ["git status", "git diff --stat", "ls"];

function CommandOutputBlock({ entry, maxPreviewLines }: { entry: TerminalCommandEntry; maxPreviewLines: number }) {
  const [expanded, setExpanded] = React.useState(false);
  const [copied, setCopied] = React.useState(false);

  const lines = React.useMemo(() => (entry.output ?? "").split("\n"), [entry.output]);
  const truncated = !expanded && lines.length > maxPreviewLines;
  const shown = truncated ? lines.slice(-maxPreviewLines) : lines;

  React.useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1800);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copyOutput() {
    if (!entry.output) return;
    try {
      await navigator.clipboard?.writeText(entry.output);
      setCopied(true);
    } catch {
      // Clipboard unavailable.
    }
  }

  return (
    <div className={cn("border-t border-dashed border-[var(--divider)] pt-2.5 first:border-t-0 first:pt-0", entry.failed && "text-[var(--red)]")}>
      <div className="flex items-start gap-2 font-medium break-words">
        <span className={cn("shrink-0 select-none", entry.failed ? "text-[var(--red)]" : "text-[var(--acc)]")}>$</span>
        <span className="min-w-0 flex-1 text-[var(--text)]">
          {entry.command}
          {entry.running && <span className="text-[var(--text-3)]"> …</span>}
          {entry.exitCode !== undefined && entry.exitCode !== null && entry.exitCode !== 0 && (
            <span className="ml-1.5 font-normal text-[var(--red)]">(exit {entry.exitCode})</span>
          )}
        </span>
        {entry.output && (
          <button
            type="button"
            onClick={() => void copyOutput()}
            aria-label={copied ? "Copied output" : "Copy output"}
            title={copied ? "Copied" : "Copy output"}
            className="inline-flex size-5 shrink-0 items-center justify-center rounded text-[var(--text-3)] hover:bg-[var(--surface-3)] hover:text-[var(--text)]"
          >
            {copied ? <CheckIcon className="size-3 text-[var(--green)]" /> : <CopyIcon className="size-3" />}
          </button>
        )}
        <span className="mt-0.5 shrink-0">
          {entry.running ? (
            <Loader2Icon className="size-3.5 animate-spin text-[var(--text-3)]" />
          ) : entry.failed ? (
            <AlertTriangleIcon className="size-3.5 text-[var(--red)]" />
          ) : entry.output !== null ? (
            <CheckIcon className="size-3.5 text-[var(--green)]" />
          ) : null}
        </span>
      </div>

      {truncated && (
        <button type="button" onClick={() => setExpanded(true)} className="mt-1 text-left font-mono text-[11px] font-medium text-[var(--acc)] hover:underline">
          Show all {lines.length} lines
        </button>
      )}

      {entry.output !== null && entry.output !== "" && (
        <pre
          className={cn(
            "mt-1 overflow-x-auto whitespace-pre-wrap break-words font-mono text-[11.5px] leading-relaxed",
            entry.failed ? "text-[var(--red)]" : "text-[var(--text-3)]",
          )}
        >
          {shown.join("\n")}
        </pre>
      )}
    </div>
  );
}

/**
 * Interactive workspace command bar with preset chips, Up/Down history,
 * status markers, output copy, and long-output folding.
 */
function TerminalView({
  entries,
  targetLabel = "Workspace shell",
  presets = DEFAULT_PRESETS,
  onRunCommand,
  disabled = false,
  maxPreviewLines = 24,
  className,
}: TerminalViewProps) {
  const [input, setInput] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [history, setHistory] = React.useState<string[]>([]);
  const [histIdx, setHistIdx] = React.useState(-1);

  async function submit(raw: string) {
    const command = raw.trim();
    if (!command || busy || disabled || !onRunCommand) return;
    setBusy(true);
    setInput("");
    setHistory((prev) => (prev[prev.length - 1] === command ? prev : [...prev.slice(-49), command]));
    setHistIdx(-1);
    try {
      await onRunCommand(command);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div data-slot="terminal-view" className={cn("flex flex-col gap-3", className)}>
      {onRunCommand && (
        <section aria-label="Interactive shell" className="overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface-2)]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-3 py-1.5">
            <span className="inline-flex items-center gap-1.5 font-mono text-xs text-[var(--text-2)]">
              <TerminalIcon className="size-3.5 text-[var(--text-3)]" />
              {targetLabel}
            </span>
            <div className="flex flex-wrap items-center gap-1">
              {presets.map((preset) => (
                <Button
                  key={preset}
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-6 px-2 font-mono text-[11px]"
                  disabled={busy || disabled}
                  onClick={() => void submit(preset)}
                >
                  {preset}
                </Button>
              ))}
            </div>
          </div>

          <form
            className="flex items-center gap-2 bg-[var(--surface)] px-3 py-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              void submit(input);
            }}
          >
            <span aria-hidden="true" className="font-mono text-xs text-[var(--text-3)]">
              $
            </span>
            <input
              value={input}
              disabled={busy || disabled}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "ArrowUp" && history.length) {
                  e.preventDefault();
                  const next = histIdx === -1 ? history.length - 1 : Math.max(0, histIdx - 1);
                  setHistIdx(next);
                  setInput(history[next] ?? "");
                } else if (e.key === "ArrowDown" && histIdx !== -1) {
                  e.preventDefault();
                  const next = histIdx + 1;
                  if (next >= history.length) {
                    setHistIdx(-1);
                    setInput("");
                  } else {
                    setHistIdx(next);
                    setInput(history[next] ?? "");
                  }
                }
              }}
              placeholder="Run command (e.g. git status, pnpm test)…"
              aria-label="Shell command"
              className="h-7 min-w-0 flex-1 border-0 bg-transparent font-mono text-xs text-[var(--text)] outline-none placeholder:text-[var(--text-4)]"
            />
            <Button type="submit" size="sm" variant="secondary" className="h-6 px-2.5 text-xs" disabled={busy || disabled || !input.trim()}>
              {busy ? "Running…" : "Run"}
            </Button>
          </form>
        </section>
      )}

      <div aria-label="Command output" className="flex flex-col gap-2.5 rounded-lg border border-[var(--border)] bg-[var(--sunken)] p-3 font-mono text-xs">
        {entries.length === 0 ? (
          <p className="font-sans text-xs text-[var(--text-3)]">No commands executed yet.</p>
        ) : (
          entries.map((entry) => <CommandOutputBlock key={entry.id} entry={entry} maxPreviewLines={maxPreviewLines} />)
        )}
      </div>
    </div>
  );
}

export { TerminalView };
