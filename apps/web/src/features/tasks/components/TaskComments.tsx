import { useRef, useState } from "react";

import { openPop } from "../../../core/actions";
import { Ic } from "../../../core/icons";
import { restore, snapshot } from "../../../core/more";
import { MOD, ago, uid } from "../../../core/utils";
import { commentDeleted, commentEdited, commentPosted, commentReacted, isLive } from "../../../data/live";
import { D, S, logAct, me, mutate, people, render, task, who } from "../../../data/store";
import type { Comment, Task } from "../../../data/types";
import { Av, CommentText } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";
import { handleFiles } from "../uploads";

function postComment(id: string) {
  const txt = (S.ui.drafts[id] || "").trim();
  if (!txt) return;
  const t = task(id)!;
  mutate(() => {
    // Live reads comments from the issue query's log; the push is the demo's optimistic echo.
    if (!isLive()) D().comments.push({ id: uid("c"), task: id, by: D().me, at: Date.now(), text: txt, re: {} });
    logAct("commented on", t);
    S.ui.drafts[id] = "";
    S.ui.mention = null;
    S.ui.drawerTab = "comments";
  });
  // Who was @mentioned by name, so the API tells them.
  commentPosted(
    t,
    txt,
    people()
      .filter((m) => txt.includes(`@${m.name}`))
      .map((m) => m.id),
  );
}

/** Add or take back your reaction to a comment. */
export function toggleReaction(c: Comment, e: string) {
  const on = !(c.re[e] || []).includes(D().me);
  mutate(() => {
    const list = c.re[e] || [];
    c.re[e] = on ? [...list, D().me] : list.filter((x) => x !== D().me);
  });
  commentReacted(c, e, on);
}

export function CommentItem({ c }: { c: Comment }) {
  const w = who(c.by);
  const mine = c.by === D().me;
  // Your own comments, and anyone's for owners and admins.
  const canDelete = mine || ["Owner", "Admin"].includes(me()?.role ?? "");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(c.text);
  const saveEdit = () => {
    const v = draft.trim();
    setEditing(false);
    if (!v || v === c.text) return;
    mutate(() => (c.text = v));
    commentEdited(c);
  };
  return (
    <div className="cmt">
      <Av id={c.by} cls="md" tip={false} />
      <div className="body">
        <div className="who">
          <b>{w?.name}</b>
          <time>{ago(c.at)}</time>
          {canDelete && (
            <>
              <span className="sp" />
              {mine && !editing && (
                <button
                  className="ibtn ibtn-xs"
                  aria-label="Edit comment"
                  data-tip="Edit"
                  onClick={() => {
                    setDraft(c.text);
                    setEditing(true);
                  }}
                >
                  <Ic n="pencil" s={12} />
                </button>
              )}
              <button
                className="ibtn ibtn-xs"
                aria-label="Delete comment"
                data-tip="Delete"
                onClick={() => {
                  if (isLive()) {
                    commentDeleted(c); // for good: no undo; the save takes it out of the issue's history
                    toast("Comment deleted");
                    return;
                  }
                  const snap = snapshot();
                  mutate(() => (D().comments = D().comments.filter((x) => x !== c)));
                  toast("Comment deleted", { action: "Undo", onAction: () => restore(snap) });
                }}
              >
                <Ic n="trash-2" s={12} />
              </button>
            </>
          )}
        </div>
        {editing ? (
          <div className="txt">
            <textarea
              className="input"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) saveEdit();
                if (e.key === "Escape") {
                  e.stopPropagation();
                  setEditing(false);
                }
              }}
              aria-label="Edit comment"
              rows={3}
              autoFocus
              style={{ width: "100%", resize: "vertical" }}
            />
            <div className="row" style={{ gap: 6, marginTop: 6 }}>
              <button className="btn btn-primary btn-sm" onClick={saveEdit}>
                Save
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <div className="txt">
            <CommentText text={c.text} />
          </div>
        )}
        <div className="reacts">
          {Object.entries(c.re || {})
            .filter(([, v]) => v.length)
            .map(([e, v]) => (
              <button
                key={e}
                className={`react ${v.includes(D().me) ? "mine" : ""}`}
                aria-label={`${e} ${v.length}`}
                title={v.map((i) => who(i)?.name).join(", ")}
                onClick={() => toggleReaction(c, e)}
              >
                {e}
                <span className="num">{v.length}</span>
              </button>
            ))}
          <button
            className="react"
            aria-label="Add reaction"
            style={{ color: "var(--text-3)" }}
            onClick={(e) => openPop(e.currentTarget, "emoji", { id: c.id })}
          >
            <Ic n="smile-plus" s={13} />
          </button>
        </div>
      </div>
    </div>
  );
}

