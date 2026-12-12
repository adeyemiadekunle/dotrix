import { useEffect, useId, useState, type FormEvent } from "react";
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api";

type Memory = Schemas["ProjectMemoryRead"];

export function WorkspaceMemory({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const [open, setOpen] = useState(false);
  const titleId = useId();
  return (
    <section className="panel" aria-labelledby={titleId}>
      <div className="panel-h" style={open ? undefined : { borderBottom: 0 }}>
        <h2 id={titleId}>Workspace Memory</h2>
        <button type="button" className="btn btn-ghost btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Close" : "Manage"}
        </button>
      </div>
      {open && <MemoryEditor key={workspaceId + ":" + projectId} workspaceId={workspaceId} projectId={projectId} />}
    </section>
  );
}

function MemoryEditor({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const id = useId();
  const [memory, setMemory] = useState<Memory>();
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [saving, setSaving] = useState(false);
  const [load, setLoad] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    unwrap(
      api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/memory", {
        params: { path: { workspace_id: workspaceId, project_id: projectId } },
        signal: controller.signal,
      }),
    )
      .then((result) => {
        if (!controller.signal.aborted) {
          setMemory(result);
          setNote(result.note);
        }
      })
      .catch((problem: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(problem));
      });
    return () => controller.abort();
  }, [workspaceId, projectId, load]);

  async function save(value: string) {
    if (saving || !memory) return;
    const clean = value.trim();
    setSaving(true);
    setSaved("");
    setError("");
    try {
      await unwrap(
        api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/memory", {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
          body: { note: clean },
        }),
      );
      setMemory({ ...memory, note: clean });
      setNote(clean);
      setSaved(clean ? "Saved for future project chats." : "Forgot your note for future project chats.");
    } catch (problem) {
      setError(errorMessage(problem));
    } finally {
      setSaving(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void save(note);
  }

  return (
    <div className="panel-b">
      {error && <p role="alert">{error}</p>}
      {!memory ? (
        error ? (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setError("");
              setLoad(load + 1);
            }}
          >
            Try again
          </button>
        ) : (
          <p role="status">Loading memory…</p>
        )
      ) : (
        <form className="stack" onSubmit={submit}>
          <label htmlFor={id}>Your private project note</label>
          <span id={id + "-help"} className="muted">
            Used in your future Project Chats. Don’t include secrets.
          </span>
          <textarea
            id={id}
            className="input"
            aria-describedby={id + "-help"}
            rows={3}
            maxLength={1200}
            value={note}
            disabled={saving}
            onChange={(event) => {
              setNote(event.target.value);
              setSaved("");
            }}
          />
          <div className="row" style={{ gap: 8 }}>
            <button type="submit" className="btn btn-secondary btn-sm" disabled={saving || note.trim() === memory.note}>
              Save
            </button>
            {memory.note && (
              <button type="button" className="btn btn-ghost btn-sm" disabled={saving} onClick={() => void save("")}>
                Forget note
              </button>
            )}
          </div>
          {saved && (
            <span className="muted" role="status">
              {saved}
            </span>
          )}
          {memory.repository_fact && (
            <div className="muted">
              Repository evidence: {memory.repository_fact.package_manager} ({memory.repository_fact.lockfiles.join(", ")}) at{" "}
              {memory.repository_fact.commit_sha.slice(0, 8)}.
            </div>
          )}
        </form>
      )}
    </div>
  );
}
