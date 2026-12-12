// Settings and Members against the API, for a real workspace (live.ts loads the rest). Your
// account (profile, sign-in methods, password, notifications, where you're signed in), the
// workspace (name and what members can do), its people
// (invites, removing, handing over ownership, who sees a restricted project), and the agents'
// settings (contracts, rules, skills, GitHub). Sections load what they show when they open
// (useApi); the seeded demo keeps its own behaviour.
import { useEffect, useState } from "react";

import { api, unwrap, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/queryClient";

/** What a save in Settings can change, by the first part of a query's key: refetched once the API has it. */
const NOTHING: readonly string[] = [];
const MODELS = ["my-models", "model-access", "models", "project-readiness", "chat-runtime-options", "coding", "coding-sessions"];
const PEOPLE = ["members", "projects", "issues", "notifications", "audit"];
const WORKSPACE = ["workspaces", "members", "projects", "approvals", "agents", "builtin-team", "model-access", "chat-runtime-options", "audit"];
const AGENTS = ["agents", "builtin-team", "chat-runtime-options", "model-access", "audit"];
const REPOSITORY = [
  "projects",
  "project-readiness",
  "repository-readiness",
  "repo-knowledge",
  "coding",
  "coding-sessions",
  "onboarding-repos",
  "project-repo-options",
  "audit",
];

/** A Settings save: sent, then the kinds of query it can change refetched. (Settings' own sections reload what they show.) */
const send = <T>(p: Promise<{ data?: T; error?: unknown; response: Response }>, kinds: readonly string[]) =>
  unwrap(p).then((r) => {
    if (kinds.length) void queryClient.invalidateQueries({ predicate: (q) => kinds.includes(q.queryKey[0] as string) });
    return r;
  });

import { toast } from "../ui/toast";
import { isLive, live, loadWorkspace } from "./live";
import { D, render } from "./store";
import type { Member } from "./types";

const wsPath = () => ({ params: { path: { workspace_id: live.ws!.id } } });
const said = (e: unknown) => (e instanceof Error ? e.message : "");
function failed(what: string, e: unknown) {
  toast(`${what} didn't save${said(e) ? `: ${said(e)}` : ""}`, { kind: "err", ms: 6000 });
}

/** What an API section shows: loaded when it opens (and again with `reload`), only in a real workspace. */
export function useApi<T>(load: () => Promise<T>, deps: unknown[] = []): { data: T | undefined; error: string; reload: () => void } {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!isLive()) return;
    let on = true;
    load()
      .then((d) => on && (setData(d), setError("")))
      .catch((e: unknown) => on && setError(said(e) || "It didn't load"));
    return () => {
      on = false;
    };
  }, [n, live.ws?.id, ...deps]);
  return { data, error, reload: () => setN((x) => x + 1) };
}

/* ---------- your account ---------- */

export const myCodeMode = () => unwrap(api.GET("/v1/me/code-mode"));
export const myCodeModeSaved = (enabled: boolean) => send(api.PUT("/v1/me/code-mode", { body: { enabled } }), NOTHING);

export const myRemoteControl = () => unwrap(api.GET("/v1/me/remote-control"));
export const myRemoteControlSaved = (enabled: boolean) => send(api.PUT("/v1/me/remote-control", { body: { enabled } }), NOTHING);
export const myRemotePairCreated = (projectKey?: string | null) =>
  unwrap(
    api.POST("/v1/me/remote-control/pair", {
      body: { workspace_id: live.ws!.id, project_key: projectKey || null },
    }),
  );

export const codingRunners = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/coding/runners", wsPath()));
export const codingRunnerRevoked = (runnerId: string) =>
  send(
    api.DELETE("/v1/workspaces/{workspace_id}/coding/runners/{runner_id}", {
      params: { path: { workspace_id: live.ws!.id, runner_id: runnerId } },
    }),
    ["coding"],
  );

export async function profileSaved(name: string, title: string) {
  await send(api.PATCH("/v1/me", { body: { display_name: name, title } }), ["members", "projects", "onboarding-profile"]);
}

