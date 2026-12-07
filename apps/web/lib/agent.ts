// Talking to the project's agents. A conversation is a thread of runs: each run is one message
// to the agent picked (Auto: the project manager with the specialists it needs) and its outcome
// (a reply, a failure, or actions waiting for approval). A conversation runs on one model, fixed
// when it starts. Runs work in the background, so active ones are polled until they finish or pause.
import type { Schemas } from "@dotrix/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { toast } from "../src/ui/toast";

import { ApiError, api, errorMessage, unwrap } from "./api";
import { mergeToolActivity, readToolActivity, useEventStream, type StreamedReply } from "./runStream";
import { issueQueriesOf, type Scope } from "./issues";

export type Run = Schemas["AgentRunRead"];
export type Approval = Schemas["ApprovalRead"];
export type Decision = Schemas["Decision"];
export type ToolReceipt = Schemas["ToolReceipt"];
export type ArtifactRef = Schemas["ArtifactRef"];
export type ScratchTree = Schemas["ScratchTreeRead"];
export type ScratchFile = Schemas["ScratchFileRead"];
export type ScratchDiff = Schemas["ScratchDiffRead"];
export type ThreadWorkspace = Schemas["ThreadWorkspaceRead"];

export type AgentId = NonNullable<Schemas["RunCreate"]["agent"]>;
export type WorkMode = NonNullable<Schemas["RunCreate"]["work_mode"]>;
export type Plan = Schemas["PlanRead"];
export type ApprovalMode = NonNullable<Schemas["RunCreate"]["approval_mode"]>;

/** How much goes through without waiting, for chat changes and coding alike (never above the workspace's cap). */
export const APPROVAL_MODES: [ApprovalMode, string, string][] = [
  ["manual", "Manual", "Every change waits for a yes; coding waits for an approver"],
  ["accept_edits", "Accept edits", "What you ask for goes through, approved by you; coding starts at once"],
  ["auto", "Auto", "The same, and checkpoints don't pause"],
];

/** How you're working in a project's conversation. Changes always wait for your approval; only Build hands code to Kai. */
export const WORK_MODES: [WorkMode, string, string][] = [
  ["discuss", "Discuss", "Talk it through: the agents advise; no coding"],
  ["plan", "Plan", "A plan to build from: acceptance criteria, tasks, open questions; no coding"],
  ["build", "Build", "Do it: changes wait for your approval, and code goes to Kai"],
  ["review", "Review", "What changed, with its evidence; no coding"],
];

/** Modes exposed in one-agent Project Chat (`fx acp`): automatic default plus an optional read-only Plan lock. */
export const ONE_AGENT_WORK_MODES: [WorkMode, string, string][] = [
  ["build", "Default", "Answers, builds, and reviews automatically"],
  ["plan", "Plan", "Read-only planning before any edits"],
];

/** Each mode's icon, in the composer and its menu. */
export const MODE_ICONS: Record<WorkMode, string> = { discuss: "message-circle", plan: "list-checks", build: "hammer", review: "eye" };

export const isActive = (run: Pick<Run, "status">) => ["queued", "running", "waiting_children", "waiting_dependency"].includes(run.status);

/** The models a conversation can start on in this workspace. */
export function useModels(workspaceId: string | undefined) {
  return useQuery({
    queryKey: ["models", workspaceId],
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/models", { params: { path: { workspace_id: workspaceId! } } })),
    enabled: Boolean(workspaceId),
    staleTime: 5 * 60_000,
  });
}

/** "gemini-3.8-flash" from "google_genai:gemini-3.8-flash". */
/** A model as people read it: "anthropic:claude-opus-5-5" → "Opus 5.5", "openai:gpt-5.4-mini" → "GPT-5.4 mini",
 *  "google_genai:gemini-3.8-flash" → "Gemini 3.8 Flash". Anything else: its `name` when given (the API's), else its id
 *  without the provider. */
