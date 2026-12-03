import { APPROVAL_MODES, modelName, type ApprovalMode } from "@/lib/agent";
import { useCodingAvailability, useStartCoding, type CodingRun } from "@/lib/coding";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
import { useMemo, useState } from "react";

import { allowed, approvalModes, canManageIssues, defaultApproval } from "../../../core/can";
import { Ic } from "../../../core/icons";
import { isLive } from "../../../data/live";
import { D } from "../../../data/store";
import { useProjectTasks } from "../../../data/tasks";

/** Inline coding launcher rendered inside a project conversation so users can start Kai without leaving the thread. */
export function InlineCodingLauncher({
  workspaceId,
  projectId,
  threadId,
  onStarted,
}: {
  workspaceId: string | undefined;
  projectId: string;
  threadId: string | null;
  onStarted?: (run: CodingRun) => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [issueKey, setIssueKey] = useState("");
  const [where, setWhere] = useState<"cloud" | "local" | null>(null);
  const [approval, setApproval] = useState<ApprovalMode>(defaultApproval());
  const [chosenModel, setChosenModel] = useState<string | null>(null);

  const scope = useMemo(() => (workspaceId ? { workspaceId, projectId } : undefined), [workspaceId, projectId]);
  const avail = useCodingAvailability(open ? scope : undefined).data;
  const { tasks } = useProjectTasks(projectId);
  const codableTasks = tasks.filter((t) => t.status !== "done" && t.type !== "epic" && (canManageIssues() || t.assignee === D().me));

  const location = where ?? (avail && !avail.available && avail.local_available ? "local" : "cloud");
  const models = location === "cloud" ? (avail?.models ?? []) : [];
  const model = location === "cloud" ? ((chosenModel && models.includes(chosenModel) ? chosenModel : avail?.default_model) ?? models[0] ?? null) : null;
  const ready =
    isLive() && (location === "local" ? Boolean(avail?.local_available && (avail.local_tools ?? []).length > 0) : Boolean(avail?.available && model));
  const approvals = APPROVAL_MODES.filter(([v]) => approvalModes().includes(v));

  const start = useStartCoding(scope, issueKey, approval, location, null, model, "build", null);

  if (!allowed("agents:code") || !isLive()) return null;

  const submit = async () => {
    if (!ready || (!issueKey && !note.trim()) || start.isPending) return;
    const run = await start.mutateAsync({ note: note.trim() || null, threadId });
    setNote("");
    setIssueKey("");
    setOpen(false);
    onStarted?.(run);
  };

  if (!open) {
    return (
      <ActionButton className="btn btn-xs btn-secondary" onClick={() => setOpen(true)}>
        <Ic n="code" s={13} />
        Start Kai run
      </ActionButton>
    );
  }

  return (
    <div className="change embedded-coding-launcher" role="region" aria-label="Start Kai run">
      <div className="change-h">
        <Ic n="code" s={14} />
        <b style={{ fontWeight: 500 }}>Start Kai run in this conversation</b>
        <span className="sp" />
        <ActionButton className="ibtn ibtn-xs" aria-label="Close launcher" onClick={() => setOpen(false)}>
          <Ic n="x" s={13} />
        </ActionButton>
      </div>
      <div className="change-b" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <textarea
          className="textarea"
          rows={3}
          aria-label="What should Kai work on?"
          placeholder="Describe what Kai should build or fix…"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <SelectField
            size="sm"
            aria-label="Issue"
            value={issueKey}
            onValueChange={setIssueKey}
            options={[{ value: "", label: "Standalone task (no issue)" }, ...codableTasks.map((t) => ({ value: t.key, label: `${t.key} · ${t.title}` }))]}
          />
          {(avail?.local_available || avail?.local_runner) && (
            <SelectField
              size="sm"
              aria-label="Environment"
              value={location}
              onValueChange={(value) => setWhere(value as "cloud" | "local")}
              options={[
                { value: "cloud", label: "Cloud sandbox" },
                { value: "local", label: avail.local_runner ?? "Your computer" },
              ]}
            />
          )}
          {location === "cloud" && models.length > 0 && (
            <SelectField
              size="sm"
              aria-label="Model"
              value={model ?? ""}
              onValueChange={setChosenModel}
              options={models.map((m) => ({ value: m, label: modelName(m) }))}
            />
          )}
          <SelectField
            size="sm"
            aria-label="Approval mode"
            value={approval}
            onValueChange={(value) => setApproval(value as ApprovalMode)}
            options={approvals.map(([value, label]) => ({ value, label }))}
          />
        </div>
        {!ready && (avail?.reason || avail?.local_reason) && (
          <p className="faint" role="status" style={{ margin: 0, fontSize: 12.5 }}>
            {location === "local" ? avail?.local_reason : avail?.reason}
          </p>
        )}
      </div>
      <div className="change-f row" style={{ gap: 8 }}>
        <span className="sp" />
        <ActionButton className="btn btn-sm btn-ghost" disabled={start.isPending} onClick={() => setOpen(false)}>
          Cancel
        </ActionButton>
        <ActionButton className="btn btn-sm btn-primary" disabled={!ready || (!issueKey && !note.trim()) || start.isPending} onClick={() => void submit()}>
          <Ic n="play" s={12} />
          {start.isPending ? "Starting…" : "Run with Kai"}
        </ActionButton>
      </div>
    </div>
  );
}
