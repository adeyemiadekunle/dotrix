import { useState, type ReactNode } from "react";

import { applyPatch, createTask, openPop, openTask } from "../../../core/actions";
import { canManageIssues } from "../../../core/can";
import { Ic } from "../../../core/icons";
import { closeModal, escapeHtml } from "../../../core/more";
import { MOD, fmtDate, uid } from "../../../core/utils";
import { filesAttached, isLive } from "../../../data/live";
import { D, S, mutate, pColor, proj, render, task, who, type Modal } from "../../../data/store";
import type { FileItem, Task } from "../../../data/types";
import { ModalHeader, modalCss } from "../../../shared/modal";
import { Av, FT, Lbl, PrPill, StPill, fileType, fsize } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";

type TaskForm = {
  title: string;
  desc: string;
  project: string;
  status: Task["status"];
  assignee: string | null;
  priority: Task["priority"];
  due: string | null;
  start: string | null;
  labels: string[];
  subtasks: Task["subtasks"];
  /** `file` is kept so a real workspace can upload it once the issue exists. */
  files: { name: string; size: string; type: string; file?: File }[];
  recur: string | null;
  type: Task["type"];
  more?: boolean;
};

function FormChip({ pop, label, field, children }: { pop: string; label: string; field?: string; children: ReactNode }) {
  return (
    <button type="button" className="pillbtn bordered" onClick={(e) => openPop(e.currentTarget, pop, { id: "__form", field })} aria-label={label}>
      {children}
    </button>
  );
}

/** The files picked in the form that can be uploaded (not just named). */
const picked = (files: TaskForm["files"]) => files.flatMap((x) => (x.file ? [x.file] : []));

