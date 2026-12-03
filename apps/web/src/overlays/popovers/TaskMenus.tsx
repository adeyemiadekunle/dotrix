import type { CSSProperties } from "react";
import { SelectField } from "@dotrix/ui/components/select";

import { applyPatch, closePop, copy, openTask, projMove, toggleDone, toggleFavProj, toggleFavTask, updateTask } from "../../core/actions";
import { canManageIssues } from "../../core/can";
import { PRIOS, STATUSES } from "../../core/constants";
import { Ic } from "../../core/icons";
import {
  archiveProject,
  archiveTask,
  colAdd,
  colArchive,
  colCollapse,
  colDoneAll,
  colSortPrio,
  copyEmail,
  delFile,
  delProject,
  delTask,
  delView,
  dupFile,
  dupProject,
  dupTask,
  editProject,
  editTask,
  newTask,
  previewFile,
  removeMember,
  renameFile,
  renameView,
  resendInvite,
  share,
  transferOwnership,
} from "../../core/more";
import { currentSlug, go } from "../../core/nav";
import { TODAY, iso } from "../../core/utils";
import { isLive, liveCommentById } from "../../data/live";
import { useMembers, useProjects } from "../../data/lists";
import { D, S, canSee, mem, mutate, pColor, people, proj, render, task } from "../../data/store";
import { useProjectTasks } from "../../data/tasks";
import type { Task } from "../../data/types";
import { toggleReaction } from "../../features/tasks";
import { Mi, Sep } from "../../shared/menu";
import { FIELDS, viewChange, viewOf } from "../../shell/viewEngine";
import { Av, PrIcon, StIcon } from "../../ui/helpers";

import { PopList, type P } from "./primitives";

const css = (o: Record<string, string | number>) => o as CSSProperties;

/** "Blocked by" candidates: the project's other issues, live when signed in. */
export function DepsMenu({ p, tk }: { p: P; tk: Task }) {
  const cands = useProjectTasks(tk.project).tasks.filter((x) => x.id !== tk.id);
  return (
    <PopList
      p={p}
      search="Blocked by…"
      items={cands.map((x) => ({ id: x.id, name: `${x.key}  ${x.title}`, html: <StIcon st={x.status} />, on: tk.deps.includes(x.id) }))}
      onPick={(v) => updateTask(tk.id, { deps: tk.deps.includes(v) ? tk.deps.filter((x) => x !== v) : [...tk.deps, v] })}
    />
  );
}

/** Comment reactions (yours toggles). */
export function react(commentId: string, e: string) {
  const c = isLive() ? liveCommentById(commentId) : D().comments.find((x) => x.id === commentId);
  if (!c) return;
  S.ui.pop = null;
  toggleReaction(c, e);
}

export function BulkMenu({ p }: { p: P }) {
  const set = (f: keyof Task, v: string | null) => {
    const ids = [...S.ui.sel];
    S.ui.pop = null;
    // Each through applyPatch, so a real workspace saves it (and the activity says so).
    mutate(() => ids.forEach((id) => task(id) && applyPatch(task(id)!, { [f]: v })));
  };
  if (p.type === "bulk-status")
    return (
      <>
        {STATUSES.filter((s) => s.id !== "done" || canManageIssues()).map((s) => (
          <button key={s.id} className="mi" onClick={() => set("status", s.id)}>
            <StIcon st={s.id} />
            {s.name}
          </button>
        ))}
      </>
    );
  if (p.type === "bulk-priority")
    return (
      <>
        {PRIOS.map((s) => (
          <button key={s.id} className="mi" onClick={() => set("priority", s.id)}>
            <PrIcon p={s.id} />
            {s.name}
          </button>
        ))}
      </>
    );
  return (
    <>
      {[{ id: "", name: "Unassigned" }, ...people().filter((m) => m.role !== "Guest")].map((m) => (
        <button key={m.id} className="mi" onClick={() => set("assignee", m.id || null)}>
          <Av id={m.id || null} cls="sm" tip={false} />
          {m.name}
        </button>
      ))}
    </>
  );
}

/** "Move to project…": the projects you can open that aren't finished. (PopInner is a plain function, so the list's hook lives here.) */
export function MoveToProject({ p, current, onPick }: { p: P; current: string | undefined; onPick: (v: string) => void }) {
  const items = useProjects()
    .items.filter((q) => canSee(q) && q.status !== "complete")
    .map((q) => ({ id: q.id, name: q.name, html: <span className="pdot" style={css({ "--c": pColor(q) })} />, on: current === q.id }));
  return <PopList p={p} search="Move to project…" items={items} onPick={onPick} />;
}