export const modelName = (model: string | null | undefined, name?: string): string => {
  const id = (model ?? "").includes(":") ? (model ?? "").split(":").slice(1).join(":") : (model ?? "");
  const claude = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$/.exec(id);
  if (claude) return `${claude[1]![0]!.toUpperCase()}${claude[1]!.slice(1)} ${claude[2]}${claude[3] ? `.${claude[3]}` : ""}`;
  const gpt = /^gpt-([\d.]+)(?:-(.+))?$/.exec(id);
  if (gpt) return `GPT-${gpt[1]}${gpt[2] ? ` ${gpt[2].replaceAll("-", " ")}` : ""}`;
  const gemini = /^gemini-([\d.]+)-(.+)$/.exec(id);
  if (gemini)
    return `Gemini ${gemini[1]} ${gemini[2]!
      .split("-")
      .map((w) => w[0]!.toUpperCase() + w.slice(1))
      .join(" ")}`;
  return name || id;
};

const PROVIDERS: Record<string, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  google_genai: "Google",
  google: "Google",
  xai: "xAI",
  deepseek: "DeepSeek",
  mistralai: "Mistral",
  mistral: "Mistral",
  groq: "Groq",
  openrouter: "OpenRouter",
  nvidia: "NVIDIA",
};

/** A model's provider as people read it, from its id's prefix ("openai:gpt-5.5" → "OpenAI"); "" without one. */
export const providerName = (model: string): string => {
  const prefix = model.includes(":") ? model.split(":")[0]! : "";
  return PROVIDERS[prefix] ?? prefix;
};

// Kept in sync with ARCHITECTURE_DRAFT_PROMPT in the backend's agents service.
const ARCHITECTURE_PROMPT_START = "Project setup: draft the architecture overview.";

/** How a run is named in lists: its message, or what a built-in request was for. */
export function runTitle(run: Pick<Run, "kind" | "message">): string {
  if (run.kind === "briefing") return "Daily briefing";
  if (run.message.startsWith(ARCHITECTURE_PROMPT_START)) return "Draft the architecture overview";
  return run.message;
}

const path = (s: Scope) => ({ workspace_id: s.workspaceId, project_id: s.projectId });
const POLL_MS = 1500;
const WAITING_POLL_MS = 5000;

const agentKeys = {
  project: (s: Scope) => ["agent", s.projectId] as const,
  thread: (s: Scope, threadId: string) => ["agent", s.projectId, "thread", threadId] as const,
  recent: (s: Scope) => ["agent", s.projectId, "recent"] as const,
  scratchProject: (s: Scope) => ["scratch", s.workspaceId, s.projectId] as const,
  scratch: (s: Scope, threadId: string) => ["scratch", s.workspaceId, s.projectId, threadId] as const,
  workspaceProject: (s: Scope) => ["workspace", s.workspaceId, s.projectId] as const,
  workspace: (s: Scope, threadId: string) => ["workspace", s.workspaceId, s.projectId, threadId] as const,
  swarmProject: (s: Scope) => ["swarm", s.workspaceId, s.projectId] as const,
  swarm: (s: Scope, threadId: string) => ["swarm", s.workspaceId, s.projectId, threadId] as const,
  workspaceApprovals: (workspaceId: string) => ["approvals", workspaceId] as const,
};

/** Private saved suggestions. A fresh New Chat reads new evidence, never runs Nova. */
export function useProjectSuggestions(scope: Scope | undefined, viewerId: string | undefined) {
  return useQuery({
    queryKey: ["nova-chat-suggestions", viewerId, scope?.workspaceId, scope?.projectId],
    enabled: Boolean(scope && viewerId),
    staleTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/chat-suggestions", { params: { path: path(scope!) } })),
  });
}