export const signInMethods = () => unwrap(api.GET("/v1/me/sign-in-methods"));
export const unlinkGitHub = () => send(api.DELETE("/v1/me/sign-in-methods/{provider}", { params: { path: { provider: "github" } } }), ["auth-providers"]);
/** GitHub links through a top-level redirect; it comes back here. */
export function linkGitHub() {
  location.assign(`/api/auth/github?link=1&next=${encodeURIComponent(location.pathname)}`);
}

export const passwordChanged = (current: string | null, next: string) =>
  send(api.PUT("/v1/me/password", { body: { current_password: current, new_password: next } }), NOTHING);
export async function passwordResetRequested(email: string) {
  await send(api.POST("/v1/auth/password-reset/request", { body: { email } }), NOTHING);
}

export type NotifSettings = Schemas["NotificationSettings"];
export const notifSettings = () => unwrap(api.GET("/v1/me/notification-settings"));
export const notifSettingsSaved = (s: NotifSettings) => send(api.PUT("/v1/me/notification-settings", { body: s }), ["notifications"]);

export const sessions = () => unwrap(api.GET("/v1/me/sessions"));
export const sessionSignedOut = (id: string) => send(api.DELETE("/v1/me/sessions/{session_id}", { params: { path: { session_id: id } } }), NOTHING);
export const otherSessionsSignedOut = () => send(api.POST("/v1/me/sessions/sign-out-others"), NOTHING);

export const tokens = () => unwrap(api.GET("/v1/me/tokens"));
export const tokenCreated = (name: string, days: number | null) =>
  send(api.POST("/v1/me/tokens", { body: { name, scopes: ["read", "write"], expires_in_days: days } }), NOTHING);
export const tokenRevoked = (id: string) => send(api.DELETE("/v1/me/tokens/{token_id}", { params: { path: { token_id: id } } }), NOTHING);

/* ---------- the workspace ---------- */

/** What the workspace has stored in uploads, and its limit. */
export const workspaceStorage = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/storage", wsPath()));

/** Rename the workspace (the store shows the new name already). */
export async function workspaceRenamed(name: string) {
  const w = await send(api.PATCH("/v1/workspaces/{workspace_id}", { ...wsPath(), body: { name } }), ["workspaces", "audit"]);
  live.ws = { ...live.ws!, name: w.name };
  const listed = D().workspaces.find((x) => x.id === w.id);
  if (listed) listed.name = w.name;
  render();
}

/** What a workspace grants its members on top of their role (owners and admins set it). */
export const GRANTABLE: [Schemas["Permission"], string, string][] = [
  ["agents:approve", "Approve other people’s agent work", "Decide eligible Chat and Codes approvals requested by teammates."],
  ["agents:code", "Start coding", "Ask Kai, the coding agent, to work on a task."],
];
export async function memberPermissionsSaved(perms: Schemas["Permission"][]) {
  const { id } = live.ws!;
  try {
    const w = await send(api.PATCH("/v1/workspaces/{workspace_id}", { ...wsPath(), body: { member_permissions: perms } }), WORKSPACE);
    if (live.ws?.id === id) {
      live.ws = { ...live.ws, member_permissions: w.member_permissions };
      render();
      toast("Member permissions updated");
    }
  } catch (error) {
    if (live.ws?.id === id) failed("Member permissions", error);
  }
}

/** The highest approval mode people may work in here: owners raise it, owners and admins lower it. */
export async function approvalCap(mode: "manual" | "accept_edits" | "auto") {
  try {
    const w = await send(api.PATCH("/v1/workspaces/{workspace_id}", { ...wsPath(), body: { approval_mode_cap: mode } }), WORKSPACE);
    live.ws = { ...live.ws!, approval_mode_cap: w.approval_mode_cap, default_approval_mode: w.default_approval_mode };
    toast("Approval modes updated");
  } catch (e) {
    failed("The highest approval mode", e);
  }
  render();
}

