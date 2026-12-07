// Modals, same markup. Each open modal is an entry in S.ui.modals; its form lives on the entry.
import { useState } from "react";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";

import { Ic } from "../core/icons";
import { tasksLabel } from "../core/features";
import { closeModal } from "../core/more";
import { go } from "../core/nav";
import { MOD, uid } from "../core/utils";
import { isLive } from "../data/live";
import { D, S, mutate, proj, type Modal } from "../data/store";
import { FilePreviewModal, LiveShareModal, ShareModal } from "../features/knowledge";
import { TaskModal } from "../features/tasks";
import { InviteModal, ProjectModal } from "../features/workspace";
import { ModalHeader, ModalWrap, modalCss } from "../shared/modal";
import { WhatsNew } from "../shell/DesktopApp";
import { viewOf } from "../shell/viewEngine";
import { toast } from "../ui/toast";

export function ModalLayer() {
  return (
    <>
      {S.ui.modals.map((m, i) => (
        <div key={i}>
          <div className="scrim enter" onClick={closeModal} style={{ zIndex: 60 + i * 2 }} />
          <div
            className="modal-wrap"
            style={{ zIndex: 61 + i * 2 }}
            onMouseDown={(e) => e.target === e.currentTarget && closeModal()}
            onKeyDown={(e) => {
              if (e.key === "Escape" && !document.querySelector('[data-slot="select-content"][data-open], [data-dotrix-select-listbox]')) closeModal();
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) (e.currentTarget.querySelector("[data-submit]") as HTMLButtonElement | null)?.click();
            }}
          >
            <ModalBody m={m} />
          </div>
        </div>
      ))}
    </>
  );
}

function ModalBody({ m }: { m: Modal }) {
  switch (m.type) {
    case "whatsNew":
      return (
        <ModalWrap m={m} cls="lg">
          <WhatsNew onClose={closeModal} />
        </ModalWrap>
      );
    case "task":
      return (
        <ModalWrap m={m}>
          <TaskModal m={m} />
        </ModalWrap>
      );
    case "project":
      return (
        <ModalWrap m={m}>
          <ProjectModal m={m} />
        </ModalWrap>
      );
    case "share":
      return <ModalWrap m={m}>{isLive() ? <LiveShareModal m={m} /> : <ShareModal m={m} />}</ModalWrap>;
    case "invite":
      return (
        <ModalWrap m={m}>
          <InviteModal />
        </ModalWrap>
      );
    case "confirm":
      return (
        <ModalWrap m={m} cls="sm">
          <ConfirmModal m={m} />
        </ModalWrap>
      );
    case "prompt":
      return (
        <ModalWrap m={m} cls="sm">
          <PromptModal m={m} />
        </ModalWrap>
      );
    case "shortcuts":
      return (
        <ModalWrap m={m} cls="lg">
          <ShortcutsModal />
        </ModalWrap>
      );
    case "filePreview":
      return (
        <ModalWrap m={m} cls="lg">
          <FilePreviewModal m={m} />
        </ModalWrap>
      );
    case "saveView":
      return (
        <ModalWrap m={m} cls="sm">
          <SaveViewModal m={m} />
        </ModalWrap>
      );
  }
  return null;
}

/* ---------- confirm, prompt ---------- */
function ConfirmModal({ m }: { m: Modal }) {
  const [text, setText] = useState("");
  const needs = m.typeName as string | undefined;
  const ok = !needs || text === needs;
  const run = () => {
    if (!ok) return;
    closeModal();
    (m.run as () => void)?.();
  };
  return (
    <>
      <div className="modal-b" style={{ paddingTop: 18, gap: 10 }}>
        <div className="row" style={{ gap: 12, alignItems: "flex-start" }}>
          <span className="ftype" style={modalCss({ "--c": m.danger ? "var(--red)" : "var(--amber)", width: 34, height: 34, borderRadius: 9 })}>
            <Ic n={(m.icon as string) || (m.danger ? "trash-2" : "archive")} s={17} />
          </span>
          <div className="grow">
            <h2 id="mt-confirm" style={{ fontSize: 15, fontWeight: 600, margin: "4px 0 6px" }}>
              {m.title as string}
            </h2>
            {/* Our own wording, with <b> for names (escaped where they come from data). */}
            <p className="muted" style={{ margin: 0, fontSize: 13, lineHeight: 1.55 }} dangerouslySetInnerHTML={{ __html: m.body as string }} />
          </div>
        </div>
        {needs && (
          <div className="field" style={{ marginTop: 6 }}>
            <label className="label" htmlFor="confirm-in" style={{ fontWeight: 400, color: "var(--text-2)" }}>
              Type <b style={{ color: "var(--text)", fontWeight: 600 }}>{needs}</b> to confirm
            </label>
            <input className="input" id="confirm-in" autoComplete="off" autoFocus value={text} onChange={(e) => setText(e.target.value)} />
          </div>
        )}
      </div>
      <div className="modal-f">
        <span className="sp" />
        <button className="btn btn-secondary" onClick={closeModal} autoFocus={!needs}>
          Cancel
        </button>
        <ActionButton
          className={`btn ${m.danger ? "btn-danger" : "btn-primary"}`}
          data-submit
          data-agent-confirm={m.danger ? (typeof m.title === "string" && m.title ? m.title : "Confirm destructive action") : undefined}
          onClick={run}
          disabled={!ok}
        >
          {m.ok as string}
        </ActionButton>
      </div>
    </>
  );
}

