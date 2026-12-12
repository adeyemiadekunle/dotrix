import type { Schemas } from "@dotrix/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { toast } from "../src/ui/toast";

import { ApiError, api, ensureSession, errorMessage, unwrap } from "@/lib/api";
import { issueQueriesOf, type Scope } from "@/lib/issues";
import type { StreamConnection } from "@/lib/runStream";
import { desktop } from "@/src/core/desktop";

export type CodingRun = Schemas["CodingRunRead"];
type CodingRunStatus = Schemas["CodingRunStatus"];
export type CodingSession = Schemas["CodingSessionRead"];
type ApprovalMode = NonNullable<Schemas["CodingRunCreate"]["approval_mode"]>;
export type CodingHelper = NonNullable<Schemas["CodingRunCreate"]["helper"]>;

const path = (scope: Scope) => ({ workspace_id: scope.workspaceId, project_id: scope.projectId });
const runsKey = (scope: Scope | undefined, issueKey?: string | null) => ["coding-runs", scope?.projectId, issueKey];

const STATUS_LABELS: Record<CodingRunStatus, string> = {
  awaiting_approval: "Waiting for approval",
  rejected: "Rejected",
  queued: "Starting",
  running: "Coding",
  changes_ready: "Changes ready",
  pr_opened: "PR opened",
  draft_ready: "Draft ready",
  no_changes: "No changes",
  failed: "Failed",
  recovery_required: "Needs recovery",
  stopped: "Stopped",
};

/** A turn's status in words, saying where a local one waits. */
export function statusLabel(run: Pick<CodingRun, "status" | "location" | "runner_name">): string {
  if (run.location === "local" && run.status === "queued") return "Waiting for your computer";
  if (run.location === "local" && run.status === "running") return `Coding on ${run.runner_name ?? "your computer"}`;
  return STATUS_LABELS[run.status];
}

export function codingDraftHref(scope: Scope, runId: string): string {
  return `/v1/workspaces/${encodeURIComponent(scope.workspaceId)}/projects/${encodeURIComponent(scope.projectId)}/coding/runs/${encodeURIComponent(runId)}/draft.patch`;
}

/** Where a coding session opens in Codes. */
export function sessionHref(workspaceSlug: string, projectKey: string, sessionId: string): string {
  return `/w/${workspaceSlug}/codes?project=${encodeURIComponent(projectKey)}&session=${encodeURIComponent(sessionId)}`;
}

const ACTIVE: CodingRunStatus[] = ["awaiting_approval", "queued", "running", "changes_ready"];
export const isActive = (run: Pick<CodingRun, "status">) => ACTIVE.includes(run.status);

/** Whether this project's issues can be coded here, and by which tool. */
export function useCodingAvailability(scope: Scope | undefined) {
  return useQuery({
    queryKey: ["coding", scope?.projectId],
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding", { params: { path: path(scope!) } })),
    enabled: Boolean(scope),
    staleTime: 60_000,
  });
}

/** One issue's coding runs, newest first; polled while one waits or works. */
export function useCodingRuns(scope: Scope | undefined, issueKey: string | null | undefined) {
  return useQuery({
    queryKey: runsKey(scope, issueKey),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs", {
          params: { path: path(scope!), query: { issue: issueKey! } },
        }),
      ),
    enabled: Boolean(scope && issueKey),
    refetchOnMount: "always",
    refetchInterval: (query) => pace(query.state.data),
  });
}

function useCodingMutation<T, R = CodingRun>(scope: Scope | undefined, issueKey: string, fn: (scope: Scope, arg: T) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (arg: T) => fn(scope!, arg),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["coding-runs", scope?.projectId] });
      void queryClient.invalidateQueries({ queryKey: ["coding-sessions"] });
      void queryClient.invalidateQueries({ queryKey: ["coding-session", scope?.projectId] });
      void queryClient.invalidateQueries({ queryKey: ["coding-run", scope?.projectId] });
      if (scope) void queryClient.invalidateQueries({ queryKey: ["agent", scope.projectId] });
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
      // Approving assigns the issue to the coding tool and moves it to in progress.
      if (scope) for (const queryKey of issueQueriesOf(scope)) void queryClient.invalidateQueries({ queryKey });
    },
  });
}

