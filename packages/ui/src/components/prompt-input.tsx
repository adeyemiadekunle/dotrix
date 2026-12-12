"use client";

import * as React from "react";
import { ArrowUpIcon, LoaderCircleIcon, SquareIcon } from "lucide-react";
import { Button } from "@dotrix/ui/components/button";
import { Textarea } from "@dotrix/ui/components/textarea";

/**
 * - `ready`: can send (when there's text)
 * - `sending`: the message is on its way
 * - `working`: the agent is working; the button stops it (if `onStop` is given)
 * - `stopping`: a stop was asked for
 * - `waiting`: nothing to do until something else happens (e.g. approvals); input is disabled
 */
type PromptStatus = "ready" | "sending" | "working" | "stopping" | "waiting";

/**
 * The message box for talking to an agent. Grows with its text; Enter sends, Shift+Enter
 * starts a new line (and Enter while an input method is composing never sends). While the
 * agent works, the send button becomes Stop.
 */
function PromptInput({
  value,
  onValueChange,
  onSubmit,
  onStop,
  status = "ready",
  placeholder,
  hint,
  label = "Message",
  maxLength = 20_000,
  start,
  end,
  footer,
  className,
  inputRef,
  onKeyDown,
  above,
}: {
  value: string;
  onValueChange: (value: string) => void;
  onSubmit: (text: string) => void;
  onStop?: () => void;
  status?: PromptStatus;
  placeholder?: string;
  hint?: React.ReactNode;
  label?: string;
  maxLength?: number;
  /** Leading controls inside the capsule before the text input, e.g. a circular + button. */
  start?: React.ReactNode;
  /** Trailing inline controls inside the capsule right before the Send/Stop button, e.g. a ghost model picker. */
  end?: React.ReactNode;
  /** Quiet borderless status bar under the capsule, e.g. branch, repo, mode, and context usage. */
  footer?: React.ReactNode;
  className?: string;
  inputRef?: React.Ref<HTMLTextAreaElement>;
  /** Runs first; return true when it handled the key (e.g. a suggestion list), so Enter doesn't send. */
  onKeyDown?: (event: React.KeyboardEvent<HTMLTextAreaElement>) => boolean | void;
  /** Shown cleanly above the capsule, e.g. suggestions or working status. */
  above?: React.ReactNode;
}) {
  const ready = status === "ready";
  const stoppable = (status === "working" || status === "stopping") && onStop !== undefined;

  function submit() {
    const text = value.trim();
    if (ready && text) onSubmit(text);
  }

  return (
    <form
      data-slot="prompt-input"
      className={className}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      {above && <div className="mb-2.5">{above}</div>}
      <div className="relative flex min-h-[52px] items-end gap-2 rounded-[26px] border border-[var(--border)] bg-[var(--surface)] p-2 shadow-[var(--shadow-sm)] transition-[border-color,box-shadow] focus-within:border-[var(--border-strong)]">
        {start && <div className="flex shrink-0 items-center gap-1 self-end">{start}</div>}
        <Textarea
          ref={inputRef}
          value={value}
          onChange={(event) => onValueChange(event.target.value)}
          onKeyDown={(event) => {
            if (onKeyDown?.(event)) return;
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              submit();
            }
          }}
          placeholder={placeholder}
          disabled={!ready && status !== "sending"}
          readOnly={status === "sending"}
          rows={1}
          maxLength={maxLength}
          aria-label={label}
          className="max-h-40 min-h-9 flex-1 resize-none border-0 bg-transparent px-2 py-2 text-sm leading-5 shadow-none focus:border-0 focus:shadow-none focus-visible:border-0 focus-visible:ring-0 focus-visible:shadow-none dark:bg-transparent"
        />
        {end && <div className="flex shrink-0 items-center gap-1 self-end">{end}</div>}
        {stoppable ? (
          <Button
            type="button"
            size="icon"
            variant="secondary"
            className="size-9 shrink-0 rounded-full"
            disabled={status === "stopping"}
            onClick={onStop}
            aria-label="Stop"
            title="Stop"
          >
            {status === "stopping" ? <LoaderCircleIcon className="animate-spin motion-reduce:animate-none" /> : <SquareIcon className="fill-current" />}
          </Button>
        ) : (
          <Button type="submit" size="icon" className="size-9 shrink-0 rounded-full" disabled={!ready || !value.trim()} aria-label="Send" title="Send">
            {status === "sending" ? <LoaderCircleIcon className="animate-spin motion-reduce:animate-none" /> : <ArrowUpIcon />}
          </Button>
        )}
      </div>
      {footer && <div className="mt-2.5 flex min-w-0 items-center justify-between gap-3 px-2.5 text-xs text-[var(--text-3)]">{footer}</div>}
      {hint && <p className="mt-2 px-2.5 text-[11px] text-[var(--text-3)]">{hint}</p>}
    </form>
  );
}

export { PromptInput, type PromptStatus };
