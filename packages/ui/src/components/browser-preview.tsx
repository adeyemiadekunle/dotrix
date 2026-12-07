"use client";

import * as React from "react";
import { ArrowLeftIcon, ArrowRightIcon, ExternalLinkIcon, GlobeIcon, MonitorIcon, PlusIcon, RotateCwIcon, SmartphoneIcon, XIcon } from "lucide-react";

import { Badge } from "@dotrix/ui/components/badge";
import { Button } from "@dotrix/ui/components/button";
import { cn } from "@dotrix/ui/lib/utils";

export interface BrowserTabItem {
  id: string;
  title: string;
  url: string | null;
  loading?: boolean;
  agentControlled?: boolean;
  failed?: string | null;
}

export interface BrowserPreviewProps {
  /** Open browser tabs shown in the strip. */
  tabs: BrowserTabItem[];
  /** Currently active tab ID. */
  activeTabId: string;
  /** Called when selecting a tab. */
  onSelectTab: (id: string) => void;
  /** Called when closing a tab. */
  onCloseTab?: (id: string) => void;
  /** Called when adding a new tab. */
  onNewTab?: () => void;
  /** Called when submitting a new address. */
  onNavigate?: (url: string) => void;
  /** Navigation history / reload controls. */
  canGoBack?: boolean;
  canGoForward?: boolean;
  onBack?: () => void;
  onForward?: () => void;
  onReload?: () => void;
  /** Desktop vs. mobile responsive viewport framing. */
  viewport?: "desktop" | "mobile";
  onViewportChange?: (viewport: "desktop" | "mobile") => void;
  /** Preview surface rendered inside the viewport frame. */
  children?: React.ReactNode;
  className?: string;
}

/**
 * Multi-tab workspace browser chrome with address bar, Desktop/Mobile viewport
 * framing, Agent control badge, and empty/error states.
 */
