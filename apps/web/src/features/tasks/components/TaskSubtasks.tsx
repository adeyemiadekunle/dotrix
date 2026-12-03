import { useState } from "react";

import { changeSubtasks, createTask, openPop } from "../../../core/actions";
import { canManageIssues } from "../../../core/can";
import { Ic } from "../../../core/icons";
import { TODAY, diffD, parse, relDate, uid } from "../../../core/utils";
import { S, logAct, mutate, render, save, who } from "../../../data/store";
import type { Subtask, Task } from "../../../data/types";
import { Av, ProgBar } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";

function toggleSub(t: Task, s: Subtask) {
  const done = !s.done;
  mutate(() => {
    changeSubtasks(t, (items) => items.map((x) => (x.id === s.id ? { ...x, done } : x)));
    logAct(done ? "completed subtask on" : "reopened subtask on", t, `“${s.title}”`);
  });
}

function openTaskById(id: string) {
  S.ui.drawer = id;
  S.ui.subOpen = null;
  render();
}

export function SubtaskView({ t, s }: { t: Task; s: Subtask & { note?: string } }) {
  const i = t.subtasks.indexOf(s);
  const [title, setTitle] = useState(s.title);
  const nav = (d: number) => {
    const n = t.subtasks[i + d];
    if (n) {
      S.ui.subOpen = { tid: t.id, sid: n.id };
      render();
    }
  };
  const promote = () => {
    if (!canManageIssues()) return;
    let n: Task | undefined;
    mutate(() => {
      n = createTask({
        title: s.title,
        project: t.project,
        status: s.done ? "done" : "todo",
        assignee: s.assignee || t.assignee,
        priority: t.priority,
        due: s.due || null,
        labels: [...t.labels],
        desc: s.note ? `<p>${s.note}</p>` : "",
      });
      changeSubtasks(t, (items) => items.filter((x) => x.id !== s.id));
      logAct("converted a subtask of", t, `into ${n.key}`);
    });
    S.ui.subOpen = null;
    render();
    toast(`Converted to ${n!.key}`, { action: "Open", onAction: () => openTaskById(n!.id) });
  };
  return (
    <div className="subview">
      <button
        className="pillbtn"
        onClick={() => ((S.ui.subOpen = null), render())}
        style={{ margin: "-4px 0 14px -7px", fontSize: 12.5, color: "var(--text-2)" }}
      >
        <Ic n="arrow-left" s={14} />
        <span className="trunc" style={{ maxWidth: 420 }}>
          {t.title}
        </span>
      </button>
      <div className="row" style={{ gap: 10, alignItems: "flex-start" }}>
        <input
          type="checkbox"
          className="check round"
          style={{ marginTop: 9 }}
          checked={s.done}
          onChange={() => toggleSub(t, s)}
          aria-label={s.done ? "Mark subtask not done" : "Mark subtask done"}
        />
        <textarea
          className="ttl-edit"
          rows={1}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={() => {
            if (title.trim() && title.trim() !== s.title) {
              const next = title.trim();
              mutate(() => changeSubtasks(t, (items) => items.map((x) => (x.id === s.id ? { ...x, title: next } : x))));
            }
          }}
          onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), e.currentTarget.blur())}
          aria-label="Subtask title"
          style={s.done ? { textDecoration: "line-through", color: "var(--text-3)" } : undefined}
        />
      </div>
      <div className="faint" style={{ fontSize: 12, margin: "4px 0 0 26px" }}>
        Subtask {i + 1} of {t.subtasks.length} · {s.done ? "Done" : "Open"}
      </div>
      <dl className="kv" style={{ marginTop: 16 }}>
        <dt>
          <Ic n="user" s={14} />
          Assignee
        </dt>
        <dd>
          <button
            className={`pillbtn ${s.assignee ? "" : "empty"}`}
            disabled={!canManageIssues()}
            onClick={(e) => openPop(e.currentTarget, "subassignee", { id: t.id, i })}
          >
            <Av id={s.assignee} cls="sm" tip={false} />
            <span>{s.assignee ? who(s.assignee)?.name : "Unassigned"}</span>
          </button>
        </dd>
        <dt>
          <Ic n="calendar" s={14} />
          Due date
        </dt>
        <dd>
          <button className={`pillbtn ${s.due ? "" : "empty"}`} onClick={(e) => openPop(e.currentTarget, "date", { id: t.id, i, field: "subdue" })}>
            <Ic n="calendar" s={13} />
            <span className="num">{s.due ? relDate(s.due) : "Set date"}</span>
          </button>
        </dd>
        <dt>
          <Ic n="folder" s={14} />
          Parent
        </dt>
        <dd>
          <button className="pillbtn" onClick={() => ((S.ui.subOpen = null), render())}>
            <span className="mono faint" style={{ fontSize: 11 }}>
              {t.key}
            </span>
            {t.title}
          </button>
        </dd>
      </dl>
      <div className="dsec">
        <div className="dsec-h">
          <h3 id="s-note-l">Notes</h3>
        </div>
        <textarea
          className="textarea"
          rows={4}
          defaultValue={s.note || ""}
          onChange={(e) => {
            s.note = e.target.value;
            save();
          }}
          placeholder="Add details, links, or acceptance criteria…"
          aria-labelledby="s-note-l"
        />
      </div>
      <div className="dsec row" style={{ gap: 6, flexWrap: "wrap" }}>
        <button className="btn btn-secondary btn-sm" onClick={promote} disabled={!canManageIssues()}>
          <Ic n="arrow-up-right" s={13} />
          Convert to task
        </button>
        <span className="sp" />
        <button className="btn btn-sm btn-ghost" onClick={() => nav(-1)} disabled={i === 0} aria-label="Previous subtask">
          <Ic n="chevron-left" s={14} />
          Previous
        </button>
        <button className="btn btn-sm btn-ghost" onClick={() => nav(1)} disabled={i === t.subtasks.length - 1} aria-label="Next subtask">
          Next
          <Ic n="chevron-right" s={14} />
        </button>
        <button
          className="btn btn-sm btn-danger-ghost"
          onClick={() => {
            S.ui.subOpen = null;
            mutate(() => {
              changeSubtasks(t, (items) => items.filter((x) => x.id !== s.id));
              logAct("removed a subtask from", t, `“${s.title}”`);
            });
          }}
        >
          <Ic n="trash-2" s={13} />
          Delete
        </button>
      </div>
    </div>
  );
}

