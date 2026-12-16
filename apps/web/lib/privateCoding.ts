import type { Schemas } from "@kunl/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, errorMessage, unwrap } from "@/lib/api";
import { toast } from "../src/ui/toast";

export type PrivateSession = Schemas["PrivateSessionRead"];
export type PrivateSessionCreate = Schemas["PrivateSessionCreate"];
export type PrivateTurnSummary = Schemas["PrivateTurnSummary"];
export type PrivateTurnRead = Schemas["PrivateTurnRead"];
export type CodingEventRead = Schemas["CodingEventRead"];
export type CloudTurnReadiness = Schemas["CloudTurnReadiness"];
export type PrivateTurnHandoffCreate = Schemas["PrivateTurnHandoffCreate"];
export type PrivateTurnHandoffRead = Schemas["PrivateTurnHandoffRead"];
type CodingRunStatus = Schemas["CodingRunStatus"];

const ACTIVE_STATUSES: CodingRunStatus[] = ["awaiting_approval", "queued", "running", "changes_ready"];

export const isPrivateTurnActive = (status: CodingRunStatus): boolean => ACTIVE_STATUSES.includes(status);

export const privateCodingKeys = {
  sessions: (userId: string | undefined, workspaceId: string | undefined) => ["private-coding", "sessions", userId ?? "", workspaceId ?? ""] as const,
  session: (userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) =>
    ["private-coding", "session", userId ?? "", workspaceId ?? "", sessionId ?? ""] as const,
  readiness: (userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) =>
    ["private-coding", "readiness", userId ?? "", workspaceId ?? "", sessionId ?? ""] as const,
  turns: (userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) =>
    ["private-coding", "turns", userId ?? "", workspaceId ?? "", sessionId ?? ""] as const,
  turn: (userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined, runId: string | undefined) =>
    ["private-coding", "turn", userId ?? "", workspaceId ?? "", sessionId ?? "", runId ?? ""] as const,
  handoffs: (userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) =>
    ["private-coding", "handoffs", userId ?? "", workspaceId ?? "", sessionId ?? ""] as const,
};

export function privateSessionHref(workspaceSlug: string, sessionId: string): string {
  return `/w/${workspaceSlug}/codes?private=${encodeURIComponent(sessionId)}`;
}

export function usePrivateCodingSessions(userId: string | undefined, workspaceId: string | undefined) {
  return useQuery({
    queryKey: privateCodingKeys.sessions(userId, workspaceId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions", {
          params: { path: { workspace_id: workspaceId! } },
        }),
      ),
    enabled: Boolean(userId && workspaceId),
  });
}

export function usePrivateCodingSession(
  userId: string | undefined,
  workspaceId: string | undefined,
  sessionId: string | undefined,
  initialData?: PrivateSession | null,
) {
  return useQuery({
    queryKey: privateCodingKeys.session(userId, workspaceId, sessionId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
        }),
      ),
    enabled: Boolean(userId && workspaceId && sessionId),
    initialData: initialData ?? undefined,
    retry: false,
  });
}

export function usePrivateCloudReadiness(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: privateCodingKeys.readiness(userId, workspaceId, sessionId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/cloud-readiness", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
        }),
      ),
    enabled: Boolean(userId && workspaceId && sessionId),
    staleTime: 30_000,
    retry: false,
  });
}

export function usePrivateTurns(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: privateCodingKeys.turns(userId, workspaceId, sessionId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
        }),
      ),
    enabled: Boolean(userId && workspaceId && sessionId),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data?.some((turn) => isPrivateTurnActive(turn.status)) ? 2500 : false;
    },
  });
}

export function usePrivateTurn(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined, runId: string | undefined) {
  return useQuery({
    queryKey: privateCodingKeys.turn(userId, workspaceId, sessionId, runId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns/{run_id}", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId!, run_id: runId! } },
        }),
      ),
    enabled: Boolean(userId && workspaceId && sessionId && runId),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data && isPrivateTurnActive(data.status) ? 2500 : false;
    },
  });
}

interface EventsState {
  scopeKey: string;
  events: CodingEventRead[];
  lastSeq: number;
  loading: boolean;
  error: string | null;
}

