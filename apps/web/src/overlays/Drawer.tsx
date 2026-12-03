// Task drawer: a side panel or
// full page with the task's fields, description, subtasks (each with its own view), attachments,
// comments (@mentions, reactions), and activity.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

import { closeDrawer, copy, openPop, toggleDone, toggleFavTask, updateTask } from "../core/actions";
import { canManageIssues } from "../core/can";
import { TY } from "../core/constants";
import { Ic } from "../core/icons";
import { openModal } from "../core/more";
import { currentSlug, go } from "../core/nav";
import { TODAY, ago, diffD, fmtDate, parse } from "../core/utils";
import { attachmentRemoved } from "../data/live";
import { D, S, isOver, logAct, mutate, pColor, proj, render, who } from "../data/store";
import { useTask, useTaskDetail } from "../data/tasks";
import type { Task } from "../data/types";
import { CodingSection } from "../features/coding";
import {
  CellAssignee,
  CellDue,
  CellPrio,
  CellProject,
  CellStatus,
  CommentBox,
  CommentItem,
  Rte,
  SubtaskView,
  Subtasks,
  handleFiles,
  uploads,
} from "../features/tasks";
import { Av, FT, FilePrev, Lbl, fileType } from "../ui/helpers";
import { toast } from "../ui/toast";

const css = (o: Record<string, string | number>) => o as CSSProperties;