/** One conversation, oldest first, polled while the PM is working. */
export function useThread(scope: Scope | undefined, threadId: string | null) {
  return useQuery({
    queryKey: scope && threadId ? agentKeys.thread(scope, threadId) : ["agent", "none"],
    queryFn: async () => {
      const runs = await unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs", {
          params: { path: path(scope!), query: { thread_id: threadId!, limit: 100 } },
        }),
      );
      return runs.slice().reverse();
    },
    enabled: Boolean(scope && threadId),
    // Fast while the PM works; slower while it waits, since the decision may come from
    // someone else (or another tab) and the run then resumes.
    refetchInterval: (query) => {
      const runs = query.state.data ?? [];
      if (runs.some(isActive)) return POLL_MS;
      return runs.some((r) => r.status === "awaiting_approval") ? WAITING_POLL_MS : false;
    },
  });
}

/** Recent conversations; a project-scoped list also identifies the signed-in viewer's home. */
export function useWorkspaceThreads(workspaceId: string | undefined, enabled = true, projectId?: string, viewerId?: string) {
  return useQuery({
    queryKey: projectId ? ["threads", workspaceId, projectId, viewerId] : ["threads", workspaceId],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/threads", {
          params: { path: { workspace_id: workspaceId! }, query: projectId ? { project_id: projectId } : undefined },
        }),
      ),
    enabled: Boolean(workspaceId) && enabled,
    refetchInterval: 20_000,
  });
}

/** Unified conversation + coding run summaries and active escalations for one project thread. */
export function useThreadUnifiedRuns(scope: Scope | undefined, threadId: string | null, enabled = true, linkedCodingActive = false) {
  return useQuery({
    queryKey: scope && threadId ? [...agentKeys.thread(scope, threadId), "unified"] : ["agent", "unified", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/runs", {
          params: { path: { ...path(scope!), thread_id: threadId! } },
        }),
      ),
    enabled: Boolean(scope && threadId) && enabled,
    refetchInterval: (query) => {
      const runs = query.state.data?.runs ?? [];
      if (runs.some((r) => r.status === "queued" || r.status === "running" || r.status === "waiting_children")) return POLL_MS;
      const openPr = runs.some((r) => r.executor_kind === "coding" && r.raw_status === "pr_opened" && r.pr_state === "open");
      if ((query.state.data?.active_escalations.length ?? 0) > 0 || linkedCodingActive || openPr) return WAITING_POLL_MS;
      return false;
    },
  });
}

function useAgentMutation<Vars, Result>(scope: Scope | undefined, fn: (scope: Scope, vars: Vars) => Promise<Result>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (vars: Vars) => fn(scope!, vars),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: async () => {
      if (!scope) return;
      await queryClient.invalidateQueries({ queryKey: agentKeys.project(scope) });
      await queryClient.invalidateQueries({ queryKey: agentKeys.scratchProject(scope) });
      await queryClient.invalidateQueries({ queryKey: agentKeys.workspaceProject(scope) });
      await queryClient.invalidateQueries({ queryKey: agentKeys.swarmProject(scope) });
      await queryClient.invalidateQueries({ queryKey: ["approvals", scope.workspaceId] });
      await queryClient.invalidateQueries({ queryKey: ["notifications", scope.workspaceId] });
      await queryClient.invalidateQueries({ queryKey: ["threads", scope.workspaceId] });
      await queryClient.invalidateQueries({ queryKey: ["review-run"] });
      await queryClient.invalidateQueries({ queryKey: ["specialist-tasks"] });
      // Approved actions may have changed issues or files.
      for (const queryKey of issueQueriesOf(scope)) await queryClient.invalidateQueries({ queryKey });
    },
  });
}

export type ChatCodingLocation = NonNullable<Schemas["RunCreate"]["coding_location"]>;

