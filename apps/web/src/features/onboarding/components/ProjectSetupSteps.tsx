import { SelectField } from "@dotrix/ui/components/select";
import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { errorMessage, type Schemas } from "@/lib/api";

import { Ic } from "../../../core/icons";
import { PROJECT_STARTS, projectStart, type ProjectStart } from "../../../core/projectSetup";
import { installGitHub } from "../../../data/account";

import type { Step } from "../types";
import { Head } from "./OnboardingChrome";

type MoveFn = (next: Step, id?: string, ws?: string, startingPoint?: ProjectStart | null) => void;

const VALID_KEY = /^[A-Z][A-Z0-9]{1,9}$/;

function deriveKey(raw: string): string {
  return raw
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .replace(/^[^A-Z]+/, "")
    .slice(0, 10);
}

export function ProjectStep({
  project,
  projectId,
  projects,
  addingProject,
  intention,
  onSelectIntent,
  choosableCount,
  workspace,
  workspaceId,
  workspacesSuccess,
  workspaceOptions,
  onSelectWorkspace,
  orgs,
  creatingTeam,
  setCreatingTeam,
  teamName,
  setTeamName,
  existingTeam,
  onUseExistingTeam,
  onCreateTeamWorkspace,
  busy,
  name,
  setName,
  keyValue,
  setKey,
  keyEdited,
  setKeyEdited,
  duplicateKey,
  description,
  setDescription,
  accessLevel,
  setAccessLevel,
  onCreate,
  onSelectExisting,
  onFinish,
  move,
}: {
  project?: Schemas["ProjectRead"];
  projectId: string;
  projects: UseQueryResult<Schemas["ProjectRead"][]>;
  addingProject: boolean;
  intention: ProjectStart;
  onSelectIntent: (id: ProjectStart) => void;
  choosableCount: number;
  workspace?: Schemas["WorkspaceWithRole"];
  workspaceId: string;
  workspacesSuccess: boolean;
  workspaceOptions: Schemas["WorkspaceWithRole"][];
  onSelectWorkspace: (id: string) => void;
  orgs: boolean;
  creatingTeam: boolean;
  setCreatingTeam: (creating: boolean) => void;
  teamName: string;
  setTeamName: (name: string) => void;
  existingTeam?: Schemas["WorkspaceWithRole"];
  onUseExistingTeam: (team: Schemas["WorkspaceWithRole"]) => void;
  onCreateTeamWorkspace: () => void;
  busy: boolean;
  name: string;
  setName: (value: string) => void;
  keyValue: string;
  setKey: (value: string) => void;
  keyEdited: boolean;
  setKeyEdited: (edited: boolean) => void;
  duplicateKey: boolean;
  description: string;
  setDescription: (value: string) => void;
  accessLevel: "workspace" | "restricted";
  setAccessLevel: (value: "workspace" | "restricted") => void;
  onCreate: () => void;
  onSelectExisting: (id: string) => void;
  onFinish: (saved?: Schemas["ProjectRead"]) => void;
  move: MoveFn;
}) {
  const keyInvalid = keyValue.length > 0 && !VALID_KEY.test(keyValue);
  return (
    <>
      <Head
        title={project ? `${project.name} is saved` : addingProject || !!projects.data?.length ? "Create a project" : "Create your first project"}
        sub={project ? project.description || undefined : undefined}
      />
      {projectId && projects.isLoading ? (
        <p role="status">Loading your saved project…</p>
      ) : project ? (
        <div className="onb2-acts">
          <button className="btn btn-primary onb2-btn" onClick={() => (intention === "idea" && !project.repo_url ? onFinish(project) : move("github"))}>
            Continue setup
          </button>
        </div>
      ) : (
        <form
          className="onb2-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy && !duplicateKey && workspace && projects.isSuccess && !creatingTeam) onCreate();
          }}
        >
          {projectId && <p role="alert">This saved project is unavailable. Choose an existing project or create one.</p>}
          <fieldset className="onb2-fields" disabled={busy}>
            <legend className="sr-only">Project setup</legend>
            <div className="onb2-choices">
              {PROJECT_STARTS.map((item) => (
                <label className={`onb2-choice ${intention === item.id ? "on" : ""}`} key={item.id}>
                  <input
                    type="radio"
                    name="project-start"
                    value={item.id}
                    aria-label={item.label}
                    checked={intention === item.id}
                    onChange={() => onSelectIntent(item.id)}
                  />
                  <span className="onb2-choice-i">
                    <Ic n={item.icon} s={18} />
                  </span>
                  <span className="onb2-choice-t">
                    <b>{item.label}</b>
                    <span>{item.description}</span>
                  </span>
                </label>
              ))}
            </div>
            {(choosableCount > 1 || addingProject) && (
              <div className="field">
                <span className="label">Workspace</span>
                <SelectField
                  aria-label="Workspace"
                  className="w-full onb2-input"
                  disabled={busy}
                  value={workspaceId}
                  onValueChange={onSelectWorkspace}
                  options={workspaceOptions.map((item) => ({ value: item.id, label: item.name }))}
                />
              </div>
            )}
            {workspaceId && workspacesSuccess && !workspace && <p role="alert">This workspace is unavailable. Select another workspace to continue.</p>}
            {addingProject &&
              orgs &&
              (creatingTeam ? (
                <div className="onb2-team">
                  <label className="field">
                    Team workspace name
                    <input
                      className="input onb2-input"
                      placeholder="e.g. Acme Engineering"
                      value={teamName}
                      onChange={(event) => setTeamName(event.target.value)}
                      maxLength={100}
                    />
                  </label>
                  {existingTeam && <p role="status">A team workspace with this name is already saved.</p>}
                  <div className="onb2-acts">
                    <button type="button" className="btn btn-ghost onb2-btn" onClick={() => setCreatingTeam(false)}>
                      Cancel
                    </button>
                    {existingTeam ? (
                      <button type="button" className="btn btn-secondary onb2-btn" onClick={() => onUseExistingTeam(existingTeam)}>
                        Use saved team workspace
                      </button>
                    ) : null}
                    <button type="button" className="btn btn-secondary onb2-btn" disabled={!teamName.trim() || !!existingTeam} onClick={onCreateTeamWorkspace}>
                      Create team workspace
                    </button>
                  </div>
                </div>
              ) : (
                <button type="button" className="link onb2-hint" onClick={() => setCreatingTeam(true)}>
                  Create a team workspace
                </button>
              ))}
            <label className="field">
              Project name
              <input
                className="input onb2-input"
                placeholder="e.g. Payments API"
                value={name}
                maxLength={100}
                autoFocus
                onChange={(event) => {
                  setName(event.target.value);
                  if (!keyEdited) setKey(deriveKey(event.target.value));
                }}
              />
            </label>
            <label className="field">
              Project key
              <input
                className={`input onb2-input mono ${keyInvalid ? "is-error" : ""}`}
                value={keyValue}
                aria-label="Project key"
                aria-invalid={keyInvalid || undefined}
                maxLength={10}
                onChange={(event) => {
                  setKeyEdited(true);
                  setKey(event.target.value.toUpperCase());
                }}
                placeholder="APP"
              />
              {keyInvalid ? (
                <span className="err" role="alert">
                  Start with a letter, 2–10 letters or numbers.
                </span>
              ) : (
                <span className="onb2-hint">Task prefix (e.g. {keyValue || "APP"}-1) · 2–10 characters</span>
              )}
            </label>
            {duplicateKey && <p role="alert">A project with this key is already saved. Continue setting it up below, or choose a different key.</p>}
            <label className="field">
              {intention === "new" ? "Project goal" : "Description (optional)"}
              <textarea
                className="textarea onb2-input"
                placeholder={intention === "new" ? "What are you building?" : "Brief summary"}
                required={intention === "new"}
                value={description}
                maxLength={500}
                rows={2}
                onChange={(event) => setDescription(event.target.value)}
              />
            </label>
            {workspace?.kind === "team" && (
              <div className="field">
                <span className="label">Who can see it</span>
                <SelectField
                  aria-label="Project access"
                  className="w-full onb2-input"
                  disabled={busy}
                  value={accessLevel}
                  onValueChange={(value) => setAccessLevel(value as "workspace" | "restricted")}
                  options={[
                    { value: "workspace", label: `Everyone in ${workspace.name}` },
                    { value: "restricted", label: "Only owners, admins and people added" },
                  ]}
                />
              </div>
            )}
          </fieldset>
          <div className="onb2-acts">
            <button
              className="btn btn-primary onb2-btn"
              disabled={
                busy ||
                creatingTeam ||
                (intention === "new" && !description.trim()) ||
                !workspace ||
                !projects.isSuccess ||
                duplicateKey ||
                !name.trim() ||
                !VALID_KEY.test(keyValue)
              }
              type="submit"
            >
              {busy ? "Creating project…" : "Create project"}
            </button>
          </div>
          {!!projects.data?.length && (
            <div className="field onb2-resume">
              <span className="label">Continue setting up an existing project</span>
              <SelectField
                aria-label="Continue setting up an existing project"
                className="w-full onb2-input"
                disabled={busy}
                value=""
                onValueChange={(value) => {
                  const saved = projects.data?.find((item) => item.id === value);
                  if (!saved) return;
                  const start = projectStart(saved.source);
                  onSelectExisting(saved.id);
                  if (start === "idea") onFinish(saved);
                  else move("github", saved.id, workspaceId, start);
                }}
                options={[{ value: "", label: "Choose a project" }, ...projects.data.map((item) => ({ value: item.id, label: item.name }))]}
              />
            </div>
          )}
        </form>
      )}
      {projects.isError && (
        <p role="alert">
          {errorMessage(projects.error)}{" "}
          <button className="link" onClick={() => void projects.refetch()}>
            Try again
          </button>
        </p>
      )}
    </>
  );
}