/** Pause (owners and admins) or resume (owners) every agent's changes without approval. */
export async function unattendedPaused(on: boolean) {
  const was = !!live.ws!.unattended_paused;
  live.ws = { ...live.ws!, unattended_paused: on };
  render();
  try {
    const w = await send(api.PATCH("/v1/workspaces/{workspace_id}", { ...wsPath(), body: { unattended_paused: on } }), WORKSPACE);
    live.ws = { ...live.ws!, unattended_paused: w.unattended_paused };
    toast(on ? "Agents ask before every change" : "Agents' standing rules are back on");
  } catch (e) {
    live.ws = { ...live.ws!, unattended_paused: was };
    failed("Pausing changes without approval", e);
  }
  render();
}

/* ---------- people ---------- */

const INVITE_ID = "invite:";
export const isInvite = (id: string) => id.startsWith(INVITE_ID);
const nameFromEmail = (e: string) =>
  e
    .split("@")[0]!
    .replace(/[._-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
const ROLE_IN: Record<string, Member["role"]> = { owner: "Owner", admin: "Admin", member: "Member", guest: "Guest" };

function toInvited(i: Schemas["InviteRead"]): Member {
  const email = i.email ?? "";
  return {
    id: INVITE_ID + i.id,
    name: nameFromEmail(email),
    email,
    role: ROLE_IN[i.role] ?? "Member",
    title: "",
    c: "#6B7280",
    status: "invited",
    last: null,
    tz: "",
  };
}

/** The pending invites the store lists with the members (lib/store-slots.ts), once that list has loaded. */
const invitesKey = () => ["members", live.ws!.id, "invites"] as const;
/** Change the pending invites; false while they haven't loaded (the store's own list takes the change). */
function patchInvites(fn: (is: Schemas["InviteRead"][]) => Schemas["InviteRead"][]): boolean {
  if (queryClient.getQueryData(invitesKey()) === undefined) return false;
  queryClient.setQueryData<Schemas["InviteRead"][]>(invitesKey(), (is) => is && fn(is));
  return true;
}

/** Pending email invites, shown with the members as "Invite pending" (owners and admins see them): fetched again. */
export async function loadInvites() {
  if (!isLive() || live.ws!.kind !== "team") return;
  await queryClient.invalidateQueries({ queryKey: invitesKey() });
}

/** Invite people by email; each one sent is listed as pending. Returns how many were sent. */
export async function invitesSent(emails: string[], role: Member["role"]): Promise<number> {
  let sent = 0;
  for (const email of emails) {
    try {
      const i = await unwrap(
        api.POST("/v1/workspaces/{workspace_id}/invites", { ...wsPath(), body: { email, role: role.toLowerCase() as Schemas["EmailInviteCreate"]["role"] } }),
      );
      const other = (x: { email?: string | null }) => (x.email ?? "").toLowerCase() !== email.toLowerCase();
      if (!patchInvites((is) => [...is.filter(other), i])) D().members = [...D().members.filter((m) => other(m) || !isInvite(m.id)), toInvited(i)];
      sent++;
    } catch (e) {
      failed(`The invite to ${email}`, e);
    }
  }
  render();
  return sent;
}

/** A link anyone can join with, for a week (until revoked). */
export async function inviteLinkCreated(role: Member["role"]): Promise<string> {
  // A link brings people in as members or guests; admins are invited by email.
  const r = role === "Guest" ? "guest" : "member";
  const l = await send(
    api.POST("/v1/workspaces/{workspace_id}/invites/links", { ...wsPath(), body: { role: r, max_uses: null, expires_in_days: 7 } }),
    NOTHING,
  );
  return l.url;
}

async function inviteRevoked(m: Member) {
  await send(
    api.DELETE("/v1/workspaces/{workspace_id}/invites/{invite_id}", {
      params: { path: { workspace_id: live.ws!.id, invite_id: m.id.slice(INVITE_ID.length) } },
    }),
    ["members"],
  );
  const id = m.id.slice(INVITE_ID.length);
  if (!patchInvites((is) => is.filter((i) => i.id !== id))) D().members = D().members.filter((x) => x.id !== m.id);
  render();
}

/** Resending is a new invite (a new link by email) in place of the old one. */
export async function inviteResent(m: Member) {
  await inviteRevoked(m);
  await invitesSent([m.email], m.role);
}

/** Take someone out of the workspace (the API unassigns their issues). */
export async function memberRemoved(m: Member) {
  if (isInvite(m.id)) return inviteRevoked(m);
  await send(api.DELETE("/v1/workspaces/{workspace_id}/members/{user_id}", { params: { path: { workspace_id: live.ws!.id, user_id: m.id } } }), PEOPLE);
  // Gone from the members list (and the copy projects read) now; the refetch confirms it and unassigns their issues.
  queryClient.setQueriesData<Schemas["MemberRead"][]>({ queryKey: ["members", live.ws!.id] }, (rows) => rows?.filter((r) => r.user_id !== m.id));
}

/** Hand the workspace to another member; you become an admin. */
export async function ownershipTransferred(m: Member) {
  // Loading the workspace again refetches everything it shows.
  await send(api.POST("/v1/workspaces/{workspace_id}/transfer-ownership", { ...wsPath(), body: { user_id: m.id } }), NOTHING);
  await loadWorkspace(live.slug!);
}

/** Who sees a project, and why (everyone, their role, or added to a restricted one). */
export const projectMembers = (pid: string) =>
  unwrap(api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/members", { params: { path: { workspace_id: live.ws!.id, project_id: pid } } }));
export async function projectMemberSet(pid: string, userId: string, on: boolean) {
  const params = { params: { path: { workspace_id: live.ws!.id, project_id: pid, user_id: userId } } };
  await unwrap(
    on
      ? api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/members/{user_id}", params)
      : api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/members/{user_id}", params),
  );
}

/* ---------- agents ---------- */

/** The API's handle for one the store names "auto". */
export const apiHandle = (h: string) => (h === "auto" ? "project-manager" : h);
export const agentDetail = (handle: string) =>
  unwrap(api.GET("/v1/workspaces/{workspace_id}/agents/{handle}", { params: { path: { workspace_id: live.ws!.id, handle: apiHandle(handle) } } }));
export const agentCatalog = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/agents/catalog", wsPath()));
export const models = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/models", wsPath()));
export const projectAgentModels = (projectId: string) =>
  unwrap(
    api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
    }),
  );
export const projectAgentModelsSaved = (
  projectId: string,
  body: Pick<Schemas["ProjectUpdate"], "model" | "specialist_model" | "automatic_model_routing" | "unified_conversation">,
) =>
  send(
    api.PATCH("/v1/workspaces/{workspace_id}/projects/{project_id}", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
      body,
    }),
    ["projects", ...MODELS],
  );