/** The comment box with @mentions (the drawer and the Inbox's reply). */
export function CommentBox({
  t,
  id = "d-cmt",
  placeholder = "Leave a comment… type @ to mention",
  label = "Comment",
}: {
  t: Task;
  id?: string;
  placeholder?: string;
  label?: string;
}) {
  const draft = S.ui.drafts[t.id] || "";
  const ref = useRef<HTMLTextAreaElement>(null);
  const ment =
    S.ui.mention && S.ui.mention.tid === t.id
      ? people()
          .filter((m) => {
            const q = S.ui.mention!.q.toLowerCase();
            return m.name.toLowerCase().startsWith(q) || m.name.split(" ")[1]?.toLowerCase().startsWith(q);
          })
          .slice(0, 5)
      : [];
  const onChange = (el: HTMLTextAreaElement) => {
    S.ui.drafts[t.id] = el.value;
    const before = el.value.slice(0, el.selectionStart);
    const m = before.match(/(?:^|\s)@([A-Za-z]*)$/);
    S.ui.mention = m ? { tid: t.id, q: m[1]! } : null;
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
    render();
  };
  const pickMention = (name: string) => {
    S.ui.drafts[t.id] = draft.replace(/@([A-Za-z]*)$/, "@" + name + " ");
    S.ui.mention = null;
    render();
    ref.current?.focus();
  };
  return (
    <div className="grow" style={{ position: "relative" }}>
      <div className="cbox">
        <textarea
          ref={ref}
          id={id}
          value={draft}
          onChange={(e) => onChange(e.target)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) postComment(t.id);
          }}
          placeholder={placeholder}
          aria-label={label}
          rows={2}
        />
        <div className="row">
          <button
            className="ibtn ibtn-xs"
            data-tip="Mention someone"
            aria-label="Mention"
            onClick={() => {
              S.ui.drafts[t.id] = draft + (draft && !draft.endsWith(" ") ? " @" : "@");
              S.ui.mention = { tid: t.id, q: "" };
              render();
              ref.current?.focus();
            }}
          >
            <Ic n="at-sign" s={14} />
          </button>
          <label className="ibtn ibtn-xs" data-tip="Attach file" style={{ cursor: "pointer" }}>
            <Ic n="paperclip" s={14} />
            <input type="file" multiple hidden onChange={(e) => handleFiles(e.target.files, { project: t.project, task: t.id })} />
          </label>
          <span className="sp" />
          <span className="faint hide-m" style={{ fontSize: 11 }}>
            {MOD}+Enter
          </span>
          <button className="btn btn-primary btn-sm" onClick={() => postComment(t.id)}>
            Comment
          </button>
        </div>
      </div>
      {ment.length > 0 && (
        <div className="pop" style={{ position: "absolute", top: "auto", bottom: "calc(100% + 4px)", left: 0 }}>
          {ment.map((m) => (
            <button key={m.id} className="mi" onClick={() => pickMention(m.name)}>
              <Av id={m.id} cls="sm" tip={false} />
              {m.name}
              <span className="r">{m.title}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
