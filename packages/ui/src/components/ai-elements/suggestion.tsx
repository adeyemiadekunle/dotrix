"use client";

import type { ReactNode } from "react";

import { cn } from "@dotrix/ui/lib/utils";

export type SuggestionItem = {
  key: string;
  /** What the suggestion chip shows; a plain string works for text-only suggestions. */
  content: ReactNode;
  /** What `onSelect` reports; defaults to `key`. */
  value?: string;
};

/**
 * Short prompts you can send to the agent in one click.
 * Lightweight rounded pill chips rendered cleanly above the composer without heavy button chrome.
 */
function Suggestions({
  items,
  onSelect,
  disabled = false,
  className,
}: {
  items: (string | SuggestionItem)[];
  onSelect: (value: string, item: SuggestionItem) => void;
  disabled?: boolean;
  className?: string;
}) {
  const normalized: SuggestionItem[] = items.map((item) => (typeof item === "string" ? { key: item, content: item } : item));
  if (normalized.length === 0) return null;
  return (
    <div data-slot="suggestions" className={cn("flex flex-wrap gap-2 pb-1", className)}>
      {normalized.map((item) => (
        <button
          key={item.key}
          type="button"
          disabled={disabled}
          onClick={() => onSelect(item.value ?? item.key, item)}
          className="inline-flex shrink-0 cursor-pointer items-center rounded-full border border-[var(--border)] bg-transparent px-3 py-1.5 text-xs font-medium text-[var(--text-2)] transition-colors outline-none hover:border-[var(--border-strong)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] focus-visible:ring-2 focus-visible:ring-[var(--acc)] disabled:pointer-events-none disabled:opacity-50 dark:hover:bg-[var(--surface-3)]"
        >
          {item.content}
        </button>
      ))}
    </div>
  );
}

export { Suggestions };