export function CtxMenu({ p }: { p: P }) {
  const { items: projects } = useProjects();
  const { items: members } = useMembers();
  const id = p.id as string;
  const to = (type: string) => () => {
    S.ui.pop = { ...S.ui.pop!, type, q: "" };
    if (type === "date") S.ui.pop.m = iso(TODAY);
    render();
  };
  if (p.ctx === "task") {
    const t = task(id);
    if (!t) return null;
    return (
      <>
        <Mi icon="panel-right-open" label="Open" onClick={() => openTask(id)} />
        <Mi icon="pencil" label="Edit" onClick={() => editTask(id)} r="E" />
        <Mi
          icon={t.status === "done" ? "rotate-ccw" : "circle-check"}
          label={t.status === "done" ? "Reopen" : "Mark complete"}
          onClick={() => toggleDone(id)}
        />
        <Sep />
        <Mi icon="circle-dot" label="Status…" onClick={to("status")} />
        {canManageIssues() && <Mi icon="user" label="Assign to…" onClick={to("assignee")} />}
        <Mi icon="signal-high" label="Priority…" onClick={to("priority")} />
        <Mi icon="folder-input" label="Move to project…" onClick={to("project")} />
        <Sep />
        <Mi icon="star" label={t.fav ? "Remove from favorites" : "Add to favorites"} onClick={() => toggleFavTask(id)} />
        <Mi
          icon="link"
          label="Copy link"
          onClick={() => (closePop(), void copy(`${location.origin}/w/${currentSlug()}/p/${proj(t.project)!.key}/board?task=${t.key}`))}
        />
        {canManageIssues() && <Mi icon="copy" label="Duplicate" onClick={() => dupTask(id)} />}
        <Mi icon="archive" label="Archive" onClick={() => archiveTask(id)} />
        <Sep />
        <Mi icon="trash-2" label="Delete" onClick={() => delTask(id)} r="Del" danger />
      </>
    );
  }
  if (p.ctx === "project") {
    const pr = proj(id);
    if (!pr) return null;
    const vis = projects;
    return (
      <>
        <Mi icon="arrow-up-right" label="Open" onClick={() => (closePop(), go("project", { id: pr.key }))} />
        <Mi icon="star" label={pr.fav ? "Remove from favorites" : "Add to favorites"} onClick={() => toggleFavProj(id)} />
        <Mi icon="pencil" label="Rename & edit" onClick={() => editProject(id)} />
        <Mi icon="share-2" label="Share" onClick={() => share(id)} />
        <Mi icon="link" label="Copy link" onClick={() => (closePop(), void copy(`${location.origin}/w/${currentSlug()}/p/${pr.key}/overview`))} />
        <Mi icon="copy" label="Duplicate" onClick={() => dupProject(id)} />
        <Sep />
        {vis.indexOf(pr) > 0 && <Mi icon="arrow-up" label="Move up in sidebar" onClick={() => projMove(id, -1)} />}
        {vis.indexOf(pr) < vis.length - 1 && <Mi icon="arrow-down" label="Move down in sidebar" onClick={() => projMove(id, 1)} />}
        <Sep />
        <Mi icon="archive" label={pr.status === "complete" ? "Archive" : "Archive project"} onClick={() => archiveProject(id)} />
        <Mi icon="trash-2" label="Delete project" onClick={() => delProject(id)} danger />
      </>
    );
  }
  if (p.ctx === "column") {
    const k = p.key as string;
    return (
      <>
        <div className="mh">{STATUSES.find((s) => s.id === id)?.name}</div>
        {canManageIssues() && <Mi icon="plus" label="Add task" onClick={() => colAdd(k, id)} />}
        <Mi icon="fold-horizontal" label="Collapse column" onClick={() => colCollapse(k, id)} />
        {id !== "done" ? (
          <Mi icon="check-check" label="Mark all as done" onClick={() => colDoneAll(k, id)} />
        ) : (
          <Mi icon="archive" label="Archive completed" onClick={() => colArchive(k)} />
        )}
        <Mi icon="arrow-down-wide-narrow" label="Sort by priority" onClick={() => colSortPrio(k, id)} />
      </>
    );
  }
  if (p.ctx === "member") {
    const m = mem(id);
    if (!m) return null;
    const myRole = members.find((x) => x.id === D().me)?.role;
    const canRm = m.role !== "Owner" && m.id !== D().me && (myRole === "Owner" || myRole === "Admin");
    const invited = m.status === "invited";
    return (
      <>
        {!invited && <Mi icon="user" label="View profile" onClick={() => (closePop(), go("member", { id }))} />}
        {!invited && mem(id)?.role !== "Guest" && canManageIssues() && <Mi icon="plus" label="Assign a task" onClick={() => newTask({ assignee: id })} />}
        <Mi icon="mail" label="Copy email" onClick={() => copyEmail(id)} />
        {canRm && (
          <>
            <Mi icon="shield" label="Change role…" onClick={to("role")} />
            {invited && <Mi icon="send" label="Resend invite" onClick={() => resendInvite(id)} />}
            {!invited && myRole === "Owner" && m.role !== "Guest" && <Mi icon="crown" label="Make owner…" onClick={() => transferOwnership(id)} />}
            <Sep />
            <Mi icon="user-minus" label={invited ? "Revoke invite" : "Remove from workspace"} onClick={() => removeMember(id)} danger />
          </>
        )}
      </>
    );
  }
  if (p.ctx === "file")
    return (
      <>
        <Mi icon="eye" label="Preview" onClick={() => previewFile(id)} />
        <Mi icon="pencil" label="Rename" onClick={() => renameFile(id)} />
        <Mi icon="link" label="Copy link" onClick={() => (closePop(), void copy(`${location.origin}/w/${currentSlug()}/files/${id}`))} />
        <Mi icon="copy" label="Duplicate" onClick={() => dupFile(id)} />
        <Sep />
        <Mi icon="trash-2" label="Delete" onClick={() => delFile(id)} danger />
      </>
    );
  if (p.ctx === "savedview")
    return (
      <>
        <Mi icon="pencil" label="Rename view" onClick={() => renameView(p.vid as string)} />
        <Mi icon="trash-2" label="Delete view" onClick={() => delView(p.vid as string)} danger />
      </>
    );
  return null;
}