export function Subtasks({ t, sd }: { t: Task; sd: number }) {
  const [v, setV] = useState("");
  return (
    <div className="dsec">
      <div className="dsec-h">
        <h3>Subtasks</h3>
        <span className="cnt num">
          {sd}/{t.subtasks.length}
        </span>
        {t.subtasks.length > 0 && (
          <span style={{ width: 90, display: "flex" }}>
            <ProgBar v={Math.round((sd / t.subtasks.length) * 100)} cls={sd === t.subtasks.length ? "green" : ""} />
          </span>
        )}
      </div>
      {t.subtasks.map((s) => (
        <div key={s.id} className={`subt ${s.done ? "done" : ""}`}>
          <input
            type="checkbox"
            className="check"
            checked={s.done}
            onChange={() => toggleSub(t, s)}
            aria-label={`${s.done ? "Reopen" : "Complete"} subtask ${s.title}`}
          />
          <button className="s" onClick={() => ((S.ui.subOpen = { tid: t.id, sid: s.id }), render())}>
            {s.title}
          </button>
          {s.due && (
            <span className={`due ${!s.done && diffD(parse(s.due)!, TODAY) < 0 ? "over" : ""}`}>
              <Ic n="calendar" s={12} />
              {relDate(s.due)}
            </span>
          )}
          {s.assignee && <Av id={s.assignee} cls="sm" />}
          <button
            className="ibtn ibtn-xs x"
            onClick={() => ((S.ui.subOpen = { tid: t.id, sid: s.id }), render())}
            aria-label="Open subtask details"
            tabIndex={-1}
          >
            <Ic n="chevron-right" s={14} />
          </button>
        </div>
      ))}
      <div className="subt" style={{ color: "var(--text-3)" }}>
        <Ic n="plus" s={15} />
        <input
          className="inline-in"
          id="d-sub"
          value={v}
          onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && v.trim()) {
              const title = v.trim();
              mutate(() => {
                changeSubtasks(t, (items) => [...items, { id: uid("s"), title, done: false }]);
                logAct("added subtask to", t, `“${title}”`);
              });
              setV("");
            }
          }}
          placeholder="Add subtask"
          aria-label="Add subtask"
          style={{ fontSize: 13.5 }}
        />
      </div>
    </div>
  );
}
