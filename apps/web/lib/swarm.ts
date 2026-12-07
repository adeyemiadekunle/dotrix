import type { Schemas } from "@dotrix/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "../src/ui/toast";

import { api, errorMessage, unwrap } from "./api";
import type { Scope } from "./issues";

export type SwarmState = Schemas["SwarmStateRead"];
export type SwarmMember = Schemas["SwarmMemberRead"];
export type SwarmMessage = Schemas["SwarmMessageRead"];

const SWARM_POLL_MS = 2000;

export function isSwarmTrigger(message: string): boolean {
  return /^\s*\/swarm(?:\s|$)/.test(message);
}

export function stripSwarmTrigger(message: string): string {
  return message.replace(/^\s*\/swarm(?:[ \t\r\n]+|$)/, "");
}

export function isSwarmActive(swarm: SwarmState | null | undefined): boolean {
  return swarm?.status === "active";
}

export function swarmRefetchInterval(swarm: SwarmState | null | undefined, keepPolling: boolean): number | false {
  return isSwarmActive(swarm) || keepPolling ? SWARM_POLL_MS : false;
}

const swarmPath = (s: Scope, threadId: string) => ({
  workspace_id: s.workspaceId,
  project_id: s.projectId,
  thread_id: threadId,
});

export const swarmKeys = {
  project: (s: Scope) => ["swarm", s.workspaceId, s.projectId] as const,
  thread: (s: Scope, threadId: string) => ["swarm", s.workspaceId, s.projectId, threadId] as const,
};

/** Thread-scoped Swarm roster and public message board, polled while active or while a turn is running. */
export function useThreadSwarm(scope: Scope | undefined, threadId: string | null, enabled = true, keepPolling = false) {
  return useQuery({
    queryKey: scope && threadId ? swarmKeys.thread(scope, threadId) : ["swarm", "none"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm", {
          params: { path: swarmPath(scope!, threadId!) },
        }),
      ),
    enabled: Boolean(scope && threadId) && enabled,
    refetchInterval: (query) => swarmRefetchInterval(query.state.data, keepPolling),
  });
}

/** Stop an active Swarm session on this thread. */
export function useStopSwarm(scope: Scope | undefined, threadId: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm/stop", {
          params: { path: swarmPath(scope!, threadId!) },
        }),
      ),
    onSuccess: (data) => {
      if (scope && threadId) queryClient.setQueryData(swarmKeys.thread(scope, threadId), data);
      toast("Swarm stopped");
    },
    onError: (error) => toast(errorMessage(error), { kind: "err" }),
    onSettled: async () => {
      if (!scope || !threadId) return;
      await queryClient.invalidateQueries({ queryKey: swarmKeys.thread(scope, threadId) });
      await queryClient.invalidateQueries({ queryKey: ["agent", scope.projectId] });
    },
  });
}

/** Permanently terminate a non-coordinator Swarm worker in this thread. */
export function useKillSwarmMember(scope: Scope | undefined, threadId: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name: string) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/threads/{thread_id}/swarm/members/{name}/kill", {
          params: { path: { ...swarmPath(scope!, threadId!), name } },
        }),
      ),
    onSuccess: (_data, name) => {
      toast(`Killed @${name}`);
    },
    onError: (error) => toast(errorMessage(error), { kind: "err" }),
    onSettled: async () => {
      if (!scope || !threadId) return;
      await queryClient.invalidateQueries({ queryKey: swarmKeys.thread(scope, threadId) });
      await queryClient.invalidateQueries({ queryKey: ["agent", scope.projectId] });
    },
  });
}