export type CodingLocation = Schemas["CodingLocation"];

/** Ask Kai to code an issue: on the platform (`cloud`) or on your own computer (`local`, through `dotrix runner`). */
export function useStartCoding(
  scope: Scope | undefined,
  issueKey: string,
  approvalMode: ApprovalMode | null = null,
  location: CodingLocation = "cloud",
  agent: Schemas["CodingAgent"] | null = null,
  model: string | null = null,
  workMode: "plan" | "build" = "build",
  effort: string | null = null,
) {
  return useCodingMutation(
    scope,
    issueKey,
    (s, { note, baseBranch, helper, threadId }: { note: string | null; baseBranch?: string; helper?: CodingHelper | null; threadId?: string | null }) => {
      // Effort: one of the model's levels, or `default` (none sent). A worker (Code's /explore, /test, …) starts the turn.
      const body = {
        approval_mode: approvalMode,
        location,
        agent,
        model,
        work_mode: workMode,
        effort: effort ?? "default",
        helper: helper ?? null,
        thread_id: threadId ?? null,
      };
      return issueKey
        ? unwrap(
            api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/issues/{key}/runs", {
              params: { path: { ...path(s), key: issueKey } },
              body: { ...body, note },
            }),
          )
        : unwrap(
            api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions", {
              params: { path: path(s) },
              body: { ...body, note: note ?? "", base_branch: baseBranch || null },
            }),
          );
    },
  );
}

export function useDecideCoding(scope: Scope | undefined, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, { runId, decision, reason }: { runId: string; decision: "approve" | "reject"; reason?: string | null }) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/decision", {
        params: { path: { ...path(s), coding_run_id: runId } },
        body: { decision, reason: reason || null },
      }),
    ),
  );
}

export function useStopCoding(scope: Scope | undefined, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, runId: string) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/stop", {
        params: { path: { ...path(s), coding_run_id: runId } },
      }),
    ),
  );
}

/** Undo a pushed turn: a new turn whose commit reverts it on the session's branch (approved like any turn). */
export function useRevertCoding(scope: Scope | undefined, issueKey: string, approvalMode: ApprovalMode | null = null) {
  return useCodingMutation(scope, issueKey, (s, runId: string) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/revert", {
        params: { path: { ...path(s), coding_run_id: runId } },
        body: { approval_mode: approvalMode },
      }),
    ),
  );
}

/** Settle a run whose outcome is uncertain: check GitHub (adopt or open its PR, or run the turn again), or discard it. */
export function useRecoverCoding(scope: Scope | undefined, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, { runId, action }: { runId: string; action: "check" | "discard" }) =>
    unwrap(
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/recover", {
        params: { path: { ...path(s), coding_run_id: runId } },
        body: { action },
      }),
    ),
  );
}

/** A run's refresh pace: quick while it works, slower while it waits for a decision. */
function pace(runs: Pick<CodingRun, "status">[] | undefined): number | false {
  if (!runs?.some(isActive)) return false;
  return runs.some((r) => r.status === "running" || r.status === "queued") ? 2_000 : 10_000;
}

/** The workspace's coding sessions (Chat's Coding tab), latest activity first. */
export function useCodingSessions(workspaceId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["coding-sessions", workspaceId],
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/coding/sessions", { params: { path: { workspace_id: workspaceId! } } })),
    enabled: Boolean(workspaceId) && enabled,
    refetchOnMount: "always",
    refetchInterval: (query) => (query.state.data?.some(isActive) ? 5_000 : false),
  });
}

// The sessions this page follows over a stream right now: their turns arrive as they change, so
// nothing polls them.
const followed = new Set<string>();
const watchers = new Set<() => void>();
function follow(sessionId: string, on: boolean): void {
  if (on === followed.has(sessionId)) return;
  if (on) followed.add(sessionId);
  else followed.delete(sessionId);
  watchers.forEach((notify) => notify());
}
const watch = (notify: () => void) => {
  watchers.add(notify);
  return () => void watchers.delete(notify);
};

