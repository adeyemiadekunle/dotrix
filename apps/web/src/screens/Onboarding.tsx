// Setting up: one decision per screen, with progress dots and Skip wherever a step is optional.
// Your profile (and, only if you want one, a Team workspace), how you want to start (an idea, a new
// codebase, or an existing repository), the project, GitHub (not for an idea), your AI provider,
// and what's ready. GitHub and the AI provider can wait: a project is useful without them.
// Only server-confirmed workspace and project IDs are kept in the URL across refreshes, sign-in and
// GitHub's redirect, so setup resumes where it was; keys stay in memory. A save whose response was
// lost is recovered from what the server saved, never made twice.
import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, authPost, errorMessage, hasSession, unwrap, type Schemas } from "@/lib/api";

import { useTeams } from "../core/features";
import { Ic } from "../core/icons";
import { PROJECT_STARTS, projectStart, readProjectStart, type ProjectStart } from "../core/projectSetup";
import { myDefaultModelSaved, myKeySaved, myModels } from "../data/account";
import {
  Frame,
  GithubStep,
  ModelStep,
  ProjectStep,
  ReadyStep,
  SignedOutScreen,
  StartStep,
  VerifyEmailScreen,
  WorkspaceStep,
  WrongRoleWorkspaceScreen,
  stepNames,
  steps,
  type Step,
} from "../features/onboarding";

import { RepositoryCreate } from "./RepositoryCreate";