export function FilterBuilder({ p }: { p: P }) {
  const k = p.key as string;
  const v = viewOf(k);
  return (
    <>
      <div className="mh fb-h">
        Filter by
        {v.filters.length > 0 && (
          <button className="btn btn-sm btn-ghost" onClick={() => viewChange(k, (vv) => (vv.filters = []))}>
            Clear all
          </button>
        )}
      </div>
      {v.filters.length ? (
        <div className="fb-rows">
          {v.filters.map((f, i) => {
            const F = FIELDS[f.f]!;
            const opts = F.opts();
            const names = f.v.map((id) => opts.find((o) => o.id === id)?.name || id);
            const open = p.edit === i;
            return (
              <div key={i}>
                <div className="frow">
                  <span className="conj">{i ? "and" : "Where"}</span>
                  <SelectField
                    size="sm"
                    className="w-full"
                    aria-label="Field"
                    value={f.f}
                    onValueChange={(value) => viewChange(k, () => ((f.f = value), (f.v = [])))}
                    options={Object.entries(FIELDS).map(([kk, x]) => ({ value: kk, label: x.name }))}
                  />
                  <SelectField
                    size="sm"
                    className="w-full"
                    aria-label="Operator"
                    value={f.op}
                    onValueChange={(value) => viewChange(k, () => (f.op = value as "is" | "not"))}
                    options={[
                      { value: "is", label: "is" },
                      { value: "not", label: "is not" },
                    ]}
                  />
                  <button className="valbtn" aria-expanded={open} onClick={() => ((p.edit = open ? undefined : i), render())}>
                    <span className="trunc grow">{names.length ? names.join(", ") : <span className="faint">Select…</span>}</span>
                    <Ic n="chevron-down" s={12} />
                  </button>
                  <button className="ibtn ibtn-xs" aria-label="Remove filter" onClick={() => viewChange(k, (vv) => vv.filters.splice(i, 1))}>
                    <Ic n="trash-2" s={13} />
                  </button>
                </div>
                {open && (
                  <div style={{ marginLeft: 50, border: "1px solid var(--border)", borderRadius: "var(--r)", padding: 4, maxHeight: 200, overflow: "auto" }}>
                    {opts.map((o) => (
                      <label key={o.id} className="mi" style={{ cursor: "pointer", minHeight: 28 }}>
                        <input
                          type="checkbox"
                          className="check"
                          checked={f.v.includes(o.id)}
                          onChange={() => viewChange(k, () => (f.v = f.v.includes(o.id) ? f.v.filter((x) => x !== o.id) : [...f.v, o.id]))}
                        />
                        {o.html}
                        {o.name}
                      </label>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ) : (
        <p className="fb-empty">No filters applied.</p>
      )}
      <Sep />
      <div className="fb-add">
        <span className="faint">Add filter:</span>
        {Object.entries(FIELDS).map(([kk, x]) => (
          <button
            key={kk}
            className="badge"
            style={{ cursor: "pointer" }}
            onClick={() => viewChange(k, (vv) => (vv.filters.push({ f: kk, op: "is", v: [] }), (p.edit = vv.filters.length - 1)))}
          >
            <Ic n={x.icon} s={11} />
            {x.name}
          </button>
        ))}
      </div>
    </>
  );
}
