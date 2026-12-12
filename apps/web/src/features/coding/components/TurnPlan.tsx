import { useMemo, useState } from "react";

import { oneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { extractTurnPlan, turnPlanProgress, type TurnPlanEvent } from "../../../core/turnPlan";

/** Live task checklist emitted by Kai during a coding turn (collapsible; open by default while running). */
export function TurnPlan({ events, running }: { events: readonly TurnPlanEvent[]; running: boolean }) {
  const items = useMemo(() => extractTurnPlan(events), [events]);
  const [toggled, setToggled] = useState<boolean | null>(null);
  if (!items.length) return null;

  const { completed, active, total } = turnPlanProgress(items);
  const open = toggled ?? running;
  const working = running && (Boolean(active) || completed < total);

  return (
    <section className="turn-plan" aria-label={oneAgentAcp() ? "Agent's task plan" : "Kai's task plan"}>
      <button type="button" className="turn-plan-head" aria-expanded={open} onClick={() => setToggled(!open)}>
        <Ic n={open ? "chevron-down" : "chevron-right"} s={13} />
        <Ic n={working ? "spinner-gap" : "list-checks"} cls={working ? "animate-spin" : undefined} s={14} />
        <span className="turn-plan-title">Plan</span>
        <span className="faint">
          {completed}/{total} done{!open && working && active ? ` · ${active.title}` : ""}
        </span>
      </button>
      {open && (
        <ol className="turn-plan-list">
          {items.map((item, index) => {
            const isActive = item.status === "in_progress";
            const isDone = item.status === "completed";
            return (
              <li key={index} className={`turn-plan-item${isDone ? " is-done" : isActive ? " is-active" : ""}`}>
                <Ic
                  n={isDone ? "check-circle" : isActive ? (running ? "spinner-gap" : "clock") : "circle"}
                  cls={isActive && running ? "animate-spin" : undefined}
                  s={13}
                />
                <span>{item.title}</span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
