import { useId, useImperativeHandle, useRef, useState, type Ref } from "react";
import { SelectField } from "@dotrix/ui/components/select";

import type { Schemas } from "@/lib/api";
import { copy } from "../../../core/actions";
import { allowed } from "../../../core/can";
import { PCOLORS, PICONS } from "../../../core/constants";
import { personal } from "../../../core/features";
import { Ic } from "../../../core/icons";
import { closeModal, createProject, TEMPLATES } from "../../../core/more";
import { go } from "../../../core/nav";
import { uid } from "../../../core/utils";
import { inviteLinkCreated, invitesSent, models, projectAgentModels, projectAgentModelsSaved, useApi } from "../../../data/account";
import { isLive, live, projectChanged } from "../../../data/live";
import { D, mutate, proj, render, tasksOf, type Modal } from "../../../data/store";
import type { Member } from "../../../data/types";
import { ModalHeader, modalCss, topModal } from "../../../shared/modal";
import { toast } from "../../../ui/toast";

type AgentModelsDraft = { model: string; specialist: string; routing: boolean; unified: boolean };
type AgentModelsControl = { saveIfChanged: () => Promise<boolean> };

/** Project-wide defaults; personal and per-agent choices still take precedence. */
function ProjectAgentModels({ projectId, control }: { projectId: string; control: Ref<AgentModelsControl> }) {
  const current = useApi(() => projectAgentModels(projectId), [projectId]);
  const options = useApi(models);
  const [saved, setSaved] = useState<Schemas["ProjectRead"]>();
  const [edited, setEdited] = useState<AgentModelsDraft | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const listId = useId();
  const project = saved ?? current.data;
  const form =
    project &&
    (edited ?? {
      model: project.model,
      specialist: project.specialist_model ?? "",
      routing: project.automatic_model_routing,
      unified: project.unified_conversation,
    });
  const changed = Boolean(
    project &&
    form &&
    (form.routing !== project.automatic_model_routing ||
      form.unified !== project.unified_conversation ||
      form.model.trim() !== project.model ||
      form.specialist.trim() !== (project.specialist_model ?? "")),
  );
  const save = async (announce = true): Promise<boolean> => {
    if (!project || !form || !changed) return true;
    if (busy) return false;
    if (!form.model.trim()) {
      setError("Choose a project model.");
      return false;
    }
    const body: Pick<Schemas["ProjectUpdate"], "model" | "specialist_model" | "automatic_model_routing" | "unified_conversation"> = {};
    if (form.routing !== project.automatic_model_routing) body.automatic_model_routing = form.routing;
    if (form.unified !== project.unified_conversation) body.unified_conversation = form.unified;
    if (form.model.trim() !== project.model) body.model = form.model.trim();
    if (form.specialist.trim() !== (project.specialist_model ?? "")) body.specialist_model = form.specialist.trim() || null;
    setBusy(true);
    try {
      const updated = await projectAgentModelsSaved(projectId, body);
      setSaved(updated);
      setEdited(null);
      if (announce) toast("Agent model settings saved");
      return true;
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : "The agent model settings didn't save.");
      return false;
    } finally {
      setBusy(false);
    }
  };
  useImperativeHandle(control, () => ({ saveIfChanged: () => save(false) }));
  if (current.error) return <div className="alert danger">{current.error}</div>;
  if (!project || !form) return <p className="faint">Loading model settings…</p>;
  const set = (patch: Partial<AgentModelsDraft>) => (setEdited({ ...form, ...patch }), setError(""));
  return (
    <fieldset
      className="sblock"
      style={{ border: 0, padding: 0, margin: "18px 0" }}
      onKeyDown={(event) => {
        if (event.key === "Enter" && event.target instanceof HTMLInputElement) {
          event.preventDefault();
          event.currentTarget.closest("form")?.requestSubmit();
        }
      }}
    >
      <legend style={{ fontWeight: 600, marginBottom: 8 }}>Agent models</legend>
      <label className="field" style={{ display: "flex", gap: 8 }}>
        <input type="checkbox" checked={form.routing} onChange={(e) => set({ routing: e.target.checked })} />
        Automatic model routing
      </label>
      <label className="field" style={{ display: "flex", gap: 8 }}>
        <input type="checkbox" checked={form.unified} onChange={(e) => set({ unified: e.target.checked })} />
        Unified project conversation
      </label>
      <datalist id={listId}>
        {(options.data ?? []).map((option) => (
          <option key={option.id} value={option.id}>
            {option.name}
          </option>
        ))}
      </datalist>
      <div className="field">
        <label className="label" htmlFor={`${listId}-model`}>
          Project model
        </label>
        <input className="input" id={`${listId}-model`} list={listId} value={form.model} onChange={(e) => set({ model: e.target.value })} />
      </div>
      <div className="field">
        <label className="label" htmlFor={`${listId}-specialist`}>
          Specialist model
        </label>
        <input
          className="input"
          id={`${listId}-specialist`}
          list={listId}
          value={form.specialist}
          onChange={(e) => set({ specialist: e.target.value })}
          placeholder="Use the conversation or project model"
        />
      </div>
      {error && (
        <div className="alert danger" role="alert">
          {error}
        </div>
      )}
      <button type="button" className="btn btn-secondary btn-sm" disabled={busy || !changed} onClick={() => void save()}>
        {busy ? "Saving…" : "Save agent models"}
      </button>
    </fieldset>
  );
}