/** A session's turns, first to latest; polled while one waits or works, unless a stream follows it. */
export function useCodingSession(scope: Scope | undefined, sessionId: string | null | undefined) {
  const live = useSyncExternalStore(watch, () => Boolean(sessionId && followed.has(sessionId)));
  return useQuery({
    queryKey: ["coding-session", scope?.projectId, sessionId],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}", {
          params: { path: { ...path(scope!), session_id: sessionId! } },
        }),
      ),
    enabled: Boolean(scope && sessionId),
    refetchOnMount: "always",
    // A command Kai left running goes on between turns: the session is looked at again until it finishes.
    refetchInterval: (query) => (live ? false : pace(query.state.data) || (keepsRunning(query.state.data) ? 15_000 : false)),
  });
}

/** Whether the session's latest turn lists a command of Kai's still running (`background-running`, not since finished). */
function keepsRunning(turns: CodingRun[] | undefined): boolean {
  const latest = turns?.at(-1);
  if (!latest) return false;
  const states = new Map<string, string>();
  for (const e of latest.events)
    if (e.ref?.startsWith("command:") && e.kind.startsWith("background-") && e.kind !== "background-output") states.set(e.ref, e.kind);
  return [...states.values()].includes("background-running");
}

/** The message Kai is writing in a session's working turn, by turn, as the stream sends it (`live`). */
const liveKey = (sessionId: string | null | undefined) => ["coding-live", sessionId];
type LiveTexts = Record<string, string>;

/** What Kai has written so far of the message it's writing in each working turn of a session ("" or absent: none). */
export function useCodingLive(sessionId: string | null | undefined): LiveTexts {
  return (
    useQuery({
      queryKey: liveKey(sessionId),
      queryFn: () => ({}) as LiveTexts,
      enabled: false,
      staleTime: Infinity,
      gcTime: 60_000,
    }).data ?? {}
  );
}

/**
 * Follow a session as it happens (Codes' open session): the server sends its turns each time one
 * moves, straight into `useCodingSession`'s data, and the message Kai is writing as it's written
 * (`useCodingLive`). While a turn waits or works only; a dropped connection goes back to polling
 * until it's open again.
 */
