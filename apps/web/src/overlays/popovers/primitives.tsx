import type { ReactNode } from "react";

import { updateTask } from "../../core/actions";
import { Ic } from "../../core/icons";
import { MONL, TODAY, WD, addD, diffD, fmtDate, iso, parse } from "../../core/utils";
import { S, render, task } from "../../data/store";
import type { Task } from "../../data/types";
import { taskForm } from "../../features/tasks";

export type P = NonNullable<typeof S.ui.pop> & Record<string, unknown>;

/** What a pick changes: the task, or the New task form. */
export function target(p: P): (Partial<Task> & Record<string, unknown>) | null {
  if (p.id === "__form") return taskForm() as unknown as Partial<Task> & Record<string, unknown>;
  return (task(p.id as string) as unknown as Partial<Task> & Record<string, unknown>) ?? null;
}

export function setField(p: P, patch: Partial<Task>) {
  if (p.id === "__form") {
    Object.assign(taskForm()!, patch);
    render();
    return;
  }
  updateTask(p.id as string, patch);
}

function startOfWeek(d: Date) {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  const diff = (x.getDay() - S.prefs.weekStart + 7) % 7;
  return addD(x, -diff);
}

interface Item {
  id: string;
  name: string;
  html?: ReactNode;
  on?: boolean;
  kbd?: string | number;
  act?: (id: string) => void;
}

export function PopList({ p, items, search, onPick }: { p: P; items: Item[]; search?: string; onPick: (id: string) => void }) {
  const q = String(p.q || "").toLowerCase();
  const list = items.filter((it) => !q || it.name.toLowerCase().includes(q));
  return (
    <>
      {search && (
        <div className="pin">
          <input autoFocus placeholder={search} value={String(p.q || "")} aria-label={search} onChange={(e) => ((p.q = e.target.value), render())} />
        </div>
      )}
      {list.map((it) => (
        <button key={it.id} className="mi" role="menuitemradio" aria-checked={Boolean(it.on)} onClick={() => (it.act ?? onPick)(it.id)}>
          {it.html}
          <span className="trunc">{it.name}</span>
          {it.kbd != null && (
            <span className="r">
              <kbd>{it.kbd}</kbd>
            </span>
          )}
          {it.on && (
            <span className="ck">
              <Ic n="check" s={14} />
            </span>
          )}
        </button>
      ))}
      {!list.length && (
        <div className="mi faint" style={{ cursor: "default" }}>
          No matches
        </div>
      )}
    </>
  );
}

export function MiniCal({ p, val, onPick }: { p: P; val: string | null | undefined; onPick: (v: string) => void }) {
  const m = parse(p.m as string)!;
  const start = startOfWeek(new Date(m.getFullYear(), m.getMonth(), 1));
  const cells = Array.from({ length: 42 }, (_, i) => addD(start, i));
  const wdn = Array.from({ length: 7 }, (_, i) => WD[(i + S.prefs.weekStart) % 7]!.slice(0, 2));
  const month = (d: number) => {
    p.m = iso(new Date(m.getFullYear(), m.getMonth() + d, 1));
    render();
  };
  return (
    <div style={{ padding: "6px 6px 2px", width: 252 }}>
      <div className="row" style={{ marginBottom: 6 }}>
        <b style={{ fontWeight: 600, fontSize: 13, paddingLeft: 4 }}>
          {MONL[m.getMonth()]} {m.getFullYear()}
        </b>
        <span className="sp" />
        <button className="ibtn ibtn-xs" onClick={() => month(-1)} aria-label="Previous month">
          <Ic n="chevron-left" s={14} />
        </button>
        <button className="ibtn ibtn-xs" onClick={() => month(1)} aria-label="Next month">
          <Ic n="chevron-right" s={14} />
        </button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(7,1fr)", gap: 2, textAlign: "center", fontSize: 11 }}>
        {wdn.map((d, i) => (
          <span key={i} className="faint" style={{ padding: "3px 0" }}>
            {d}
          </span>
        ))}
        {cells.map((d) => {
          const ds = iso(d);
          const on = ds === val;
          const today = diffD(d, TODAY) === 0;
          return (
            <button
              key={ds}
              className="num cal-day"
              onClick={() => onPick(ds)}
              aria-label={fmtDate(ds, true)}
              style={{
                height: 30,
                borderRadius: 6,
                fontSize: 12,
                ...(on
                  ? { background: "var(--acc)", color: "var(--on-accent)", fontWeight: 600 }
                  : today
                    ? { color: "var(--acc)", fontWeight: 600, boxShadow: "inset 0 0 0 1px var(--accent-line)" }
                    : d.getMonth() !== m.getMonth()
                      ? { color: "var(--text-3)" }
                      : {}),
              }}
            >
              {d.getDate()}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** The table's columns (views/table): id, name, width. */
export const TCOLS: [string, string, number][] = [
  ["title", "Task", 314],
  ["status", "Status", 132],
  ["priority", "Priority", 112],
  ["assignee", "Assignee", 156],
  ["due", "Due date", 112],
  ["start", "Start date", 112],
  ["labels", "Labels", 180],
  ["deps", "Dependencies", 150],
  ["estimate", "Estimate", 92],
  ["created", "Created", 112],
  ["project", "Project", 156],
];