export function TaskModal({ m }: { m: Modal }) {
  const f = m.form as TaskForm;
  const err = m.err as string | undefined;
  const p = proj(f.project);
  const set = (k: keyof TaskForm, v: unknown) => {
    (f as Record<string, unknown>)[k] = v;
    if (k === "title" && m.err && String(v).trim()) m.err = undefined;
    render();
  };
  const submit = () => {
    if (!m.edit && !canManageIssues()) return;
    const title = f.title.trim();
    if (!title) {
      m.err = "Give the task a name";
      return render();
    }
    m.err = undefined;
    const files = f.files.map((x) => ({ id: uid("a"), name: x.name, type: x.type, size: x.size, by: D().me, at: Date.now() }));
    const base: Partial<Task> = {
      title,
      project: f.project,
      status: f.status,
      assignee: f.assignee,
      priority: f.priority,
      due: f.due,
      start: f.start && f.due && f.start > f.due ? f.due : f.start,
      labels: f.labels,
      recur: f.recur,
      subtasks: f.subtasks,
      type: f.type,
    };
    if (m.edit) {
      const t = task(m.edit as string)!;
      mutate(() => {
        const descChanged =
          f.desc !==
          (t.desc || "")
            .replace(/<[^>]+>/g, " ")
            .replace(/\s+/g, " ")
            .trim();
        applyPatch(t, descChanged ? { ...base, desc: f.desc ? `<p>${escapeHtml(f.desc)}</p>` : "" } : base);
        if (!isLive()) t.attachments.push(...files);
      });
      if (isLive()) filesAttached(t, picked(f.files));
      closeModal();
      toast("Changes saved");
      return;
    }
    let t: Task | undefined;
    mutate(() => {
      t = createTask({ ...base, desc: f.desc ? `<p>${escapeHtml(f.desc)}</p>` : "", attachments: isLive() ? [] : files });
      if (!isLive()) files.forEach((x) => D().files.unshift({ ...x, project: t!.project, task: t!.id } as FileItem));
    });
    if (isLive()) filesAttached(t!, picked(f.files));
    if (f.more) {
      Object.assign(f, { title: "", desc: "", subtasks: [], files: [] });
      render();
      toast(t!.key.startsWith("new-") ? `Created “${t!.title}”` : `Created ${t!.key}`, { ms: 2000 });
      return;
    }
    closeModal();
    toast(`${t!.key.startsWith("new-") ? `Created “${t!.title}”` : `Created ${t!.key}`} in ${proj(t!.project)!.name}`, {
      action: "Open",
      onAction: () => openTask(t!.id),
    });
  };
  const [sub, setSub] = useState("");
  return (
    <>
      <ModalHeader id="task" title={m.edit ? "Edit task" : "New task"} sub={m.edit ? <span className="mono">{task(m.edit as string)?.key}</span> : undefined} />
      <form
        className="modal-b"
        style={{ gap: 12 }}
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="field">
          <label className="sr" htmlFor="f-title">
            Task name
          </label>
          <input
            className={`input input-lg ${err ? "is-error" : ""}`}
            id="f-title"
            value={f.title}
            onChange={(e) => set("title", e.target.value)}
            placeholder="Task name"
            autoFocus
            aria-invalid={Boolean(err)}
            style={{ fontSize: 15, fontWeight: 500 }}
          />
          {err && (
            <span className="err">
              <Ic n="circle-alert" s={12} />
              {err}
            </span>
          )}
        </div>
        <div className="field">
          <label className="sr" htmlFor="f-desc">
            Description
          </label>
          <textarea
            className="textarea"
            id="f-desc"
            value={f.desc}
            onChange={(e) => set("desc", e.target.value)}
            placeholder="Add a description… (optional)"
            rows={3}
          />
        </div>
        <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
          <FormChip pop="project" label="Project">
            <span className="pdot" style={modalCss({ "--c": pColor(p) })} />
            {p?.name || "Project"}
          </FormChip>
          <FormChip pop="status" label="Status">
            <StPill st={f.status} />
          </FormChip>
          {canManageIssues() && (
            <FormChip pop="assignee" label="Assignee">
              <Av id={f.assignee} cls="sm" tip={false} />
              {who(f.assignee)?.name || "Assignee"}
            </FormChip>
          )}
          <FormChip pop="priority" label="Priority">
            <PrPill p={f.priority} />
          </FormChip>
          <FormChip pop="date" label="Due date" field="due">
            <Ic n="calendar" s={13} />
            {f.due ? "Due " + fmtDate(f.due) : "Due date"}
          </FormChip>
          <FormChip pop="date" label="Start date" field="start">
            <Ic n="calendar-arrow-up" s={13} />
            {f.start ? "Starts " + fmtDate(f.start) : "Start date"}
          </FormChip>
          <FormChip pop="labels" label="Labels">
            {f.labels.length ? (
              f.labels.map((l) => <Lbl key={l} id={l} />)
            ) : (
              <>
                <Ic n="tag" s={13} />
                Labels
              </>
            )}
          </FormChip>
          {canManageIssues() && (
            <FormChip pop="recur" label="Repeat">
              <Ic n="repeat" s={13} />
              {f.recur || "Repeat"}
            </FormChip>
          )}
        </div>
        <div className="field">
          <span className="label">Subtasks</span>
          {f.subtasks.map((s, i) => (
            <div key={s.id} className="subt" style={{ padding: "0 4px" }}>
              <Ic n="circle" s={13} />
              <span className="s">{s.title}</span>
              <button type="button" className="ibtn ibtn-xs x" style={{ opacity: 1 }} onClick={() => (f.subtasks.splice(i, 1), render())} aria-label="Remove">
                <Ic n="x" s={12} />
              </button>
            </div>
          ))}
          <div className="inwrap">
            <Ic n="plus" s={14} />
            <input
              className="input"
              id="f-sub"
              value={sub}
              onChange={(e) => setSub(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  if (sub.trim()) {
                    f.subtasks.push({ id: uid("s"), title: sub.trim(), done: false });
                    setSub("");
                    render();
                  }
                }
              }}
              placeholder="Add a subtask and press Enter"
            />
          </div>
        </div>
        <div className="field">
          <span className="label">Attachments</span>
          {f.files.length > 0 && (
            <div className="col" style={{ gap: 4 }}>
              {f.files.map((x, i) => (
                <div key={i} className="upl" style={{ padding: "6px 10px" }}>
                  <span className="ftype" style={modalCss({ "--c": FT[x.type]!.c, width: 22, height: 22 })}>
                    <Ic n={FT[x.type]!.i} s={12} />
                  </span>
                  <span className="grow trunc">{x.name}</span>
                  <span className="faint" style={{ fontSize: 11.5 }}>
                    {x.size}
                  </span>
                  <button type="button" className="ibtn ibtn-xs" onClick={() => (f.files.splice(i, 1), render())} aria-label="Remove">
                    <Ic n="x" s={12} />
                  </button>
                </div>
              ))}
            </div>
          )}
          <label className="dropzone" style={{ padding: 10 }}>
            <Ic n="paperclip" s={14} />
            <span>Attach files</span>
            <input
              type="file"
              multiple
              hidden
              onChange={(e) => {
                [...(e.target.files ?? [])].forEach((x) => f.files.push({ name: x.name, size: fsize(x.size), type: fileType(x.name), file: x }));
                render();
              }}
            />
          </label>
        </div>
      </form>
      <div className="modal-f">
        {!m.edit && (
          <label className="row" style={{ gap: 8, fontSize: 12.5, color: "var(--text-2)", cursor: "pointer" }}>
            <input type="checkbox" className="toggle" id="f-more" checked={Boolean(f.more)} onChange={(e) => set("more", e.target.checked)} />
            Create more
          </label>
        )}
        <span className="sp" />
        <span className="faint hide-m" style={{ fontSize: 11.5 }}>
          <kbd>{MOD}</kbd> <kbd>↵</kbd>
        </span>
        <button className="btn btn-secondary" onClick={closeModal}>
          Cancel
        </button>
        <button className="btn btn-primary" data-submit onClick={submit}>
          {m.edit ? "Save changes" : "Create task"}
        </button>
      </div>
    </>
  );
}

/** The new-task form, for popovers editing it ("__form"). */
export function taskForm(): TaskForm | null {
  const m = [...S.ui.modals].reverse().find((x) => x.type === "task");
  return (m?.form as TaskForm) ?? null;
}
