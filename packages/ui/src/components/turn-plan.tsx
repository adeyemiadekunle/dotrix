"use client";

import * as React from "react";
import { AlertCircleIcon, CheckCircle2Icon, ChevronDownIcon, ChevronRightIcon, CircleIcon, ClockIcon, ListChecksIcon, Loader2Icon } from "lucide-react";

import { cn } from "@dotrix/ui/lib/utils";

export type TurnPlanStepStatus = "pending" | "in_progress" | "completed" | "failed";

export interface TurnPlanStep {
  title: string;
  status: TurnPlanStepStatus;
}

export interface TurnPlanProps {
  /** Ordered execution plan steps emitted during an agent turn. */
  steps: readonly TurnPlanStep[];
  /** True while the turn is actively executing (controls header & active step spinners). */
  running?: boolean;
  /** Accessible landmark label. */
  ariaLabel?: string;
  className?: string;
}

/**
 * Collapsible Agent execution plan checklist showing live step progression
 * across pending, active, completed, and failed states.
 */
function TurnPlan({ steps, running = false, ariaLabel = "Agent task plan", className }: TurnPlanProps) {
  const [toggled, setToggled] = React.useState<boolean | null>(null);
  if (!steps.length) return null;

  const completed = steps.filter((s) => s.status === "completed").length;
  const active = steps.find((s) => s.status === "in_progress") ?? null;
  const open = toggled ?? running;
  const working = running && (Boolean(active) || completed < steps.length);

  return (
    <section
      data-slot="turn-plan"
      aria-label={ariaLabel}
      className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface-2)]", className)}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setToggled(!open)}
        className="flex w-full cursor-pointer items-center gap-2 px-3 py-2 text-left text-xs text-[var(--text)] hover:bg-[var(--surface-3)]"
      >
        {open ? (
          <ChevronDownIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
        ) : (
          <ChevronRightIcon className="size-3.5 shrink-0 text-[var(--text-3)]" />
        )}
        {working ? (
          <Loader2Icon className="size-3.5 shrink-0 animate-spin text-[var(--acc)] motion-reduce:animate-none" />
        ) : (
          <ListChecksIcon className="size-3.5 shrink-0 text-[var(--text-2)]" />
        )}
        <span className="font-semibold">Plan</span>
        <span className="truncate text-[var(--text-3)]">
          {completed}/{steps.length} done{!open && working && active ? ` · ${active.title}` : ""}
        </span>
      </button>

      {open && (
        <ol className="m-0 flex list-none flex-col gap-1.5 border-t border-[var(--border)] px-3 py-2.5 pl-7">
          {steps.map((step, index) => {
            const isDone = step.status === "completed";
            const isActive = step.status === "in_progress";
            const isFailed = step.status === "failed";
            return (
              <li
                key={index}
                className={cn(
                  "flex items-start gap-2 text-xs leading-relaxed",
                  isDone && "text-[var(--text-3)] line-through opacity-80",
                  isActive && "font-medium text-[var(--text)]",
                  isFailed && "font-medium text-[var(--red)]",
                  !isDone && !isActive && !isFailed && "text-[var(--text-2)]",
                )}
              >
                <span className="mt-0.5 shrink-0">
                  {isDone ? (
                    <CheckCircle2Icon className="size-3.5 text-[var(--green)]" />
                  ) : isFailed ? (
                    <AlertCircleIcon className="size-3.5 text-[var(--red)]" />
                  ) : isActive ? (
                    running ? (
                      <Loader2Icon className="size-3.5 animate-spin text-[var(--acc)] motion-reduce:animate-none" />
                    ) : (
                      <ClockIcon className="size-3.5 text-[var(--amber)]" />
                    )
                  ) : (
                    <CircleIcon className="size-3.5 text-[var(--text-4)]" />
                  )}
                </span>
                <span>{step.title}</span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export { TurnPlan };
