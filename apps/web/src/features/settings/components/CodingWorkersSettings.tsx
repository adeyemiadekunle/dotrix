import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useState } from "react";
import { modelName } from "@/lib/agent";
import { useOneAgentAcp } from "../../../core/features";
import { codingWorkers, codingWorkersSaved, type CodingWorkers } from "../../../data/account";
import { isLive } from "../../../data/live";
import { toast } from "../../../ui/toast";

type Draft = Record<string, { model: string; effort: string }>;

const draftOf = (data: CodingWorkers | undefined, project: boolean): Draft =>
  Object.fromEntries(
    (data?.workers ?? []).map((w) => [
      w.name,
      // A project shows only its own choice; the workspace's is the placeholder it falls back to.
      {
        model: (project ? (w.model !== w.workspace_model ? w.model : "") : w.model) ?? "",
        effort: (project ? (w.effort !== w.workspace_effort ? w.effort : "") : w.effort) ?? "",
      },
    ]),
  );

/** Kai's workers (explorer, tester, triage, reviewer): the model and effort level each runs on, for the workspace or
 *  one project over it. A session uses a worker's model only on its own provider, and pins what applies at its first
 *  turn. Owners and admins change it; everyone reads it. */
export function CodingWorkersSettings({ projectId, canEdit }: { projectId?: string; canEdit: boolean }) {
  const oneAgent = useOneAgentAcp();
  const [data, setData] = useState<CodingWorkers>();
  const [draft, setDraft] = useState<Draft>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const project = Boolean(projectId);

  useEffect(() => {
    if (!isLive()) return;
    let on = true;
    codingWorkers(projectId)
      .then((loaded) => on && (setData(loaded), setDraft(draftOf(loaded, project)), setError("")))
      .catch((e: unknown) => on && setError(e instanceof Error && e.message ? e.message : "It didn't load"));
    return () => {
      on = false;
    };
  }, [projectId, project]);

  const changed = JSON.stringify(draft) !== JSON.stringify(draftOf(data, project));
  const save = async () => {
    setBusy(true);
    try {
      const workers = Object.fromEntries(Object.entries(draft).map(([name, w]) => [name, { model: w.model || null, effort: w.effort || null }]));
      const saved = await codingWorkersSaved({ workers }, projectId);
      setData(saved);
      setDraft(draftOf(saved, project));
      toast(oneAgent ? "Workers saved" : "Kai's workers saved");
    } catch (e) {
      toast(`It didn't save: ${e instanceof Error && e.message ? e.message : "try again"}`, { kind: "err", ms: 7000 });
    } finally {
      setBusy(false);
    }
  };

  if (!isLive()) return null;
  const models = data?.models ?? [];
  const defaultModelLabel = oneAgent ? "Agent's model" : "Kai's model";
  return (
    <div className="sblock">
      <h2>{oneAgent ? "Workers" : "Kai's workers"}</h2>
      {error && <div className="alert danger">{error}</div>}
      {(data?.workers ?? []).map((w) => {
        const current = draft[w.name] ?? { model: "", effort: "" };
        const runsOn = current.model || (project ? w.workspace_model : null) || "";
        const levels = runsOn ? data?.efforts?.[runsOn]?.levels : undefined;
        const inherited = project ? (w.workspace_model ? modelName(w.workspace_model) : defaultModelLabel) : defaultModelLabel;
        const inheritedEffort = project && w.workspace_effort ? w.workspace_effort : "Default";
        return (
          <div key={w.name} className="env-worker" style={{ display: "grid", gap: 6, padding: "10px 0", borderTop: "1px solid var(--line)" }}>
            <div>
              <b style={{ textTransform: "capitalize" }}>{w.name}</b>
              {w.runs_commands && (
                <span className="badge" style={{ marginLeft: 6 }}>
                  Runs commands
                </span>
              )}
            </div>
            <div className="row" style={{ gap: 12, flexWrap: "wrap", alignItems: "center" }}>
              <label className="row faint" style={{ gap: 6, fontSize: 12.5 }}>
                <span>Model</span>
                <SelectField
                  aria-label={`${w.name} model`}
                  size="sm"
                  value={current.model}
                  disabled={!canEdit || busy}
                  onValueChange={(model) => setDraft({ ...draft, [w.name]: { ...current, model } })}
                  options={[{ value: "", label: inherited }, ...models.map((m) => ({ value: m, label: modelName(m) }))]}
                />
              </label>
              <label className="row faint" style={{ gap: 6, fontSize: 12.5 }}>
                <span>Effort</span>
                <SelectField
                  aria-label={`${w.name} effort`}
                  size="sm"
                  value={current.effort}
                  disabled={!canEdit || busy || (!levels?.length && !current.effort)}
                  onValueChange={(effort) => setDraft({ ...draft, [w.name]: { ...current, effort } })}
                  options={[
                    { value: "", label: inheritedEffort },
                    ...(levels ?? []).map((l) => ({ value: l.name, label: l.label })),
                    ...(current.effort && !levels?.some((l) => l.name === current.effort) ? [{ value: current.effort, label: current.effort }] : []),
                  ]}
                />
              </label>
            </div>
          </div>
        );
      })}
      {canEdit && (
        <div className="row" style={{ gap: 8, marginTop: 12 }}>
          <ActionButton className="btn btn-primary btn-sm" disabled={!changed || busy} onClick={save}>
            Save workers
          </ActionButton>
          {changed && (
            <ActionButton className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setDraft(draftOf(data, project))}>
              Discard
            </ActionButton>
          )}
        </div>
      )}
    </div>
  );
}
