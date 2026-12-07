import { SelectField } from "@dotrix/ui/components/select";
import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { errorMessage, type Schemas } from "@/lib/api";

import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { PROJECT_STARTS, projectDiscussionHref, projectImplementationHref, projectStart, type ProjectStart } from "../../../core/projectSetup";
import { installGitHub, type myModels } from "../../../data/account";
import { ProjectReadiness } from "../../../views/ProjectReadiness";

import type { Step } from "../types";
import { Head } from "./OnboardingChrome";

type MoveFn = (next: Step, id?: string, ws?: string, startingPoint?: ProjectStart | null) => void;

export function StartStep({
  busy,
  intention,
  onSelectIntent,
  choosableCount,
  addingProject,
  workspaceId,
  workspace,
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
  onContinue,
}: {
  busy: boolean;
  intention: ProjectStart | null;
  onSelectIntent: (id: ProjectStart) => void;
  choosableCount: number;
  addingProject: boolean;
  workspaceId: string;
  workspace?: Schemas["WorkspaceWithRole"];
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
  onContinue: () => void;
}) {
  return (
    <form
      className="onb2-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (intention && workspace) onContinue();
      }}
    >
      <Head title="How do you want to start?" />
      <fieldset className="onb2-fields" disabled={busy}>
        <legend className="sr-only">Starting point</legend>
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
                <input className="input onb2-input" value={teamName} onChange={(event) => setTeamName(event.target.value)} maxLength={100} />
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
      </fieldset>
      <div className="onb2-acts">
        <button className="btn btn-primary onb2-btn" type="submit" disabled={busy || !intention || !workspace || creatingTeam}>
          Continue
        </button>
      </div>
    </form>
  );
}