function PromptModal({ m }: { m: Modal }) {
  const [v, setV] = useState((m.value as string) || "");
  const run = () => {
    closeModal();
    (m.run as (s: string) => void)(v.trim());
  };
  return (
    <>
      <ModalHeader id="prompt" title={m.title as string} />
      <form
        className="modal-b"
        onSubmit={(e) => {
          e.preventDefault();
          run();
        }}
      >
        <div className="field">
          <label className="label" htmlFor="prompt-in">
            {m.label as string}
          </label>
          <input className="input" id="prompt-in" value={v} onChange={(e) => setV(e.target.value)} autoFocus />
        </div>
      </form>
      <div className="modal-f">
        <span className="sp" />
        <button className="btn btn-secondary" onClick={closeModal}>
          Cancel
        </button>
        <button className="btn btn-primary" data-submit onClick={run}>
          {(m.ok as string) || "Save"}
        </button>
      </div>
    </>
  );
}

/* ---------- shortcuts ---------- */
export function getShortcuts(): [string, [string, string[]][]][] {
  return [
    [
      "General",
      [
        ["Command menu", [MOD, "K"]],
        ["Search", ["/"]],
        ["Keyboard shortcuts", ["?"]],
        ["Toggle sidebar", ["["]],
        ["Toggle dark mode", [MOD, "Shift", "L"]],
        ["Close panel or dialog", ["Esc"]],
      ],
    ],
    [
      "Create",
      [
        ["New task", ["N"]],
        ["New project", ["P"]],
        ["Submit form", [MOD, "↵"]],
        ["Send comment", [MOD, "↵"]],
      ],
    ],
    [
      "Navigate",
      [
        ["Go to Home", ["G", "H"]],
        [`Go to ${tasksLabel()}`, ["G", "T"]],
        ["Go to Projects", ["G", "P"]],
        ["Go to Inbox", ["G", "I"]],
        ["Go to Settings", ["G", "S"]],
      ],
    ],
    [
      "Command menu",
      [
        ["Move selection", ["↑", "↓"]],
        ["Run command", ["↵"]],
        ["Search mode", ["Tab"]],
      ],
    ],
  ];
}

function ShortcutsModal() {
  return (
    <>
      <ModalHeader id="shortcuts" title="Keyboard shortcuts" />
      <div className="modal-b" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(280px,1fr))", gap: 22 }}>
        {getShortcuts().map(([g, list]) => (
          <div key={g}>
            <div className="eyebrow" style={{ marginBottom: 6 }}>
              {g}
            </div>
            {list.map(([n, k]) => (
              <div key={n} className="row" style={{ height: 30, fontSize: 13, borderBottom: "1px solid var(--divider)" }}>
                <span className="grow">{n}</span>
                {k.map((x, i) => (
                  <span key={i} style={{ display: "contents" }}>
                    {i > 0 && k[0] === "G" && (
                      <span className="faint" style={{ fontSize: 11 }}>
                        then
                      </span>
                    )}
                    <kbd>{x}</kbd>
                  </span>
                ))}
              </div>
            ))}
          </div>
        ))}
      </div>
    </>
  );
}

function SaveViewModal({ m }: { m: Modal }) {
  const [name, setName] = useState("");
  const [type, setType] = useState("list");
  const nf = m.nf as number;
  const submit = () => {
    const pid = m.pid as string;
    const sv = { id: uid("v"), project: pid, name: name.trim() || "Untitled view", type, filters: JSON.parse(JSON.stringify(viewOf("p:" + pid).filters)) };
    mutate(() => D().savedViews.push(sv));
    closeModal();
    go("project", { id: proj(pid)!.key, tab: "v:" + sv.id });
    toast(`Saved view “${sv.name}”`);
  };
  return (
    <>
      <ModalHeader id="saveView" title="Save view" />
      <form
        className="modal-b"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="field">
          <label className="label" htmlFor="sv-name">
            View name
          </label>
          <input className="input" id="sv-name" placeholder="e.g. Design review queue" autoFocus value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label className="label" htmlFor="sv-type">
            Layout
          </label>
          <SelectField
            id="sv-type"
            aria-label="Layout"
            className="w-full"
            value={type}
            onValueChange={setType}
            options={[
              { value: "list", label: "List" },
              { value: "board", label: "Board" },
            ]}
          />
        </div>
        {nf ? (
          <div className="hint">
            {nf} filter{nf > 1 ? "s" : ""} saved with this view.
          </div>
        ) : (
          <div className="hint">No active filters (shows all tasks).</div>
        )}
      </form>
      <div className="modal-f">
        <span className="sp" />
        <button className="btn btn-secondary" onClick={closeModal}>
          Cancel
        </button>
        <button className="btn btn-primary" data-submit onClick={submit}>
          Save view
        </button>
      </div>
    </>
  );
}