export function Drawer() {
  const id = S.ui.drawer;
  const { task: t, find } = useTask(id);
  const detail = useTaskDetail(t);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (t && ref.current && !ref.current.contains(document.activeElement)) ref.current.focus({ preventScroll: true });
  }, [id]);
  useEffect(() => {
    if (!t) return;
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !S.ui.pop && !S.ui.modals.length) closeDrawer();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [id]);
  if (!t) return null;
  const p = proj(t.project)!;
  const u = S.ui;
  const { comments: cs, activity: acts, attachments: atts } = detail;
  const sd = t.subtasks.filter((s) => s.done).length;
  const tab = u.drawerTab;
  const ups = uploads.filter((x) => x.task === t.id);
  const sub = u.subOpen && u.subOpen.tid === t.id ? t.subtasks.find((s) => s.id === u.subOpen!.sid) : undefined;
  const prop = (icon: string, label: string, val: ReactNode) => (
    <>
      <dt>
        <Ic n={icon} s={14} />
        {label}
      </dt>
      <dd>{val}</dd>
    </>
  );
  return (
    <>
      {u.drawerFull && <div className="drawer-scrim full enter" onClick={closeDrawer} />}
      <aside ref={ref} className={`drawer enter ${u.drawerFull ? "full" : ""}`} role="dialog" aria-modal={u.drawerFull} aria-labelledby="d-h" tabIndex={-1}>
        <h2 className="sr" id="d-h">
          {sub ? "Subtask: " + sub.title : "Task: " + t.title}
        </h2>
        <div className="drawer-h">
          <button className="pillbtn" onClick={() => go("project", { id: p.key, tab: "board" })} style={{ fontSize: 12.5 }}>
            <span className="pdot" style={css({ "--c": pColor(p) })} />
            {p.name}
          </button>
          <span className="faint">/</span>
          <span className="mono faint" style={{ fontSize: 11.5, padding: "0 6px" }}>
            {t.key}
          </span>
          <span className="sp" />
          <button
            className={`btn btn-sm ${t.status === "done" ? "btn-secondary" : "btn-ghost"}`}
            onClick={() => toggleDone(t.id)}
            disabled={t.status !== "done" && !canManageIssues()}
            style={t.status === "done" ? { color: "var(--green)" } : undefined}
          >
            <Ic n={t.status === "done" ? "circle-check" : "circle"} s={14} />
            <span className="hide-m">{t.status === "done" ? "Completed" : "Mark complete"}</span>
          </button>
          <button
            className="ibtn ibtn-sm"
            onClick={() => toggleFavTask(t.id)}
            data-tip={t.fav ? "Unfavorite" : "Favorite"}
            aria-pressed={t.fav}
            aria-label="Favorite"
            style={t.fav ? { color: "var(--amber)" } : undefined}
          >
            <Ic n="star" s={15} />
          </button>
          <button
            className="ibtn ibtn-sm"
            onClick={() => void copy(`${location.origin}/w/${currentSlug()}/p/${p.key}/board?task=${t.key}`)}
            data-tip="Copy link"
            aria-label="Copy link"
          >
            <Ic n="link" s={15} />
          </button>
          <button
            className="ibtn ibtn-sm hide-m"
            onClick={() => ((u.drawerFull = !u.drawerFull), render())}
            data-tip={u.drawerFull ? "Side panel" : "Full page"}
            aria-label="Toggle full page"
          >
            <Ic n={u.drawerFull ? "minimize-2" : "maximize-2"} s={15} />
          </button>
          <button className="ibtn ibtn-sm" onClick={(e) => openPop(e.currentTarget, "ctx", { ctx: "task", id: t.id })} aria-label="More">
            <Ic n="ellipsis" s={15} />
          </button>
          <button className="ibtn ibtn-sm" onClick={closeDrawer} data-tip="Close  Esc" aria-label="Close">
            <Ic n="x" s={16} />
          </button>
        </div>
        <div className="drawer-b">
          {sub ? (
            <SubtaskView key={sub.id} t={t} s={sub} />
          ) : (
            <>
              {t.status === "done" ? (
                <div className="alert ok" style={{ marginBottom: 12 }}>
                  <Ic n="circle-check" s={15} />
                  <span>
                    Completed {t.completedAt ? ago(t.completedAt) : ""}.{" "}
                    <button className="link" onClick={() => toggleDone(t.id)}>
                      Reopen task
                    </button>
                  </span>
                </div>
              ) : isOver(t) ? (
                <div className="alert danger" style={{ marginBottom: 12 }}>
                  <Ic n="clock-alert" s={15} />
                  <span>
                    Overdue by {-diffD(parse(t.due)!, TODAY)} day{-diffD(parse(t.due)!, TODAY) > 1 ? "s" : ""}.{" "}
                    <button className="link" onClick={(e) => openPop(e.currentTarget, "date", { id: t.id, field: "due" })}>
                      Reschedule
                    </button>
                  </span>
                </div>
              ) : null}
              <DrawerTitle t={t} />
              <dl className="kv" style={{ marginTop: 12, ...(u.drawerFull ? { gridTemplateColumns: "112px minmax(0,1fr) 112px minmax(0,1fr)" } : {}) }}>
                {prop("circle-dot", "Status", <CellStatus t={t} />)}
                {prop("signal-high", "Priority", <CellPrio t={t} />)}
                {prop("user", "Assignee", <CellAssignee t={t} />)}
                {prop("calendar", "Due date", <CellDue t={t} />)}
                {prop(
                  "calendar-arrow-up",
                  "Start date",
                  <button className={`pillbtn ${t.start ? "" : "empty"}`} onClick={(e) => openPop(e.currentTarget, "date", { id: t.id, field: "start" })}>
                    <Ic n="calendar" s={13} />
                    {t.start ? fmtDate(t.start) : "Set date"}
                  </button>,
                )}
                {prop("folder", "Project", <CellProject t={t} />)}
                {prop(
                  TY[t.type].icon,
                  "Type",
                  <button
                    className="pillbtn"
                    aria-label={`Type: ${TY[t.type].name}`}
                    aria-haspopup="menu"
                    onClick={(e) => openPop(e.currentTarget, "issue-type", { id: t.id })}
                  >
                    <Ic n={TY[t.type].icon} s={13} />
                    {TY[t.type].name}
                  </button>,
                )}
                {prop(
                  "tag",
                  "Labels",
                  <button
                    className={`pillbtn ${t.labels.length ? "" : "empty"}`}
                    onClick={(e) => openPop(e.currentTarget, "labels", { id: t.id })}
                    style={{ flexWrap: "wrap", height: "auto", minHeight: 26, padding: "3px 7px" }}
                  >
                    {t.labels.length ? (
                      t.labels.map((l) => <Lbl key={l} id={l} />)
                    ) : (
                      <>
                        <Ic n="tag" s={13} />
                        Add labels
                      </>
                    )}
                  </button>,
                )}
                {prop(
                  "repeat",
                  "Repeat",
                  <button
                    className={`pillbtn ${t.recur ? "" : "empty"}`}
                    disabled={!canManageIssues()}
                    onClick={(e) => openPop(e.currentTarget, "recur", { id: t.id })}
                  >
                    <Ic n="repeat" s={13} />
                    {t.recur || "Does not repeat"}
                  </button>,
                )}
                {prop(
                  "timer",
                  "Estimate",
                  <button className={`pillbtn ${t.estimate ? "" : "empty"}`} onClick={(e) => openPop(e.currentTarget, "estimate", { id: t.id })}>
                    <Ic n="timer" s={13} />
                    {t.estimate || "Add estimate"}
                  </button>,
                )}
                {prop(
                  "git-branch",
                  "Blocked by",
                  <button
                    className={`pillbtn ${t.deps.length ? "" : "empty"}`}
                    onClick={(e) => openPop(e.currentTarget, "deps", { id: t.id })}
                    style={{ height: "auto", minHeight: 26, flexWrap: "wrap" }}
                  >
                    {t.deps.length ? (
                      t.deps.map((d) =>
                        find(d) ? (
                          <span key={d} style={{ display: "contents" }}>
                            <span className="depchip mono" style={{ fontSize: 11, padding: "1px 5px", borderRadius: 4, background: "var(--surface-3)" }}>
                              {find(d)!.key}
                            </span>
                            <span className="trunc" style={{ maxWidth: 160 }}>
                              {find(d)!.title}
                            </span>
                          </span>
                        ) : null,
                      )
                    ) : (
                      <>
                        <Ic n="git-branch" s={13} />
                        None
                      </>
                    )}
                  </button>,
                )}
              </dl>
              {detail.state !== "ready" ? (
                // The list rows carry no description — typing into an empty editor now would
                // overwrite the real one on blur; wait for the detail query instead.
                <div className="dsec">
                  <h3>Description</h3>
                  {detail.state === "error" ? (
                    <div className="muted">
                      The description didn't load.{" "}
                      <button className="btn btn-link" onClick={detail.retry}>
                        Try again
                      </button>
                    </div>
                  ) : (
                    <div className="muted">Loading…</div>
                  )}
                </div>
              ) : (
                <Rte t={t} desc={detail.desc} md={detail.md} />
              )}
              <Subtasks t={t} sd={sd} />
              <div className="dsec">
                <div className="dsec-h">
                  <h3>Attachments</h3>
                  <span className="cnt">{atts.length}</span>
                  <div className="acts">
                    <label className="btn btn-sm btn-ghost" style={{ cursor: "pointer" }}>
                      <Ic n="upload" s={13} />
                      Upload
                      <input type="file" multiple hidden onChange={(e) => handleFiles(e.target.files, { project: t.project, task: t.id })} />
                    </label>
                  </div>
                </div>
                {ups.map((x) => (
                  <div key={x.id} className="upl" style={{ marginBottom: 6 }}>
                    <span className="ftype" style={css({ "--c": FT[fileType(x.name)]!.c })}>
                      <Ic n={FT[fileType(x.name)]!.i} s={14} />
                    </span>
                    <div className="grow">
                      <div className="row">
                        <span className="trunc">{x.name}</span>
                        <span className="sp" />
                        <span className="faint num" style={{ fontSize: 11 }}>
                          {x.pct}%
                        </span>
                      </div>
                      <div className="prog" style={{ marginTop: 5 }}>
                        <i style={css({ "--p": x.pct / 100 })} />
                      </div>
                    </div>
                  </div>
                ))}
                {atts.length > 0 ? (
                  <div className="att">
                    {atts.map((f) => (
                      <div key={f.id} className="attc" onClick={() => openModal({ type: "filePreview", file: f, tid: t.id })} role="button" tabIndex={0}>
                        <FilePrev f={f} />
                        <div className="fi">
                          <div className="trunc" style={{ fontWeight: 500 }}>
                            {f.name}
                          </div>
                          <div className="faint">
                            {FT[f.type]?.n || "File"} · {f.size}
                          </div>
                        </div>
                        <button
                          className="ibtn ibtn-xs x"
                          aria-label="Remove attachment"
                          onClick={(e) => {
                            e.stopPropagation();
                            mutate(() => {
                              t.attachments = t.attachments.filter((a) => a.id !== f.id);
                              logAct("removed a file from", t);
                            });
                            attachmentRemoved(t, f.id);
                            toast(`Removed ${f.name}`);
                          }}
                        >
                          <Ic n="x" s={12} />
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  !ups.length && (
                    <label
                      className="dropzone"
                      style={{ padding: 12 }}
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.preventDefault();
                        handleFiles(e.dataTransfer.files, { project: t.project, task: t.id });
                      }}
                    >
                      <Ic n="paperclip" s={15} />
                      <span>Drop files or click to attach</span>
                      <input type="file" multiple hidden onChange={(e) => handleFiles(e.target.files, { project: t.project, task: t.id })} />
                    </label>
                  )
                )}
              </div>
              <CodingSection t={t} />
              <div className="dsec">
                <div className="tabs" style={{ marginBottom: 6 }}>
                  {(
                    [
                      ["comments", "Comments", cs.length],
                      ["activity", "Activity", acts.length],
                    ] as const
                  ).map(([k, n, c]) => (
                    <button key={k} className={`tab ${tab === k ? "on" : ""}`} onClick={() => ((u.drawerTab = k), render())}>
                      {n}
                      <span className="cnt">{c}</span>
                    </button>
                  ))}
                </div>
                {tab === "comments" ? (
                  <>
                    {cs.length ? (
                      cs.map((c) => <CommentItem key={c.id} c={c} />)
                    ) : (
                      <p className="faint" style={{ fontSize: 13, margin: "10px 0" }}>
                        No comments yet. Start the conversation.
                      </p>
                    )}
                    <div className="row" style={{ alignItems: "flex-start", gap: 10, marginTop: 8 }}>
                      <Av id={D().me} cls="md" tip={false} />
                      <CommentBox t={t} />
                    </div>
                  </>
                ) : (
                  <div style={{ paddingTop: 4 }}>
                    {acts.map((a) => (
                      <div key={a.id} className="act-line">
                        <span className="ico">
                          <Av id={a.by} cls="sm" tip={false} />
                        </span>
                        <span className="grow">
                          <b>{a.by === D().me ? "You" : who(a.by)?.name}</b> {a.verb.replace(/ of$/, "")}
                          {a.extra ? " " + a.extra : ""}
                        </span>
                        <time className="faint" style={{ fontSize: 11.5 }}>
                          {ago(a.at)}
                        </time>
                      </div>
                    ))}
                    <div className="act-line">
                      <span className="ico">
                        <Ic n="plus" s={13} />
                      </span>
                      <span className="grow">Task created</span>
                      <time className="faint" style={{ fontSize: 11.5 }}>
                        {ago(t.created)}
                      </time>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </aside>
    </>
  );
}

function DrawerTitle({ t }: { t: Task }) {
  const [v, setV] = useState(t.title);
  useEffect(() => setV(t.title), [t.id, t.title]);
  return (
    <textarea
      className="ttl-edit"
      id="d-title"
      rows={1}
      value={v}
      onChange={(e) => {
        setV(e.target.value);
        e.target.style.height = "auto";
        e.target.style.height = e.target.scrollHeight + "px";
      }}
      onBlur={() => v.trim() && v.trim() !== t.title && updateTask(t.id, { title: v.trim() })}
      onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), e.currentTarget.blur())}
      aria-label="Task title"
    />
  );
}
