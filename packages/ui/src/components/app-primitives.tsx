"use client";

import * as React from "react";
import { CheckIcon, FolderGit2Icon, LockIcon, Maximize2Icon, Minimize2Icon, SearchIcon, XIcon } from "lucide-react";

import { Badge } from "@dotrix/ui/components/badge";
import { Button } from "@dotrix/ui/components/button";
import { cn } from "@dotrix/ui/lib/utils";

/* ---------- 1. SettingsRow ---------- */

export interface SettingsRowProps {
  title: React.ReactNode;
  description?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}

/** Two-column preference row used across Account, Project, and Agent settings screens. */
function SettingsRow({ title, description, children, className }: SettingsRowProps) {
  return (
    <div
      data-slot="settings-row"
      className={cn("flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border)] py-3 last:border-b-0", className)}
    >
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium text-[var(--text)]">{title}</div>
        {description && <div className="mt-0.5 text-xs text-[var(--text-3)]">{description}</div>}
      </div>
      <div className="flex shrink-0 items-center gap-2">{children}</div>
    </div>
  );
}

/* ---------- 2. SwitchToggle ---------- */

export interface SwitchToggleProps {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label: string;
  disabled?: boolean;
  className?: string;
}

/** Accessible binary switch control styled cleanly with Dotrix accent tokens. */
function SwitchToggle({ checked, onCheckedChange, label, disabled = false, className }: SwitchToggleProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      data-slot="switch-toggle"
      className={cn(
        "relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-[var(--border-strong)] transition-colors outline-none focus-visible:ring-2 focus-visible:ring-[var(--acc)] disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "border-[var(--acc)] bg-[var(--acc)]" : "bg-[var(--surface-3)]",
        className,
      )}
    >
      <span
        className={cn(
          "pointer-events-none block size-3.5 rounded-full bg-[var(--surface)] shadow-xs transition-transform",
          checked ? "translate-x-[18px]" : "translate-x-[2px]",
        )}
      />
    </button>
  );
}

/* ---------- 3. SegmentedControl ---------- */

export interface SegmentedOption<V extends string = string> {
  value: V;
  label: string;
}

export interface SegmentedControlProps<V extends string = string> {
  options: readonly SegmentedOption<V>[];
  value: V;
  onValueChange: (value: V) => void;
  ariaLabel: string;
  className?: string;
}

