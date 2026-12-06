// One server-sent-events stream of an agent's reply as it's written, shared by a project's runs and conversations across projects.
import { useEffect, useRef, useState } from "react";

import { ensureSession } from "@/lib/api";

/** Live SSE connection state while following an active run. */
export type StreamConnection = "live" | "reconnecting" | "offline";

/** The reply as it's being written. */
export type ToolActivityStatus = "running" | "awaiting_approval" | "completed" | "rejected" | "failed";

export interface ToolActivity {
  tool_call_id: string;
  label: string;
  status: ToolActivityStatus;
  seq: number;
  activity_id?: string;
  approval_id?: string;
}

export function readToolActivity(value: unknown): ToolActivity | undefined {
  if (!value || typeof value !== "object") return;
  const { tool_call_id, label, status, seq, activity_id, approval_id } = value as Partial<ToolActivity>;
  if (typeof tool_call_id !== "string" || typeof label !== "string" || typeof seq !== "number") return;
  if (status !== "running" && status !== "awaiting_approval" && status !== "completed" && status !== "rejected" && status !== "failed") return;
  return {
    tool_call_id,
    label,
    status,
    seq,
    ...(typeof activity_id === "string" ? { activity_id } : {}),
    ...(typeof approval_id === "string" ? { approval_id } : {}),
  };
}

export function mergeToolActivity(...lists: ToolActivity[][]): ToolActivity[] {
  const rows = new Map<string, ToolActivity>();
  for (const row of lists.flat()) {
    const previous = rows.get(row.tool_call_id);
    if (!previous || row.seq > previous.seq) rows.set(row.tool_call_id, row);
  }
  return [...rows.values()];
}

export interface StreamedReply {
  /** The reply so far. */
  text: string;
  /** What the agent is doing right now ("Reading roadmap.md"), or null. */
  activity: string | null;
  tools: ToolActivity[];
  /** What it has thought so far, as its model summarises it (empty when it shows none). */
  thinking: string;
  /** Connection status while the stream is active. */
  connection: StreamConnection;
}

export type StreamEvent = "text" | "delta" | "activity" | "thinking_text" | "thinking" | "end";

interface Held {
  /** The run this state belongs to: state for another run is never shown. */
  key: string;
  text: string;
  activity: string | null;
  thinking: string;
}

const EMPTY = { text: "", thinking: "", activity: null as string | null };

/** The state for `key` after an event: state held for any other run starts over from empty. */
export function reduce(state: Held, key: string, event: StreamEvent, data = ""): Held {
  const base: Held = state.key === key ? state : { key, ...EMPTY };
  switch (event) {
    case "text":
      return { ...base, text: data, thinking: "" };
    case "delta":
      return { ...base, text: base.text + data };
    case "activity":
      return { ...base, activity: data };
    case "thinking_text":
      return { ...base, thinking: data };
    case "thinking":
      return { ...base, thinking: base.thinking + data };
    case "end":
      return { ...base, activity: null };
  }
}

/** The delay before reconnecting after the nth failure in a row: doubling from a second, to 15 seconds at most. */
export const retryDelay = (failures: number) => Math.min(1000 * 2 ** failures, 15_000);

/**
 * Follows a run's stream while `active` and `url` is set. A dropped connection reconnects (the server
 * sends the text so far again), a little later each time. State is kept with the run's `key`, so a
 * new run starts empty and a late event from an old stream changes nothing.
 */
export function useEventStream({ url, key, active, onEnd }: { url: string | undefined; key: string; active: boolean; onEnd?: () => void }): StreamedReply {
  const [toolState, setToolState] = useState<{ key: string; rows: ToolActivity[] }>({ key, rows: [] });
  const [state, setState] = useState<Held>({ key, ...EMPTY });
  const [connection, setConnection] = useState<StreamConnection>("live");
  const [attempt, setAttempt] = useState(0);
  const failures = useRef(0);
  const ended = useRef(onEnd);
  ended.current = onEnd;
  useEffect(() => {
    failures.current = 0;
    setConnection("live");
  }, [key]);
  useEffect(() => {
    if (!url || !active) {
      setConnection("live");
      return;
    }
    let source: EventSource | undefined;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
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
    // An EventSource can't refresh an expired session itself: check it's current first.
    void ensureSession().then(() => {
      if (closed) return;
      source = new EventSource(url);
      const stream = source;
      const read = (event: Event) => (JSON.parse((event as MessageEvent).data) as { text: string }).text;
      // Each connection (and each new step) starts with the text so far, then the thinking so far.
      for (const name of ["text", "delta", "activity", "thinking_text", "thinking"] as const) {
        stream.addEventListener(name, (e) => {
          if (closed) return;
          const data = read(e);
          setState((s) => reduce(s, key, name, data));
        });
      }
      stream.addEventListener("tool", (event) => {
        if (closed) return;
        const row = readToolActivity(JSON.parse(event.data));
        if (row) setToolState((previous) => ({ key, rows: mergeToolActivity(previous.key === key ? previous.rows : [], [row]) }));
      });
      // The stream ends when the run does (or wasn't running): don't let EventSource reconnect,
      // and fetch the finished run right away rather than at the next poll.
      stream.addEventListener("end", () => {
        stream.close();
        if (closed) return;
        setConnection("live");
        setState((s) => reduce(s, key, "end"));
        ended.current?.();
      });
      stream.addEventListener("open", () => {
        failures.current = 0;
        if (!closed) setConnection("live");
      });
      stream.onerror = () => {
        stream.close();
        if (!closed) {
          setConnection(typeof navigator !== "undefined" && !navigator.onLine ? "offline" : "reconnecting");
          retry = setTimeout(() => setAttempt((a) => a + 1), retryDelay(failures.current++));
        }
      };
    });
    return () => {
      closed = true;
      clearTimeout(retry);
      source?.close();
      if (typeof window !== "undefined") {
        window.removeEventListener("offline", onOffline);
        window.removeEventListener("online", onOnline);
      }
    };
  }, [url, key, active, attempt]);
  // Another run's state is never returned, not even for one render.
  const current = state.key === key ? state : { key, ...EMPTY };
  return {
    text: current.text,
    activity: current.activity,
    thinking: current.thinking,
    tools: toolState.key === key ? toolState.rows : [],
    connection: active ? connection : "live",
  };
}