const EMPTY_EVENTS: EventsState = {
  scopeKey: "",
  events: [],
  lastSeq: -1,
  loading: false,
  error: null,
};

function mergeEvents(existing: CodingEventRead[], incoming: CodingEventRead[]): { merged: CodingEventRead[]; lastSeq: number } {
  if (!incoming.length) {
    const lastSeq = existing.length ? existing[existing.length - 1].seq : -1;
    return { merged: existing, lastSeq };
  }
  const bySeq = new Map<number, CodingEventRead>();
  for (const item of existing) bySeq.set(item.seq, item);
  for (const item of incoming) bySeq.set(item.seq, item);
  const merged = Array.from(bySeq.values()).sort((a, b) => a.seq - b.seq);
  return { merged, lastSeq: merged.length ? merged[merged.length - 1].seq : -1 };
}

/** Durable cursor-paged event replay for one private coding turn, isolated by user, workspace, session, and run. */
export function usePrivateTurnEvents(
  userId: string | undefined,
  workspaceId: string | undefined,
  sessionId: string | undefined,
  runId: string | undefined,
  active: boolean,
) {
  const scopeKey = `${userId ?? ""}:${workspaceId ?? ""}:${sessionId ?? ""}:${runId ?? ""}`;
  const enabled = Boolean(userId && workspaceId && sessionId && runId);
  const [state, setState] = useState<EventsState>(() => ({ ...EMPTY_EVENTS, scopeKey }));
  const generationRef = useRef(0);
  const lastSeqRef = useRef(-1);

  useEffect(() => {
    generationRef.current += 1;
    const gen = generationRef.current;
    lastSeqRef.current = -1;

    if (!enabled) {
      setState({ ...EMPTY_EVENTS, scopeKey });
      return;
    }

    setState({ scopeKey, events: [], lastSeq: -1, loading: true, error: null });
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const poll = async () => {
      let after = lastSeqRef.current;
      let hasMore = false;
      try {
        for (let pageIndex = 0; pageIndex < 10; pageIndex += 1) {
          const page = await unwrap(
            api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns/{run_id}/events", {
              params: {
                path: { workspace_id: workspaceId!, session_id: sessionId!, run_id: runId! },
                query: { after, limit: 300 },
              },
            }),
          );
          if (cancelled || generationRef.current !== gen) return;
          if (page.events.length > 0) {
            setState((prev) => {
              if (prev.scopeKey !== scopeKey) return prev;
              const { merged, lastSeq } = mergeEvents(prev.events, page.events);
              lastSeqRef.current = lastSeq;
              return { scopeKey, events: merged, lastSeq, loading: false, error: null };
            });
          } else {
            setState((prev) => (prev.scopeKey === scopeKey && (prev.loading || prev.error !== null) ? { ...prev, loading: false, error: null } : prev));
          }
          if (page.next === null || page.next === undefined) {
            hasMore = false;
            break;
          }
          hasMore = true;
          after = page.next;
          lastSeqRef.current = Math.max(lastSeqRef.current, page.next);
        }
        setState((prev) => (prev.scopeKey === scopeKey && (prev.loading || prev.error !== null) ? { ...prev, loading: false, error: null } : prev));
      } catch (err) {
        if (cancelled || generationRef.current !== gen) return;
        setState((prev) => (prev.scopeKey === scopeKey ? { ...prev, loading: false, error: errorMessage(err) } : prev));
      }
      if (!cancelled && generationRef.current === gen) {
        if (hasMore) {
          timer = setTimeout(() => void poll(), 0);
        } else if (active) {
          timer = setTimeout(() => void poll(), 2000);
        }
      }
    };

    void poll();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [enabled, scopeKey, userId, workspaceId, sessionId, runId, active]);

  if (state.scopeKey !== scopeKey) {
    return { events: [] as CodingEventRead[], loading: enabled, error: null as string | null };
  }
  return { events: state.events, loading: state.loading, error: state.error };
}

