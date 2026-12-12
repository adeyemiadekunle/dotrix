import { apiFetch, problemMessage, unwrap, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/queryClient";
import { forgetSlots } from "@/lib/store-slots";
import { MutationObserver, type QueryKey } from "@tanstack/react-query";

import { D, render } from "../store";
import type { Task } from "../types";
import { toast } from "../../ui/toast";

export type W = Schemas["WorkspaceWithRole"];

/** Run after a real workspace loads (account.ts adds its pending invites). */
export const onLoaded: (() => void)[] = [];

/** Where the store's data comes from right now. */
export const live = {
  mode: "idle" as "idle" | "demo" | "loading" | "live" | "error",
  slug: null as string | null,
  ws: null as W | null,
  error: "",
  /** The bridge set it once the directory queries (members, agents, projects) have landed — the shell waits on it. */
  dirReady: false,
};
export const isLive = () => live.mode === "live";
export const isDemo = () => live.mode === "demo";

/** What a change can show up in, by the first part of a query's key: refetched once the API has answered. */
export const ISSUES = ["issues", "activity", "notifications", "graph", "search", "audit", "project-readiness", "coding-sessions", "coding", "agent-activity"];
export const PROJECTS = ["projects", "issues", "activity", "audit", "notifications", "search", "project-readiness"];
export const MEMBERS = ["members", "projects", "audit"];
export const NOTIFICATIONS = ["notifications"];
export const KNOWLEDGE = ["knowledge", "graph", "search", "activity", "audit", "project-readiness", "repo-knowledge"];
export const DOCUMENTS = ["documents", ...KNOWLEDGE];
export const AUTOMATIONS = ["automations", "audit"];
export const refresh = (kinds: readonly string[]) => void queryClient.invalidateQueries({ predicate: (q) => kinds.includes(q.queryKey[0] as string) });

/** Writes in flight, by kind of query: a kind is refetched only when the last write touching it settles. */
const inFlight = new Map<string, number>();
/** Kinds a refused change left wrong on screen: refetched once no write to them is in flight. */
const owed = new Set<string>();
const flying = (kind: string) => inFlight.get(kind) ?? 0;

export const wsId = () => live.ws!.id;
export const projectPath = (pid: string) => ({ workspace_id: wsId(), project_id: pid });

export function failed(what: string, e: unknown) {
  const msg = e instanceof Error ? e.message : "";
  toast(`${what} didn't save${msg ? `: ${msg}` : ""}`, { kind: "err", ms: 6000 });
}

type Req<T> = Promise<{ data?: T; error?: unknown; response: Response }>;
export interface Write<T> {
  /** What a refusal names ("“Fix the login” didn't save: …"); empty says nothing. */
  what: string;
  /** The caches it changes (by key prefix): kept as they were, to put back if the API refuses it. */
  touches: QueryKey[];
  /** The change, made in those caches at once; every screen and the store's lists read them. */
  show?: () => void;
  request: () => Req<T>;
  /** The kinds of query to refetch once it has settled (see ISSUES and the rest). */
  refresh: readonly string[];
  /** The API's answer, put where the screens read it. */
  done?: (r: T) => void | Promise<void>;
  /** After a refusal, once the caches are back as they were. */
  undone?: () => void;
}

/** A change, as a TanStack mutation: shown in the query cache at once (refetches of what it touches are
 * cancelled, so a stale answer can't land over it), sent, then refetched from what the API has. A refusal
 * puts the caches back as they were and says why. Resolves with the API's answer, or undefined if refused. */
export function write<T>(w: Write<T>): Promise<T | undefined> {
  let before: [QueryKey, unknown][] = [];
  // Counted before anything async, so a write started later sees this one in flight.
  const kinds = [...new Set([...w.refresh, ...w.touches.map((k) => String(k[0]))])];
  for (const k of kinds) inFlight.set(k, flying(k) + 1);
  const m = new MutationObserver<T, unknown, void>(queryClient, {
    mutationKey: ["write", ...w.refresh.slice(0, 1)],
    onMutate: async () => {
      await Promise.all(w.touches.map((k) => queryClient.cancelQueries({ queryKey: k })));
      before = w.touches.flatMap((k) => queryClient.getQueriesData({ queryKey: k }));
      w.show?.();
      render();
    },
    mutationFn: () => unwrap(w.request()),
    onSuccess: (r) => w.done?.(r),
    onError: (e) => {
      // Another change to the same caches is in flight: restoring the snapshot would wipe it too, so the
      // refetch once they have all settled corrects this one instead.
      const overlapped = w.touches.some((k) => flying(String(k[0])) > 1);
      if (overlapped) for (const k of w.refresh) owed.add(k);
      else {
        for (const [k, d] of before) queryClient.setQueryData(k, d);
        // A change the store made in place that never reached a cache goes too.
        forgetSlots();
      }
      if (w.what) failed(w.what, e);
      w.undone?.();
      render();
    },
    onSettled: () => {
      const due: string[] = [];
      for (const k of kinds) {
        const n = flying(k) - 1;
        if (n > 0) inFlight.set(k, n);
        else inFlight.delete(k);
      }
      for (const k of w.refresh) if (!flying(k)) due.push(k);
      for (const k of owed) if (!flying(k)) due.push(k);
      for (const k of due) owed.delete(k);
      if (due.length) refresh(due);
    },
  });
  return m.mutate().catch(() => undefined);
}

export type WIssue = Schemas["WorkspaceIssue"];
type Row = { key: string; project_id: string };
/** Every workspace-scoped issues cache (the filtered list variants and the starred-keys set share this prefix). */
export const issuesCaches = { queryKey: ["issues", "workspace"] } as const;
export const isRow = (t: Pick<Task, "key" | "project">) => (r: Row) => r.key === t.key && r.project_id === t.project;
/** Change a task's rows in every issue list. */
export const patchIssueRows = (t: Task, patch: (r: WIssue) => Partial<WIssue>) => {
  const it = isRow(t);
  queryClient.setQueriesData<WIssue[]>(issuesCaches, (rows) => rows?.map((r) => (it(r) ? { ...r, ...patch(r) } : r)));
};
/** The issue lists a new issue belongs in before the API has answered: not the starred or archived ones,
 * and a list of someone's issues only when it is theirs. */
const listsNewIssue = (key: readonly unknown[], row: WIssue) => {
  const f = key[3];
  if (key[2] !== live.ws?.id || !f || typeof f !== "object") return false;
  const { starred, archived, assignee, reporter, watching, status, type, label, due_before } = f as Record<string, unknown>;
  if (starred || watching || reporter || label || due_before || archived === "only") return false;
  if (assignee && !(assignee === "me" && row.assignee_user_id === D().me)) return false;
  if (Array.isArray(status) && !status.includes(row.status)) return false;
  return !(Array.isArray(type) && !type.includes(row.type));
};
/** Put a row for an issue being created into the lists it belongs in, so the board shows it at once. */
export const addIssueRow = (row: WIssue) => {
  queryClient.setQueriesData<WIssue[]>({ ...issuesCaches, predicate: (q) => listsNewIssue(q.queryKey, row) }, (rows) => (rows ? [...rows, row] : rows));
};
/** Take a task's rows out of every issue list. */
export const dropIssueRows = (t: Pick<Task, "key" | "project">) => {
  const it = isRow(t);
  queryClient.setQueriesData<WIssue[]>(issuesCaches, (rows) => rows?.filter((r) => !it(r)));
};
/** Change a cached list (one query), if it has loaded. */
export const patchList = <R>(key: QueryKey, fn: (rows: R[]) => R[]) => queryClient.setQueryData<R[]>(key, (rows) => rows && fn(rows));
/** Whether a list query has loaded: before it has, the store keeps its own list and a change goes there. */
export const loaded = (key: QueryKey) => queryClient.getQueryData(key) !== undefined;

export async function upload<T>(url: string, file: File, onProgress: (pct: number) => void): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  onProgress(15);
  const res = await apiFetch(url, { method: "POST", body });
  if (!res.ok) {
    const problem = (await res.json().catch(() => undefined)) as Parameters<typeof problemMessage>[0];
    throw new Error(problemMessage(problem) ?? "The file didn't upload");
  }
  return (await res.json()) as T;
}

/** Refetch the workspace's agents (Settings' agent edits): the store reads that query. */
export async function reloadAgents() {
  if (!isLive()) return;
  await queryClient.invalidateQueries({ queryKey: ["agents", live.ws!.id] });
}
