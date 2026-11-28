import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useState } from "react";
import { modelName } from "@/lib/agent";
import { codingWorkers, codingWorkersSaved, type CodingWorkers } from "../data/account";
import { isLive } from "../data/live";
import { toast } from "../ui/toast";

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
      toast("Kai's workers saved");
    } catch (e) {
      toast(`It didn't save: ${e instanceof Error && e.message ? e.message : "try again"}`, { kind: "err", ms: 7000 });
    } finally {
      setBusy(false);
    }
  };

  if (!isLive()) return null;
  const models = data?.models ?? [];
  return (
    <div className="sblock">
      <h2>Kai&apos;s workers</h2>
      <p className="faint" style={{ marginTop: 6 }}>
        The helpers Kai can hand part of a turn to, and what each runs on. A session uses a worker&apos;s model only when it&apos;s on the session&apos;s own
        provider, and its level only where the engine can send one; otherwise the worker runs as Kai does. New sessions use these; running ones keep theirs.
        {project ? " Anything left on the workspace's choice follows it." : ""}
      </p>
      {error && <div className="alert danger">{error}</div>}
      {(data?.workers ?? []).map((w) => {
        const current = draft[w.name] ?? { model: "", effort: "" };
        const runsOn = current.model || (project ? w.workspace_model : null) || "";
        const levels = runsOn ? data?.efforts?.[runsOn]?.levels : undefined;
        const inherited = project ? (w.workspace_model ? modelName(w.workspace_model) : "Kai's model") : "Kai's model";
        const inheritedEffort = project && w.workspace_effort ? w.workspace_effort : "Its model's own";
        return (
          <div key={w.name} className="env-worker" style={{ display: "grid", gap: 6, padding: "10px 0", borderTop: "1px solid var(--line)" }}>
            <div>
              <b style={{ textTransform: "capitalize" }}>{w.name}</b>
              {w.runs_commands && (
                <span className="badge" style={{ marginLeft: 6 }}>
                  Runs commands
                </span>
              )}
              <div className="faint" style={{ fontSize: 12.5 }}>
                {w.description}
              </div>
            </div>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <SelectField
                aria-label={`${w.name} model`}
                size="sm"
                value={current.model}
                disabled={!canEdit || busy}
                onValueChange={(model) => setDraft({ ...draft, [w.name]: { ...current, model } })}
                options={[{ value: "", label: inherited }, ...models.map((m) => ({ value: m, label: modelName(m) }))]}
              />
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
