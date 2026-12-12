import { documentUploaded, isLive, issueFileAttached } from "../../data/live";
import { uid } from "../../core/utils";
import { D, S, logAct, mutate, render, task } from "../../data/store";
import { fileType, fsize } from "../../ui/helpers";
import { toast } from "../../ui/toast";

export interface Upload {
  id: string;
  name: string;
  size: string;
  project: string;
  task?: string;
  pct: number;
}

export let uploads: Upload[] = [];

export function handleFiles(files: FileList | File[] | null, ctx: { project: string; task?: string }) {
  if (!files || !files.length) return;
  if (S.ui.offline) {
    toast("Upload failed — you're offline.", { kind: "err" });
    return;
  }
  [...files].forEach((file) => {
    const up: Upload = { id: uid("u"), name: file.name, size: fsize(file.size), project: ctx.project, task: ctx.task, pct: 0 };
    uploads = [...uploads, up];
    render();
    // A real workspace: the file goes to the API, onto the issue or into the project's files.
    if (isLive()) {
      const onPct = (pct: number) => {
        up.pct = pct;
        render();
      };
      const onIssue = ctx.task ? task(ctx.task) : undefined;
      void (onIssue ? issueFileAttached(file, onIssue, onPct) : documentUploaded(file, ctx.project, onPct))
        .then(() => toast(`Uploaded ${up.name}`))
        .catch((e) => toast(`${up.name} didn't upload${e instanceof Error ? `: ${e.message}` : ""}`, { kind: "err", ms: 6000 }))
        .finally(() => {
          uploads = uploads.filter((x) => x !== up);
          render();
        });
      return;
    }
    const iv = setInterval(() => {
      up.pct = Math.min(100, up.pct + 9 + Math.round(Math.random() * 22));
      render();
      if (up.pct >= 100) {
        clearInterval(iv);
        uploads = uploads.filter((x) => x !== up);
        const rec = { id: uid("f"), name: up.name, type: fileType(up.name), size: up.size, by: D().me, at: Date.now() };
        mutate(() => {
          D().files.unshift({ ...rec, project: up.project, task: up.task });
          if (up.task) {
            const t = task(up.task)!;
            t.attachments.push(rec);
            logAct("added a file to", t, up.name);
          }
        });
        toast(`Uploaded ${up.name}`);
      }
    }, 160);
  });
}