export type AgentFields = Schemas["AgentFields"];
/** The fields of a contract as saved (everything an AgentRead carries that a save takes). */
export function fieldsOf(a: Schemas["AgentRead"]): AgentFields {
  const {
    name,
    description,
    instructions,
    additional_instructions,
    model,
    budget_tokens,
    tools,
    access,
    issue_types,
    can_call,
    autonomy,
    output,
    pipeline,
    triggers,
  } = a;
  return {
    name,
    description,
    instructions,
    additional_instructions,
    model,
    budget_tokens,
    tools,
    access,
    issue_types,
    can_call,
    autonomy,
    output,
    pipeline,
    triggers,
  };
}
export const agentSaved = (handle: string, agent: AgentFields, base: number | null, note = "") =>
  unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/agents/{handle}", {
      params: { path: { workspace_id: live.ws!.id, handle: apiHandle(handle) } },
      body: { agent, note, base_version: base },
    }),
  );
/** A built-in back to its default, or a custom agent removed. */
export const agentReset = (handle: string) =>
  send(api.DELETE("/v1/workspaces/{workspace_id}/agents/{handle}", { params: { path: { workspace_id: live.ws!.id, handle: apiHandle(handle) } } }), AGENTS);

/* ---------- models: the Team workspace's own keys, your own, and each agent's model ---------- */