export function useCodingSessionStream(scope: Scope | undefined, sessionId: string | null | undefined, active: boolean): StreamConnection {
  const queryClient = useQueryClient();
  const [attempt, setAttempt] = useState(0);
  const [connection, setConnection] = useState<StreamConnection>("live");
  const failures = useRef(0);
  useEffect(() => {
    if (!scope || !sessionId || !active || typeof EventSource === "undefined") {
      setConnection("live");
      return;
    }
    let source: EventSource | undefined;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let statuses = "";
    const onOffline = () => {
      if (!closed) setConnection("offline");
    };
    const onOnline = () => {
      if (closed) return;
      clearTimeout(retry);
      failures.current = 0;
      setConnection("reconnecting");
      setAttempt((a) => a + 1);
    };
    if (typeof window !== "undefined") {
      window.addEventListener("offline", onOffline);
      window.addEventListener("online", onOnline);
    }
    const messages = new Map<string, number>(); // each turn's recorded messages: a new one replaces its live text
    const setLive = (runId: string, text: string) =>
      queryClient.setQueryData<LiveTexts>(liveKey(sessionId), (live) => {
        const next = { ...(live ?? {}) };
        if (text) next[runId] = text;
        else delete next[runId];
        return next;
      });
    // An EventSource can't refresh an expired session itself: check it's current first.
    void ensureSession().then(() => {
      if (closed) return;
      source = new EventSource(`/v1/workspaces/${scope.workspaceId}/projects/${scope.projectId}/coding/sessions/${sessionId}/stream`);
      const stream = source;
      stream.addEventListener("open", () => {
        failures.current = 0;
        if (!closed) setConnection("live");
        follow(sessionId, true);
        // A new connection starts afresh: the server sends whatever is still being written, and a message
        // that finished while we were away is in the turns it sends first.
        queryClient.setQueryData<LiveTexts>(liveKey(sessionId), {});
      });
      stream.addEventListener("turns", (event) => {
        const turns = JSON.parse((event as MessageEvent).data) as CodingRun[];
        queryClient.setQueryData(["coding-session", scope.projectId, sessionId], turns);
        for (const turn of turns) {
          const count = turn.events.filter((e) => e.kind === "text").length;
          if ((messages.get(turn.id) ?? count) < count || turn.status !== "running") setLive(turn.id, "");
          messages.set(turn.id, count);
        }
        // A turn moved on (or its CI/PR check state changed): the lists that show its status follow.
        const now = turns.map((turn) => `${turn.id}:${turn.status}:${turn.ci_state ?? ""}:${turn.pr_state ?? ""}`).join();
        if (statuses && statuses !== now) {
          void queryClient.invalidateQueries({ queryKey: ["coding-sessions"] });
          void queryClient.invalidateQueries({ queryKey: ["coding-runs", scope.projectId] });
          void queryClient.invalidateQueries({ queryKey: ["agent", scope.projectId] });
          void queryClient.invalidateQueries({ queryKey: ["notifications"] });
        }
        statuses = now;
      });
      stream.addEventListener("live", (event) => {
        const { run_id: runId, text } = JSON.parse((event as MessageEvent).data) as { run_id: string; text: string };
        setLive(runId, text);
      });
      // Nothing waits or works any more: the server is done, so don't let EventSource reconnect.
      stream.addEventListener("end", () => {
        stream.close();
        if (!closed) setConnection("live");
        follow(sessionId, false);
      });
      stream.onerror = () => {
        stream.close();
        follow(sessionId, false);
        if (!closed) {
          setConnection(typeof navigator !== "undefined" && !navigator.onLine ? "offline" : "reconnecting");
          retry = setTimeout(() => setAttempt((a) => a + 1), Math.min(1000 * 2 ** failures.current++, 15_000));
        }
      };
    });
    return () => {
      closed = true;
      clearTimeout(retry);
      source?.close();
      follow(sessionId, false);
      if (typeof window !== "undefined") {
        window.removeEventListener("offline", onOffline);
        window.removeEventListener("online", onOnline);
      }
    };
  }, [scope, sessionId, active, queryClient, attempt]);
  return active ? connection : "live";
}

/** One run (a notification's coding approval). */
export function useCodingRun(scope: Scope | undefined, runId: string | null | undefined) {
  return useQuery({
    queryKey: ["coding-run", scope?.projectId, runId],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}", {
          params: { path: { ...path(scope!), coding_run_id: runId! } },
        }),
      ),
    enabled: Boolean(scope && runId),
    refetchOnMount: "always",
    refetchInterval: (query) => pace(query.state.data ? [query.state.data] : undefined),
  });
}

/** Another turn in a session: the same agent, on its branch and PR. */
export function useFollowUp(scope: Scope | undefined, sessionId: string, issueKey: string, approvalMode: ApprovalMode | null = null) {
  return useCodingMutation(
    scope,
    issueKey,
    (
      s,
      request:
        | string
        | {
            message: string;
            work_mode: "plan" | "build";
            source_plan_id?: string;
            step_by_step?: boolean;
            effort?: string | null;
            helper?: CodingHelper | null;
          },
    ) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}/turns", {
          params: { path: { ...path(s), session_id: sessionId } },
          body: {
            step_by_step: false,
            ...(typeof request === "string" ? { message: request, work_mode: "build" as const } : request),
            approval_mode: approvalMode,
          },
        }),
      ),
  );
}

const sessionPath = (s: Scope, sessionId: string) => ({ ...path(s), session_id: sessionId });

const inputsKey = (scope: Scope | undefined, sessionId: string) => ["coding-inputs", scope?.projectId, sessionId];

