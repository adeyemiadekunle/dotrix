import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useRef, useState } from "react";
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api";

const FALLBACK_TEMPLATES: Schemas["RepoTemplateRead"][] = [
  { id: "blank", label: "Blank repository", summary: "Only GitHub's initial README.", stack: [], verify_commands: [] },
  {
    id: "web-ts",
    label: "Web app (TypeScript + React + Vite)",
    summary: "React 19, Vite, TypeScript, Vitest, and CI with a passing smoke test.",
    stack: ["TypeScript", "React", "Vite", "Vitest"],
    verify_commands: ["npm run typecheck", "npm test", "npm run build"],
  },
  {
    id: "python-api",
    label: "Python API (FastAPI + uv)",
    summary: "FastAPI service managed with uv, Ruff, Pytest, health endpoint, and CI.",
    stack: ["Python", "FastAPI", "uv", "Pytest", "Ruff"],
    verify_commands: ["uv run ruff check .", "uv run pytest -q"],
  },
  {
    id: "fullstack",
    label: "Full-stack (FastAPI + React/TypeScript)",
    summary: "Monorepo with apps/api (FastAPI + uv) and apps/web (React + Vite) plus CI.",
    stack: ["Python", "FastAPI", "TypeScript", "React", "Vite"],
    verify_commands: [],
  },
  {
    id: "python-cli",
    label: "Python CLI / package (uv + Typer)",
    summary: "Typed CLI package with Typer, Ruff, Pytest, and CI.",
    stack: ["Python", "Typer", "uv", "Pytest", "Ruff"],
    verify_commands: ["uv run ruff check .", "uv run pytest -q"],
  },
];

