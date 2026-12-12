"use client";

import * as React from "react";
import { Maximize2Icon, Minimize2Icon, PlusIcon, XIcon } from "lucide-react";

import { Button } from "@dotrix/ui/components/button";
import { cn } from "@dotrix/ui/lib/utils";

export interface WorkspacePaneItem {
  id: string;
  label: string;
  description?: string;
  icon?: React.ReactNode;
}

export interface WorkspacePaneTabsProps {
  /** Catalog of all available workspace panes that can be opened from "+". */
  items: WorkspacePaneItem[];
  /** Currently open pane IDs shown in the tab bar. */
  openIds: string[];
  /** Currently active pane ID. */
  activeId: string | null;
  /** Called when selecting an open tab. */
  onSelect: (id: string) => void;
  /** Called when closing a tab (via × or middle-click). */
  onClose: (id: string) => void;
  /** Called when opening a pane from the "+ Open a pane" chooser. */
  onAdd: (id: string) => void;
  /** Called when clicking Close all. */
  onCloseAll?: () => void;
  /** Expand / restore state of the side dock. */
  expanded?: boolean;
  onToggleExpand?: () => void;
  /** Active pane content. */
  children?: React.ReactNode;
  className?: string;
}

/**
 * Multi-pane tab strip and inline "+ Open a pane" chooser for docked workspace
 * panels (Changes, Files, Terminal, Review, Browser).
 */
function WorkspacePaneTabs({
  items,
  openIds,
  activeId,
  onSelect,
  onClose,
  onAdd,
  onCloseAll,
  expanded = false,
  onToggleExpand,
  children,
  className,
}: WorkspacePaneTabsProps) {
  const [adding, setAdding] = React.useState(false);
  const stripRef = React.useRef<HTMLDivElement>(null);
  const baseId = React.useId().replace(/:/g, "");

  const findItem = (id: string) => items.find((item) => item.id === id);

  const handleKeyDown = (event: React.KeyboardEvent, id: string) => {
    const idx = openIds.indexOf(id);
    if (idx === -1) return;
    const next =
      event.key === "ArrowRight"
        ? openIds[(idx + 1) % openIds.length]
        : event.key === "ArrowLeft"
          ? openIds[(idx - 1 + openIds.length) % openIds.length]
          : event.key === "Home"
            ? openIds[0]
            : event.key === "End"
              ? openIds[openIds.length - 1]
              : undefined;
    if (!next) return;
    event.preventDefault();
    setAdding(false);
    onSelect(next);
    requestAnimationFrame(() => {
      stripRef.current?.querySelector<HTMLButtonElement>(`#${baseId}-tab-${next}`)?.focus();
    });
  };

  return (
    <section
      data-slot="workspace-pane-tabs"
      className={cn("flex min-h-[280px] flex-col overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}
    >
      <div className="flex items-center gap-1 border-b border-[var(--border)] bg-[var(--bg-side)] px-2 py-1">
        <div ref={stripRef} role="tablist" aria-label="Workspace panes" className="flex min-w-0 flex-1 items-center gap-1 overflow-hidden">
          {openIds.map((id) => {
            const meta = findItem(id);
            const selected = !adding && id === activeId;
            return (
              <div
                key={id}
                onAuxClick={(e) => {
                  if (e.button === 1) {
                    e.preventDefault();
                    onClose(id);
                  }
                }}
                className={cn(
                  "flex min-w-0 shrink items-center rounded-md text-xs transition-colors",
                  selected ? "bg-[var(--surface)] text-[var(--text)] shadow-xs" : "text-[var(--text-3)] hover:text-[var(--text)]",
                )}
              >
                <button
                  type="button"
                  role="tab"
                  id={`${baseId}-tab-${id}`}
                  aria-selected={selected}
                  aria-controls={`${baseId}-panel-${id}`}
                  tabIndex={id === activeId ? 0 : -1}
                  onClick={() => {
                    setAdding(false);
                    onSelect(id);
                  }}
                  onKeyDown={(e) => handleKeyDown(e, id)}
                  className="inline-flex h-7 min-w-0 cursor-pointer items-center gap-1.5 px-2.5 whitespace-nowrap"
                >
                  <span className="shrink-0">{meta?.icon}</span>
                  <span className="truncate">{meta?.label ?? id}</span>
                </button>
                <button
                  type="button"
                  aria-label={`Close ${meta?.label ?? id}`}
                  onClick={() => onClose(id)}
                  className="mr-1 inline-flex size-4 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--text-3)] hover:bg-[var(--surface-3)] hover:text-[var(--text)]"
                >
                  <XIcon className="size-3" />
                </button>
              </div>
            );
          })}
        </div>

        <Button
          type="button"
          size="icon"
          variant={adding ? "secondary" : "ghost"}
          className="size-7 shrink-0"
          aria-expanded={adding}
          aria-label="Open a pane"
          onClick={() => setAdding((v) => !v)}
        >
          <PlusIcon className="size-3.5" />
        </Button>

        {onToggleExpand && (
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="size-7 shrink-0"
            aria-pressed={expanded}
            aria-label={expanded ? "Restore panes" : "Expand panes"}
            onClick={onToggleExpand}
          >
            {expanded ? <Minimize2Icon className="size-3.5" /> : <Maximize2Icon className="size-3.5" />}
          </Button>
        )}

        {onCloseAll && openIds.length > 0 && (
          <Button type="button" size="icon" variant="ghost" className="size-7 shrink-0" aria-label="Close all panes" onClick={onCloseAll}>
            <XIcon className="size-3.5" />
          </Button>
        )}
      </div>

      <div className="flex-1 bg-[var(--surface)] p-3">
        {adding ? (
          <div className="flex flex-col gap-3">
            <h3 className="m-0 text-sm font-semibold text-[var(--text)]">Open a pane</h3>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setAdding(false);
                    onAdd(item.id);
                  }}
                  className="flex items-start gap-2.5 rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-3 text-left transition-colors hover:border-[var(--acc)] hover:bg-[var(--accent-soft)]"
                >
                  {item.icon && <span className="mt-0.5 shrink-0 text-[var(--acc)]">{item.icon}</span>}
                  <span className="flex flex-col gap-0.5">
                    <span className="text-xs font-semibold text-[var(--text)]">{item.label}</span>
                    {item.description && <span className="text-xs text-[var(--text-3)]">{item.description}</span>}
                  </span>
                </button>
              ))}
            </div>
          </div>
        ) : activeId ? (
          <div role="tabpanel" id={`${baseId}-panel-${activeId}`} aria-labelledby={`${baseId}-tab-${activeId}`}>
            {children}
          </div>
        ) : (
          <div className="flex h-full items-center justify-center py-8 text-xs text-[var(--text-3)]">No panes open. Select + to open a pane.</div>
        )}
      </div>
    </section>
  );
}

export { WorkspacePaneTabs };