type ProjectForm = { name: string; desc: string; icon: string; color: string; lead: string; due: string; tmpl: string };

export function ProjectModal({ m }: { m: Modal }) {
  const f = m.form as ProjectForm;
  const err = m.err as string | undefined;
  const modelSettings = useRef<AgentModelsControl>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof ProjectForm, v: string) => {
    f[k] = v;
    if (k === "name" && m.err && v.trim()) m.err = undefined;
    render();
  };
  const submit = async () => {
    f.name = f.name.trim();
    if (!f.name) {
      m.err = "Give the project a name";
      return render();
    }
    if (m.edit) {
      if (saving) return;
      setSaving(true);
      const saved = await modelSettings.current?.saveIfChanged();
      setSaving(false);
      if (saved === false) return;
      const p = proj(m.edit as string)!;
      mutate(() =>
        Object.assign(p, {
          name: f.name,
          desc: f.desc,
          icon: f.icon,
          color: f.color,
          lead: f.lead,
          due: f.due,
          members: [...new Set([...p.members, f.lead])],
        }),
      );
      projectChanged(p, ["name", "desc", "icon", "color", "due"]);
      closeModal();
      toast("Project updated");
      return;
    }
    let p: ReturnType<typeof createProject> | undefined;
    mutate(() => (p = createProject(f, f.tmpl)));
    closeModal();
    go("project", { id: p!.key, tab: f.tmpl === "blank" ? "overview" : "board" });
    const n = tasksOf(p!.id).length;
    toast(`Created ${p!.name}${n ? ` with ${n} starter tasks` : ""}`);
  };
  return (
    <>
      <ModalHeader id="project" title={m.edit ? "Project settings" : "New project"} />
      <form
        className="modal-b"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="row" style={{ gap: 10, alignItems: "flex-start" }}>
          <span className="picon lg" style={modalCss({ "--c": PCOLORS[f.color]!, flexShrink: 0, marginTop: 22 })} aria-hidden="true">
            <Ic n={f.icon} s={18} />
          </span>
          <div className="field grow">
            <label className="label" htmlFor="p-name">
              Project name
            </label>
            <input
              className={`input ${err ? "is-error" : ""}`}
              id="p-name"
              value={f.name}
              onChange={(e) => set("name", e.target.value)}
              placeholder="e.g. Website Redesign"
              autoFocus
              aria-invalid={Boolean(err)}
            />
            {err && (
              <span className="err">
                <Ic n="circle-alert" s={12} />
                {err}
              </span>
            )}
          </div>
        </div>
        <div className="field">
          <label className="label" htmlFor="p-desc">
            Description
          </label>
          <textarea
            className="textarea"
            id="p-desc"
            rows={2}
            value={f.desc}
            onChange={(e) => set("desc", e.target.value)}
            placeholder="What is this project about?"
          />
        </div>
        {Boolean(m.edit) && isLive() && allowed("projects:manage") && <ProjectAgentModels projectId={m.edit as string} control={modelSettings} />}
        <div className="row" style={{ gap: 16, alignItems: "flex-start", flexWrap: "wrap" }}>
          <div className="field" style={{ flex: 1, minWidth: 220 }}>
            <span className="label">Icon</span>
            <div className="iconpick" role="radiogroup" aria-label="Icon">
              {PICONS.map((i) => (
                <button
                  key={i}
                  type="button"
                  role="radio"
                  aria-checked={f.icon === i}
                  className={f.icon === i ? "on" : ""}
                  onClick={() => set("icon", i)}
                  aria-label={i}
                >
                  <Ic n={i} s={15} />
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <span className="label">Color</span>
            <div className="swatches" role="radiogroup" aria-label="Color" style={{ maxWidth: 140 }}>
              {Object.entries(PCOLORS).map(([k, v]) => (
                <button
                  key={k}
                  type="button"
                  role="radio"
                  aria-checked={f.color === k}
                  className={`sw ${f.color === k ? "on" : ""}`}
                  style={modalCss({ "--c": v, width: 22, height: 22 })}
                  onClick={() => set("color", k)}
                  aria-label={k}
                >
                  {f.color === k && <Ic n="check" s={12} />}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
          <div className="field" style={{ flex: 1, minWidth: 150 }} hidden={personal()}>
            <label className="label" htmlFor="p-lead">
              Lead
            </label>
            <SelectField
              id="p-lead"
              aria-label="Lead"
              className="w-full"
              value={f.lead}
              onValueChange={(value) => set("lead", value)}
              options={D()
                .members.filter((x) => x.status === "active")
                .map((x) => ({ value: x.id, label: x.name }))}
            />
          </div>
          <div className="field" style={{ flex: 1, minWidth: 150 }}>
            <label className="label" htmlFor="p-due">
              Target date
            </label>
            <input type="date" className="input" id="p-due" value={f.due || ""} onChange={(e) => set("due", e.target.value)} />
          </div>
        </div>
        {!m.edit && (
          <div className="field">
            <span className="label">Template</span>
            <div className="tmpls" role="radiogroup">
              {TEMPLATES.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="radio"
                  aria-checked={f.tmpl === t.id}
                  className={`opt ${f.tmpl === t.id ? "on" : ""}`}
                  onClick={() => set("tmpl", t.id)}
                  style={{ padding: 10 }}
                >
                  <Ic n={t.icon} s={16} />
                  <b style={{ fontSize: 12.5 }}>{t.name}</b>
                  <span>{t.tasks.length ? t.tasks.length + " starter tasks" : t.desc}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </form>
      <div className="modal-f">
        <span className="sp" />
        <button className="btn btn-secondary" onClick={closeModal}>
          Cancel
        </button>
        <button className="btn btn-primary" data-submit disabled={saving} onClick={() => void submit()}>
          {m.edit ? "Save changes" : "Create project"}
        </button>
      </div>
    </>
  );
}

export function InviteModal() {
  const m = topModal();
  const [emails, setEmails] = useState((m.draft as string) || "");
  const [role, setRole] = useState("Member");
  const err = m.err as string | undefined;
  // A personal workspace is just for its owner: only teams invite.
  const isPersonal = isLive() && live.ws?.kind === "personal";
  const submit = () => {
    if (isPersonal) return;
    const list = emails
      .split(/[\s,;]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    const bad = list.filter((e) => !/^\S+@\S+\.\S+$/.test(e));
    if (!list.length) return ((m.err = "Enter at least one email address"), render());
    if (bad.length) return ((m.err = `${bad[0]} isn't a valid email address`), render());
    if (isLive()) {
      closeModal();
      void invitesSent(list, role as Member["role"]).then((n) => n && toast(`${n} invitation${n > 1 ? "s" : ""} sent`));
      return;
    }
    mutate(() =>
      list.forEach((e) => {
        if (!D().members.some((x) => x.email === e))
          D().members.push({
            id: uid("m"),
            name: e
              .split("@")[0]!
              .replace(/[._-]+/g, " ")
              .replace(/\b\w/g, (c) => c.toUpperCase()),
            email: e,
            role: role as "Member",
            title: role,
            c: "#6B7280",
            status: "invited",
            last: null,
            tz: "—",
          });
      }),
    );
    closeModal();
    toast(`${list.length} invitation${list.length > 1 ? "s" : ""} sent`);
  };
  return (
    <>
      <ModalHeader id="invite" title={"Invite to " + D().ws.name} />
      <form
        className="modal-b"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="field">
          <label className="label" htmlFor="inv-emails">
            Email addresses
          </label>
          <textarea
            className={`textarea ${err ? "is-error" : ""}`}
            id="inv-emails"
            placeholder="name@company.com, another@company.com"
            rows={3}
            autoFocus
            value={emails}
            onChange={(e) => ((m.draft = e.target.value), setEmails(e.target.value))}
          />
          {err && (
            <span className="err">
              <Ic n="circle-alert" s={12} />
              {err}
            </span>
          )}
        </div>
        <div className="row" style={{ gap: 12 }}>
          <div className="field grow">
            <label className="label" htmlFor="inv-role">
              Role
            </label>
            <SelectField
              id="inv-role"
              aria-label="Role"
              className="w-full"
              value={role}
              onValueChange={setRole}
              options={["Member", "Admin", "Guest"].map((r) => ({ value: r, label: r }))}
            />
          </div>
        </div>
        {isPersonal ? (
          <div className="alert warn">
            <Ic n="info" s={14} />
            <span>A personal workspace is just for you. Create a Team workspace to invite people.</span>
          </div>
        ) : role === "Guest" ? (
          <div className="hint">Guests only see projects they&apos;re added to.</div>
        ) : null}
      </form>
      <div className="modal-f">
        <button
          className="btn btn-ghost"
          disabled={isPersonal}
          onClick={() =>
            isLive()
              ? void inviteLinkCreated(role as Member["role"])
                  .then((url) => copy(url, `Invite link copied: anyone with it joins as ${role === "Guest" ? "a guest" : "a member"} for a week`))
                  .catch((e: unknown) => toast(`No link: ${e instanceof Error ? e.message : "try again"}`, { kind: "err" }))
              : void copy(`${location.origin}/join/${D().ws.url}-7f3k2`, "Invite link copied")
          }
        >
          <Ic n="link" s={14} />
          Copy invite link
        </button>
        <span className="sp" />
        <button className="btn btn-secondary" onClick={closeModal}>
          Cancel
        </button>
        <button className="btn btn-primary" data-submit onClick={submit} disabled={isPersonal}>
          Send invites
        </button>
      </div>
    </>
  );
}