/** Creation is separate from attachment: even a recovered repository needs an explicit selection. */
export function RepositoryCreate({
  workspaceId,
  installations,
  repositories,
  refresh,
  onCreated,
}: {
  workspaceId: string;
  installations: Schemas["InstallationRead"][];
  repositories: Schemas["RepoOption"][];
  refresh: () => Promise<void>;
  onCreated: (repo: Schemas["RepoOption"]) => void;
}) {
  const organisations = installations.filter((item) => item.account_type === "Organization" && !item.suspended);
  const [owner, setOwner] = useState("");
  const [name, setName] = useState("");
  const [privateRepo, setPrivate] = useState(true);
  const [description, setDescription] = useState("");
  const [template, setTemplate] = useState<Schemas["RepoCreate"]["template"]>("blank");
  const [templates, setTemplates] = useState<Schemas["RepoTemplateRead"][]>(FALLBACK_TEMPLATES);
  const [stage, setStage] = useState<"edit" | "confirm" | "uncertain" | "created">("edit");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);

  useEffect(() => {
    let active = true;
    void unwrap(api.GET("/v1/workspaces/{workspace_id}/github/templates", { params: { path: { workspace_id: workspaceId } } }))
      .then((rows) => {
        if (active && rows.length) setTemplates(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [workspaceId]);

  const selectedTemplate = templates.find((item) => item.id === template) ?? templates[0];
  const installation = organisations.find((item) => item.id === owner);
  const fullName = installation ? `${installation.account_login}/${name.trim()}` : "";
  const existing = repositories.find((repo) => repo.full_name.toLowerCase() === fullName.toLowerCase());
  const create = async () => {
    if (sending.current || stage !== "confirm" || !installation || existing) return;
    sending.current = true;
    setBusy(true);
    setError("");
    try {
      const repo = await unwrap(
        api.POST("/v1/workspaces/{workspace_id}/github/repos", {
          params: { path: { workspace_id: workspaceId } },
          body: {
            installation_ref: installation.id,
            name: name.trim(),
            private: privateRepo,
            description: description.trim(),
            template,
          },
        }),
      );
      setStage("created");
      onCreated(repo);
    } catch (cause) {
      // GitHub may have accepted a request whose response was lost. Never retry it automatically.
      setStage("uncertain");
      setError(errorMessage(cause));
      await refresh().catch(() => undefined);
    } finally {
      sending.current = false;
      setBusy(false);
    }
  };
  return (
    <section aria-label="Create repository" className="onb2-fields">
      {organisations.length === 0 ? (
        <p className="onb2-hint">
          Need a new repository?{" "}
          <a className="link" href="https://github.com/new" target="_blank" rel="noreferrer">
            Create one on GitHub
          </a>{" "}
          with a README, grant the GitHub App access, then refresh.
        </p>
      ) : (
        <>
          <p className="onb2-hint">
            Create in a connected GitHub organisation, or{" "}
            <a className="link" href="https://github.com/new" target="_blank" rel="noreferrer">
              create a personal repository on GitHub
            </a>
            .
          </p>
          <fieldset disabled={busy || stage !== "edit"} style={{ border: 0, padding: 0, margin: 0 }}>
            <legend>Create in a GitHub organisation</legend>
            <div className="field">
              <span className="label">Repository owner</span>
              <SelectField
                aria-label="Repository owner"
                className="w-full"
                disabled={busy || stage !== "edit"}
                value={owner}
                onValueChange={setOwner}
                options={[{ value: "", label: "Choose an organisation" }, ...organisations.map((item) => ({ value: item.id, label: item.account_login }))]}
              />
            </div>
            <label className="field">
              Repository name
              <input className="input" value={name} maxLength={100} onChange={(event) => setName(event.target.value)} />
            </label>
            <div className="field">
              <span className="label">Repository visibility</span>
              <SelectField
                aria-label="Repository visibility"
                className="w-full"
                disabled={busy || stage !== "edit"}
                value={privateRepo ? "private" : "public"}
                onValueChange={(value) => setPrivate(value === "private")}
                options={[
                  { value: "private", label: "Private" },
                  { value: "public", label: "Public" },
                ]}
              />
            </div>
            <div className="field">
              <span className="label">Starter template</span>
              <SelectField
                aria-label="Starter template"
                className="w-full"
                disabled={busy || stage !== "edit"}
                value={template ?? "blank"}
                onValueChange={(value) => setTemplate(value as Schemas["RepoCreate"]["template"])}
                options={templates.map((item) => ({ value: item.id, label: item.label }))}
              />
            </div>
            <label className="field">
              Repository description (optional)
              <input className="input" value={description} maxLength={350} onChange={(event) => setDescription(event.target.value)} />
            </label>
          </fieldset>
          {stage === "edit" && (
            <button
              className="btn btn-secondary"
              disabled={!installation || !/^[A-Za-z0-9._-]+$/.test(name.trim()) || !!existing}
              onClick={() => setStage("confirm")}
            >
              Review repository
            </button>
          )}
          {stage === "confirm" && (
            <>
              <p>
                Create <strong>{fullName}</strong> ({privateRepo ? "private" : "public"}, {selectedTemplate?.label ?? "Blank repository"})?
              </p>
              <button className="btn btn-primary" disabled={busy || !installation || !!existing} onClick={() => void create()}>
                {busy ? "Creating repository…" : "Confirm creation"}
              </button>
              <button className="btn btn-ghost" disabled={busy} onClick={() => setStage("edit")}>
                Cancel creation
              </button>
            </>
          )}
          {stage === "uncertain" && (
            <>
              <p role="alert">
                {error} Creation was not confirmed. Check {fullName} on GitHub and refresh before retrying.
              </p>
              <button
                className="btn btn-secondary"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await refresh();
                    setStage("edit");
                    setError("");
                  } catch (cause) {
                    setError(errorMessage(cause));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Check available repositories
              </button>
            </>
          )}
          {existing && <p role="status">{existing.full_name} already exists — select it above.</p>}
          {stage === "created" && <p role="status">Repository created. Choose Use repository to connect it.</p>}
        </>
      )}
    </section>
  );
}