export function ProjectStep({
  project,
  projectId,
  projects,
  addingProject,
  intention,
  workspace,
  workspaceId,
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
  move,
}: {
  project?: Schemas["ProjectRead"];
  projectId: string;
  projects: UseQueryResult<Schemas["ProjectRead"][]>;
  addingProject: boolean;
  intention: ProjectStart | null;
  workspace?: Schemas["WorkspaceWithRole"];
  workspaceId: string;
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
  move: MoveFn;
}) {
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
          <button className="btn btn-primary onb2-btn" onClick={() => move(intention === "idea" && !project.repo_url ? "model" : "github")}>
            Continue setup
          </button>
        </div>
      ) : (
        <form
          className="onb2-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy && !duplicateKey && workspace && projects.isSuccess && intention) onCreate();
          }}
        >
          {projectId && <p role="alert">This saved project is unavailable. Choose an existing project or create one.</p>}
          <fieldset className="onb2-fields" disabled={busy}>
            <label className="field">
              Project name
              <input
                className="input onb2-input"
                value={name}
                maxLength={100}
                autoFocus
                onChange={(event) => {
                  setName(event.target.value);
                  if (!keyEdited)
                    setKey(
                      event.target.value
                        .toUpperCase()
                        .replace(/[^A-Z0-9]/g, "")
                        .slice(0, 10),
                    );
                }}
              />
            </label>
            <label className="field">
              Project key
              <input
                className="input onb2-input mono"
                value={keyValue}
                aria-label="Project key"
                maxLength={10}
                onChange={(event) => {
                  setKeyEdited(true);
                  setKey(event.target.value.toUpperCase());
                }}
                placeholder="APP"
              />
              <span className="onb2-hint">Task prefix (e.g. {keyValue || "APP"}-1) · 2–10 characters</span>
            </label>
            {duplicateKey && <p role="alert">A project with this key is already saved. Continue setting it up below, or choose a different key.</p>}
            <label className="field">
              {intention === "new" ? "Project goal" : "Description (optional)"}
              <textarea
                className="textarea onb2-input"
                required={intention === "new"}
                value={description}
                maxLength={500}
                rows={3}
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
                !intention ||
                (intention === "new" && !description.trim()) ||
                !workspace ||
                !projects.isSuccess ||
                duplicateKey ||
                !name.trim() ||
                !/^[A-Z][A-Z0-9]{1,9}$/.test(keyValue)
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
                  move(start === "idea" ? "model" : "github", saved.id, workspaceId, start);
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
  github,
  repos,
  repoId,
  setRepo,
  busy,
  repositoryCreate,
  onRefreshRepos,
  onConnectRepo,
  move,
}: {
  project?: Schemas["ProjectRead"];
  workspaceId: string;
  github: UseQueryResult<Schemas["GitHubStatus"]>;
  repos: UseQueryResult<Schemas["RepoOption"][]>;
  repoId: string;
  setRepo: (value: string) => void;
  busy: boolean;
  repositoryCreate: ReactNode;
  onRefreshRepos: () => void;
  onConnectRepo: () => void;
  move: MoveFn;
}) {
  return (
    <>
      <Head title="Connect GitHub" sub={`Connect a repository to ${project?.name ?? "your project"}.`} />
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
          {repositoryCreate}
          <button className="link onb2-hint" disabled={busy || repos.isFetching} onClick={onRefreshRepos}>
            Refresh repositories
          </button>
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
          <button className="btn btn-primary onb2-btn" disabled={busy} onClick={() => move("model")}>
            Continue
          </button>
        ) : (
          <>
            <button className="btn btn-ghost onb2-btn" disabled={busy} onClick={() => move("model")} aria-label="Continue with documents only">
              Skip
            </button>
            {repoId ? (
              <button className="btn btn-primary onb2-btn" disabled={busy} onClick={onConnectRepo}>
                Use repository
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

export function ModelStep({
  busy,
  models,
  access,
  provider,
  setProvider,
  apiKey,
  setApiKey,
  modelReady,
  onSaveKey,
  onSelectDefaultModel,
  move,
}: {
  busy: boolean;
  models: UseQueryResult<Awaited<ReturnType<typeof myModels>>>;
  access: UseQueryResult<Schemas["ModelAccessRead"]>;
  provider: string;
  setProvider: (value: string) => void;
  apiKey: string;
  setApiKey: (value: string) => void;
  modelReady: boolean;
  onSaveKey: () => void;
  onSelectDefaultModel: (model: string | null) => void;
  move: MoveFn;
}) {
  return (
    <>
      <Head
        title={access.data?.ready ? "Choose your default model" : "Connect your model"}
        sub={access.data?.ready ? "Use a model that’s already connected to your account." : "Encrypted personal API key used only for your runs."}
      />
      {models.isError && (
        <p role="alert">
          {errorMessage(models.error)}{" "}
          <button className="link" onClick={() => void models.refetch()}>
            Try again
          </button>
        </p>
      )}
      {access.data?.ready && <p role="status">A personal model connection is available.</p>}
      {access.data && !access.data.can_store_keys && (
        <p role="alert">Encrypted key storage isn&apos;t available here. Ask your administrator to configure it.</p>
      )}
      <div className="onb2-fields">
        {access.isSuccess && !access.data.ready && (
          <>
            <div className="field">
              <span className="label">Model provider</span>
              <SelectField
                aria-label="Model provider"
                disabled={busy || !models.data}
                className="w-full onb2-input"
                value={provider}
                onValueChange={(value) => {
                  setProvider(value);
                  setApiKey("");
                }}
                options={(models.data?.keys ?? []).map((item) => ({ value: item.provider, label: item.label }))}
              />
            </div>
            <label className="field">
              Model API key
              <span className="onb2-name">
                <input
                  className="input onb2-input"
                  type="password"
                  value={apiKey}
                  aria-label="Model API key"
                  autoComplete="off"
                  maxLength={400}
                  spellCheck={false}
                  onChange={(event) => setApiKey(event.target.value)}
                />
                <button className="btn btn-secondary onb2-btn" disabled={busy || !access.data?.can_store_keys || apiKey.trim().length < 20} onClick={onSaveKey}>
                  {busy ? "Saving…" : "Save personal key"}
                </button>
              </span>
            </label>
          </>
        )}
        {!!access.data?.models.length && (
          <div className="field">
            <span className="label">Default model</span>
            <SelectField
              aria-label="Default model"
              disabled={busy}
              className="w-full onb2-input"
              value={models.data?.default_model ?? ""}
              onValueChange={(value) => onSelectDefaultModel(value || null)}
              options={[{ value: "", label: "Choose a default model" }, ...access.data.models.map((model) => ({ value: model, label: model }))]}
            />
          </div>
        )}
      </div>
      {access.isError && (
        <p role="alert">
          {errorMessage(access.error)}{" "}
          <button className="link" onClick={() => void access.refetch()}>
            Try again
          </button>
        </p>
      )}
      <div className="onb2-acts">
        {access.data?.ready ? (
          <button className="btn btn-primary onb2-btn" disabled={busy || !modelReady} onClick={() => move("ready")}>
            Continue
          </button>
        ) : (
          <button className="btn btn-ghost onb2-btn" disabled={busy} onClick={() => move("ready")} aria-label="Set up models later">
            Skip
          </button>
        )}
      </div>
    </>
  );
}

export function ReadyStep({
  project,
  workspace,
  discussionStart,
  intention,
  repositoryReady,
  modelReady,
  busy,
  move,
}: {
  project?: Schemas["ProjectRead"];
  workspace?: Schemas["WorkspaceWithRole"];
  discussionStart: ProjectStart | null;
  intention: ProjectStart | null;
  repositoryReady: UseQueryResult<Schemas["RepositoryReadiness"]>;
  modelReady: boolean;
  busy: boolean;
  move: MoveFn;
}) {
  const oneAgent = useOneAgentAcp();
  return (
    <>
      <Head
        title={discussionStart === "idea" ? "Your idea has a home" : "Your project is saved"}
        sub={`${project?.name ?? "Your project"} · ${workspace?.name ?? "your workspace"}`}
      />
      {project && workspace && <ProjectReadiness workspaceId={workspace.id} projectId={project.id} slug={workspace.slug} projectKey={project.key} />}
      {project?.repo_url && (
        <section aria-label="Repository readiness" className="onb2-fields">
          {repositoryReady.isFetching && <p role="status">Checking the repository&apos;s default branch…</p>}
          {repositoryReady.data?.ready && !repositoryReady.isError && !repositoryReady.isFetching && (
            <p role="status">
              Ready for a new coding branch: {repositoryReady.data.full_name} · {repositoryReady.data.default_branch} ·{" "}
              {repositoryReady.data.commit_sha?.slice(0, 7)}.
            </p>
          )}
          {repositoryReady.data && !repositoryReady.data.ready && <p role="alert">{repositoryReady.data.reason}</p>}
          {repositoryReady.isError && <p role="alert">Couldn&apos;t verify the repository: {errorMessage(repositoryReady.error)}</p>}
          <button className="link onb2-hint" disabled={repositoryReady.isFetching} onClick={() => void repositoryReady.refetch()}>
            {repositoryReady.data || repositoryReady.isError ? "Check repository again" : "Check repository"}
          </button>
        </section>
      )}
      <div className="onb2-acts onb2-acts-wrap">
        {modelReady ? (
          <a className="btn btn-secondary onb2-btn" href={projectDiscussionHref(workspace!.slug, project!.key, discussionStart!)}>
            {discussionStart === "idea"
              ? `Explore with ${oneAgent ? "Agent" : "Nova"}`
              : discussionStart === "new"
                ? `Plan with ${oneAgent ? "Agent" : "Nova"}`
                : `Discuss with ${oneAgent ? "Agent" : "Nova"}`}
          </a>
        ) : (
          <button className="btn btn-secondary onb2-btn" disabled={busy} onClick={() => move("model")}>
            {oneAgent ? "Set up Agent" : "Set up Nova"}
          </button>
        )}
        {project?.repo_url && intention === "existing" && (
          <a className="btn btn-secondary onb2-btn" href={`/w/${workspace!.slug}/p/${project.key}/knowledge?view=coverage`}>
            Understand repository first
          </a>
        )}
        {modelReady && repositoryReady.data?.ready && !repositoryReady.isError && !repositoryReady.isFetching && intention === "new" && (
          <a className="btn btn-secondary onb2-btn" href={projectImplementationHref(workspace!.slug, project!.key)}>
            Plan first implementation
          </a>
        )}
        <a className="btn btn-primary onb2-btn" href={`/w/${workspace?.slug}/p/${project?.key}/chat`}>
          Open project
        </a>
      </div>
    </>
  );
}
