"use client";

import * as React from "react";
import { CheckIcon, CopyIcon, FolderIcon, GitBranchIcon, Loader2Icon, TerminalIcon, Trash2Icon } from "lucide-react";

import { Button } from "@dotrix/ui/components/button";
import { cn } from "@dotrix/ui/lib/utils";

export interface TerminalCommandEntry {
  id: string;
  command: string;
  output: string | null;
  cwd?: string;
  exitCode?: number | null;
  failed?: boolean;
  running?: boolean;
}

export interface TerminalViewProps {
  /** Commands executed by the user in this workspace directory (rendered top to bottom). */
  entries: TerminalCommandEntry[];
  /** Working directory path displayed in the header and shell prompt (e.g. `~/dotrix`). */
  cwd?: string;
  /** Optional Git branch shown alongside the working directory. */
  branch?: string;
  /** Target environment label displayed when `cwd` is not provided. */
  targetLabel?: string;
  /** Quick preset commands shown in the shell toolbar when `onRunCommand` is set. */
  presets?: string[];
  /** Optional command submission handler enabling the interactive shell prompt. */
  onRunCommand?: (command: string) => void | Promise<void>;
  /** Optional handler to clear terminal output (`Clear` button or typing `clear`). */
  onClear?: () => void;
  /** Disables interactive execution while busy or disconnected. */
  disabled?: boolean;
  /** Number of trailing output lines shown before displaying "Show all N lines". */
  maxPreviewLines?: number;
  className?: string;
}

const DEFAULT_PRESETS = ["git status", "git diff --stat", "ls"];

function CommandOutputBlock({ entry, defaultCwd, maxPreviewLines }: { entry: TerminalCommandEntry; defaultCwd: string; maxPreviewLines: number }) {
  const [expanded, setExpanded] = React.useState(false);
  const [copied, setCopied] = React.useState(false);

  const lines = React.useMemo(() => (entry.output ?? "").split("\n"), [entry.output]);
  const truncated = !expanded && lines.length > maxPreviewLines;
  const shown = truncated ? lines.slice(-maxPreviewLines) : lines;
  const isError = Boolean(entry.failed || (entry.exitCode !== undefined && entry.exitCode !== null && entry.exitCode !== 0));

  React.useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1800);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copyOutput(e: React.MouseEvent) {
    e.stopPropagation();
    if (!entry.output) return;
    try {
      await navigator.clipboard?.writeText(entry.output);
      setCopied(true);
    } catch {
      // Clipboard unavailable.
    }
  }

  return (
    <div className="group/cmd flex flex-col gap-1">
      <div className="flex items-start gap-1.5 break-words">
        <span className="shrink-0 select-none text-[var(--text-3)]">{entry.cwd ?? defaultCwd}</span>
        <span className={cn("shrink-0 select-none font-semibold", isError ? "text-[var(--red)]" : "text-[var(--acc)]")}>$</span>
        <span className="min-w-0 flex-1 font-medium text-[var(--text)]">
          {entry.command}
          {entry.running && <Loader2Icon className="ml-1.5 inline size-3 animate-spin text-[var(--text-3)] motion-reduce:animate-none" />}
          {entry.exitCode !== undefined && entry.exitCode !== null && entry.exitCode !== 0 && (
            <span className="ml-1.5 font-normal text-[var(--red)]">[exit {entry.exitCode}]</span>
          )}
        </span>
        {entry.output && (
          <button
            type="button"
            onClick={(e) => void copyOutput(e)}
            aria-label={copied ? "Copied output" : "Copy output"}
            title={copied ? "Copied" : "Copy output"}
            className="inline-flex size-5 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--text-3)] opacity-0 transition-opacity hover:bg-[var(--surface-3)] hover:text-[var(--text)] focus-visible:opacity-100 group-hover/cmd:opacity-100"
          >
            {copied ? <CheckIcon className="size-3 text-[var(--green)]" /> : <CopyIcon className="size-3" />}
          </button>
        )}
      </div>

      {truncated && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setExpanded(true);
          }}
          className="w-fit cursor-pointer text-left font-mono text-[11px] font-medium text-[var(--acc)] hover:underline"
        >
          Show all {lines.length} lines
        </button>
      )}

      {entry.output !== null && entry.output !== "" && (
        <pre
          className={cn(
            "m-0 overflow-x-auto whitespace-pre-wrap break-words p-0 text-left font-mono text-[12px] leading-relaxed",
            isError ? "text-[var(--red)]" : "text-[var(--text-2)]",
          )}
        >
          {shown.join("\n")}
        </pre>
      )}
    </div>
  );
}

