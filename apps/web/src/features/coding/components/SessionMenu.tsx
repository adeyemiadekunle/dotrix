import { useCloseSession, useDeleteSandbox, useDeleteSession, useUpdateSession, type CodingSession } from "@/lib/coding";
import { closePop, openTask } from "../../../core/actions";
import { confirmDlg, promptDlg } from "../../../core/more";
import { go } from "../../../core/nav";
import { isLive, live } from "../../../data/live";
import { D } from "../../../data/store";
import { Mi, Sep } from "../../../shared/menu";
import { toast } from "../../../ui/toast";

/** Navigation shared by live and sample session menus. */
function SessionLinks({ cs }: { cs: CodingSession }) {
  const it = isLive() ? { id: cs.issue_key } : D().tasks.find((task) => task.key === cs.issue_key);
  const act = (f: () => void) => () => (closePop(), f());
  return (
    <>
      {cs.pr_url && <Mi icon="git-pull-request" label="Open PR" onClick={act(() => window.open(cs.pr_url!, "_blank", "noopener"))} />}
      {it && <Mi icon="panel-right-open" label="Open issue" onClick={act(() => openTask(it.id))} />}
      <Sep />
    </>
  );
}

// Sample menus never mount the live mutation hooks, even for a signed-in browser viewing the demo.
export function SessionMenu({ cs }: { cs: CodingSession }) {
  const workspace = isLive() ? live.ws : null;
  if (!workspace)
    return (
      <>
        <SessionLinks cs={cs} />
        <div className="faint" style={{ padding: "6px 10px", fontSize: 12 }}>
          {live.mode === "demo" ? "Sample session · Read-only" : "Session actions unavailable"}
        </div>
        <Mi icon={cs.pinned ? "pin-off" : "pin"} label={cs.pinned ? "Unpin" : "Pin"} disabled />
        <Mi icon="pencil" label="Rename" disabled />
        {cs.state !== "closed" && <Mi icon="power" label="Close session" disabled />}
        {cs.sandbox && <Mi icon="box" label="Delete sandbox" disabled />}
        <Mi icon="archive" label={cs.archived ? "Unarchive" : "Archive"} disabled />
        <Mi icon="trash-2" label="Delete" danger disabled />
      </>
    );
  return <LiveSessionMenu cs={cs} workspaceId={workspace.id} />;
}

function LiveSessionMenu({ cs, workspaceId }: { cs: CodingSession; workspaceId: string }) {
  const scope = { workspaceId, projectId: cs.project_id };
  const update = useUpdateSession(scope, cs.session_id, cs.issue_key);
  const close = useCloseSession(scope, cs.session_id, cs.issue_key);
  const remove = useDeleteSession(scope, cs.session_id, cs.issue_key);
  const dropSandbox = useDeleteSandbox(scope, cs.session_id, cs.issue_key);
  const act = (f: () => void) => () => (closePop(), f());
  return (
    <>
      <SessionLinks cs={cs} />
      <Mi icon={cs.pinned ? "pin-off" : "pin"} label={cs.pinned ? "Unpin" : "Pin"} onClick={act(() => update.mutate({ pinned: !cs.pinned }))} />
      <Mi
        icon="pencil"
        label="Rename"
        onClick={act(() =>
          promptDlg({ title: "Rename session", label: "Name", value: cs.title ?? cs.issue_title, run: (v) => update.mutate({ title: v.trim() || null }) }),
        )}
      />
      <Sep />
      {cs.state !== "closed" && <Mi icon="power" label="Close session" onClick={act(() => close.mutate())} />}
      {cs.sandbox && (
        <Mi
          icon="box"
          label="Delete sandbox"
          onClick={act(() =>
            confirmDlg({
              title: "Delete this session's sandbox?",
              body: "Uncommitted files and installed packages will be removed. The session, branch, and PR stay.",
              ok: "Delete sandbox",
              danger: true,
              run: () =>
                dropSandbox.mutateAsync().then(
                  () => toast("Sandbox deleted"),
                  () => {},
                ),
            }),
          )}
        />
      )}
      <Mi icon="archive" label={cs.archived ? "Unarchive" : "Archive"} onClick={act(() => update.mutate({ archived: !cs.archived }))} />
      <Mi
        icon="trash-2"
        label="Delete"
        danger
        onClick={act(() =>
          confirmDlg({
            title: "Delete this session?",
            body: "Deletes turns and history. The branch and PR stay on GitHub.",
            ok: "Delete",
            danger: true,
            run: () =>
              // The menu has closed by now, so the promise (not mutate's callbacks) says when it's gone.
              remove.mutateAsync().then(
                () => {
                  if (new URLSearchParams(location.search).get("session") === cs.session_id) go("codes");
                },
                () => {},
              ),
          }),
        )}
      />
    </>
  );
}