export const myModels = () => unwrap(api.GET("/v1/me/models"));
export const myDefaultModelSaved = (model: string | null) => send(api.PUT("/v1/me/models", { body: { default_model: model } }), MODELS);
export const myKeySaved = (provider: string, apiKey: string) =>
  send(api.PUT("/v1/me/model-keys/{provider}", { params: { path: { provider } }, body: { api_key: apiKey } }), MODELS);
export const myKeyRemoved = (provider: string) => send(api.DELETE("/v1/me/model-keys/{provider}", { params: { path: { provider } } }), MODELS);
export const myAgents = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/my-agents", wsPath()));
export const myAgentSaved = (handle: string, instructions: string, model: string | null) =>
  unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/my-agents/{handle}", {
      params: { path: { workspace_id: live.ws!.id, handle: apiHandle(handle) } },
      body: { instructions, model },
    }),
  );

/** A run that stopped at its model's limit goes on: now, or once the limit resets. */
export const runContinued = (projectId: string, runId: string, whenReset: boolean) =>
  unwrap(
    api.POST("/v1/workspaces/{workspace_id}/projects/{project_id}/agent/runs/{run_id}/continue", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId, run_id: runId } },
      body: { when_reset: whenReset },
    }),
  );

export const rules = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/rules", wsPath()));
export const ruleSaved = (handle: string, content: string, base: number) =>
  unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/rules/{handle}", { params: { path: { workspace_id: live.ws!.id, handle } }, body: { content, base_version: base } }),
  );
export const skills = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/skills", wsPath()));
export type SkillRegistry = Schemas["SkillRegistryRead"];
export type SkillRegistryItem = Schemas["SkillRegistryItemRead"];
export const skillRegistry = () => unwrap(api.GET("/v1/workspaces/{workspace_id}/skills/registry", wsPath()));
export const skillSaved = (name: string, content: string, base: number) =>
  unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/skills/{name}", { params: { path: { workspace_id: live.ws!.id, name } }, body: { content, base_version: base } }),
  );
export type GitHubSkillPreview = Schemas["GitHubSkillPreviewRead"];
export const skillFetchedFromGitHub = (source: string) =>
  unwrap(api.POST("/v1/workspaces/{workspace_id}/skills/fetch-github", { params: { path: { workspace_id: live.ws!.id } }, body: { source } }));

/* ---------- GitHub ---------- */

export const githubStatus = (workspaceId = live.ws!.id) =>
  unwrap(api.GET("/v1/workspaces/{workspace_id}/github", { params: { path: { workspace_id: workspaceId } } }));
export const githubRepos = (workspaceId = live.ws!.id) =>
  unwrap(api.GET("/v1/workspaces/{workspace_id}/github/repos", { params: { path: { workspace_id: workspaceId } } }));
export const installationRemoved = (ref: string) =>
  unwrap(
    api.DELETE("/v1/workspaces/{workspace_id}/github/installations/{installation_ref}", {
      params: { path: { workspace_id: live.ws!.id, installation_ref: ref } },
    }),
  );
export function installGitHub(status: Schemas["GitHubStatus"], workspaceId = live.ws!.id, next = location.pathname + location.search) {
  if (!status.install_url) return;
  const params = new URLSearchParams({ workspace: workspaceId, install_url: status.install_url, next });
  location.assign(`/api/github/install?${params}`);
}
export async function repoConnected(pid: string, r: Schemas["RepoOption"] | null, workspaceId = live.ws!.id) {
  const params = { params: { path: { workspace_id: workspaceId, project_id: pid } } };
  if (!r) {
    await send(api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/repository", params), REPOSITORY);
    return null;
  }
  return send(
    api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/repository", {
      ...params,
      body: { installation_ref: r.installation_ref, github_repo_id: r.github_repo_id },
    }),
    REPOSITORY,
  );
}

/* ---------- Network policy: the hosts Kai's sandboxes may reach besides the model API ---------- */
// One policy: the workspace's optional limit, and each project's choice within it (new sessions pin it).
export type SandboxNetwork = Schemas["SandboxNetworkRead"];
type NetworkBody = Schemas["SandboxNetworkUpdate"] & { limited?: boolean };