export function useSendMessage(scope: Scope | undefined) {
  return useAgentMutation(
    scope,
    (
      s,
      {
        message,
        threadId,
        newThread = false,
        agent = "auto",
        model,
        mentions = [],
        workMode = null,
        planId = null,
        approvalMode = null,
        codingLocation,
      }: {
        message: string;
        threadId: string | null;
        newThread?: boolean;
        agent?: AgentId;
        model?: string | null;
        mentions?: string[];
        workMode?: WorkMode | null;
        planId?: string | null;
        approvalMode?: ApprovalMode | null;
        codingLocation?: ChatCodingLocation;
      },
    ) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs", {
          params: { path: path(s) },
          // FX chat can change model on an idle follow-up; omitted means keep the last choice.
          body: {
            message,
            thread_id: threadId,
            new_thread: newThread,
            agent,
            model: model ?? null,
            mentions,
            work_mode: workMode,
            plan_id: planId,
            approval_mode: approvalMode,
            coding_location: codingLocation,
          },
        }),
      ),
  );
}

/** Compact an existing project conversation into a fresh continuation thread, optionally switching models. */
export function useCompactThread(scope: Scope | undefined) {
  return useAgentMutation(
    scope,
    (s, { threadId, model = null, instructions = null }: { threadId: string; model?: string | null; instructions?: string | null }) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/compact", {
          params: { path: { ...path(s), thread_id: threadId } },
          body: { model, instructions },
        }),
      ),
  );
}

/** A conversation's plan versions, first to latest; `stamp` (its finished runs) refetches them after a run. */
export function useThreadPlans(scope: Scope | undefined, threadId: string | null, stamp: number) {
  return useQuery({
    queryKey: ["agent", scope?.projectId, "plans", threadId, stamp],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/plans", {
          params: { path: { ...path(scope!), thread_id: threadId! } },
        }),
      ),
    enabled: Boolean(scope && threadId),
  });
}

export function useDecide(scope: Scope | undefined) {
  return useAgentMutation(scope, (s, { runId, decisions }: { runId: string; decisions: Decision[] }) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs/{run_id}/decisions", {
        params: { path: { ...path(s), run_id: runId } },
        body: { decisions },
      }),
    ),
  );
}

/** Everything waiting for a decision in the workspace (sidebar count and the approvals page). */
export function useWorkspaceApprovals(workspaceId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: workspaceId ? agentKeys.workspaceApprovals(workspaceId) : ["approvals", "none"],
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/approvals", { params: { path: { workspace_id: workspaceId! } } })),
    enabled: Boolean(workspaceId) && enabled,
    refetchInterval: 20_000,
  });
}

/**
 * The PM's reply as it's being written (server-sent events through the API proxy). Empty until
 * the first words arrive; the run's saved reply replaces it when the run finishes.
 */
export type RunStreamState = StreamedReply;

export function useRunStream(scope: Scope | undefined, runId: string, active: boolean): RunStreamState {
  const queryClient = useQueryClient();
  return useEventStream({
    url: scope ? `/v1/workspaces/${scope.workspaceId}/projects/${scope.projectId}/agent/runs/${runId}/stream` : undefined,
    key: runId,
    active,
    onEnd: () => {
      if (!scope) return;
      void queryClient.invalidateQueries({ queryKey: agentKeys.project(scope) });
      void queryClient.invalidateQueries({ queryKey: agentKeys.scratchProject(scope) });
      void queryClient.invalidateQueries({ queryKey: ["approvals", scope.workspaceId] });
      void queryClient.invalidateQueries({ queryKey: ["notifications", scope.workspaceId] });
      void queryClient.invalidateQueries({ queryKey: ["coding-sessions", scope.workspaceId] });
      void queryClient.invalidateQueries({ queryKey: ["specialist-tasks", runId] });
      void queryClient.invalidateQueries({ queryKey: ["run-events", scope.workspaceId, runId] });
      void queryClient.invalidateQueries({ queryKey: ["threads", scope.workspaceId] });
      for (const queryKey of issueQueriesOf(scope)) void queryClient.invalidateQueries({ queryKey });
    },
  });
}

