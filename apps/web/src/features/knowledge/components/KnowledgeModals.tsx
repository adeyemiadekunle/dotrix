import { useEffect, useState } from "react";
import { SelectField } from "@dotrix/ui/components/select";

import type { Schemas } from "@/lib/api";
import { copy, openTask } from "../../../core/actions";
import { Ic } from "../../../core/icons";
import { closeModal, restore, snapshot } from "../../../core/more";
import { currentSlug } from "../../../core/nav";
import { ago, uid } from "../../../core/utils";
import { projectMemberSet, projectMembers } from "../../../data/account";
import { useMembers } from "../../../data/lists";
import { live, projectChanged } from "../../../data/live";
import { D, mem, mutate, proj, render, task, type Modal } from "../../../data/store";
import type { FileItem } from "../../../data/types";
import { ModalHeader, modalCss } from "../../../shared/modal";
import { Av, FT, FilePrev } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";

const PERMS = ["Can view", "Can comment", "Can edit", "Full access"];
const errOf = (e: unknown) => (e instanceof Error && e.message ? e.message : "try again");

export function ShareModal({ m }: { m: Modal }) {
  const { items: members } = useMembers();
  const p = proj(m.id as string)! as ReturnType<typeof proj> & { perms?: Record<string, string>; access?: string };
  p.perms = p.perms || {};
  p.access = p.access || "workspace";
  const q = (m.q as string) || "";
  const [perm, setPerm] = useState("Can edit");
  const invite = () => {
    const v = q.trim();
    if (!v) return;
    const ex = D().members.find((x) => x.email.toLowerCase() === v.toLowerCase() || x.name.toLowerCase() === v.toLowerCase());
    if (ex) {
      if (!p.members.includes(ex.id))
        mutate(() => {
          p.members.push(ex.id);
          p.perms![ex.id] = perm;
        });
      m.q = "";
      render();
      toast(`Shared with ${ex.name}`);
      return;
    }
    if (!/^\S+@\S+\.\S+$/.test(v)) {
      toast("Enter a valid email address, like name@company.com", { kind: "err" });
      return;
    }
    const nm = v
      .split("@")[0]!
      .replace(/[._-]+/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
    mutate(() => {
      const id = uid("m");
      D().members.push({ id, name: nm, email: v, role: "Guest", title: "Guest", c: "#6B7280", status: "invited", last: null, tz: "—" });
      p.members.push(id);
      p.perms![id] = perm;
    });
    m.q = "";
    render();
    toast(`Invitation sent to ${v}`);
  };
  return (
    <>
      <ModalHeader id="share" title={`Share “${p.name}”`} />
      <div className="modal-b">
        <form
          className="row"
          style={{ gap: 6 }}
          onSubmit={(e) => {
            e.preventDefault();
            invite();
          }}
        >
          <div className="grow">
            <label className="sr" htmlFor="share-in">
              Invite by email
            </label>
            <input
              className="input"
              id="share-in"
              placeholder="Add people by name or email"
              value={q}
              onChange={(e) => ((m.q = e.target.value), render())}
              autoFocus
            />
          </div>
          <SelectField
            aria-label="Permission"
            style={{ width: 132 }}
            value={perm}
            onValueChange={setPerm}
            options={PERMS.map((x) => ({ value: x, label: x }))}
          />
          <button className="btn btn-primary" type="submit">
            Invite
          </button>
        </form>
        {q && (
          <div className="panel" style={{ padding: 4 }}>
            {D()
              .members.filter((x) => !p.members.includes(x.id) && (x.name.toLowerCase().includes(q.toLowerCase()) || x.email.includes(q.toLowerCase())))
              .map((x) => (
                <button
                  key={x.id}
                  className="mi"
                  onClick={() => {
                    mutate(() => p.members.push(x.id));
                    m.q = "";
                    render();
                    toast(`${x.name} can now edit ${p.name}`);
                  }}
                >
                  <Av id={x.id} cls="sm" tip={false} />
                  {x.name}
                  <span className="r">{x.email}</span>
                </button>
              ))}
            {!members.some((x) => !p.members.includes(x.id) && (x.name.toLowerCase().includes(q.toLowerCase()) || x.email.includes(q.toLowerCase()))) && (
              <div className="mi faint" style={{ cursor: "default" }}>
                {q.includes("@") ? `Press Invite to send an invitation to ${q}` : "No matching members — enter an email to invite someone new"}
              </div>
            )}
          </div>
        )}
        <div>
          <div className="eyebrow" style={{ marginBottom: 4 }}>
            People with access
          </div>
          {p.members.map((id) => {
            const x = mem(id);
            if (!x) return null;
            const pm = id === p.lead ? "Full access" : p.perms![id] || (x.role === "Guest" ? "Can comment" : "Can edit");
            return (
              <div key={id} className="row" style={{ height: 44 }}>
                <Av id={id} cls="md" tip={false} />
                <div className="grow">
                  <div style={{ fontWeight: 500, fontSize: 13 }}>
                    {x.name}
                    {id === D().me && (
                      <span className="faint" style={{ fontWeight: 400 }}>
                        {" "}
                        (you)
                      </span>
                    )}
                  </div>
                  <div className="faint" style={{ fontSize: 11.5 }}>
                    {x.email}
                    {id === p.lead ? " · Project lead" : ""}
                  </div>
                </div>
                {id === p.lead ? (
                  <span className="muted" style={{ fontSize: 12.5, paddingRight: 8 }}>
                    Full access
                  </span>
                ) : (
                  <SelectField
                    size="sm"
                    variant="ghost"
                    value={pm}
                    aria-label={`Permission for ${x.name}`}
                    onValueChange={(v) => {
                      if (v === "__remove") {
                        const snap = snapshot();
                        mutate(() => (p.members = p.members.filter((y) => y !== id)));
                        toast(`Removed ${x.name}`, { action: "Undo", onAction: () => restore(snap) });
                      } else {
                        mutate(() => (p.perms![id] = v));
                        toast(`${x.name}: ${v}`, { ms: 1800 });
                      }
                    }}
                    options={[...PERMS.map((qq) => ({ value: qq, label: qq })), { value: "__remove", label: "Remove access" }]}
                  />
                )}
              </div>
            );
          })}
        </div>
        <div style={{ borderTop: "1px solid var(--divider)", paddingTop: 12 }}>
          <div className="eyebrow" style={{ marginBottom: 8 }}>
            General access
          </div>
          <div className="row" style={{ gap: 10 }}>
            <span className="ftype" style={modalCss({ "--c": "var(--text-2)" })}>
              <Ic n={p.access === "private" ? "lock" : "building-2"} s={14} />
            </span>
            <div className="grow">
              <SelectField
                size="sm"
                variant="ghost"
                className="font-medium"
                value={p.access}
                aria-label="General access"
                onValueChange={(value) =>
                  mutate(() => {
                    p.access = value;
                    p.private = value === "private";
                  })
                }
                options={[
                  { value: "private", label: "Only people invited" },
                  { value: "workspace", label: `Everyone at ${D().ws.name}` },
                ]}
              />
              <div className="faint" style={{ fontSize: 11.5, paddingLeft: 4 }}>
                {p.access === "private" ? "Only people listed above can open this project." : "Anyone in the workspace can view and comment."}
              </div>
            </div>
          </div>
        </div>
      </div>
      <div className="modal-f">
        <button className="btn btn-secondary" onClick={() => void copy(`${location.origin}/w/${currentSlug()}/p/${p.key}/overview`)}>
          <Ic n="link" s={14} />
          Copy link
        </button>
        <span className="sp" />
        <button className="btn btn-primary" onClick={closeModal}>
          Done
        </button>
      </div>
    </>
  );
}

/** Who sees a project in a real workspace: everyone, or (restricted) owners, admins, and the
 * people added. Changes go to the API as they're made. */
export function LiveShareModal({ m }: { m: Modal }) {
  const { items: members } = useMembers();
  const p = proj(m.id as string)!;
  const [rows, setRows] = useState<Schemas["ProjectMemberRead"][] | null>(null);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const admin = live.ws?.role === "owner" || live.ws?.role === "admin";
  const load = () =>
    projectMembers(p.id)
      .then((r) => {
        setRows(r);
        mutate(() => (p.members = r.map((x) => x.user_id)));
      })
      .catch((e: unknown) => toast(`Who sees ${p.name} didn't load: ${errOf(e)}`, { kind: "err" }));
  useEffect(() => {
    void load();
  }, [p.id]);
  const act = (f: () => Promise<unknown>, done: string) => {
    setBusy(true);
    f()
      .then(() => (toast(done), load()))
      .catch((e: unknown) => toast(`It didn't change: ${errOf(e)}`, { kind: "err", ms: 6000 }))
      .finally(() => setBusy(false));
  };
  const setAccess = (restricted: boolean) => {
    mutate(() => (p.private = restricted));
    void projectChanged(p, ["private"]).then(load);
  };
  const seeing = new Set((rows ?? []).map((r) => r.user_id));
  const candidates = members.filter(
    (x) => !seeing.has(x.id) && x.status !== "invited" && (x.name.toLowerCase().includes(q.toLowerCase()) || x.email.toLowerCase().includes(q.toLowerCase())),
  );
  const VIA: Record<string, string> = { role: "Owners and admins see every project", workspace: "Everyone in the workspace", added: "Added to this project" };
  return (
    <>
      <ModalHeader id="share" title={`Share “${p.name}”`} />
      <div className="modal-b">
        {p.private && admin && (
          <div>
            <label className="sr" htmlFor="share-in">
              Add people
            </label>
            <input
              className="input"
              id="share-in"
              placeholder="Add people in this workspace by name or email"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              autoFocus
            />
            {q && (
              <div className="panel" style={{ padding: 4, marginTop: 6 }}>
                {candidates.map((x) => (
                  <button
                    key={x.id}
                    className="mi"
                    disabled={busy}
                    onClick={() => (setQ(""), act(() => projectMemberSet(p.id, x.id, true), `${x.name} can see ${p.name}`))}
                  >
                    <Av id={x.id} cls="sm" tip={false} />
                    {x.name}
                    <span className="r">{x.email}</span>
                  </button>
                ))}
                {!candidates.length && (
                  <div className="mi faint" style={{ cursor: "default" }}>
                    Nobody else matches. Invite people to the workspace from Members first.
                  </div>
                )}
              </div>
            )}
          </div>
        )}
        <div>
          <div className="eyebrow" style={{ marginBottom: 4 }}>
            People with access
          </div>
          {!rows && <div className="faint">Loading…</div>}
          {(rows ?? []).map((r) => (
            <div key={r.user_id} className="row" style={{ height: 44 }}>
              <Av id={r.user_id} cls="md" tip={false} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 500, fontSize: 13 }}>
                  {r.display_name}
                  {r.user_id === D().me && (
                    <span className="faint" style={{ fontWeight: 400 }}>
                      {" "}
                      (you)
                    </span>
                  )}
                </div>
                <div className="faint trunc" style={{ fontSize: 11.5 }}>
                  {r.email} · {VIA[r.via] ?? r.via}
                </div>
              </div>
              {r.added && admin && (
                <button
                  className="btn btn-ghost btn-sm"
                  disabled={busy}
                  onClick={() => act(() => projectMemberSet(p.id, r.user_id, false), `${r.display_name} no longer sees ${p.name}`)}
                >
                  Remove
                </button>
              )}
            </div>
          ))}
        </div>
        <div style={{ borderTop: "1px solid var(--divider)", paddingTop: 12 }}>
          <div className="eyebrow" style={{ marginBottom: 8 }}>
            General access
          </div>
          <div className="row" style={{ gap: 10 }}>
            <span className="ftype" style={modalCss({ "--c": "var(--text-2)" })}>
              <Ic n={p.private ? "lock" : "building-2"} s={14} />
            </span>
            <div className="grow">
              <SelectField
                size="sm"
                variant="ghost"
                className="font-medium"
                value={p.private ? "private" : "workspace"}
                aria-label="General access"
                disabled={!admin}
                onValueChange={(value) => setAccess(value === "private")}
                options={[
                  { value: "private", label: "Only people added" },
                  { value: "workspace", label: `Everyone at ${D().ws.name}` },
                ]}
              />
              <div className="faint" style={{ fontSize: 11.5, paddingLeft: 4 }}>
                {p.private ? "Owners, admins, and the people added." : "All members (excludes guests)."}
              </div>
            </div>
          </div>
        </div>
      </div>
      <div className="modal-f">
        <button className="btn btn-secondary" onClick={() => void copy(`${location.origin}/w/${currentSlug()}/p/${p.key}/overview`)}>
          <Ic n="link" s={14} />
          Copy link
        </button>
        <span className="sp" />
        <button className="btn btn-primary" onClick={closeModal}>
          Done
        </button>
      </div>
    </>
  );
}

export function FilePreviewModal({ m }: { m: Modal }) {
  const f = m.file as FileItem;
  const t = FT[f.type] || FT.other!;
  return (
    <>
      <ModalHeader id="filePreview" title={f.name} sub={`${t.n} · ${f.size} · Uploaded by ${mem(f.by)?.name || "you"} ${ago(f.at)}`} />
      <div className="modal-b">
        <div style={{ border: "1px solid var(--border)", borderRadius: "var(--r-lg)", overflow: "hidden" }}>
          <FilePrev f={f} />
        </div>
        {Boolean(m.tid) && (
          <div className="row faint" style={{ fontSize: 12.5 }}>
            <Ic n="link" s={13} />
            Attached to{" "}
            <button className="link" onClick={() => (closeModal(), openTask(m.tid as string))}>
              {task(m.tid as string)?.title}
            </button>
          </div>
        )}
      </div>
      <div className="modal-f">
        <button className="btn btn-secondary" onClick={() => void copy(`${location.origin}/w/${currentSlug()}/files/${f.id}`)}>
          <Ic n="link" s={14} />
          Copy link
        </button>
        <span className="sp" />
        <button className="btn btn-primary" onClick={closeModal}>
          Close
        </button>
      </div>
    </>
  );
}