export function Onboarding() {
  const queryClient = useQueryClient();
  const query = new URLSearchParams(location.search);
  const addingProject = query.get("mode") === "project";
  const initialWorkspaceFlow = useRef(!addingProject && !query.has("workspace") && !query.has("project")).current;
  const workspaceChoiceState = useRef<"unseen" | "pending" | "reviewed">("unseen");
  const submission = useRef(false);
  const [selectedStart, setStart] = useState<ProjectStart | null>(readProjectStart(query.get("intent")));
  const [workspaceId, setWorkspace] = useState(query.get("workspace") ?? "");
  const [projectId, setProject] = useState(query.get("project") ?? "");
  const [step, setStep] = useState<Step>(
    steps.includes(query.get("step") as Step) || (!addingProject && query.get("step") === "workspace")
      ? (query.get("step") as Step)
      : readProjectStart(query.get("intent"))
        ? "project"
        : "start",
  );
  const [teamName, setTeamName] = useState("");
  const [workspaceKind, setWorkspaceKind] = useState<"personal" | "team">("personal");
  const [teamAsked, setCreatingTeam] = useState(query.get("team") === "1");
  // Team workspaces may be turned off on this server (personal workspaces launch first): then
  // every team option here is hidden, and the API refuses one anyway.
  const orgs = useTeams();
  const creatingTeam = orgs && teamAsked;
  const [displayName, setDisplayName] = useState<string | null>(null);
  const chosenKind = orgs ? workspaceKind : "personal";
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [accessLevel, setAccessLevel] = useState<"workspace" | "restricted">("workspace");
  const [key, setKey] = useState("");
  const [keyEdited, setKeyEdited] = useState(false);
  const [provider, setProvider] = useState("openai");
  const [apiKey, setApiKey] = useState("");
  const [repoId, setRepo] = useState("");
  const [verifyInput, setVerifyInput] = useState("");
  const [verifySent, setVerifySent] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const signedIn = hasSession();
  const profile = useQuery({ queryKey: ["onboarding-profile"], enabled: signedIn, queryFn: () => unwrap(api.GET("/v1/me")) });
  const unverified = signedIn && !!profile.data && !profile.data.email_verified;
  const refetchProfile = profile.refetch;
  useEffect(() => {
    if (!unverified) return;
    const check = () => {
      if (document.visibilityState === "visible") void refetchProfile();
    };
    const timer = window.setInterval(check, 4000);
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [unverified, refetchProfile]);
  const workspaces = useQuery({ queryKey: ["workspaces"], enabled: signedIn, queryFn: () => unwrap(api.GET("/v1/workspaces")) });
  const workspace = workspaces.data?.find((item) => item.id === workspaceId);
  const knownWorkspaces = workspaces.data;
  const reloadWorkspaceChoices = workspaces.refetch;
  const observedSavedChoice = initialWorkspaceFlow && workspaceChoiceState.current === "pending" ? profile.data?.onboarding_workspace_id : null;
  const savedChoiceIsKnown = !!observedSavedChoice && !!knownWorkspaces?.some((item) => item.id === observedSavedChoice);
  const summaryWorkspace = observedSavedChoice ? workspaces.data?.find((item) => item.id === observedSavedChoice) : workspace;
  useEffect(() => {
    if (!workspaces.data || !profile.data) return;
    if (workspaceChoiceState.current === "unseen")
      workspaceChoiceState.current = initialWorkspaceFlow && !profile.data.onboarding_workspace_id ? "pending" : "reviewed";
    if (!workspaceId)
      setWorkspace(
        (
          workspaces.data.find((item) => item.id === profile.data.onboarding_workspace_id) ??
          workspaces.data.find((item) => item.kind === "personal") ??
          workspaces.data[0]
        )?.id ?? "",
      );
  }, [workspaces.data, workspaceId, profile.data, initialWorkspaceFlow]);
  useEffect(() => {
    if (!observedSavedChoice || busy || workspaceChoiceState.current !== "pending") return;
    setWorkspace(observedSavedChoice);
    setCreatingTeam(false);
    setStep("workspace");
    if (!savedChoiceIsKnown) void reloadWorkspaceChoices();
  }, [observedSavedChoice, busy, savedChoiceIsKnown, reloadWorkspaceChoices]);
  const path = { workspace_id: workspaceId };
  const projects = useQuery({
    queryKey: ["projects", workspaceId],
    enabled: !!workspace,
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/projects", { params: { path } })),
  });
  const project = projects.data?.find((item) => item.id === projectId);
  const intention = project ? projectStart(project.source) : selectedStart;
  const projectSteps: Step[] =
    intention === "idea" && step !== "github" && !project?.repo_url ? ["start", "project", "model", "ready"] : ["start", "project", "github", "model", "ready"];
  const flowSteps: Step[] = addingProject ? projectSteps : ["workspace", ...projectSteps];
  const needsWorkspaceChoice = !addingProject && !query.has("workspace") && !query.has("project") && profile.data?.onboarding_workspace_id == null;
  const github = useQuery({
    queryKey: ["onboarding-github", workspaceId],
    enabled: !!workspace && step === "github",
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/github", { params: { path } })),
  });
  const repos = useQuery({
    queryKey: ["onboarding-repos", workspaceId],
    enabled: !!workspace && step === "github" && github.data?.configured === true,
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/github/repos", { params: { path } })),
  });
  const repositoryReady = useQuery({
    queryKey: ["repository-readiness", workspaceId, projectId, project?.repo_url],
    enabled: !!project?.repo_url && step === "github",
    retry: false,
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/repository/readiness", {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
        }),
      ),
  });
  const models = useQuery({ queryKey: ["my-models"], enabled: signedIn, queryFn: myModels });
  const access = useQuery({
    queryKey: ["model-access", workspaceId],
    enabled: !!workspace && (step === "model" || step === "ready"),
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/model-access", { params: { path } })),
  });
  const move = useCallback(
    (next: Step, id = projectId, ws = workspaceId, startingPoint = intention) => {
      setError("");
      setStep(next);
      const params = new URLSearchParams({ workspace: ws, step: next });
      if (id) params.set("project", id);
      if (addingProject) params.set("mode", "project");
      if (startingPoint) params.set("intent", startingPoint);
      history.replaceState(history.state, "", `/onboarding?${params}`);
    },
    [addingProject, intention, projectId, workspaceId],
  );
  const modelReady =
    !!access.data?.ready &&
    !!((models.data?.default_model && access.data.models.includes(models.data.default_model)) || (project && access.data.models.includes(project.model)));
  const skipConnectedModel = step === "model" && !!project && modelReady && !access.isFetching && !models.isFetching;
  useEffect(() => {
    if (skipConnectedModel && !busy && profile.data?.email_verified && (workspace?.role === "owner" || workspace?.role === "admin")) move("ready");
  }, [skipConnectedModel, busy, profile.data?.email_verified, workspace?.role, move]);
  const perform = async (action: () => Promise<void>) => {
    if (submission.current) return;
    submission.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      submission.current = false;
      setBusy(false);
    }
  };
  const create = () =>
    perform(async () => {
      if (!intention) throw new Error("Choose how you want to start this project.");
      if (intention === "new" && !description.trim()) throw new Error("Describe the goal before setting up the new codebase.");
      if (!name.trim() || !/^[A-Z][A-Z0-9]{1,9}$/.test(key))
        throw new Error("Enter a project name and a key of 2–10 letters or digits, starting with a letter.");
      // Keep the same key on retries. Refresh after an uncertain response so saved work can be resumed explicitly.
      try {
        const created = await unwrap(
          api.POST("/v1/workspaces/{workspace_id}/projects", {
            params: { path },
            body: {
              name: name.trim(),
              key,
              source: PROJECT_STARTS.find((item) => item.id === intention)!.source,
              description: description.trim(),
              access: workspace?.kind === "team" ? accessLevel : "workspace",
            },
          }),
        );
        setProject(created.id);
        move(intention === "idea" ? "model" : "github", created.id);
        await projects.refetch();
      } catch (cause) {
        await projects.refetch();
        throw cause;
      }
    });
  const chooseWorkspace = (kind: "personal" | "team", rename: boolean) =>
    perform(async () => {
      setStep("workspace");
      const typed = (displayName ?? "").trim();
      if (rename && typed && typed !== profile.data?.display_name) {
        await unwrap(api.PATCH("/v1/me", { body: { display_name: typed } }));
      }
      const body = { kind, name: kind === "team" ? teamName.trim() : null };
      let chosen;
      try {
        chosen = await unwrap(api.POST("/v1/me/onboarding-workspace", { body }));
      } catch (cause) {
        // The response may have been lost after commit; recover only the same saved choice.
        const saved = await profile.refetch();
        const available = await workspaces.refetch();
        chosen = available.data?.find((item) => item.id === saved.data?.onboarding_workspace_id);
        if (!chosen) throw cause;
        if (chosen.kind !== kind || (kind === "team" && chosen.name !== body.name)) {
          setWorkspace(chosen.id);
          setCreatingTeam(false);
          move("workspace", "", chosen.id);
          throw new Error("A workspace choice is already saved. Review it before continuing.");
        }
      }
      workspaceChoiceState.current = "reviewed";
      setWorkspace(chosen.id);
      setCreatingTeam(false);
      await workspaces.refetch();
      await profile.refetch();
      move("start", "", chosen.id);
    });
  const connectRepo = () =>
    perform(async () => {
      const repo = repos.data?.find((item) => `${item.installation_ref}:${item.github_repo_id}` === repoId);
      if (!repo || !project) throw new Error("Select an available repository and project.");
      await unwrap(
        api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/repository", {
          params: { path: { ...path, project_id: project.id } },
          body: { installation_ref: repo.installation_ref, github_repo_id: repo.github_repo_id },
        }),
      );
      await projects.refetch();
      move("model");
    });
  const saveKey = () =>
    perform(async () => {
      await myKeySaved(provider, apiKey.trim());
      setApiKey("");
      await models.refetch();
      await access.refetch();
    });
  if (!signedIn) return <SignedOutScreen />;
  if (workspaces.isLoading || profile.isLoading)
    return (
      <Frame art="workspace" center>
        <p role="status" className="muted">
          Loading your workspaces…
        </p>
      </Frame>
    );
  if (workspaces.isError || profile.isError)
    return (
      <Frame art="workspace" center>
        <p role="alert" className="err">
          {errorMessage(workspaces.error ?? profile.error)}
        </p>
        <div className="onb2-acts">
          <button
            className="btn btn-primary onb2-btn"
            onClick={() => {
              void workspaces.refetch();
              void profile.refetch();
            }}
          >
            Try again
          </button>
        </div>
      </Frame>
    );
  const ownWorkspace =
    workspaces.data?.find((item) => item.kind === "personal" && item.role === "owner") ??
    workspaces.data?.find((item) => item.role === "owner" || item.role === "admin");
  const ownSetupHref = `/onboarding?${new URLSearchParams(ownWorkspace ? { mode: "project", workspace: ownWorkspace.id } : { mode: "project", team: "1" })}`;
  if (workspace && workspace.role !== "owner" && workspace.role !== "admin" && !creatingTeam && !needsWorkspaceChoice)
    return <WrongRoleWorkspaceScreen workspace={workspace} ownSetupHref={ownSetupHref} />;
  if (unverified)
    return (
      <VerifyEmailScreen
        email={profile.data?.email}
        verifyInput={verifyInput}
        setVerifyInput={setVerifyInput}
        verifySent={verifySent}
        error={error}
        busy={busy}
        onVerify={(token) =>
          void perform(async () => {
            setVerifySent(false);
            await unwrap(api.POST("/v1/auth/verify-email", { body: { token } }));
            setVerifyInput("");
            await profile.refetch();
          })
        }
        onResend={() =>
          void perform(async () => {
            setVerifySent(false);
            await unwrap(api.POST("/v1/auth/verify-email/resend"));
            setVerifySent(true);
          })
        }
        onUseDifferentAccount={() => void authPost("logout").finally(() => location.assign("/login"))}
      />
    );
  const duplicateKey = !!projects.data?.some((item) => item.key === key);
  const existingTeam = workspaces.data?.find((item) => item.kind === "team" && item.name.toLowerCase() === teamName.trim().toLowerCase());
  const current: Step =
    needsWorkspaceChoice || observedSavedChoice || (step === "workspace" && !addingProject)
      ? "workspace"
      : !project
        ? step === "start" || !intention
          ? "start"
          : "project"
        : step === "start"
          ? "project"
          : step;
  const discussionStart = project?.repo_url ? "existing" : intention;
  const at = flowSteps.indexOf(current);
  const back = at > 0 && current !== "ready" ? flowSteps[at - 1] : null;
  const typedName = displayName ?? profile.data?.display_name ?? "";
  // Where to create the project: shown only when there's a choice to make.
  const choosable = workspaces.data?.filter((item) => item.role === "owner" || item.role === "admin") ?? [];
  const dots = (
    <nav aria-label="Onboarding progress" className="onb2-dots">
      <ol>
        {flowSteps.map((item, index) => (
          <li key={item} aria-current={item === current ? "step" : undefined} className={index < at ? "done" : index === at ? "on" : ""}>
            <span className="sr-only">
              {stepNames[item]}
              {index < at ? " completed" : ""}
            </span>
          </li>
        ))}
      </ol>
      <span className="sr-only">
        Step {at + 1} of {flowSteps.length}: {stepNames[current]}
      </span>
    </nav>
  );
  return (
    <Frame art={current} projectKey={project?.key ?? key} dots={dots}>
      {back && (
        <button type="button" className="onb2-back" disabled={busy} onClick={() => move(back)}>
          <Ic n="chevron-left" s={14} />
          Back
        </button>
      )}
      {current === "workspace" && (
        <WorkspaceStep
          needsWorkspaceChoice={needsWorkspaceChoice}
          busy={busy}
          typedName={typedName}
          setDisplayName={setDisplayName}
          chosenKind={chosenKind}
          setWorkspaceKind={setWorkspaceKind}
          teamName={teamName}
          setTeamName={setTeamName}
          orgs={orgs}
          summaryWorkspace={summaryWorkspace}
          workspacesFetching={workspaces.isFetching}
          ownSetupHref={ownSetupHref}
          onChooseWorkspace={(kind, rename) => void chooseWorkspace(kind, rename)}
          onContinueSummary={(summary) => {
            workspaceChoiceState.current = "reviewed";
            if (observedSavedChoice) {
              setWorkspace(summary.id);
              setProject("");
              move("start", "", summary.id);
            } else move("start");
          }}
          onRefresh={() => {
            void profile.refetch();
            void workspaces.refetch();
          }}
        />
      )}
      {current === "start" && (
        <StartStep
          busy={busy}
          intention={intention}
          onSelectIntent={(id) => {
            setStart(id);
            const params = new URLSearchParams(location.search);
            params.set("intent", id);
            history.replaceState(history.state, "", `/onboarding?${params}`);
          }}
          choosableCount={choosable.length}
          addingProject={addingProject}
          workspaceId={workspaceId}
          workspace={workspace}
          workspacesSuccess={workspaces.isSuccess}
          workspaceOptions={workspaces.data ?? []}
          onSelectWorkspace={(value) => {
            setWorkspace(value);
            setProject("");
            move("start", "", value);
          }}
          orgs={orgs}
          creatingTeam={creatingTeam}
          setCreatingTeam={setCreatingTeam}
          teamName={teamName}
          setTeamName={setTeamName}
          existingTeam={existingTeam}
          onUseExistingTeam={(team) => {
            setWorkspace(team.id);
            setProject("");
            setCreatingTeam(false);
            move("start", "", team.id);
          }}
          onCreateTeamWorkspace={() =>
            void perform(async () => {
              try {
                const created = await unwrap(api.POST("/v1/workspaces", { body: { name: teamName.trim(), kind: "team" } }));
                setWorkspace(created.id);
                setProject("");
                move("start", "", created.id);
                setCreatingTeam(false);
                await workspaces.refetch();
              } catch (cause) {
                await workspaces.refetch();
                throw cause;
              }
            })
          }
          onContinue={() => move("project")}
        />
      )}
      {current === "project" && (
        <ProjectStep
          project={project}
          projectId={projectId}
          projects={projects}
          addingProject={addingProject}
          intention={intention}
          workspace={workspace}
          workspaceId={workspaceId}
          busy={busy}
          name={name}
          setName={setName}
          keyValue={key}
          setKey={setKey}
          keyEdited={keyEdited}
          setKeyEdited={setKeyEdited}
          duplicateKey={duplicateKey}
          description={description}
          setDescription={setDescription}
          accessLevel={accessLevel}
          setAccessLevel={setAccessLevel}
          onCreate={() => void create()}
          onSelectExisting={setProject}
          move={move}
        />
      )}
      {current === "github" && (
        <GithubStep
          project={project}
          workspaceId={workspaceId}
          github={github}
          repos={repos}
          repoId={repoId}
          setRepo={setRepo}
          busy={busy}
          repositoryCreate={
            github.data?.configured ? (
              <RepositoryCreate
                key={`${workspaceId}:${projectId}`}
                workspaceId={workspaceId}
                installations={github.data.installations}
                repositories={repos.data ?? []}
                refresh={async () => {
                  const result = await repos.refetch();
                  if (result.error) throw result.error;
                }}
                onCreated={(repo) => {
                  queryClient.setQueryData<Schemas["RepoOption"][]>(["onboarding-repos", workspaceId], (items = []) => [
                    ...items.filter((item) => item.github_repo_id !== repo.github_repo_id),
                    repo,
                  ]);
                  setRepo(`${repo.installation_ref}:${repo.github_repo_id}`);
                }}
              />
            ) : null
          }
          onRefreshRepos={() =>
            void perform(async () => {
              const status = await github.refetch();
              if (status.error) throw status.error;
              const result = await repos.refetch();
              if (result.error) throw result.error;
            })
          }
          onConnectRepo={() => void connectRepo()}
          move={move}
        />
      )}
      {current === "model" && (access.isPending || models.isPending || skipConnectedModel) && (
        <p role="status" className="muted">
          Checking your saved model access…
        </p>
      )}
      {current === "model" && !access.isPending && !models.isPending && !skipConnectedModel && (
        <ModelStep
          busy={busy}
          models={models}
          access={access}
          provider={provider}
          setProvider={setProvider}
          apiKey={apiKey}
          setApiKey={setApiKey}
          modelReady={modelReady}
          onSaveKey={() => void saveKey()}
          onSelectDefaultModel={(model) =>
            void perform(async () => {
              await myDefaultModelSaved(model);
              await models.refetch();
            })
          }
          move={move}
        />
      )}
      {current === "ready" && (
        <ReadyStep
          project={project}
          workspace={workspace}
          discussionStart={discussionStart}
          intention={intention}
          repositoryReady={repositoryReady}
          modelReady={modelReady}
          busy={busy}
          move={move}
        />
      )}
      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}
      {workspace && current !== "ready" && !needsWorkspaceChoice && (
        <a className="onb2-later" href={`/w/${workspace.slug}`}>
          {project ? "Finish setup later" : "Back to workspace"}
        </a>
      )}
    </Frame>
  );
}