/** What a run did, kept after it: its steps (what the agents were doing), in order, and what Nova thought. */
export function useRunSteps(scope: Scope | undefined, runId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["run-events", scope?.workspaceId, runId],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs/{run_id}/events", {
          params: { path: { ...path(scope!), run_id: runId }, query: { limit: 500, trace_only: true } },
        }),
      ),
    enabled: Boolean(scope) && enabled,
    select: (page) => ({
      tools: mergeToolActivity(
        page.events.flatMap((event) => {
          const row = event.kind === "activity" ? readToolActivity({ ...event.data, seq: event.seq }) : undefined;
          return row ? [row] : [];
        }),
      ),
      steps: page.events.filter((e) => e.kind === "activity" && !("tool_call_id" in e.data)).map((e) => String("label" in e.data ? e.data.label : "")),
      thinking: page.events
        .filter((e) => e.kind === "thinking")
        .map((e) => String("text" in e.data ? e.data.text : ""))
        .join(""),
    }),
  });
}

export function useStopRun(scope: Scope | undefined) {
  return useAgentMutation(scope, (s, runId: string) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs/{run_id}/stop", {
        params: { path: { ...path(s), run_id: runId } },
      }),
    ),
  );
}

/** Continue a run that stopped at its model's limit: now, or once the limit resets. */
export function useContinueRun(scope: Scope | undefined) {
  return useAgentMutation(scope, (s, { runId, whenReset }: { runId: string; whenReset: boolean }) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs/{run_id}/continue", {
        params: { path: { ...path(s), run_id: runId } },
        body: { when_reset: whenReset },
      }),
    ),
  );
}

/** A run someone stopped (it's recorded as failed with "Stopped by …"). */
export const wasStopped = (run: Pick<Run, "status" | "error">) =>
  run.status === "cancelled" || (run.status === "failed" && (run.error ?? "").startsWith("Stopped"));

export function useChatInputs(scope: Scope | undefined, threadId: string) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: scope ? [...agentKeys.project(scope), "inputs", threadId] : ["chat-inputs", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/inputs", {
          params: { path: { ...path(scope!), thread_id: threadId } },
        }),
      ),
    enabled: Boolean(scope && threadId),
    refetchInterval: 1500,
  });
  const delivered = (query.data ?? [])
    .map((item) => item.delivered_run_id)
    .filter(Boolean)
    .sort()
    .join(",");
  useEffect(() => {
    if (scope && delivered) void client.invalidateQueries({ queryKey: agentKeys.thread(scope, threadId) });
  }, [client, scope, threadId, delivered]);
  return query;
}

/** The server's answer when the turn a follow-up was meant for has already finished (agents/chat_inputs.py). */
const IDLE = "The conversation is idle";

/** Queue a follow-up or steer the active turn. Resolves to null when that turn had already finished (the page
 * hadn't seen it end yet): send the message as a new one instead. */
export function useSubmitChatInput(scope: Scope | undefined, threadId: string) {
  return useAgentMutation(scope, (s, body: Schemas["ChatInputCreate"]) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/inputs", {
        params: { path: { ...path(s), thread_id: threadId } },
        body,
      }),
    ).catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 409 && e.problem?.detail?.startsWith(IDLE)) return null;
      throw e;
    }),
  );
}

export function useCancelChatInput(scope: Scope | undefined, threadId: string) {
  return useAgentMutation(scope, (s, inputId: string) =>
    unwrap(
      api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/inputs/{input_id}", {
        params: { path: { ...path(s), thread_id: threadId, input_id: inputId } },
      }),
    ),
  );
}

/** Files in the private repo-less scratch workspace for a project thread (read-only; allocates nothing). */
export function useScratchTree(scope: Scope | undefined, threadId: string | null, enabled = true) {
  return useQuery({
    queryKey: scope && threadId ? [...agentKeys.scratch(scope, threadId), "tree"] : ["scratch", "tree", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/scratch/tree", {
          params: { path: { ...path(scope!), thread_id: threadId! } },
        }),
      ),
    enabled: Boolean(scope && threadId) && enabled,
  });
}

