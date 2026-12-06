import { ActionButton } from "@dotrix/ui/components/action-button";
import { languageOf, useHighlight } from "@dotrix/ui/hooks/use-highlight";
import { Fragment, useEffect, useId, useMemo, useRef, useState } from "react";

import { useScratchDiff, useScratchFile, useScratchTree } from "@/lib/agent";
import type { Scope } from "@/lib/issues";

import { Ic } from "../../../core/icons";
import { buildTree, fileIcon, parseDiff } from "../../../core/kaiWork";
import { toast } from "../../../ui/toast";
import { CODING_VIEWS, CodePaneAside, ChangeList, FileTree, FilesEmpty, PaneTabs, codingPaneType, type CodingPaneId, type CodingView } from "../../coding";

const SCRATCH_ITEMS = CODING_VIEWS.filter((v) => v.id === "changes" || v.id === "files");
const narrowPanes = () => typeof window !== "undefined" && window.matchMedia("(max-width: 900px)").matches;

function ScratchChangesTab({ scope, threadId, active }: { scope: Scope | undefined; threadId: string | null; active: boolean }) {
  const diff = useScratchDiff(scope, threadId, active && Boolean(scope && threadId));
  const files = useMemo(() => parseDiff(diff.data?.diff ?? ""), [diff.data?.diff]);

  if (!scope || !threadId) {
    return (
      <div className="side-panel-body">
        <p className="muted">No changes yet.</p>
      </div>
    );
  }
  if (diff.isError) {
    return (
      <div className="side-panel-body">
        <p className="muted">
          Couldn’t load changes.{" "}
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void diff.refetch()}>
            Try again
          </button>
        </p>
      </div>
    );
  }
  if (!diff.isLoading && !(diff.data?.files?.length ?? 0) && !files.length) {
    return (
      <div className="side-panel-body">
        <p className="muted">No changes yet.</p>
      </div>
    );
  }
  return (
    <div className="side-panel-body">
      <ChangeList files={files} loading={diff.isLoading} turn={{ status: "draft_ready", turn: 1 }} />
    </div>
  );
}

function ScratchFileViewer({ scope, threadId, path, onBack }: { scope: Scope | undefined; threadId: string | null; path: string; onBack: () => void }) {
  const file = useScratchFile(scope, threadId, path, Boolean(scope && threadId));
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

function ScratchFilesTab({ scope, threadId, active }: { scope: Scope | undefined; threadId: string | null; active: boolean }) {
  const tree = useScratchTree(scope, threadId, active && Boolean(scope && threadId));
  const [selected, setSelected] = useState<string | null>(null);
  const root = useMemo(() => buildTree((tree.data?.files ?? []).map((f) => ({ path: f.path, status: f.status, size: f.size }))), [tree.data?.files]);

  if (!scope || !threadId) {
    return (
      <div className="side-panel-body">
        <p className="muted">No files yet.</p>
      </div>
    );
  }
  if (tree.isLoading) {
    return (
      <div className="side-panel-body">
        <p className="muted">Loading files…</p>
      </div>
    );
  }
  if (tree.isError) {
    return (
      <div className="side-panel-body">
        <p className="muted">
          Couldn’t load files.{" "}
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void tree.refetch()}>
            Try again
          </button>
        </p>
      </div>
    );
  }
  if (!(tree.data?.files?.length ?? 0)) {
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
          {selected ? <ScratchFileViewer scope={scope} threadId={threadId} path={selected} onBack={() => setSelected(null)} /> : <FilesEmpty />}
        </div>
      </div>
    </div>
  );
}

/** On-demand right-side `<aside>` (and sheet on phones) for thread scratch Changes and Files. */
export function ScratchWorkPanel({
  scope,
  threadId,
  active,
  views,
  onAdd,
  onSelect,
  onClose,
  onCloseAll,
}: {
  scope: Scope | undefined;
  threadId: string | null;
  active: CodingPaneId | null;
  views: CodingPaneId[];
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

  const scratchViews = views.filter((v) => codingPaneType(v) === "changes" || codingPaneType(v) === "files");
  const current = scratchViews.includes(active as CodingPaneId) ? active : (scratchViews.at(-1) ?? null);
  if (!scratchViews.length || !current) return null;

  return (
    <CodePaneAside column={column} expanded={expanded}>
      <PaneTabs
        items={SCRATCH_ITEMS}
        open={scratchViews}
        active={current}
        idPrefix={panelId}
        onSelect={onSelect}
        onClose={onClose}
        onAdd={onAdd}
        onCloseAll={onCloseAll}
        expanded={expanded}
        onExpand={() => setExpanded((v) => !v)}
      >
        {scratchViews.map((id) => {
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
                <ScratchFilesTab scope={scope} threadId={threadId} active={isActive} />
              ) : (
                <ScratchChangesTab scope={scope} threadId={threadId} active={isActive} />
              )}
            </div>
          );
        })}
      </PaneTabs>
    </CodePaneAside>
  );
}
