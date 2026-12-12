import { api, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/queryClient";

import { D, render } from "../store";
import type { Member, Project } from "../types";
import { MEMBERS, NOTIFICATIONS, PROJECTS, isLive, issuesCaches, patchList, projectPath, write, wsId, type WIssue } from "./core";
import { taskCreated } from "./tasks";

const PSTATUS_OUT: Record<Project["status"], Pick<Schemas["ProjectUpdate"], "status" | "health">> = {
  planning: { status: "planning" },
  active: { status: "active", health: "on_track" },
  risk: { status: "active", health: "at_risk" },
  hold: { status: "on_hold" },
  complete: { status: "completed" },
};

type ProjectRow = Schemas["ProjectRead"];
const projectsKey = () => ["projects", wsId()] as const;
const patchProject = (id: string, fields: Partial<ProjectRow>) =>
  patchList<ProjectRow>(projectsKey(), (ps) => ps.map((x) => (x.id === id ? { ...x, ...fields } : x)));

/** A project's fields changed in the store: show them in the projects list, then send them. Settles once the API has them (or refused). */
export function projectChanged(p: Project, keys: (keyof Project)[]): Promise<void> {
  if (!isLive()) return Promise.resolve();
  const body: Schemas["ProjectUpdate"] = {};
  for (const k of keys) {
    if (k === "name") body.name = p.name;
    else if (k === "desc") body.description = p.desc;
    else if (k === "icon") body.icon = p.icon;
    else if (k === "color") body.color = p.color as Schemas["ProjectColor"];
    else if (k === "due") body.target_date = p.due || null;
    else if (k === "status") Object.assign(body, PSTATUS_OUT[p.status]);
    else if (k === "private") body.access = p.private ? "restricted" : "workspace";
    else if (k === "archived") body.archived = Boolean(p.archived);
    else if (k === "unifiedConversation") body.unified_conversation = Boolean(p.unifiedConversation);
  }
  if (!Object.keys(body).length) return Promise.resolve();
  const { archived, ...same } = body;
  const fields = { ...same, ...(archived === undefined ? {} : { archived_at: archived ? new Date().toISOString() : null }) } as Partial<ProjectRow>;
  return write({
    what: p.name,
    touches: [projectsKey()],
    show: () => patchProject(p.id, fields),
    request: () => api.PATCH("/v1/workspaces/{workspace_id}/projects/{project_id}", { params: { path: projectPath(p.id) }, body }),
    refresh: PROJECTS,
  }).then(() => undefined);
}

/** A project made in the store (newProject): listed under its provisional id, created, then given the API's id and its starter issues. */
export function projectCreated(p: Project) {
  if (!isLive()) return;
  const was = p.id;
  const now = new Date().toISOString();
  const body: Schemas["ProjectCreate"] = {
    key: p.key,
    name: p.name,
    source: "docs_only",
    description: p.desc === "No description yet." ? "" : p.desc,
    icon: p.icon,
    color: p.color as Schemas["ProjectColor"],
    access: p.private ? "restricted" : "workspace",
  };
  const row = {
    ...body,
    id: was,
    workspace_id: wsId(),
    repo_url: null,
    model: null,
    specialist_model: null,
    automatic_model_routing: false,
    unified_conversation: false,
    health: null,
    target_date: p.due || null,
    status: "planning",
    archived_at: null,
    knowledge_revision: 0,
    created_at: now,
    updated_at: now,
  } as unknown as ProjectRow;
  void write({
    what: p.name,
    touches: [projectsKey()],
    show: () => patchList<ProjectRow>(projectsKey(), (ps) => [...ps, row]),
    request: () => api.POST("/v1/workspaces/{workspace_id}/projects", { params: { path: { workspace_id: wsId() } }, body }),
    refresh: PROJECTS,
    done: async (made) => {
      patchList<ProjectRow>(projectsKey(), (ps) => ps.map((x) => (x.id === was ? made : x)));
      // Its starter issues were made against the store's id; create them now it exists.
      const starters = D().tasks.filter((t) => t.project === was);
      p.id = made.id;
      p.key = made.key;
      D().projOrder = D().projOrder.map((x) => (x === was ? made.id : x));
      starters.forEach((t) => (t.project = made.id));
      render();
      for (const t of starters) await taskCreated(t); // one at a time, so keys follow their order
      if (p.status !== "planning" || p.due) void projectChanged(p, ["status", "due"]);
      render();
    },
    undone: () => {
      D().projOrder = D().projOrder.filter((x) => x !== was);
    },
  });
}

export function projectStarred(p: Project) {
  if (!isLive()) return;
  const params = { params: { path: projectPath(p.id) } };
  const on = p.fav;
  const key = [...projectsKey(), "starred"];
  void write({
    what: "The star",
    touches: [key],
    show: () => patchList<string>(key, (ids) => (on ? [...ids.filter((x) => x !== p.id), p.id] : ids.filter((x) => x !== p.id))),
    request: () =>
      on
        ? api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/star", params)
        : api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/star", params),
    refresh: ["projects"],
  });
}

/** A project deleted in the screens, with everything in it: gone from the lists at once, back if the API refuses. */
export function projectDeleted(pr: Project) {
  if (!isLive()) return;
  void write({
    what: `Deleting ${pr.name}`,
    touches: [projectsKey(), ["issues", "workspace"]],
    show: () => {
      patchList<ProjectRow>(projectsKey(), (ps) => ps.filter((x) => x.id !== pr.id));
      queryClient.setQueriesData<WIssue[]>(issuesCaches, (rows) => rows?.filter((r) => r.project_id !== pr.id));
    },
    request: () => api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}", { params: { path: projectPath(pr.id) } }),
    refresh: PROJECTS,
  });
}

export function roleChanged(m: Member) {
  if (!isLive()) return;
  const role = m.role.toLowerCase() as Schemas["Role"];
  void write({
    what: `${m.name}'s role`,
    touches: [["members", wsId()]],
    // The members list and the copy the projects read; the invites list has no user_id to match.
    show: () =>
      queryClient.setQueriesData<Schemas["MemberRead"][]>({ queryKey: ["members", wsId()] }, (rows) =>
        rows?.map((r) => (r.user_id === m.id ? { ...r, role } : r)),
      ),
    request: () => api.PATCH("/v1/workspaces/{workspace_id}/members/{user_id}", { params: { path: { workspace_id: wsId(), user_id: m.id } }, body: { role } }),
    refresh: MEMBERS,
  });
}

/** Notifications marked read (the API keeps read, not unread). */
export function notifsRead(ids: string[] | "all") {
  if (!isLive() || (ids !== "all" && !ids.length)) return;
  const has = (id: string) => ids === "all" || ids.includes(id);
  void write({
    what: "",
    touches: [["notifications", wsId()]],
    show: () =>
      queryClient.setQueriesData<Schemas["NotificationRead"][]>({ queryKey: ["notifications", wsId()] }, (rows) =>
        Array.isArray(rows) ? rows.map((n) => (has(n.id) ? { ...n, read: true } : n)) : rows,
      ),
    request: () =>
      api.POST("/v1/workspaces/{workspace_id}/notifications/read", {
        params: { path: { workspace_id: wsId() } },
        body: ids === "all" ? { all: true, ids: [] } : { ids, all: false },
      }),
    refresh: NOTIFICATIONS,
  });
}