export function GithubStep({
  project,
  workspaceId,
  intention,
  github,
  repos,
  repoId,
  setRepo,
  busy,
  repositoryCreate,
  onRefreshRepos,
  onConnectRepo,
  onFinish,
  move,
}: {
  project?: Schemas["ProjectRead"];
  workspaceId: string;
  intention: ProjectStart;
  github: UseQueryResult<Schemas["GitHubStatus"]>;
  repos: UseQueryResult<Schemas["RepoOption"][]>;
  repoId: string;
  setRepo: (value: string) => void;
  busy: boolean;
  repositoryCreate: ReactNode;
  onRefreshRepos: () => void;
  onConnectRepo: () => void;
  onFinish: () => void;
  move: MoveFn;
}) {
  const hasInstallations = !!github.data?.installations.length;
  return (
    <>
      <Head
        title="Connect GitHub"
        sub={
          github.data?.configured && !hasInstallations
            ? `Install the GitHub App to grant repository access for ${project?.name ?? "your project"}.`
            : `Connect a repository to ${project?.name ?? "your project"}.`
        }
      />
      {github.isLoading && <p role="status">Checking GitHub…</p>}
      {github.isError && (
        <p role="alert">
          {errorMessage(github.error)}{" "}
          <button className="link" onClick={() => void github.refetch()}>
            Try again
          </button>
        </p>
      )}
      {github.data && !github.data.configured && <p className="onb2-hint">GitHub isn&apos;t set up on this server yet.</p>}
      {github.data?.configured && (
        <div className="onb2-fields">
          {!!repos.data?.length && (
            <div className="field">
              <span className="label">Repository</span>
              <SelectField
                aria-label="Repository"
                className="w-full onb2-input"
                value={repoId}
                onValueChange={setRepo}
                options={[
                  { value: "", label: "Select a repository" },
                  ...repos.data.map((repo) => ({
                    value: `${repo.installation_ref}:${repo.github_repo_id}`,
                    label: repo.full_name,
                  })),
                ]}
              />
            </div>
          )}
          {intention === "new" && repositoryCreate}
          {hasInstallations && (
            <button className="link onb2-hint" disabled={busy || repos.isFetching} onClick={onRefreshRepos}>
              Refresh repositories
            </button>
          )}
        </div>
      )}
      {repos.isError && (
        <p role="alert">
          {errorMessage(repos.error)}{" "}
          <button className="link" onClick={() => void repos.refetch()}>
            Try again
          </button>
        </p>
      )}
      {project?.repo_url && <p role="status">Connected: {project.repo_url}</p>}
      <div className="onb2-acts">
        {project?.repo_url ? (
          <button className="btn btn-primary onb2-btn" disabled={busy} onClick={onFinish}>
            Open project
          </button>
        ) : (
          <>
            <button className="btn btn-ghost onb2-btn" disabled={busy} onClick={onFinish} aria-label="Continue with documents only">
              Skip
            </button>
            {repoId ? (
              <button className="btn btn-primary onb2-btn" disabled={busy} onClick={onConnectRepo}>
                {busy ? "Connecting…" : "Use repository"}
              </button>
            ) : (
              github.data?.install_url && (
                <button
                  className="btn btn-primary onb2-btn"
                  disabled={busy}
                  onClick={() => {
                    move("github");
                    installGitHub(github.data as Schemas["GitHubStatus"], workspaceId, location.pathname + location.search);
                  }}
                >
                  <Ic n="github" s={16} />
                  Connect GitHub App
                </button>
              )
            )}
          </>
        )}
      </div>
    </>
  );
}
