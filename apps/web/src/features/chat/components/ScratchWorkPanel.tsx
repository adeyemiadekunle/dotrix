import { ActionButton } from "@dotrix/ui/components/action-button";
import { languageOf, useHighlight } from "@dotrix/ui/hooks/use-highlight";
import { Fragment, useEffect, useId, useMemo, useRef, useState } from "react";

import { useScratchDiff, useScratchFile, useScratchTree, useThreadWorkspace, useThreadWorkspaceFile, type ThreadWorkspace } from "@/lib/agent";
import type { Scope } from "@/lib/issues";

import { Ic } from "../../../core/icons";
import { buildTree, fileIcon, parseDiff } from "../../../core/kaiWork";
import { toast } from "../../../ui/toast";
import { CODING_VIEWS, CodePaneAside, ChangeList, FileTree, FilesEmpty, PaneTabs, codingPaneType, type CodingPaneId, type CodingView } from "../../coding";
import { SwarmPanelTab } from "./SwarmPanelTab";

const WORKSPACE_ITEMS = CODING_VIEWS.filter((v) => v.id !== "browser");
const SWARM_TAB_ITEM: { id: CodingView; label: string; icon: string } = { id: "swarm", label: "Swarm", icon: "users" };
const narrowPanes = () => typeof window !== "undefined" && window.matchMedia("(max-width: 900px)").matches;

function WorkspaceLocationBadge({ workspace }: { workspace: ThreadWorkspace | undefined }) {
  if (!workspace || workspace.kind !== "repo") return null;
  const where = workspace.location === "local" ? (workspace.runner_name ? `Local (${workspace.runner_name})` : "Local") : "Cloud";
  return (
    <div className="row faint" style={{ fontSize: 12, gap: 8, marginBottom: 8 }}>
      {workspace.repo_full_name && <span className="mono">{workspace.repo_full_name}</span>}
      <span>{where}</span>
      {workspace.base_branch && <span>{workspace.base_branch}</span>}
    </div>
  );
}

function ScratchChangesTab({
  scope,
  threadId,
  active,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetry,
}: {
  scope: Scope | undefined;
  threadId: string | null;
  active: boolean;
  workspace: ThreadWorkspace | undefined;
  workspaceLoading: boolean;
  workspaceError: boolean;
  onRetry: () => void;
}) {
  const scratchDiff = useScratchDiff(scope, threadId, active && Boolean(scope && threadId) && !workspace);
  const diffText = workspace ? (workspace.diff ?? "") : (scratchDiff.data?.diff ?? "");
  const rawFiles = (workspace ? workspace.files : scratchDiff.data?.files) ?? [];
  const files = useMemo(() => parseDiff(diffText), [diffText]);
  const isLoading = workspaceLoading && !workspace ? true : scratchDiff.isLoading;
  const isError = !workspace && workspaceError && scratchDiff.isError;

  if (!scope || !threadId) {
    return (
      <div className="side-panel-body">
        <p className="muted">No changes yet.</p>
      </div>
    );
  }
  if (isError) {
    return (
      <div className="side-panel-body">
        <p className="muted">
          Couldn’t load changes.{" "}
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => {
              onRetry();
              void scratchDiff.refetch();
            }}
          >
            Try again
          </button>
        </p>
      </div>
    );
  }
  if (!isLoading && !rawFiles.length && !files.length) {
    return (
      <div className="side-panel-body">
        <WorkspaceLocationBadge workspace={workspace} />
        <p className="muted">No changes yet.</p>
      </div>
    );
  }
  return (
    <div className="side-panel-body">
      <WorkspaceLocationBadge workspace={workspace} />
      <ChangeList files={files} loading={isLoading} turn={{ status: "draft_ready", turn: Math.max(1, workspace?.revision ?? 1) }} />
    </div>
  );
}