/** Compact multi-option segmented toggle group for layout, density, or view modes. */
function SegmentedControl<V extends string = string>({ options, value, onValueChange, ariaLabel, className }: SegmentedControlProps<V>) {
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      data-slot="segmented-control"
      className={cn("inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-0.5", className)}
    >
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onValueChange(option.value)}
            className={cn(
              "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
              selected ? "bg-[var(--surface)] text-[var(--text)] shadow-xs" : "text-[var(--text-3)] hover:text-[var(--text)]",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

/* ---------- 4. StrengthMeter ---------- */

export interface StrengthMeterProps {
  password: string;
  className?: string;
}

function evaluatePasswordStrength(pw: string): number {
  let score = 0;
  if (pw.length >= 8) score += 1;
  if (pw.length >= 12) score += 1;
  if (/[0-9]/.test(pw) && /[a-zA-Z]/.test(pw)) score += 1;
  if (/[^a-zA-Z0-9]/.test(pw)) score += 1;
  return score;
}

/** Four-bar password strength meter colored with semantic status tokens. */
function StrengthMeter({ password, className }: StrengthMeterProps) {
  if (!password) return null;
  const score = evaluatePasswordStrength(password);
  const label = ["Too short", "Weak", "Fair", "Good", "Strong"][score] ?? "Weak";
  const barColor = score <= 1 ? "bg-[var(--red)]" : score === 2 ? "bg-[var(--amber)]" : "bg-[var(--green)]";
  const textColor = score <= 1 ? "text-[var(--red)]" : score === 2 ? "text-[var(--amber)]" : "text-[var(--green)]";

  return (
    <div data-slot="strength-meter" className={cn("flex items-center gap-2.5", className)}>
      <div className="grid flex-1 grid-cols-4 gap-1" aria-hidden="true">
        {[0, 1, 2, 3].map((idx) => (
          <span key={idx} className={cn("h-1 rounded-full transition-colors", idx < score ? barColor : "bg-[var(--surface-3)]")} />
        ))}
      </div>
      <span className={cn("w-16 text-right text-xs font-medium", textColor)}>{label}</span>
    </div>
  );
}

/* ---------- 5. OnboardingStepper ---------- */

export interface OnboardingStepItem {
  id: string;
  label: string;
  status: "done" | "active" | "upcoming";
}

export interface OnboardingStepperProps {
  steps: readonly OnboardingStepItem[];
  className?: string;
}

/** Labelled multi-step onboarding progress header showing completed, active, and upcoming steps. */
function OnboardingStepper({ steps, className }: OnboardingStepperProps) {
  return (
    <nav aria-label="Onboarding progress" data-slot="onboarding-stepper" className={cn("flex flex-wrap items-center gap-2", className)}>
      {steps.map((step, idx) => (
        <React.Fragment key={step.id}>
          {idx > 0 && <span className="h-px w-5 bg-[var(--border-strong)]" aria-hidden="true" />}
          <div
            className={cn(
              "inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-medium",
              step.status === "active" && "border-[var(--acc)] bg-[var(--accent-soft)] text-[var(--acc)]",
              step.status === "done" && "border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-2)]",
              step.status === "upcoming" && "border-[var(--border)] bg-transparent text-[var(--text-3)]",
            )}
          >
            <span
              className={cn(
                "inline-flex size-4 items-center justify-center rounded-full text-[10px] font-semibold",
                step.status === "active" && "bg-[var(--acc)] text-[var(--on-accent)]",
                step.status === "done" && "bg-[var(--green-soft)] text-[var(--green)]",
                step.status === "upcoming" && "bg-[var(--surface-3)] text-[var(--text-3)]",
              )}
            >
              {step.status === "done" ? <CheckIcon className="size-2.5" /> : idx + 1}
            </span>
            <span>{step.label}</span>
          </div>
        </React.Fragment>
      ))}
    </nav>
  );
}

/* ---------- 6. Splitter ---------- */

export interface SplitterProps {
  orientation?: "vertical" | "horizontal";
  label?: string;
  onResize: (delta: number) => void;
  className?: string;
}

/** Keyboard and pointer accessible pane resize splitter handle. */
function Splitter({ orientation = "vertical", label = "Resize panel", onResize, className }: SplitterProps) {
  const dragging = React.useRef(false);
  const lastPos = React.useRef(0);

  return (
    <div
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-orientation={orientation}
      data-slot="splitter"
      onPointerDown={(e) => {
        dragging.current = true;
        lastPos.current = orientation === "vertical" ? e.clientX : e.clientY;
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (!dragging.current) return;
        const next = orientation === "vertical" ? e.clientX : e.clientY;
        const delta = next - lastPos.current;
        if (delta !== 0) {
          lastPos.current = next;
          onResize(delta);
        }
      }}
      onPointerUp={(e) => {
        dragging.current = false;
        if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
      }}
      onKeyDown={(e) => {
        const step = e.shiftKey ? 24 : 8;
        if (orientation === "vertical" && e.key === "ArrowLeft") {
          e.preventDefault();
          onResize(-step);
        } else if (orientation === "vertical" && e.key === "ArrowRight") {
          e.preventDefault();
          onResize(step);
        } else if (orientation === "horizontal" && e.key === "ArrowUp") {
          e.preventDefault();
          onResize(-step);
        } else if (orientation === "horizontal" && e.key === "ArrowDown") {
          e.preventDefault();
          onResize(step);
        }
      }}
      className={cn(
        "flex shrink-0 items-center justify-center transition-colors outline-none hover:bg-[var(--accent-soft)] focus-visible:bg-[var(--acc)]",
        orientation === "vertical" ? "w-1.5 cursor-col-resize" : "h-1.5 cursor-row-resize",
        className,
      )}
    >
      <span className={cn("rounded-full bg-[var(--border-strong)]", orientation === "vertical" ? "h-6 w-0.5" : "h-0.5 w-6")} />
    </div>
  );
}

/* ---------- 7. TaskCard ---------- */

export type TaskStatus = "backlog" | "todo" | "in_progress" | "in_review" | "done" | "blocked";
export type TaskPriority = "urgent" | "high" | "medium" | "low";

export interface TaskCardProps {
  issueKey: string;
  title: string;
  status: TaskStatus;
  priority?: TaskPriority;
  assignee?: string;
  subtasksDone?: number;
  subtasksTotal?: number;
  onClick?: () => void;
  className?: string;
}

const STATUS_DOT_COLOR: Record<TaskStatus, string> = {
  backlog: "bg-[var(--status-backlog)]",
  todo: "bg-[var(--status-todo)]",
  in_progress: "bg-[var(--status-progress)]",
  in_review: "bg-[var(--status-review)]",
  done: "bg-[var(--status-done)]",
  blocked: "bg-[var(--status-blocked)]",
};

const STATUS_TEXT: Record<TaskStatus, string> = {
  backlog: "Backlog",
  todo: "Todo",
  in_progress: "In Progress",
  in_review: "In Review",
  done: "Done",
  blocked: "Blocked",
};

/** Compact issue/task card displaying status dot, key, title, priority badge, and subtask count. */
function TaskCard({ issueKey, title, status, priority, assignee, subtasksDone, subtasksTotal, onClick, className }: TaskCardProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-slot="task-card"
      className={cn(
        "flex w-full items-center gap-3 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3.5 py-2.5 text-left transition-colors hover:bg-[var(--surface-2)]",
        className,
      )}
    >
      <span className={cn("size-2.5 shrink-0 rounded-full", STATUS_DOT_COLOR[status])} title={STATUS_TEXT[status]} />
      <span className="shrink-0 font-mono text-xs text-[var(--text-3)]">{issueKey}</span>
      <span className="min-w-0 flex-1 truncate text-sm font-medium text-[var(--text)]">{title}</span>
      {subtasksTotal !== undefined && subtasksTotal > 0 && (
        <span className="shrink-0 font-mono text-xs text-[var(--text-3)]">
          {subtasksDone ?? 0}/{subtasksTotal}
        </span>
      )}
      {priority && (
        <Badge variant={priority === "urgent" ? "danger" : priority === "high" ? "warning" : "outline"} className="capitalize">
          {priority}
        </Badge>
      )}
      {assignee && <Badge variant="secondary">{assignee}</Badge>}
    </button>
  );
}

/* ---------- 8. RepositorySearch ---------- */

export interface RepositoryOption {
  id: string;
  fullName: string;
  defaultBranch: string;
  private?: boolean;
}

export interface RepositorySearchProps {
  repositories: readonly RepositoryOption[];
  selectedId?: string | null;
  onSelect: (repo: RepositoryOption) => void;
  placeholder?: string;
  className?: string;
}

/** Searchable GitHub repository selector used in project setup and onboarding. */
function RepositorySearch({ repositories, selectedId, onSelect, placeholder = "Search repositories…", className }: RepositorySearchProps) {
  const [query, setQuery] = React.useState("");
  const filtered = React.useMemo(() => repositories.filter((r) => r.fullName.toLowerCase().includes(query.trim().toLowerCase())), [repositories, query]);

  return (
    <div data-slot="repository-search" className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}>
      <div className="relative flex items-center border-b border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5">
        <SearchIcon className="pointer-events-none size-3.5 shrink-0 text-[var(--text-3)]" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={placeholder}
          aria-label={placeholder}
          className="h-7 min-w-0 flex-1 border-0 bg-transparent px-2 text-xs text-[var(--text)] outline-none placeholder:text-[var(--text-4)]"
        />
      </div>
      <div role="listbox" aria-label="Repositories" className="flex max-h-56 flex-col divide-y divide-[var(--divider)] overflow-y-auto">
        {filtered.length === 0 ? (
          <p className="m-0 px-3 py-4 text-center text-xs text-[var(--text-3)]">No matching repositories.</p>
        ) : (
          filtered.map((repo) => {
            const selected = repo.id === selectedId;
            return (
              <button
                key={repo.id}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => onSelect(repo)}
                className={cn(
                  "flex items-center gap-2.5 px-3 py-2 text-left text-xs transition-colors hover:bg-[var(--surface-2)]",
                  selected && "bg-[var(--accent-soft)]",
                )}
              >
                <FolderGit2Icon className="size-3.5 shrink-0 text-[var(--text-3)]" />
                <span className="min-w-0 flex-1 truncate font-mono text-[var(--text)]">{repo.fullName}</span>
                {repo.private && <LockIcon className="size-3 shrink-0 text-[var(--text-3)]" aria-label="Private repository" />}
                <Badge variant="outline" className="font-mono">
                  {repo.defaultBranch}
                </Badge>
                {selected && <CheckIcon className="size-3.5 shrink-0 text-[var(--acc)]" />}
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}

/* ---------- 9. Lightbox ---------- */

export interface LightboxProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title?: string;
  src?: string;
  alt?: string;
  children?: React.ReactNode;
}

/** Accessible full-screen media lightbox overlay with zoom toggle and Escape dismissal. */
function Lightbox({ open, onOpenChange, title = "Attachment preview", src, alt = "Attachment", children }: LightboxProps) {
  const [zoomed, setZoomed] = React.useState(false);

  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onOpenChange(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      data-slot="lightbox"
      className="fixed inset-0 z-50 flex flex-col bg-[var(--overlay)] backdrop-blur-xs"
      onClick={() => onOpenChange(false)}
    >
      <div
        className="flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface)] px-4 py-2.5 text-xs"
        onClick={(e) => e.stopPropagation()}
      >
        <span className="font-medium text-[var(--text)]">{title}</span>
        <div className="flex items-center gap-1.5">
          <Button type="button" size="sm" variant="ghost" onClick={() => setZoomed((z) => !z)}>
            {zoomed ? <Minimize2Icon className="size-3.5" /> : <Maximize2Icon className="size-3.5" />}
            {zoomed ? "Fit" : "100%"}
          </Button>
          <Button type="button" size="icon" variant="ghost" aria-label="Close lightbox" onClick={() => onOpenChange(false)}>
            <XIcon className="size-4" />
          </Button>
        </div>
      </div>

      <div className="flex flex-1 items-center justify-center overflow-auto p-6" onClick={(e) => e.stopPropagation()}>
        <div className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)] shadow-xl", zoomed ? "max-w-none" : "max-w-3xl")}>
          {src ? <img src={src} alt={alt} className="block max-h-[80vh] w-auto object-contain" /> : children}
        </div>
      </div>
    </div>
  );
}

export { SettingsRow, SwitchToggle, SegmentedControl, StrengthMeter, OnboardingStepper, Splitter, TaskCard, RepositorySearch, Lightbox };
