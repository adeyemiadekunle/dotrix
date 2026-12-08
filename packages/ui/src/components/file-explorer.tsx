"use client";

import * as React from "react";
import { CheckIcon, ChevronRightIcon, CopyIcon, FileCode2Icon, FileIcon, FolderIcon, FolderOpenIcon } from "lucide-react";

import { Splitter } from "@dotrix/ui/components/app-primitives";
import { Button } from "@dotrix/ui/components/button";
import { Checkbox } from "@dotrix/ui/components/checkbox";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@dotrix/ui/components/collapsible";
import { languageOf, useHighlight, type HighlightToken } from "@dotrix/ui/hooks/use-highlight";
import { cn } from "@dotrix/ui/lib/utils";

export type FileStatus = "unchanged" | "modified" | "added" | "deleted";

export interface FileEntry {
  path: string;
  status: FileStatus;
  content?: string;
  binary?: boolean;
  highlightLine?: number;
}

export interface FileTreeNode {
  name: string;
  path: string;
  file?: { status: FileStatus };
  children: FileTreeNode[];
  changed: number;
}

export interface FileExplorerProps {
  /** Flat file entries converted internally into a navigable directory tree. */
  files: FileEntry[];
  /** Controlled selected file path. */
  selectedPath?: string | null;
  /** Initial selected path for uncontrolled mode. */
  defaultSelectedPath?: string | null;
  /** Called whenever a file is selected in the tree. */
  onSelectPath?: (path: string) => void;
  /** Optional branch or short SHA badge displayed beside the filter bar. */
  refLabel?: string;
  /** Optional path-copied callback (receives copied path). */
  onCopyPath?: (path: string) => void;
  className?: string;
}

const STATUS_BADGE: Record<Exclude<FileStatus, "unchanged">, { letter: string; label: string; colorClass: string }> = {
  added: { letter: "A", label: "Added", colorClass: "text-[var(--green)]" },
  deleted: { letter: "D", label: "Deleted", colorClass: "text-[var(--red)]" },
  modified: { letter: "M", label: "Modified", colorClass: "text-[var(--amber)]" },
};

/** Build a sorted folder-first tree from flat file paths, counting changed descendants per folder. */
export function buildFileTree(entries: readonly Pick<FileEntry, "path" | "status">[]): FileTreeNode {
  const root: FileTreeNode = { name: "", path: "", children: [], changed: 0 };
  for (const entry of entries) {
    const parts = entry.path.split("/").filter(Boolean);
    let node = root;
    const isChanged = entry.status !== "unchanged";
    if (isChanged) root.changed += 1;

    parts.forEach((part, idx) => {
      const path = parts.slice(0, idx + 1).join("/");
      const isLeaf = idx === parts.length - 1;
      let next = node.children.find((child) => child.name === part && Boolean(child.file) === isLeaf);
      if (!next) {
        next = {
          name: part,
          path,
          children: [],
          changed: 0,
          ...(isLeaf ? { file: { status: entry.status } } : {}),
        };
        node.children.push(next);
      }
      if (isChanged && !isLeaf) next.changed += 1;
      node = next;
    });
  }

  const sortTree = (n: FileTreeNode) => {
    n.children.sort((a, b) => Number(Boolean(a.file)) - Number(Boolean(b.file)) || a.name.localeCompare(b.name));
    n.children.forEach(sortTree);
  };
  sortTree(root);
  return root;
}

