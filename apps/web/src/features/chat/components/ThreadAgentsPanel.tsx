import type { Schemas } from "@dotrix/api-client";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Popover, PopoverPopup, PopoverTrigger } from "@dotrix/ui/components/chat/ui/popover";
import { useState } from "react";

import { Ic } from "../../../core/icons";
import { AGENTS, CODING_AGENT } from "../../../core/team";
import { useAgents } from "../../../data/lists";
import { Face } from "../../../ui/face";

export type ThreadRun = Schemas["UnifiedRunSummary"];
type Activity = Schemas["UnifiedConversationRunsRead"];

const WORKING = new Set(["queued", "running", "waiting_children"]);
const STATUS: Record<ThreadRun["status"], string> = {
  queued: "Queued",
  running: "Working",
  waiting_children: "Waiting on specialists",
  waiting_for_approval: "Approval needed",
  succeeded: "Finished",
  failed: "Didn’t finish",
  cancelled: "Stopped",
  recovery_required: "Recovery needed",
};

const ESCALATION: Record<NonNullable<ThreadRun["escalation"]>, string> = {
  "approval.required": "Approval needed",
  ready_for_review: "Ready for review",
  recovery_required: "Recovery needed",
  "check.failed": "Check failed",
  "question.asked": "Question for you",
};

/** Keep previous Kai turns out of the live list once the same session has moved on. */
export function threadAgentGroups(activity?: Activity) {
  const runs = new Map<string, ThreadRun>();
  for (const run of activity?.runs ?? []) runs.set(run.session_id ?? run.run_id, run);
  const attention = (activity?.active_escalations ?? []).filter((run) => !run.redacted);
  const needs = new Set(attention.map((run) => run.run_id));
  const visible = [...runs.values()].reverse().filter((run) => !run.redacted && !needs.has(run.run_id));
  return {
    attention,
    working: visible.filter((run) => WORKING.has(run.status)),
    recent: visible.filter((run) => !WORKING.has(run.status)).slice(0, 5),
  };
}

export function threadRunAnchor(runId: string) {
  return `chat-run-${runId}`;
}
export function threadCodingAnchor(sessionId: string) {
  return `chat-coding-${sessionId}`;
}

export function ThreadAgentsPanel({
  activity,
  loading,
  failed,
  onRetry,
  onSelect,
}: {
  activity?: Activity;
  loading: boolean;
  failed: boolean;
  onRetry: () => void;
  onSelect: (run: ThreadRun) => void;
}) {
  const [open, setOpen] = useState(false);
  const { items: roster } = useAgents();
  const { attention, working, recent } = threadAgentGroups(activity);
  const lead = roster.find((agent) => agent.handle === "auto" || agent.handle === "project-manager");
  const nameOf = (run: ThreadRun) => {
    if (run.executor_kind === "coding" || run.agent === "kai") return CODING_AGENT.name;
    if (["nova", "auto", "project-manager", "pm"].includes(run.agent)) return lead?.name ?? "Nova";
    return (roster.find((agent) => agent.handle === run.agent) ?? AGENTS.find((agent) => agent.handle === run.agent))?.name ?? "Specialist";
  };
  const renderRows = (title: string, list: ThreadRun[], needs = false) =>
    list.length ? (
      <section className="thread-agents-group" aria-label={title}>
        <h3>{title}</h3>
        {list.map((run) => {
          const name = nameOf(run);
          const status = needs && run.escalation ? ESCALATION[run.escalation] : STATUS[run.status];
          return (
            <button
              type="button"
              key={run.run_id}
              className="thread-agent-row"
              onClick={() => {
                setOpen(false);
                onSelect(run);
              }}
            >
              <span>
                <strong>{name}</strong> <span className="muted">· {status}</span>
                {(run.title || run.issue_key) && <span className="thread-agent-title">{run.title ?? run.issue_key}</span>}
              </span>
              <Ic n="arrow-right" s={14} />
            </button>
          );
        })}
      </section>
    ) : null;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger render={<ActionButton className="btn btn-xs btn-ghost thread-agents-trigger" />} aria-label="Agents in this thread">
        <Face c={lead?.c ?? "#E0A92E"} size={18} mood="idle" />
        <span className="thread-agents-label">Agents</span>
        {attention.length > 0 && (
          <span className="pill" data-testid="unified-escalation-badge">
            <span aria-hidden="true">{attention.length}</span>
            <span className="sr-only">{attention.length === 1 ? "1 needs attention" : `${attention.length} need attention`}</span>
          </span>
        )}
      </PopoverTrigger>
      <PopoverPopup aria-label="Agents in this thread" align="end" sideOffset={8} collisionPadding={12} className="thread-agents-popup">
        <h2>Agents in this thread</h2>
        <p className="muted">{lead?.name ?? "Nova"} coordinates work here. Select an item to see it in Chat.</p>
        {loading && (
          <p className="muted" role="status">
            Loading thread activity…
          </p>
        )}
        {failed && (
          <div className="row" role="alert">
            Couldn’t refresh agent activity.
            <ActionButton className="btn btn-xs btn-ghost" onClick={onRetry}>
              Retry
            </ActionButton>
          </div>
        )}
        {renderRows("Needs attention", attention, true)}
        {renderRows("Working and queued", working)}
        {renderRows("Recent activity", recent)}
        {!loading && !failed && !attention.length && !working.length && !recent.length && <p className="muted">No agent work in this thread yet.</p>}
      </PopoverPopup>
    </Popover>
  );
}