/** One file from the private repo-less scratch workspace for a project thread. */
export function useScratchFile(scope: Scope | undefined, threadId: string | null, filePath: string | null, enabled = true) {
  return useQuery({
    queryKey: scope && threadId && filePath ? [...agentKeys.scratch(scope, threadId), "file", filePath] : ["scratch", "file", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/scratch/file", {
          params: { path: { ...path(scope!), thread_id: threadId! }, query: { path: filePath! } },
        }),
      ),
    enabled: Boolean(scope && threadId && filePath) && enabled,
  });
}

/** Unified diff for the private repo-less scratch workspace of a project thread. */
export function useScratchDiff(scope: Scope | undefined, threadId: string | null, enabled = true) {
  return useQuery({
    queryKey: scope && threadId ? [...agentKeys.scratch(scope, threadId), "diff"] : ["scratch", "diff", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/scratch/diff", {
          params: { path: { ...path(scope!), thread_id: threadId! } },
        }),
      ),
    enabled: Boolean(scope && threadId) && enabled,
  });
}

/** Private repo or scratch workspace snapshot for a project thread (diff, files, terminal, self-review). */
export function useThreadWorkspace(scope: Scope | undefined, threadId: string | null, enabled = true) {
  return useQuery({
    queryKey: scope && threadId ? agentKeys.workspace(scope, threadId) : ["workspace", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/workspace", {
          params: { path: { ...path(scope!), thread_id: threadId! } },
        }),
      ),
    enabled: Boolean(scope && threadId) && enabled,
  });
}

/** Read one file from the private repo or scratch workspace of a project thread. */
export function useThreadWorkspaceFile(scope: Scope | undefined, threadId: string | null, filePath: string | null, enabled = true) {
  return useQuery({
    queryKey: scope && threadId && filePath ? [...agentKeys.workspace(scope, threadId), "file", filePath] : ["workspace", "file", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/threads/{thread_id}/workspace/file", {
          params: { path: { ...path(scope!), thread_id: threadId! }, query: { path: filePath! } },
        }),
      ),
    enabled: Boolean(scope && threadId && filePath) && enabled,
  });
}

export type SwarmState = Schemas["SwarmStateRead"];
export type SwarmMember = Schemas["SwarmMemberRead"];
export type SwarmMessage = Schemas["SwarmMessageRead"];

/** Read the latest owner-scoped Swarm state, roster, and public board messages for one thread. */
export function useThreadSwarm(scope: Scope | undefined, threadId: string | null, enabled = true) {
  const thread = useThread(enabled ? scope : undefined, threadId);
  const swarmRun = thread.data?.findLast((run) => /^\/swarm(?: |\n|$)/.test(run.message.trimStart()));
  const startingSwarm = swarmRun !== undefined && isActive(swarmRun);
  const settledSwarmRunId = startingSwarm ? undefined : swarmRun?.id;
  const swarm = useQuery({
    queryKey: scope && threadId ? agentKeys.swarm(scope, threadId) : ["swarm", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm", {
          params: { path: { ...path(scope!), thread_id: threadId! } },
        }),
      ),
    enabled: Boolean(scope && threadId) && enabled,
    refetchInterval: (query) => (startingSwarm || query.state.data?.status === "active" ? POLL_MS : false),
  });

  // A fast run can create and finish its swarm between two polls.
  const { refetch } = swarm;
  useEffect(() => {
    if (settledSwarmRunId) void refetch({ cancelRefetch: false });
  }, [refetch, settledSwarmRunId]);

  return swarm;
}

/** Stop the active Swarm session and running workers for a thread. */
export function useStopThreadSwarm(scope: Scope | undefined) {
  return useAgentMutation(scope, (s, threadId: string) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm/stop", {
        params: { path: { ...path(s), thread_id: threadId } },
      }),
    ),
  );
}

/** Terminate a single non-coordinator member in an active Swarm session. */
export function useKillSwarmMember(scope: Scope | undefined) {
  return useAgentMutation(scope, (s, { threadId, name }: { threadId: string; name: string }) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm/members/{name}/kill", {
        params: { path: { ...path(s), thread_id: threadId, name } },
      }),
    ),
  );
}
