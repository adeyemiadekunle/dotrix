"use client";

import * as React from "react";
import { CheckCircle2Icon, ChevronDownIcon, ChevronRightIcon, CircleIcon, ShieldAlertIcon } from "lucide-react";

import { Button } from "@dotrix/ui/components/button";
import { languageOf, useHighlight, type HighlightToken } from "@dotrix/ui/hooks/use-highlight";
import { cn } from "@dotrix/ui/lib/utils";

export interface DiffLine {
  kind: "add" | "del" | "ctx";
  text: string;
  old: number | null;
  new: number | null;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface DiffFile {
  path: string;
  status: "added" | "deleted" | "modified";
  binary?: boolean;
  added: number;
  removed: number;
  hunks: DiffHunk[];
}

export interface DiffFinding {
  line: number;
  title: string;
  severity?: "high" | "medium" | "low";
}

export interface ChangesDiffProps {
  /** Parsed diff entries by file. */
  files: DiffFile[];
  /** Findings keyed by file path and annotated inline under matching added/context lines. */
  findings?: Record<string, DiffFinding[]>;
  /** Called when the user clicks an inline finding annotation. */
  onFindingClick?: (path: string, finding: DiffFinding) => void;
  /** Controlled or initial wrap-lines state. */
  defaultWrap?: boolean;
  /** Empty-state label when `files` is empty. */
  emptyMessage?: string;
  className?: string;
}

const STATUS_STYLE: Record<DiffFile["status"], { label: string; colorClass: string }> = {
  added: { label: "A", colorClass: "text-[var(--green)]" },
  deleted: { label: "D", colorClass: "text-[var(--red)]" },
  modified: { label: "M", colorClass: "text-[var(--amber)]" },
};

function HighlightedCodeLine({ text, tokens }: { text: string; tokens?: HighlightToken[] }) {
  if (!tokens?.length || tokens.map((t) => t.content).join("") !== text) {
    return <>{text || " "}</>;
  }
  return (
    <span className="code-block-shiki">
      {tokens.map((t, i) => (
        <span key={i} style={t.style}>
          {t.content}
        </span>
      ))}
    </span>
  );
}

function DiffHunksView({
  hunks,
  path,
  findings = [],
  wrap,
  onFindingClick,
}: {
  hunks: DiffHunk[];
  path: string;
  findings?: DiffFinding[];
  wrap: boolean;
  onFindingClick?: (path: string, finding: DiffFinding) => void;
}) {
  const sides = React.useMemo(() => {
    const after: string[] = [];
    const before: string[] = [];
    const at = hunks.map((h) =>
      h.lines.map((l) => {
        const place = l.kind === "del" ? before.length : after.length;
        if (l.kind !== "del") after.push(l.text);
        if (l.kind !== "add") before.push(l.text);
        return l.kind === "ctx" ? { after: after.length - 1 } : l.kind === "add" ? { after: place } : { before: place };
      }),
    );
    return { after: after.join("\n"), before: before.join("\n"), at };
  }, [hunks]);

  const language = languageOf(path);
  const afterTokens = useHighlight(sides.after, language);
  const beforeTokens = useHighlight(sides.before, language);

  return (
    <div className={cn("font-mono text-[12px] leading-[1.55]", wrap ? "overflow-x-hidden" : "overflow-x-auto")} role="table" aria-label={`Diff for ${path}`}>
      {hunks.map((hunk, hunkIdx) => (
        <div key={hunkIdx}>
          <div className="border-y border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-0.5 whitespace-pre text-[var(--text-3)] first:border-t-0">
            {hunk.header}
          </div>
          {hunk.lines.map((line, lineIdx) => {
            const place = sides.at[hunkIdx]?.[lineIdx];
            const tokens = place && "before" in place ? beforeTokens?.[place.before!] : afterTokens?.[place?.after ?? -1];
            const matchingFindings = line.kind !== "del" && line.new !== null ? findings.filter((f) => f.line === line.new) : [];

            return (
              <React.Fragment key={lineIdx}>
                <div
                  role="row"
                  className={cn(
                    "flex",
                    wrap ? "min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere]" : "min-w-max whitespace-pre",
                    line.kind === "add" && "bg-[var(--green-soft)]",
                    line.kind === "del" && "bg-[var(--red-soft)]",
                  )}
                >
                  <span className="w-[2.6em] shrink-0 pr-1.5 text-right text-[var(--text-4)] select-none">{line.old ?? ""}</span>
                  <span className="w-[2.6em] shrink-0 pr-1.5 text-right text-[var(--text-4)] select-none">{line.new ?? ""}</span>
                  <span
                    className={cn(
                      "w-[1.2em] shrink-0 text-center select-none",
                      line.kind === "add" ? "text-[var(--green)]" : line.kind === "del" ? "text-[var(--red)]" : "text-[var(--text-3)]",
                    )}
                  >
                    {line.kind === "add" ? "+" : line.kind === "del" ? "-" : " "}
                  </span>
                  <span className={cn("pr-3 text-[var(--text)]", wrap && "min-w-0 flex-1")}>
                    <HighlightedCodeLine text={line.text} tokens={tokens} />
                  </span>
                </div>
                {matchingFindings.map((finding, fIdx) => (
                  <button
                    key={fIdx}
                    type="button"
                    onClick={() => onFindingClick?.(path, finding)}
                    className="flex w-full items-center gap-2 border-y border-[var(--border)] bg-[var(--amber-soft)] px-3 py-1.5 text-left font-sans text-xs text-[var(--text)] transition-colors hover:bg-[var(--surface-2)]"
                  >
                    <ShieldAlertIcon className="size-3.5 shrink-0 text-[var(--amber)]" />
                    <span className="font-semibold">Agent</span>
                    {finding.severity && (
                      <span className="rounded bg-[var(--surface)] px-1.5 py-0.5 text-[11px] font-medium capitalize text-[var(--text-2)]">
                        {finding.severity}
                      </span>
                    )}
                    <span className="truncate">{finding.title}</span>
                  </button>
                ))}
              </React.Fragment>
            );
          })}
        </div>
      ))}
    </div>
  );
}

/**
 * Multi-file unified diff viewer with line numbers, Shiki highlighting, line wrap toggle,
 * viewed tracking, and optional inline review findings.
 */
function ChangesDiff({ files, findings, onFindingClick, defaultWrap = false, emptyMessage = "No changes recorded.", className }: ChangesDiffProps) {
  const [closed, setClosed] = React.useState<Set<string>>(() => new Set());
  const [viewed, setViewed] = React.useState<Set<string>>(() => new Set());
  const [wrap, setWrap] = React.useState(defaultWrap);

  const toggleSet = (prev: Set<string>, path: string) => {
    const next = new Set(prev);
    if (next.has(path)) next.delete(path);
    else next.add(path);
    return next;
  };

  if (!files.length) {
    return (
      <div className={cn("rounded-lg border border-[var(--border)] bg-[var(--surface)] px-4 py-6 text-center text-sm text-[var(--text-3)]", className)}>
        {emptyMessage}
      </div>
    );
  }

  const totalAdded = files.reduce((sum, f) => sum + f.added, 0);
  const totalRemoved = files.reduce((sum, f) => sum + f.removed, 0);

  return (
    <div data-slot="changes-diff" className={cn("flex flex-col gap-2.5", className)}>
      <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-3)]">
        <span>
          {files.length} {files.length === 1 ? "file" : "files"} changed
        </span>
        <span className="font-mono font-medium text-[var(--green)]">+{totalAdded}</span>
        <span className="font-mono font-medium text-[var(--red)]">-{totalRemoved}</span>
        {viewed.size > 0 && (
          <span>
            · {viewed.size} of {files.length} viewed
          </span>
        )}
        <span className="flex-1" />
        <Button type="button" size="sm" variant={wrap ? "secondary" : "ghost"} aria-pressed={wrap} onClick={() => setWrap((w) => !w)}>
          Wrap lines
        </Button>
      </div>

