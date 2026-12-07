import { api, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/queryClient";
import { ms, toAutomation, toFile } from "@/lib/view-models";

import { fileType } from "../../ui/helpers";
import { toast } from "../../ui/toast";
import { D, render } from "../store";
import type { Automation, FileItem, KnowledgeFile } from "../types";
import { AUTOMATIONS, DOCUMENTS, KNOWLEDGE, isLive, loaded, patchList, projectPath, refresh, upload, write, wsId } from "./core";

/** A knowledge file saved from Knowledge: the text shows at once; the API's version replaces the guess. */
export function knowledgeSaved(f: KnowledgeFile, content: string, message: string) {
  if (!isLive()) return;
  const base = f.version;
  const fileKey = ["knowledge", f.project, "file", f.path];
  f.content = content;
  void write({
    what: f.path,
    touches: [["knowledge", f.project]],
    show: () => queryClient.setQueryData<Schemas["FileRead"]>(fileKey, (x) => x && { ...x, content }),
    request: () =>
      api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/knowledge/files/{path}", {
        params: { path: { ...projectPath(f.project), path: f.path } },
        body: { content, base_version: base, message: message || null },
      }),
    refresh: KNOWLEDGE,
    done: (r) => {
      queryClient.setQueryData<Schemas["FileRead"]>(fileKey, (x) => x && { ...x, content, version: r.version, updated_at: r.updated_at });
      queryClient.setQueryData<Schemas["Manifest"]>(
        ["knowledge", f.project],
        (m) => m && { ...m, files: m.files.map((x) => (x.path === f.path ? { ...x, version: r.version, updated_at: r.updated_at } : x)) },
      );
      f.version = r.version;
      f.by = D().me;
      f.at = ms(r.updated_at);
      render();
      toast(`Saved ${f.path} (v${r.version})`);
    },
  });
}

type AutomationRow = Schemas["AutomationRead"];
const automationsKey = (pid: string) => ["automations", pid] as const;

/** An automation switched on or off, set unattended, or switched between single and Swarm mode. */
export function automationToggled(a: Automation, field: "enabled" | "unattended" | "mode" = "enabled") {
  if (!isLive()) return;
  const val = field === "mode" ? (a.mode === "swarm" ? "swarm" : "single") : !!a[field];
  void write({
    what: a.name,
    touches: [automationsKey(a.project)],
    show: () => patchList<AutomationRow>(automationsKey(a.project), (as) => as.map((x) => (x.id === a.id ? { ...x, [field]: val } : x))),
    request: () =>
      api.PATCH("/v1/workspaces/{workspace_id}/projects/{project_id}/automations/{automation_id}", {
        params: { path: { ...projectPath(a.project), automation_id: a.id } },
        body: { [field]: val },
      }),
    refresh: AUTOMATIONS,
  });
}

/** The presets in Settings → Automations, as the API takes them. */
const PRESETS: Record<string, { agent: string; events?: Schemas["AutomationEvent"][]; weekly?: boolean; instructions: string }> = {
  "Keep documents current": {
    agent: "documentation",
    events: ["changes.approved", "issue.done"],
    instructions: "After approved changes or a finished issue, propose the matching current-state and roadmap updates, as changes to approve.",
  },
  "Flag stale documents": { agent: "documentation", weekly: true, instructions: "List the documents that may be out of date, and why." },
  "Triage new bugs": {
    agent: "auto",
    events: ["issue.created"],
    instructions: "For each new issue, check for duplicates and fill in missing fields, as changes to approve.",
  },
  "Watch a topic": {
    agent: "research",
    weekly: true,
    instructions: "Re-check the topic against the newest research note and report what changed, with sources.",
  },
};