function ScratchFileViewer({
  scope,
  threadId,
  path,
  preferWorkspace,
  onBack,
}: {
  scope: Scope | undefined;
  threadId: string | null;
  path: string;
  preferWorkspace: boolean;
  onBack: () => void;
}) {
  const wsFile = useThreadWorkspaceFile(scope, threadId, path, Boolean(scope && threadId && preferWorkspace));
  const scFile = useScratchFile(scope, threadId, path, Boolean(scope && threadId && !preferWorkspace));
  const file = preferWorkspace ? wsFile : scFile;
  const content = file.data?.content ?? "";
  const tokens = useHighlight(content, languageOf(path));
  const parts = path.split("/");
  const copyPath = () =>
    void navigator.clipboard
      ?.writeText(path)
      .then(() => toast("Path copied"))
      .catch(() => toast("Couldn’t copy path"));

  return (
    <div className="kp-fileview">
      <div className="kp-file-bar">
        <button type="button" className="ibtn ibtn-sm kp-files-back" onClick={onBack} aria-label="Back to files">
          <Ic n="arrow-left" s={13} />
        </button>
        <Ic n={fileIcon(path)} s={14} cls="kp-file-icon" />
        <span className="kp-crumbs mono" title={path}>
          {parts.map((part, i) => (
            <Fragment key={i}>
              {i > 0 && <span className="kp-crumb-sep">/</span>}
              <span className={i === parts.length - 1 ? "kp-crumb-file" : "kp-crumb"}>{part}</span>
            </Fragment>
          ))}
        </span>
        <span className="sp" />
        <ActionButton className="ibtn ibtn-sm" onClick={copyPath} aria-label="Copy path" data-tip="Copy path">
          <Ic n="copy" s={13} />
        </ActionButton>
      </div>
      {file.isLoading ? (
        <p className="muted">Loading…</p>
      ) : file.isError ? (
        <p className="muted">
          Couldn’t load file.{" "}
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void file.refetch()}>
            Try again
          </button>
        </p>
      ) : (
        <div className="kp-source mono" role="table" aria-label={path}>
          {(content.endsWith("\n") ? content.slice(0, -1) : content).split("\n").map((line, i) => (
            <div key={i} className="kp-src-line" role="row">
              <span className="kp-no" role="rowheader">
                {i + 1}
              </span>
              <span className="kp-text" role="cell">
                {tokens?.[i]?.length
                  ? tokens[i]!.map((tok, j) => (
                      <span key={j} className="kp-tok" style={tok.style}>
                        {tok.content}
                      </span>
                    ))
                  : line}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ScratchFilesTab({
  scope,
  threadId,
  active,
  workspace,
  workspaceLoading,
  workspaceError,
  onRetry,
}: {
  scope: Scope | undefined;
  threadId: string | null;
  active: boolean;
  workspace: ThreadWorkspace | undefined;
  workspaceLoading: boolean;
  workspaceError: boolean;
  onRetry: () => void;
}) {
  const scratchTree = useScratchTree(scope, threadId, active && Boolean(scope && threadId) && !workspace);
  const [selected, setSelected] = useState<string | null>(null);
  const entries = useMemo(() => (workspace ? workspace.tree : scratchTree.data?.files) ?? [], [workspace, scratchTree.data?.files]);
  const root = useMemo(() => buildTree(entries.map((f) => ({ path: f.path, status: f.status ?? "added", size: f.size ?? 0 }))), [entries]);
  const isLoading = workspaceLoading && !workspace ? true : scratchTree.isLoading;
  const isError = !workspace && workspaceError && scratchTree.isError;

  if (!scope || !threadId) {
    return (
      <div className="side-panel-body">
        <p className="muted">No files yet.</p>
      </div>
    );
  }
  if (isLoading) {
    return (
      <div className="side-panel-body">
        <p className="muted">Loading files…</p>
      </div>
    );
  }
  if (isError) {
    return (
      <div className="side-panel-body">
        <p className="muted">
          Couldn’t load files.{" "}
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={() => {
              onRetry();
              void scratchTree.refetch();
            }}
          >
            Try again
          </button>
        </p>
      </div>
    );
  }
  if (!entries.length) {
    return (
      <div className="side-panel-body">
        <p className="muted">No files yet.</p>
      </div>
    );
  }
  return (
    <div className="side-panel-body">
      <div className="kp-files" data-open={Boolean(selected)}>
        <div className="kp-files-tree">
          <FileTree nodes={root.children} onOpen={setSelected} expanded activePath={selected} />
        </div>
        <div className="kp-files-viewer">
          {selected ? (
            <ScratchFileViewer scope={scope} threadId={threadId} path={selected} preferWorkspace={Boolean(workspace)} onBack={() => setSelected(null)} />
          ) : (
            <FilesEmpty />
          )}
        </div>
      </div>
    </div>
  );
}

function WorkspaceTerminalTab({ workspace, loading }: { workspace: ThreadWorkspace | undefined; loading: boolean }) {
  const terminal = workspace?.terminal ?? [];
  if (loading && !workspace) {
    return (
      <div className="side-panel-body">
        <p className="muted">Loading output…</p>
      </div>
    );
  }
  if (!terminal.length) {
    return (
      <div className="side-panel-body">
        <p className="muted">No commands yet.</p>
      </div>
    );
  }
  return (
    <div className="side-panel-body">
      <WorkspaceLocationBadge workspace={workspace} />
      <div className="kp-cmds">
        {terminal.map((entry) => {
          const badge = entry.cancelled ? "Stopped" : entry.timed_out ? "Timed out" : entry.exit_code === 0 ? "Passed" : `Exit ${entry.exit_code ?? "?"}`;
          return (
            <div key={entry.command_id} className="kp-cmd" style={{ marginBottom: 12 }}>
              <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                <code className="mono grow">$ {entry.command}</code>
                <span className="pill">{badge}</span>
                {entry.duration_ms > 0 && <span className="faint">{entry.duration_ms} ms</span>}
              </div>
              {entry.stdout && (
                <pre className="mono" style={{ whiteSpace: "pre-wrap", margin: "4px 0" }}>
                  {entry.stdout}
                </pre>
              )}
              {entry.stderr && (
                <pre className="mono muted" style={{ whiteSpace: "pre-wrap", margin: "4px 0" }}>
                  {entry.stderr}
                </pre>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function WorkspaceReviewTab({ workspace, loading }: { workspace: ThreadWorkspace | undefined; loading: boolean }) {
  const review = workspace?.review ?? null;
  if (loading && !workspace) {
    return (
      <div className="side-panel-body">
        <p className="muted">Loading review…</p>
      </div>
    );
  }
  if (!review) {
    return (
      <div className="side-panel-body">
        <p className="muted">No review yet.</p>
      </div>
    );
  }
  return (
    <div className="side-panel-body">
      <div className="row" style={{ gap: 8, marginBottom: 8 }}>
        <span className="pill">Self-review</span>
        <span className="pill">{(review.verdict ?? "incomplete").replaceAll("_", " ")}</span>
      </div>
      <p style={{ marginBottom: 10 }}>{review.summary}</p>
      {(review.checks ?? []).length > 0 && (
        <div style={{ marginBottom: 10 }}>
          {(review.checks ?? []).map((c, idx) => (
            <div key={`${c.command}-${idx}`} className="row" style={{ gap: 8, marginBottom: 4 }}>
              <code className="mono grow">$ {c.command}</code>
              <span className="pill">{c.status ?? "unrun"}</span>
            </div>
          ))}
        </div>
      )}
      {(review.findings ?? []).length > 0 && (
        <div>
          {(review.findings ?? []).map((f, idx) => (
            <div key={`${f.title}-${idx}`} style={{ marginBottom: 8 }}>
              <div className="row" style={{ gap: 6 }}>
                <span className="pill">{f.severity ?? "medium"}</span>
                <strong>{f.title}</strong>
                {f.file && (
                  <span className="mono faint">
                    {f.file}
                    {f.line ? `:${f.line}` : ""}
                  </span>
                )}
              </div>
              {f.detail && <p className="muted">{f.detail}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** On-demand right-side `<aside>` (and sheet on phones) for thread Changes, Files, Terminal, and self-Review. */
export function ScratchWorkPanel({
  scope,
  threadId,
  active,
  views,
  swarmEnabled = false,
  onAdd,
  onSelect,
  onClose,
  onCloseAll,
}: {
  scope: Scope | undefined;
  threadId: string | null;
  active: CodingPaneId | null;
  views: CodingPaneId[];
  swarmEnabled?: boolean;
  onAdd: (view: CodingView) => void;
  onSelect: (view: CodingPaneId) => void;
  onClose: (view: CodingPaneId) => void;
  onCloseAll: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const panelId = useId().replace(/:/g, "");
  const closeAll = useRef(onCloseAll);
  closeAll.current = onCloseAll;
  const column = useRef<HTMLElement>(null);
  const workspace = useThreadWorkspace(scope, threadId, Boolean(scope && threadId));

  useEffect(() => {
    if (!narrowPanes()) return;
    const previous = document.activeElement;
    column.current?.querySelector<HTMLButtonElement>('[role="tab"][aria-selected="true"]')?.focus();
    return () => {
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);

  useEffect(() => {
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !expanded && !event.defaultPrevented && narrowPanes()) closeAll.current();
    };
    document.addEventListener("keydown", escape);
    return () => document.removeEventListener("keydown", escape);
  }, [expanded]);

  const items = swarmEnabled ? [...WORKSPACE_ITEMS, SWARM_TAB_ITEM] : WORKSPACE_ITEMS;
  const panelViews = views.filter((v) => {
    const kind = codingPaneType(v);
    return kind !== "browser" && (kind !== "swarm" || swarmEnabled);
  });
  const current = panelViews.includes(active as CodingPaneId) ? active : (panelViews.at(-1) ?? null);
  if (!panelViews.length || !current) return null;

  return (
    <CodePaneAside column={column} expanded={expanded}>
      <PaneTabs
        items={items}
        open={panelViews}
        active={current}
        idPrefix={panelId}
        onSelect={onSelect}
        onClose={onClose}
        onAdd={onAdd}
        onCloseAll={onCloseAll}
        expanded={expanded}
        onExpand={() => setExpanded((v) => !v)}
      >
        {panelViews.map((id) => {
          const view = codingPaneType(id);
          const isActive = id === current;
          return (
            <div
              key={id}
              className="ptabs-panel"
              data-inactive={!isActive || undefined}
              inert={!isActive}
              role="tabpanel"
              id={`${panelId}-panel-${id}`}
              aria-labelledby={`${panelId}-tab-${id}`}
            >
              {view === "files" ? (
                <ScratchFilesTab
                  scope={scope}
                  threadId={threadId}
                  active={isActive}
                  workspace={workspace.data}
                  workspaceLoading={workspace.isLoading}
                  workspaceError={workspace.isError}
                  onRetry={() => void workspace.refetch()}
                />
              ) : view === "terminal" ? (
                <WorkspaceTerminalTab workspace={workspace.data} loading={workspace.isLoading} />
              ) : view === "review" ? (
                <WorkspaceReviewTab workspace={workspace.data} loading={workspace.isLoading} />
              ) : view === "swarm" && swarmEnabled ? (
                <SwarmPanelTab scope={scope} threadId={threadId} active={isActive} />
              ) : (
                <ScratchChangesTab
                  scope={scope}
                  threadId={threadId}
                  active={isActive}
                  workspace={workspace.data}
                  workspaceLoading={workspace.isLoading}
                  workspaceError={workspace.isError}
                  onRetry={() => void workspace.refetch()}
                />
              )}
            </div>
          );
        })}
      </PaneTabs>
    </CodePaneAside>
  );
}