function HighlightedSourceLine({ text, tokens }: { text: string; tokens?: HighlightToken[] }) {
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

function TreeBranch({
  node,
  depth,
  activePath,
  defaultExpandAll,
  onSelect,
}: {
  node: FileTreeNode;
  depth: number;
  activePath: string | null;
  defaultExpandAll: boolean;
  onSelect: (path: string) => void;
}) {
  const [open, setOpen] = React.useState(defaultExpandAll || node.changed > 0 || depth === 0);
  const indentStyle = { paddingLeft: 8 + depth * 14 };

  if (node.file) {
    const status = node.file.status;
    const isActive = activePath === node.path;
    return (
      <button
        type="button"
        role="treeitem"
        aria-current={isActive ? "true" : undefined}
        onClick={() => onSelect(node.path)}
        title={node.path}
        style={indentStyle}
        className={cn(
          "flex h-7 w-full items-center gap-1.5 rounded-sm pr-2 text-left font-mono text-xs transition-colors hover:bg-[var(--surface-3)]",
          isActive && "bg-[var(--surface-3)] font-medium text-[var(--text)]",
          !isActive && (status === "unchanged" ? "text-[var(--text-3)]" : "text-[var(--text)]"),
        )}
      >
        <FileIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
        <span className={cn("min-w-0 flex-1 truncate", status === "deleted" && "line-through")}>{node.name}</span>
        {status !== "unchanged" && (
          <span className={cn("shrink-0 font-semibold", STATUS_BADGE[status].colorClass)} aria-label={STATUS_BADGE[status].label}>
            {STATUS_BADGE[status].letter}
          </span>
        )}
      </button>
    );
  }

  return (
    <Collapsible open={open} onOpenChange={setOpen} role="group">
      <CollapsibleTrigger
        role="treeitem"
        style={indentStyle}
        title={node.path}
        className="flex h-7 w-full items-center gap-1.5 rounded-sm pr-2 text-left font-mono text-xs text-[var(--text)] transition-colors hover:bg-[var(--surface-3)] [&[data-open]_.ft-chev]:rotate-90"
      >
        <ChevronRightIcon className="ft-chev size-3 shrink-0 text-[var(--text-3)] transition-transform" />
        {open ? <FolderOpenIcon className="size-3.5 shrink-0 text-[var(--text-2)]" /> : <FolderIcon className="size-3.5 shrink-0 text-[var(--text-2)]" />}
        <span className="min-w-0 flex-1 truncate">{node.name}</span>
        {node.changed > 0 && <span className="shrink-0 text-[11px] text-[var(--text-3)]">{node.changed}</span>}
      </CollapsibleTrigger>
      <CollapsibleContent>
        {node.children.map((child) => (
          <TreeBranch key={child.path} node={child} depth={depth + 1} activePath={activePath} defaultExpandAll={defaultExpandAll} onSelect={onSelect} />
        ))}
      </CollapsibleContent>
    </Collapsible>
  );
}

/** Recursive collapsible directory and file tree for repository views. */
function FileTree({
  nodes,
  activePath = null,
  defaultExpandAll = false,
  onSelect,
  className,
}: {
  nodes: FileTreeNode[];
  activePath?: string | null;
  defaultExpandAll?: boolean;
  onSelect: (path: string) => void;
  className?: string;
}) {
  return (
    <div role="tree" aria-label="Repository files" className={cn("flex flex-col gap-0.5", className)}>
      {nodes.map((node) => (
        <TreeBranch key={node.path} node={node} depth={0} activePath={activePath} defaultExpandAll={defaultExpandAll} onSelect={onSelect} />
      ))}
    </div>
  );
}

/**
 * Two-pane repository file explorer combining a collapsible changed-filter file tree
 * and a syntax-highlighted numbered source viewer.
 */
function FileExplorer({ files, selectedPath, defaultSelectedPath, onSelectPath, refLabel, onCopyPath, className }: FileExplorerProps) {
  const [internalPath, setInternalPath] = React.useState<string | null>(defaultSelectedPath ?? files[0]?.path ?? null);
  const [changedOnly, setChangedOnly] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const [treeWidth, setTreeWidth] = React.useState(240);

  const activePath = selectedPath !== undefined ? selectedPath : internalPath;
  const setActivePath = (next: string) => {
    if (selectedPath === undefined) setInternalPath(next);
    onSelectPath?.(next);
  };

  const filteredFiles = React.useMemo(() => files.filter((f) => !changedOnly || f.status !== "unchanged"), [files, changedOnly]);
  const tree = React.useMemo(() => buildFileTree(filteredFiles), [filteredFiles]);
  const totalChanged = React.useMemo(() => files.filter((f) => f.status !== "unchanged").length, [files]);
  const activeFile = files.find((f) => f.path === activePath) ?? null;

  const sourceText = activeFile?.content ?? "";
  const sourceLines = React.useMemo(() => (sourceText.endsWith("\n") ? sourceText.slice(0, -1) : sourceText).split("\n"), [sourceText]);
  const tokens = useHighlight(sourceText, activeFile ? languageOf(activeFile.path) : undefined);

  React.useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1800);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function handleCopyPath() {
    if (!activeFile) return;
    try {
      await navigator.clipboard?.writeText(activeFile.path);
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
    setCopied(true);
    onCopyPath?.(activeFile.path);
  }

  return (
    <div
      data-slot="file-explorer"
      className={cn("flex min-h-[300px] flex-col overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)] md:flex-row", className)}
    >
      <div
        style={{ "--tree-w": `${treeWidth}px` } as React.CSSProperties}
        className="flex w-full shrink-0 flex-col border-b border-[var(--border)] bg-[var(--surface-2)] p-2 md:w-[var(--tree-w)] md:border-b-0"
      >
        <div className="mb-2 flex items-center justify-between gap-2 px-1 text-xs text-[var(--text-3)]">
          <label className="flex cursor-pointer items-center gap-1.5 select-none">
            <Checkbox aria-label={`Changed (${totalChanged})`} checked={changedOnly} onCheckedChange={(val) => setChangedOnly(Boolean(val))} />
            <span>Changed ({totalChanged})</span>
          </label>
          {refLabel && <span className="truncate font-mono text-[11px]">{refLabel}</span>}
        </div>
        {tree.children.length > 0 ? (
          <FileTree nodes={tree.children} activePath={activePath} defaultExpandAll={changedOnly} onSelect={setActivePath} />
        ) : (
          <p className="px-2 py-4 text-xs text-[var(--text-3)]">{changedOnly ? "No changed files." : "No files found."}</p>
        )}
      </div>

      <Splitter
        orientation="vertical"
        label="Resize file tree"
        onResize={(delta) => setTreeWidth((w) => Math.max(160, Math.min(420, w + delta)))}
        className="hidden md:flex"
      />

      <div className="flex min-w-0 flex-1 flex-col bg-[var(--surface)]">
        {!activeFile ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-[var(--text-3)]">
            <FileCode2Icon className="size-6" />
            <span className="text-sm font-medium text-[var(--text-2)]">Select a file to view</span>
          </div>
        ) : (
          <>
            <div className="flex items-center gap-2 border-b border-[var(--border)] bg-[var(--surface-2)] px-3 py-1.5 text-xs">
              <FileIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
              <nav aria-label="File path" className="flex min-w-0 flex-1 items-center overflow-hidden font-mono text-[var(--text-2)]">
                {(() => {
                  const parts = activeFile.path.split("/");
                  const fileName = parts.pop() ?? activeFile.path;
                  const dirPrefix = parts.join(" / ");
                  return (
                    <>
                      {dirPrefix && (
                        <>
                          <span className="min-w-0 truncate">{dirPrefix}</span>
                          <span className="mx-1 shrink-0 text-[var(--text-4)]">/</span>
                        </>
                      )}
                      <span className="shrink-0 font-medium text-[var(--text)]">{fileName}</span>
                    </>
                  );
                })()}
              </nav>
              {activeFile.status !== "unchanged" && (
                <span className={cn("font-mono font-semibold", STATUS_BADGE[activeFile.status].colorClass)}>{STATUS_BADGE[activeFile.status].letter}</span>
              )}
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-6 shrink-0"
                aria-label={copied ? "Path copied" : "Copy path"}
                title={copied ? "Copied" : "Copy path"}
                onClick={() => void handleCopyPath()}
              >
                {copied ? <CheckIcon className="size-3.5 text-[var(--green)]" /> : <CopyIcon className="size-3.5" />}
              </Button>
            </div>

            {activeFile.binary ? (
              <p className="p-4 text-xs text-[var(--text-3)]">Binary file not shown.</p>
            ) : activeFile.status === "deleted" ? (
              <p className="p-4 text-xs text-[var(--text-3)]">This file was deleted in the workspace.</p>
            ) : (
              <div role="table" aria-label={activeFile.path} className="overflow-auto py-2 font-mono text-xs leading-[1.6]">
                {sourceLines.map((line, idx) => {
                  const lineNo = idx + 1;
                  const isHighlighted = activeFile.highlightLine === lineNo;
                  return (
                    <div
                      key={lineNo}
                      role="row"
                      className={cn("flex min-w-max whitespace-pre", isHighlighted && "bg-[var(--accent-soft)] shadow-[inset_2px_0_0_var(--acc)]")}
                    >
                      <span role="rowheader" className="w-10 shrink-0 pr-3 text-right text-[var(--text-4)] select-none">
                        {lineNo}
                      </span>
                      <span role="cell" className="pr-4 text-[var(--text)]">
                        <HighlightedSourceLine text={line} tokens={tokens?.[idx]} />
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export { FileExplorer, FileTree };