export async function sandboxNetwork(projectId?: string): Promise<SandboxNetwork> {
  if (!projectId) return unwrap(api.GET("/v1/workspaces/{workspace_id}/coding/network", wsPath()));
  return unwrap(
    api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/network", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
    }),
  );
}

export async function sandboxNetworkSaved(body: NetworkBody, projectId?: string): Promise<SandboxNetwork> {
  if (!projectId) return unwrap(api.PUT("/v1/workspaces/{workspace_id}/coding/network", { ...wsPath(), body: { ...body, limited: body.limited ?? false } }));
  return unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/network", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
      body: { presets: body.presets, hosts: body.hosts },
    }),
  );
}

export type CloudEnvironment = Schemas["EnvironmentRead"];
export async function cloudEnvironment(projectId: string): Promise<CloudEnvironment> {
  return unwrap(
    api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/environment", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
    }),
  );
}
export async function cloudEnvironmentSaved(projectId: string, body: Schemas["EnvironmentSave"]): Promise<CloudEnvironment> {
  return unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/environment", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
      body,
    }),
  );
}

/* ---------- Host secrets: write-only values the sandbox's proxy adds to one host's requests ---------- */
export type CodingSecret = Schemas["CodingSecretRead"];
const secretPath = (projectId: string) => ({ workspace_id: live.ws!.id, project_id: projectId });

export async function codingSecrets(projectId: string): Promise<CodingSecret[]> {
  return unwrap(api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/secrets", { params: { path: secretPath(projectId) } }));
}
export async function codingSecretSaved(projectId: string, name: string, body: Schemas["CodingSecretSave"]): Promise<CodingSecret> {
  return unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/secrets/{name}", {
      params: { path: { ...secretPath(projectId), name } },
      body,
    }),
  );
}
export async function codingSecretDeleted(projectId: string, name: string): Promise<void> {
  await unwrap(
    api.DELETE("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/secrets/{name}", {
      params: { path: { ...secretPath(projectId), name } },
    }),
  );
}

/* ---------- Shared secrets: kept once for the workspace, used by projects that reference them by name ---------- */
export type SharedSecret = Schemas["SharedSecretRead"];

export async function sharedSecrets(): Promise<SharedSecret[]> {
  return unwrap(api.GET("/v1/workspaces/{workspace_id}/coding/shared-secrets", wsPath()));
}
export async function sharedSecretSaved(name: string, body: Schemas["SharedSecretSave"]): Promise<SharedSecret> {
  return unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/coding/shared-secrets/{name}", {
      params: { path: { workspace_id: live.ws!.id, name } },
      body,
    }),
  );
}
export async function sharedSecretDeleted(name: string): Promise<void> {
  await unwrap(
    api.DELETE("/v1/workspaces/{workspace_id}/coding/shared-secrets/{name}", {
      params: { path: { workspace_id: live.ws!.id, name } },
    }),
  );
}

// Kai's workers' models and effort levels: the workspace's, and a project's over them (new sessions pin them).
export type CodingWorkers = Schemas["CodingWorkersRead"];
type WorkersBody = Schemas["CodingWorkersUpdate"];

export async function codingWorkers(projectId?: string): Promise<CodingWorkers> {
  if (!projectId) return unwrap(api.GET("/v1/workspaces/{workspace_id}/coding/workers", wsPath()));
  return unwrap(
    api.GET("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/workers", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
    }),
  );
}

export async function codingWorkersSaved(body: WorkersBody, projectId?: string): Promise<CodingWorkers> {
  if (!projectId) return unwrap(api.PUT("/v1/workspaces/{workspace_id}/coding/workers", { ...wsPath(), body }));
  return unwrap(
    api.PUT("/v1/workspaces/{workspace_id}/projects/{project_id}/coding/workers", {
      params: { path: { workspace_id: live.ws!.id, project_id: projectId } },
      body,
    }),
  );
}