function useInvalidatePrivate(userId: string | undefined, workspaceId: string | undefined, sessionId?: string | undefined) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: privateCodingKeys.sessions(userId, workspaceId) });
    if (sessionId) {
      void queryClient.invalidateQueries({ queryKey: privateCodingKeys.session(userId, workspaceId, sessionId) });
      void queryClient.invalidateQueries({ queryKey: privateCodingKeys.readiness(userId, workspaceId, sessionId) });
      void queryClient.invalidateQueries({ queryKey: privateCodingKeys.turns(userId, workspaceId, sessionId) });
      void queryClient.invalidateQueries({ queryKey: privateCodingKeys.handoffs(userId, workspaceId, sessionId) });
      void queryClient.invalidateQueries({ queryKey: ["private-coding", "turn", userId ?? "", workspaceId ?? "", sessionId] });
    }
  };
}

export function useCreatePrivateSession(userId: string | undefined, workspaceId: string | undefined) {
  const invalidate = useInvalidatePrivate(userId, workspaceId);
  return useMutation({
    mutationFn: (body: PrivateSessionCreate) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions", {
          params: { path: { workspace_id: workspaceId! } },
          body,
        }),
      ),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: invalidate,
  });
}

export function useStartPrivateTurn(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  const invalidate = useInvalidatePrivate(userId, workspaceId, sessionId);
  return useMutation({
    mutationFn: ({ message, afterRunId, location = "cloud" }: { message: string; afterRunId?: string | null; location?: "cloud" | "local" }) =>
      afterRunId
        ? unwrap(
            api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns", {
              params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
              body: { message, after_run_id: afterRunId, location },
            }),
          )
        : unwrap(
            api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/first-turn", {
              params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
              body: { message, location },
            }),
          ),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: invalidate,
  });
}

export function usePrivateTurnDecision(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  const invalidate = useInvalidatePrivate(userId, workspaceId, sessionId);
  return useMutation({
    mutationFn: ({ runId, isFirstTurn, decision, reason }: { runId: string; isFirstTurn: boolean; decision: "approve" | "reject"; reason?: string }) =>
      isFirstTurn
        ? unwrap(
            api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/first-turn/decision", {
              params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
              body: { decision, reason },
            }),
          )
        : unwrap(
            api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns/{run_id}/decision", {
              params: { path: { workspace_id: workspaceId!, session_id: sessionId!, run_id: runId } },
              body: { decision, reason },
            }),
          ),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: invalidate,
  });
}

export function useStopPrivateTurn(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  const invalidate = useInvalidatePrivate(userId, workspaceId, sessionId);
  return useMutation({
    mutationFn: ({ runId, isFirstTurn }: { runId: string; isFirstTurn: boolean }) =>
      isFirstTurn
        ? unwrap(
            api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/first-turn/stop", {
              params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
            }),
          )
        : unwrap(
            api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns/{run_id}/stop", {
              params: { path: { workspace_id: workspaceId!, session_id: sessionId!, run_id: runId } },
            }),
          ),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: invalidate,
  });
}

export function useRecoverPrivateTurn(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  const invalidate = useInvalidatePrivate(userId, workspaceId, sessionId);
  return useMutation({
    mutationFn: ({ runId }: { runId: string }) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns/{run_id}/recover", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId!, run_id: runId } },
        }),
      ),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: invalidate,
  });
}

export function usePrivateSessionHandoffs(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: privateCodingKeys.handoffs(userId, workspaceId, sessionId),
    queryFn: () =>
      unwrap(
        api.GET("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/handoffs", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId! } },
        }),
      ),
    enabled: Boolean(userId && workspaceId && sessionId),
  });
}

export function useHandoffPrivateTurn(userId: string | undefined, workspaceId: string | undefined, sessionId: string | undefined) {
  const invalidate = useInvalidatePrivate(userId, workspaceId, sessionId);
  return useMutation({
    mutationFn: ({ runId, body }: { runId: string; body: PrivateTurnHandoffCreate }) =>
      unwrap(
        api.POST("/v1/workspaces/{workspace_id}/coding/private-sessions/{session_id}/turns/{run_id}/handoff", {
          params: { path: { workspace_id: workspaceId!, session_id: sessionId!, run_id: runId } },
          body,
        }),
      ),
    onSuccess: (res) => toast(`Handed off to ${res.destination_issue_key}`),
    onError: (e) => toast(errorMessage(e), { kind: "err" }),
    onSettled: invalidate,
  });
}