/** A preset toggled off: the automation is deleted (the list row has no remove of its own). */
export function automationRemoved(a: Automation) {
  if (!isLive()) return;
  void write({
    what: a.name,
    touches: [automationsKey(a.project)],
    show: () => patchList<AutomationRow>(automationsKey(a.project), (as) => as.filter((x) => x.id !== a.id)),
    request: () =>
      api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/automations/{automation_id}", {
        params: { path: { ...projectPath(a.project), automation_id: a.id } },
      }),
    refresh: AUTOMATIONS,
  });
}
/** A preset added in Settings: created for the project, then shown. */
export async function automationAdded(pid: string, preset: string) {
  const spec = PRESETS[preset];
  if (!spec || !isLive()) return;
  const made = await write({
    what: `“${preset}”`,
    touches: [],
    request: () =>
      api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/automations", {
        params: { path: projectPath(pid) },
        body: {
          name: preset,
          agent: spec.agent,
          mode: "single",
          instructions: spec.instructions,
          events: spec.events ?? [],
          schedule_hour: spec.weekly ? 8 : null,
          schedule_weekday: spec.weekly ? 0 : null,
          enabled: true,
          max_runs_per_day: null,
          unattended: false,
        },
      }),
    refresh: AUTOMATIONS,
    done: (a) => {
      if (loaded(automationsKey(pid))) patchList<AutomationRow>(automationsKey(pid), (as) => [...as, a]);
      else D().automations.push(toAutomation(a));
    },
  });
  if (made) toast(`Added “${preset}”`);
}

type DocumentRow = Schemas["DocumentRead"];
const documentsKey = (pid: string) => ["documents", pid] as const;

/** A file uploaded to a project's files; listed once the API has it (converted in the background). */
export async function documentUploaded(file: File, pid: string, onProgress: (pct: number) => void): Promise<void> {
  const doc = await upload<DocumentRow>(`/v1/workspaces/${wsId()}/projects/${pid}/documents`, file, onProgress);
  if (loaded(documentsKey(pid))) patchList<DocumentRow>(documentsKey(pid), (ds) => [doc, ...ds]);
  else D().files.unshift(toFile(doc, pid));
  refresh(DOCUMENTS);
  render();
  onProgress(100);
}

const docPath = (f: FileItem) => ({ params: { path: { ...projectPath(f.project), document_id: f.id } } });
const patchDocument = (f: FileItem, fields: Partial<DocumentRow>) =>
  patchList<DocumentRow>(documentsKey(f.project), (ds) => ds.map((d) => (d.id === f.id ? { ...d, ...fields } : d)));

/** A project file renamed in Files (the store shows the new name already). */
export function fileRenamed(f: FileItem, was: string) {
  if (!isLive()) return;
  const name = f.name;
  void write({
    what: `“${was}”`,
    touches: [documentsKey(f.project)],
    show: () => patchDocument(f, { filename: name }),
    request: () => api.PATCH("/v1/workspaces/{workspace_id}/projects/{project_id}/documents/{document_id}", { ...docPath(f), body: { filename: name } }),
    refresh: DOCUMENTS,
    // As the API cleaned it.
    done: (d) => {
      patchDocument(f, d);
      f.name = d.filename;
      f.type = fileType(d.filename);
    },
    undone: () => {
      f.name = was;
      f.type = fileType(was);
    },
  });
}

/** A copy of a project file: the API stores and converts it, then it's listed after the original. */
export async function fileDuplicated(f: FileItem) {
  const d = await write({
    what: `The copy of “${f.name}”`,
    touches: [],
    request: () => api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/documents/{document_id}/duplicate", docPath(f)),
    refresh: DOCUMENTS,
    done: (d) => {
      if (loaded(documentsKey(f.project)))
        patchList<DocumentRow>(documentsKey(f.project), (ds) => {
          const i = ds.findIndex((x) => x.id === f.id);
          return [...ds.slice(0, i + 1), d, ...ds.slice(i + 1)];
        });
      else D().files.splice(D().files.indexOf(f) + 1, 0, toFile(d, f.project));
    },
  });
  if (d) toast(`Duplicated as ${d.filename}`);
}

/** A project file deleted in Files (already gone from the store): its markdown in Knowledge goes too. */
export function fileDeleted(f: FileItem) {
  if (!isLive()) return;
  void write({
    what: `Deleting “${f.name}”`,
    touches: [documentsKey(f.project)],
    show: () => patchList<DocumentRow>(documentsKey(f.project), (ds) => ds.filter((d) => d.id !== f.id)),
    request: () => api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/documents/{document_id}", docPath(f)),
    refresh: DOCUMENTS,
  });
}