/**
 * Interactive workspace directory shell for running code and git commands directly,
 * with directory/branch context, quick presets, Up/Down history, and inline prompt.
 */
function TerminalView({
  entries,
  cwd,
  branch,
  targetLabel = "~/workspace",
  presets = DEFAULT_PRESETS,
  onRunCommand,
  onClear,
  disabled = false,
  maxPreviewLines = 24,
  className,
}: TerminalViewProps) {
  const [input, setInput] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [history, setHistory] = React.useState<string[]>([]);
  const [histIdx, setHistIdx] = React.useState(-1);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const scrollRef = React.useRef<HTMLDivElement>(null);
  const activeDir = cwd ?? targetLabel;

  React.useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [entries.length]);

  async function submit(raw: string) {
    const command = raw.trim();
    if (!command || busy || disabled) return;
    if (command === "clear" && onClear) {
      setInput("");
      onClear();
      return;
    }
    if (!onRunCommand) return;
    setBusy(true);
    setInput("");
    setHistory((prev) => (prev[prev.length - 1] === command ? prev : [...prev.slice(-49), command]));
    setHistIdx(-1);
    try {
      await onRunCommand(command);
    } finally {
      setBusy(false);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }

  return (
    <section
      data-slot="terminal-view"
      aria-label="Workspace terminal"
      className={cn("flex flex-col overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--sunken)]", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-2)] px-3 py-1.5">
        <div className="flex min-w-0 items-center gap-2 font-mono text-xs text-[var(--text-2)]">
          <TerminalIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
          <span className="inline-flex min-w-0 items-center gap-1 truncate font-medium text-[var(--text)]">
            <FolderIcon className="size-3 shrink-0 text-[var(--text-3)]" />
            <span className="truncate">{activeDir}</span>
          </span>
          {branch && (
            <span className="inline-flex shrink-0 items-center gap-1 rounded bg-[var(--surface)] px-1.5 py-0.5 text-[11px] text-[var(--text-3)]">
              <GitBranchIcon className="size-3" />
              {branch}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {onRunCommand &&
            presets.map((preset) => (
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
          {onClear && entries.length > 0 && (
            <Button type="button" size="sm" variant="ghost" className="h-6 px-1.5 text-[11px]" aria-label="Clear terminal" onClick={onClear}>
              <Trash2Icon className="size-3" />
            </Button>
          )}
        </div>
      </div>

      <div
        ref={scrollRef}
        aria-label="Terminal output"
        onClick={() => {
          const sel = window.getSelection?.()?.toString();
          if (!sel) inputRef.current?.focus();
        }}
        className="flex max-h-72 min-h-44 cursor-text flex-col gap-3 overflow-y-auto p-3 text-left font-mono text-xs"
      >
        {entries.map((entry) => (
          <CommandOutputBlock key={entry.id} entry={entry} defaultCwd={activeDir} maxPreviewLines={maxPreviewLines} />
        ))}

        {onRunCommand && (
          <form
            className="flex items-center gap-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              void submit(input);
            }}
          >
            <span aria-hidden="true" className="shrink-0 select-none text-[var(--text-3)]">
              {activeDir}
            </span>
            <span aria-hidden="true" className="shrink-0 select-none font-semibold text-[var(--acc)]">
              $
            </span>
            <input
              ref={inputRef}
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
              placeholder="Run git or shell command…"
              aria-label="Shell command"
              className="h-6 min-w-0 flex-1 border-0 bg-transparent font-mono text-xs text-[var(--text)] outline-none placeholder:text-[var(--text-4)]"
            />
            {busy && <Loader2Icon className="size-3.5 shrink-0 animate-spin text-[var(--text-3)] motion-reduce:animate-none" />}
          </form>
        )}
      </div>
    </section>
  );
}

export { TerminalView };