/** Your messages to a session while Kai worked (steered into the turn, or queued for the next), polled while any wait. */
export function useCodingInputs(scope: Scope | undefined, sessionId: string, enabled = true) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: inputsKey(scope, sessionId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}/inputs", {
          params: { path: sessionPath(scope!, sessionId) },
        }),
      ),
    enabled: Boolean(scope && sessionId && enabled),
    refetchInterval: (q) => ((q.state.data ?? []).some((i) => ["pending", "sending", "accepted"].includes(i.status)) ? 1500 : false),
  });
  // A queued message that became a turn: the session has a new turn to show.
  const delivered = (query.data ?? [])
    .map((i) => (i.kind === "queue" ? i.delivered_run_id : null))
    .filter(Boolean)
    .sort()
    .join(",");
  useEffect(() => {
    if (scope && delivered) void client.invalidateQueries({ queryKey: ["coding-session", scope.projectId, sessionId] });
  }, [client, scope, sessionId, delivered]);
  return query;
}

/** The server's answer when Kai's turn had finished before the message arrived (coding/inputs.py): send a follow-up instead. */
const NOT_WORKING = "Kai isn't working in this session";

/** Steer Kai's working turn, or queue a message for its next. Resolves to null when the turn had already finished
 * (the page hadn't seen it end yet): send the message as a follow-up instead. */
export function useSendCodingInput(scope: Scope | undefined, sessionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["CodingInputCreate"]) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}/inputs", {
          params: { path: sessionPath(scope!, sessionId) },
          body,
        }),
      ).catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 409 && e.problem?.detail?.startsWith(NOT_WORKING)) return null;
        throw e;
      }),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: () => void client.invalidateQueries({ queryKey: inputsKey(scope, sessionId) }),
  });
}

/** Take back a message Kai doesn't have yet. */
export function useCancelCodingInput(scope: Scope | undefined, sessionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (inputId: string) =>
      unwrap(
        api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}/inputs/{input_id}", {
          params: { path: { ...sessionPath(scope!, sessionId), input_id: inputId } },
        }),
      ),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: () => void client.invalidateQueries({ queryKey: inputsKey(scope, sessionId) }),
  });
}

/** Rename, pin, or archive a session. */
export function useUpdateSession(scope: Scope | undefined, sessionId: string, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, body: Schemas["CodingSessionUpdate"]) =>
    unwrap(
      api.PATCH("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}", { params: { path: sessionPath(s, sessionId) }, body }),
    ),
  );
}

/** Close a session: no more turns on its branch. */
export function useCloseSession(scope: Scope | undefined, sessionId: string, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, _: void) =>
    unwrap(api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}/close", { params: { path: sessionPath(s, sessionId) } })),
  );
}

/** Delete a session's cloud sandbox (warm or asleep); the session stays and its next turn starts fresh. */
export function useDeleteSandbox(scope: Scope | undefined, sessionId: string, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, _: void) =>
    unwrap(
      api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}/sandbox", { params: { path: sessionPath(s, sessionId) } }),
    ),
  );
}

export function useDeleteSession(scope: Scope | undefined, sessionId: string, issueKey: string) {
  return useCodingMutation(scope, issueKey, (s, _: void) =>
    unwrap(api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/sessions/{session_id}", { params: { path: sessionPath(s, sessionId) } })),
  );
}

export type CodingTree = Schemas["CodingTree"];
export type CodingFile = Schemas["CodingFile"];
type CodingEventRead = Schemas["CodingEventRead"];

const ACTIVE_TURN: CodingRunStatus[] = ["queued", "running"];

/** A turn's changes as a unified diff (the panel's Changes); refreshed while the turn works. */
export function useCodingDiff(scope: Scope | undefined, run: Pick<CodingRun, "id" | "status"> | undefined) {
  return useQuery({
    // The status in the key: when the turn moves on (finished, changes ready), the diff is fetched once more.
    queryKey: ["coding-run", scope?.projectId, run?.id, "diff", run?.status],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/diff", {
          params: { path: { ...path(scope!), coding_run_id: run!.id } },
        }),
      ),
    enabled: Boolean(scope && run),
    placeholderData: (previous, query) => (query?.queryKey[2] === run?.id ? previous : undefined), // the same turn's, while its next status loads
    refetchInterval: run && ACTIVE_TURN.includes(run.status) ? 5_000 : false,
  });
}