function BrowserPreview({
  tabs,
  activeTabId,
  onSelectTab,
  onCloseTab,
  onNewTab,
  onNavigate,
  canGoBack = false,
  canGoForward = false,
  onBack,
  onForward,
  onReload,
  viewport: controlledViewport,
  onViewportChange,
  children,
  className,
}: BrowserPreviewProps) {
  const activeTab = tabs.find((t) => t.id === activeTabId) ?? tabs[0];
  const [draftUrl, setDraftUrl] = React.useState(activeTab?.url ?? "");
  const [internalViewport, setInternalViewport] = React.useState<"desktop" | "mobile">("desktop");

  const viewport = controlledViewport ?? internalViewport;
  const setViewport = (next: "desktop" | "mobile") => {
    if (controlledViewport === undefined) setInternalViewport(next);
    onViewportChange?.(next);
  };

  React.useEffect(() => {
    setDraftUrl(activeTab?.url ?? "");
  }, [activeTab?.id, activeTab?.url]);

  return (
    <section
      data-slot="browser-preview"
      className={cn("flex min-h-[300px] flex-col overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}
    >
      <div
        role="tablist"
        aria-label="Browser tabs"
        className="flex items-center gap-0.5 overflow-x-auto border-b border-[var(--border)] bg-[var(--bg-side)] px-2 pt-1.5"
      >
        {tabs.map((tab) => {
          const isActive = tab.id === activeTab?.id;
          return (
            <div
              key={tab.id}
              className={cn(
                "flex max-w-[190px] items-center rounded-t-md text-xs transition-colors",
                isActive ? "bg-[var(--surface)] text-[var(--text)] shadow-xs" : "text-[var(--text-3)] hover:text-[var(--text)]",
              )}
            >
              <button
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => onSelectTab(tab.id)}
                className="flex h-7 min-w-0 items-center gap-1.5 px-2.5 text-left"
              >
                {tab.loading && <span className="size-2 shrink-0 animate-spin rounded-full border-[1.5px] border-[var(--acc)] border-t-transparent" />}
                {tab.agentControlled && <Badge variant="brand">Agent</Badge>}
                <span className="truncate">{tab.title || tab.url || "New tab"}</span>
              </button>
              {onCloseTab && (
                <button
                  type="button"
                  aria-label={`Close ${tab.title || "tab"}`}
                  onClick={() => onCloseTab(tab.id)}
                  className="mr-1 inline-flex size-4 shrink-0 items-center justify-center rounded text-[var(--text-3)] hover:bg-[var(--surface-3)] hover:text-[var(--text)]"
                >
                  <XIcon className="size-3" />
                </button>
              )}
            </div>
          );
        })}
        {onNewTab && (
          <Button type="button" size="icon" variant="ghost" className="ml-0.5 size-6 shrink-0" aria-label="New tab" onClick={onNewTab}>
            <PlusIcon className="size-3.5" />
          </Button>
        )}
      </div>

      <form
        className="flex items-center gap-1 border-b border-[var(--border)] bg-[var(--surface)] px-2 py-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          onNavigate?.(draftUrl.trim());
        }}
      >
        <Button type="button" size="icon" variant="ghost" className="size-7" disabled={!canGoBack} onClick={onBack} aria-label="Back">
          <ArrowLeftIcon className="size-3.5" />
        </Button>
        <Button type="button" size="icon" variant="ghost" className="size-7" disabled={!canGoForward} onClick={onForward} aria-label="Forward">
          <ArrowRightIcon className="size-3.5" />
        </Button>
        <Button type="button" size="icon" variant="ghost" className="size-7" onClick={onReload} aria-label="Reload">
          <RotateCwIcon className={cn("size-3.5", activeTab?.loading && "animate-spin")} />
        </Button>
        <input
          value={draftUrl}
          onChange={(e) => setDraftUrl(e.target.value)}
          placeholder="localhost:3000 or a web address"
          aria-label="Address"
          spellCheck={false}
          className="mx-1 h-7 min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2.5 font-mono text-xs text-[var(--text)] outline-none focus-visible:border-[var(--acc)]"
        />
        <div className="flex items-center rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-0.5">
          <button
            type="button"
            aria-label="Desktop viewport"
            aria-pressed={viewport === "desktop"}
            onClick={() => setViewport("desktop")}
            className={cn(
              "inline-flex size-6 items-center justify-center rounded-sm transition-colors",
              viewport === "desktop" ? "bg-[var(--surface)] text-[var(--text)] shadow-xs" : "text-[var(--text-3)] hover:text-[var(--text)]",
            )}
          >
            <MonitorIcon className="size-3.5" />
          </button>
          <button
            type="button"
            aria-label="Mobile viewport"
            aria-pressed={viewport === "mobile"}
            onClick={() => setViewport("mobile")}
            className={cn(
              "inline-flex size-6 items-center justify-center rounded-sm transition-colors",
              viewport === "mobile" ? "bg-[var(--surface)] text-[var(--text)] shadow-xs" : "text-[var(--text-3)] hover:text-[var(--text)]",
            )}
          >
            <SmartphoneIcon className="size-3.5" />
          </button>
        </div>
        {activeTab?.url && (
          <a
            href={activeTab.url}
            target="_blank"
            rel="noreferrer"
            aria-label="Open in browser"
            className="inline-flex size-7 items-center justify-center rounded-md text-[var(--text-3)] hover:bg-[var(--surface-2)] hover:text-[var(--text)]"
          >
            <ExternalLinkIcon className="size-3.5" />
          </a>
        )}
      </form>

      {activeTab?.failed && (
        <p role="alert" className="m-0 border-b border-[var(--border)] bg-[var(--red-soft)] px-3 py-1.5 text-xs text-[var(--red)]">
          {activeTab.failed}
        </p>
      )}

      <div className="flex flex-1 flex-col bg-[var(--bg)] p-3">
        {!activeTab?.url || !children ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 py-10 text-center text-[var(--text-3)]">
            <GlobeIcon className="size-6" />
            <p className="m-0 text-xs">Enter a URL above to preview the running app.</p>
          </div>
        ) : (
          <div
            className={cn(
              "w-full flex-1 overflow-auto rounded-md border border-[var(--border)] bg-[var(--surface)] transition-[max-width]",
              viewport === "mobile" && "mx-auto max-w-[360px]",
            )}
          >
            {children}
          </div>
        )}
      </div>
    </section>
  );
}

export { BrowserPreview };
