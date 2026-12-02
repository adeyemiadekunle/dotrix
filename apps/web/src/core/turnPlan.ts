/** Kai's live task checklist emitted during a coding turn (`kind === "plan"`). */

export type TurnPlanStatus = "pending" | "in_progress" | "completed";

export interface TurnPlanItem {
  title: string;
  status: TurnPlanStatus;
}

export interface TurnPlanEvent {
  kind: string;
  text: string;
}

const VALID_STATUSES = new Set<TurnPlanStatus>(["pending", "in_progress", "completed"]);

/** Return the latest valid task plan from a turn's event stream, or an empty list if none was emitted. */
export function extractTurnPlan(events: readonly TurnPlanEvent[] | undefined): TurnPlanItem[] {
  if (!events?.length) return [];
  for (let i = events.length - 1; i >= 0; i--) {
    const event = events[i];
    if (!event || event.kind !== "plan" || !event.text) continue;
    try {
      const parsed: unknown = JSON.parse(event.text);
      if (!Array.isArray(parsed)) continue;
      const items: TurnPlanItem[] = [];
      for (const raw of parsed) {
        if (!raw || typeof raw !== "object") continue;
        const entry = raw as Record<string, unknown>;
        const title = typeof entry.title === "string" ? entry.title.trim() : "";
        if (!title) continue;
        const rawStatus = typeof entry.status === "string" ? entry.status : "pending";
        const status: TurnPlanStatus = VALID_STATUSES.has(rawStatus as TurnPlanStatus) ? (rawStatus as TurnPlanStatus) : "pending";
        items.push({ title, status });
      }
      if (items.length > 0) return items;
    } catch {
      continue;
    }
  }
  return [];
}

export function turnPlanProgress(items: readonly TurnPlanItem[]): { completed: number; active: TurnPlanItem | null; total: number } {
  const completed = items.filter((item) => item.status === "completed").length;
  const active = items.find((item) => item.status === "in_progress") ?? null;
  return { completed, active, total: items.length };
}