/** Every file as a turn leaves the repository (the panel's Files). */
export function useCodingTree(
  scope: Scope | undefined,
  run: Pick<CodingRun, "id" | "status" | "base_sha"> | undefined,
  enabled: boolean,
  worktree: string | null = null,
) {
  // A turn coding on this computer (the desktop app): its worktree as it is now, read every few seconds.
  const here = worktree ? desktop() : null;
  return useQuery<CodingTree>({
    queryKey: ["coding-run", scope?.projectId, run?.id, "tree", run?.status, worktree],
    queryFn: async () =>
      here
        ? { base_sha: run!.base_sha ?? "", ...(await here.worktree.tree(worktree!)) }
        : unwrap(
            api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/tree", {
              params: { path: { ...path(scope!), coding_run_id: run!.id } },
            }),
          ),
    enabled: Boolean(scope && run?.base_sha) && enabled,
    retry: false,
    staleTime: here ? 0 : 30_000,
    refetchInterval: here && run?.status === "running" ? 3000 : false,
  });
}

export function useCodingTerminal(scope: Scope | undefined, runId: string | undefined) {
  return useMutation({
    mutationFn: (command: string) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/terminal", {
          params: { path: { ...path(scope!), coding_run_id: runId! } },
          body: { command },
        }),
      ),
  });
}

/** One file before a turn and after it (on this computer: in its worktree, as it is now). */
export function useCodingFile(scope: Scope | undefined, runId: string | undefined, filePath: string | null, worktree: string | null = null, working = false) {
  const here = worktree ? desktop() : null;
  return useQuery<CodingFile>({
    queryKey: ["coding-run", scope?.projectId, runId, "file", filePath, worktree],
    queryFn: () =>
      here
        ? here.worktree.file(worktree!, filePath!)
        : unwrap(
            api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/file", {
              params: { path: { ...path(scope!), coding_run_id: runId! }, query: { path: filePath! } },
            }),
          ),
    enabled: Boolean(scope && runId && filePath),
    retry: false,
    staleTime: here ? 0 : 30_000,
    refetchInterval: here && working ? 3000 : false,
  });
}

/**
 * Every event of a turn (its commands and their output, for the panel's Terminal). While the turn
 * works, only what's new since the last one read is fetched, each time the turn reports more.
 */
export function useCodingEvents(scope: Scope | undefined, run: Pick<CodingRun, "id" | "status" | "event_count"> | undefined, enabled: boolean) {
  const queryClient = useQueryClient();
  const queryKey = ["coding-run", scope?.projectId, run?.id, "events"];
  const query = useQuery({
    queryKey,
    queryFn: async () => {
      const all: CodingEventRead[] = [...(queryClient.getQueryData<CodingEventRead[]>(queryKey) ?? [])];
      let after = all.at(-1)?.seq ?? -1;
      for (let page = 0; page < 10; page++) {
        const got = await unwrap(
          api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/runs/{coding_run_id}/events", {
            params: { path: { ...path(scope!), coding_run_id: run!.id }, query: { after, limit: 500 } },
          }),
        );
        all.push(...got.events);
        if (got.next == null) break;
        after = got.next;
      }
      return all;
    },
    enabled: Boolean(scope && run) && enabled,
    staleTime: Infinity,
  });
  // The turn said more, or moved on: read what's new.
  const { refetch, data } = query;
  const have = data?.length ?? null;
  const count = run?.event_count ?? 0;
  const status = run?.status;
  const asked = useRef("");
  useEffect(() => {
    if (have == null || !enabled || !run?.id) return;
    const mark = `${run.id}:${count}:${status}`;
    if (asked.current === mark) return;
    const loadedJustNow = !asked.current.startsWith(`${run.id}:`);
    asked.current = mark;
    if (!loadedJustNow || count > have) void refetch();
  }, [refetch, have, count, status, enabled, run?.id]);
  return query;
}

/** Published code evidence is shared with the task; coding conversations remain private. */
export function useSharedCodingOutcomes(scope: Scope | undefined, key: string) {
  return useQuery({
    queryKey: ["shared-coding-outcomes", scope?.workspaceId, scope?.projectId, key],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/issues/{key}/outcomes", {
          params: { path: { ...path(scope!), key } },
        }),
      ),
    enabled: Boolean(scope && key),
    refetchInterval: 15000,
  });
}
