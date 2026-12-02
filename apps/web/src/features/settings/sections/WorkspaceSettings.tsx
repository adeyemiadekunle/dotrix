import { ActionButton } from "@dotrix/ui/components/action-button";
import { Input as DesignInput } from "@dotrix/ui/components/input";
import { useState } from "react";

import { teams } from "../../../core/features";
import { WsLogo } from "../../../core/icons";
import { storageLine } from "../../../core/storage";
import { useApi, workspaceRenamed, workspaceStorage } from "../../../data/account";
import { isLive } from "../../../data/live";
import { D, mutate } from "../../../data/store";
import { toast } from "../../../ui/toast";
import { SRow, css, errText } from "../primitives";

function StorageUsage() {
  const live_ = isLive();
  const u = useApi(workspaceStorage);
  if (live_ && u.error) return <div className="hint">Storage usage didn't load.</div>;
  if (live_ && !u.data) return null;
  const line = live_ ? storageLine(u.data!.used_bytes, u.data!.limit_bytes) : storageLine(312_000_000, 1_000_000_000);
  return (
    <div className="sblock">
      <h2>Storage</h2>
      <div className="col" style={{ gap: 8, maxWidth: 440 }}>
        <div className="row" style={{ gap: 8 }}>
          <span className="grow">{line.text}</span>
          {!live_ && <span className="hint">Sample data</span>}
        </div>
        {line.ratio !== null && (
          <div
            className={`prog ${line.tone === "full" ? "red" : line.tone === "warn" ? "amber" : ""}`}
            style={css({ "--p": line.ratio, flex: "none", width: "100%" })}
            role="progressbar"
            aria-label="Storage used"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(line.ratio * 100)}
          >
            <i />
          </div>
        )}
        {line.note && (
          <span className="hint" style={{ color: "var(--red)" }}>
            {line.note}
          </span>
        )}
      </div>
    </div>
  );
}

export function Workspace() {
  const d = D();
  const [name, setName] = useState(d.ws.name);
  const [url, setUrl] = useState(d.ws.url);
  const saveWs = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return toast("Give the workspace a name", { kind: "err" });
    if (isLive()) {
      const was = d.ws.name;
      mutate(() => (d.ws.name = name.trim()));
      workspaceRenamed(name.trim())
        .then(() => toast("Workspace saved"))
        .catch((er: unknown) => {
          mutate(() => (d.ws.name = was));
          setName(was);
          toast(`The workspace didn't save: ${errText(er)}`, { kind: "err" });
        });
      return;
    }
    mutate(() => Object.assign(d.ws, { name: name.trim(), url: url.trim() }));
    toast("Workspace saved");
  };
  return (
    <>
      <form onSubmit={saveWs}>
        <div className="sblock" style={{ marginTop: 0 }}>
          <div className="row" style={{ gap: 14, marginBottom: 18 }}>
            <WsLogo w={d.ws} px={52} />
            <div>
              <div className="label" style={{ marginBottom: 6 }}>
                Workspace icon
              </div>
              <div className="swatches">
                {(
                  [
                    ["#2F2E2A", "Charcoal"],
                    ["#5A67D8", "Indigo"],
                    ["#3B82C4", "Blue"],
                    ["#23918A", "Teal"],
                    ["#C54B78", "Rose"],
                    ["#C48A1E", "Amber"],
                  ] as const
                ).map(([c, label]) => (
                  <ActionButton
                    key={c}
                    type="button"
                    className={`sw ${d.ws.c === c ? "on" : ""}`}
                    style={css({ "--c": c, width: 22, height: 22 })}
                    onClick={() => mutate(() => (d.ws.c = c))}
                    aria-label={`Workspace color: ${label}`}
                    aria-pressed={d.ws.c === c}
                  />
                ))}
              </div>
            </div>
          </div>
          <div className="col" style={{ gap: 14, maxWidth: 440 }}>
            <div className="field">
              <label className="label" htmlFor="ws-name">
                Workspace name
              </label>
              <DesignInput aria-label="Workspace name" className="input" id="ws-name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="field">
              <label className="label" htmlFor="ws-url">
                Workspace URL
              </label>
              <div className="row" style={{ gap: 0 }}>
                <span
                  className="input"
                  style={{
                    width: "auto",
                    background: "var(--surface-2)",
                    borderRight: 0,
                    borderRadius: "6px 0 0 6px",
                    display: "flex",
                    alignItems: "center",
                    color: "var(--text-2)",
                  }}
                >
                  dotrix.app/w/
                </span>
                <DesignInput
                  aria-label="Workspace URL"
                  className="input"
                  id="ws-url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  style={{ borderRadius: "0 6px 6px 0" }}
                  disabled={isLive()}
                />
              </div>
              <span className="hint">{isLive() ? "The address is fixed when the workspace is created." : "Changing the URL will break existing links."}</span>
            </div>
            <div>
              <ActionButton className="btn btn-primary" type="submit">
                Save changes
              </ActionButton>
            </div>
          </div>
        </div>
      </form>
      <StorageUsage />
      {d.ws.kind === "personal" && teams() && (
        <div className="sblock">
          <h2>Work with a team</h2>
          <SRow t="Create a Team workspace" d="Keep this workspace personal. Manage projects and assign tasks in a separate Team workspace.">
            {isLive() ? (
              <a className="btn btn-secondary" href="/onboarding?mode=project&team=1">
                Create Team workspace
              </a>
            ) : (
              <ActionButton className="btn btn-secondary" onClick={() => toast("Sample workspace setup is read-only")}>
                Create Team workspace
              </ActionButton>
            )}
          </SRow>
        </div>
      )}
      <div className="sblock">
        <h2 style={{ color: "var(--red)" }}>Danger zone</h2>
        <SRow t="Delete workspace" d="Permanently delete this workspace, its projects, tasks, documents, and files. This cannot be undone.">
          <ActionButton
            className="btn btn-danger-ghost"
            style={{ border: "1px solid color-mix(in srgb,var(--red) 35%,transparent)" }}
            data-agent-confirm="Deletes the workspace and all of its data"
            onClick={() => toast("Deleting a workspace isn't available yet", { kind: "info" })}
          >
            Delete workspace
          </ActionButton>
        </SRow>
      </div>
    </>
  );
}

/** An agent's contract in a real workspace: loaded from the API, saved as a new version. */
