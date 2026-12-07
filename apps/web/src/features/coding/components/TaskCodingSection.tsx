import { useCodingRuns } from "@/lib/coding";
import { closeDrawer } from "../../../core/actions";
import { startCoding } from "../../../core/agents";
import { allowed, canManageIssues } from "../../../core/can";
import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { go } from "../../../core/nav";
import { CODING_AGENT } from "../../../core/team";
import { ago } from "../../../core/utils";
import { isLive, live } from "../../../data/live";
import { D, S, toolName } from "../../../data/store";
import type { CodingSession, Task } from "../../../data/types";
import { Av } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";
import { SharedCodingOutcomes } from "./SharedCodingOutcomes";

/** Leave the issue for Codes: the drawer closes so the session is in view at once. */
function openInCoding(search: string) {
  closeDrawer();
  go("codes", {}, { search });
}

export function CodingSection({ t }: { t: Task }) {
  const oneAgent = useOneAgentAcp();
  const scope = isLive() && live.ws ? { workspaceId: live.ws.id, projectId: t.project } : undefined;
  const runs = useCodingRuns(scope, isLive() ? t.key : null);
  const sessions = isLive()
    ? (runs.data ?? []).map((r): CodingSession => ({
        id: r.id,
        project: r.project_id,
        task: t.id,
        tool: r.agent,
        status: r.status,
        by: r.requested_by_id ?? "",
        at: Date.parse(r.created_at),
        turns: [{ at: Date.parse(r.created_at), ask: r.brief, summary: r.summary ?? undefined, events: [] }],
        pr: r.pr_url ? { url: r.pr_url, number: r.pr_number ?? 0, state: (r.pr_state ?? "open") as "open" | "merged" | "closed" } : undefined,
      }))
    : D().coding.filter((c) => c.task === t.id);
  const latest = sessions[0];
  const canStart = !isLive() || (allowed("agents:code") && (canManageIssues() || t.assignee === D().me) && t.status !== "done" && t.type !== "epic");
  const start = () => {
    S.ui.pop = null;
    if (isLive()) {
      closeDrawer();
      go(
        "project",
        { id: D().projects.find((project) => project.id === t.project)?.key ?? t.key.split("-")[0] },
        {
          search: new URLSearchParams({ mode: "build", q: `Work on issue ${t.key}` }).toString(),
        },
      );
      return;
    }
    if (!startCoding(t, "fx")) return;
    toast(`${CODING_AGENT.name} will start once someone approves`, { action: "Open Code", onAction: () => openInCoding("") });
  };
  const label: Record<string, [string, string]> = {
    awaiting_approval: ["Waiting for approval", "amber"],
    queued: ["Queued", ""],
    running: ["Coding", "accent"],
    changes_ready: ["Changes ready", "amber"],
    pr_opened: ["PR opened", "green"],
    draft_ready: ["Draft ready", "green"],
    no_changes: ["No changes", ""],
    failed: ["Failed", "red"],
    recovery_required: ["Needs recovery", "amber"],
    stopped: ["Stopped", ""],
    rejected: ["Rejected", "red"],
  };
  return (
    <div className="dsec">
      <div className="dsec-h">
        <h3>Coding</h3>
        {sessions.length > 0 && <span className="cnt">{sessions.length}</span>}
        <div className="acts">
          {canStart && (
            <button className="btn btn-sm btn-ghost" onClick={start}>
              <Ic n="bot" s={13} />
              {oneAgent ? "Ask Agent to build" : "Ask Nova to build"}
            </button>
          )}
        </div>
      </div>
      {latest ? (
        <div className="panel" style={{ padding: "10px 12px" }}>
          <div className="row" style={{ gap: 8 }}>
            <Av id={`agent:${latest.tool}`} cls="sm" tip={false} />
            <b style={{ fontWeight: 500, fontSize: 13 }}>{toolName(latest.tool)}</b>
            <span className={`badge ${label[latest.status]![1]}`}>{label[latest.status]![0]}</span>
            <span className="sp" />
            <span className="faint" style={{ fontSize: 11.5 }}>
              {ago(latest.at)}
            </span>
          </div>
          {latest.turns.at(-1)?.summary && (
            <p className="muted" style={{ margin: "8px 0 0", fontSize: 12.5 }}>
              {latest.turns.at(-1)!.summary}
            </p>
          )}
          <div className="row" style={{ gap: 6, marginTop: 8, flexWrap: "wrap" }}>
            {latest.pr && (
              <a className="btn btn-sm btn-secondary" href={latest.pr.url} target="_blank" rel="noreferrer">
                <Ic n="git-pull-request" s={13} />
                PR #{latest.pr.number} · {latest.pr.state}
              </a>
            )}
            <button className="btn btn-sm btn-ghost" onClick={() => openInCoding(`session=${latest.id}&from=issue`)}>
              <Ic n="arrow-up-right" s={13} />
              Open the session
            </button>
          </div>
        </div>
      ) : null}
      <SharedCodingOutcomes scope={scope} issueKey={t.key} />
    </div>
  );
}