      {files.map((file) => {
        const isViewed = viewed.has(file.path);
        const isOpen = !closed.has(file.path);
        const meta = STATUS_STYLE[file.status];
        const fileFindings = findings?.[file.path] ?? [];

        return (
          <section key={file.path} className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", isViewed && "opacity-75")}>
            <div className="flex items-center gap-1 border-b border-[var(--border)] bg-[var(--surface-2)] pr-2 last:border-b-0">
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setClosed((prev) => toggleSet(prev, file.path))}
                className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 px-2.5 py-2 text-left text-xs text-[var(--text)] hover:bg-[var(--surface-3)]"
              >
                {isOpen ? (
                  <ChevronDownIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
                ) : (
                  <ChevronRightIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
                )}
                <span className={cn("w-3.5 shrink-0 text-center font-mono font-semibold", meta.colorClass)}>{meta.label}</span>
                <span className="min-w-0 flex-1 truncate font-mono">{file.path}</span>
                {fileFindings.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded bg-[var(--amber-soft)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--amber)]">
                    <ShieldAlertIcon className="size-3" />
                    {fileFindings.length}
                  </span>
                )}
                <span className="shrink-0 font-mono text-[var(--green)]">+{file.added}</span>
                <span className="shrink-0 font-mono text-[var(--red)]">-{file.removed}</span>
              </button>
              <button
                type="button"
                aria-pressed={isViewed}
                aria-label={isViewed ? `Mark ${file.path} as not viewed` : `Mark ${file.path} as viewed`}
                title={isViewed ? "Viewed" : "Mark as viewed"}
                onClick={() => {
                  const nextViewed = !isViewed;
                  setViewed((prev) => toggleSet(prev, file.path));
                  setClosed((prev) => {
                    const next = new Set(prev);
                    if (nextViewed) next.add(file.path);
                    else next.delete(file.path);
                    return next;
                  });
                }}
                className={cn(
                  "inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--text-3)] transition-colors hover:bg-[var(--surface-3)] hover:text-[var(--text)]",
                  isViewed && "text-[var(--green)]",
                )}
              >
                {isViewed ? <CheckCircle2Icon className="size-3.5" /> : <CircleIcon className="size-3.5" />}
              </button>
            </div>

            {isOpen &&
              (file.binary ? (
                <p className="px-3 py-2 text-xs text-[var(--text-3)]">Binary file diff not shown.</p>
              ) : (
                <DiffHunksView hunks={file.hunks} path={file.path} findings={fileFindings} wrap={wrap} onFindingClick={onFindingClick} />
              ))}
          </section>
        );
      })}
    </div>
  );
}

export { ChangesDiff };
