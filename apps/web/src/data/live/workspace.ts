import { api, authPost, hasSession, unwrap } from "@/lib/api";
import { invalidateLiveQueries, queryClient } from "@/lib/queryClient";
import { SLOT_NAMES, readSlot } from "@/lib/store-slots";
import { hashTint } from "@/lib/view-models";

import { featuresQuery } from "../../core/features";
import { defaultWorkspaceHref } from "../../core/productPreference";
import { S, emptyData, render, setLiveData } from "../store";
import type { Data } from "../types";
import { live, onLoaded, type W } from "./core";

async function myWorkspaces(): Promise<W[]> {
  return unwrap(api.GET("/v1/workspaces"));
}

/** Load workspace {slug} from the API into the store. False when it isn't one of yours. */
export async function loadWorkspace(slug: string): Promise<boolean> {
  if (!hasSession()) return false;
  live.mode = "loading";
  live.slug = slug;
  // A retry after an error — or a hop between workspaces — refetches the queries the
  // bridge mirrors; a query that settled in error only fetches again on invalidation.
  void invalidateLiveQueries();
  render();
  try {
    // The features first, so menus know whether teams exist here (core/features.ts). An
    // API without the probe (older than the web) just offers none, rather than failing to load.
    const [me, wss] = await Promise.all([unwrap(api.GET("/v1/me")), myWorkspaces(), queryClient.fetchQuery(featuresQuery).catch(() => undefined)]);
    const ws = wss.find((w) => w.slug === slug);
    if (!ws) {
      clearLive();
      return false;
    }
    // Everything workspace-scoped — members, projects, agents, issues, notifications,
    // activity, conversations, coding, documents, knowledge, automations, the audit log —
    // comes from the StoreBridge's TanStack queries; the store holds you and your
    // workspaces here, and the bridge fills the rest as its queries land.
    live.dirReady = false;
    const data: Data = {
      ws: { id: ws.id, name: ws.name, c: hashTint(ws.id), plan: ws.kind === "personal" ? "Personal" : "Team", kind: ws.kind, url: ws.slug },
      workspaces: wss.map((w) => ({
        id: w.id,
        name: w.name,
        c: hashTint(w.id),
        plan: w.kind === "personal" ? "Personal" : "Team",
        kind: w.kind,
        slug: w.slug,
      })),
      me: me.id,
      members: [],
      projects: [],
      tasks: [],
      comments: [],
      activity: [],
      notifs: [],
      files: [],
      projOrder: [],
      savedViews: [],
      recentSearches: [],
      sessions: [],
      notifPrefs: {},
      agents: [],
      threads: [],
      knowledge: [],
      coding: [],
      audit: [],
      automations: [],
    };
    // Its lists are the query cache's, read as they are now (lib/store-slots.ts): nothing copies them in,
    // so a lookup never lags behind a write. Until a list's queries have loaded, it's an array of its own;
    // after that a change goes through its save (below), and replacing the list does nothing.
    for (const name of SLOT_NAMES) {
      let early: unknown[] = [];
      Object.defineProperty(data, name, {
        enumerable: true,
        get: () => readSlot(name, ws.id) ?? early,
        set: (v: unknown[]) => {
          if (readSlot(name, ws.id) === undefined) early = v;
          else if (import.meta.env.DEV) console.warn(`D().${name} is the query cache here: change it through its save in data/live.ts.`);
        },
      });
    }
    // Live data gets its own object — the demo's seed stays in S.data, untouched.
    setLiveData(data);
    S.prefs.name = me.display_name;
    S.prefs.title = me.title ?? "";
    live.ws = ws;
    live.mode = "live";
    // Nothing opened against the previous data stays open.
    Object.assign(S.ui, { drawer: null, modals: [], pop: null, palette: null, sel: new Set<string>(), composer: null, editCell: null });
    render();
    onLoaded.forEach((f) => f());
    try {
      localStorage.setItem("dotrix.lastWorkspace", slug);
    } catch {
      /* only a convenience */
    }
    return true;
  } catch (e) {
    setLiveData(null);
    live.mode = "error";
    live.error = e instanceof Error ? e.message : "The workspace didn't load.";
    render();
    return true;
  }
}

/** Clear active live workspace state without loading demo seed data. */
export function clearLive() {
  setLiveData(null);
  S.data = emptyData();
  live.mode = "idle";
  live.slug = null;
  live.ws = null;
  live.dirReady = false;
  Object.assign(S.ui, { drawer: null, modals: [], pop: null, palette: null, sel: new Set<string>(), composer: null, editCell: null });
  render();
}

/** Where "/" goes: your last workspace, or your first; null without a session. */
export async function homeSlug(): Promise<string | null> {
  if (!hasSession()) return null;
  try {
    const wss = await myWorkspaces();
    let last: string | null = null;
    try {
      last = localStorage.getItem("dotrix.lastWorkspace");
    } catch {
      /* ignore */
    }
    return (wss.find((w) => w.slug === last) ?? wss.find((w) => w.kind === "team") ?? wss[0])?.slug ?? null;
  } catch {
    return null;
  }
}

/** Where "/" (and sign-in with no explicit return path) routes: /login when signed out, /onboarding until verified and set up, else your workspace. */
export async function startDestination(): Promise<string> {
  if (!hasSession()) return "/login";
  try {
    const [me, wss] = await Promise.all([unwrap(api.GET("/v1/me")), myWorkspaces()]);
    if (!me.email_verified) return "/onboarding";
    if (me.onboarding_workspace_id == null && !wss.some((w) => w.kind === "team")) {
      return "/onboarding";
    }
    let last: string | null = null;
    try {
      last = localStorage.getItem("dotrix.lastWorkspace");
    } catch {
      /* ignore */
    }
    const chosen = wss.find((w) => w.id === me.onboarding_workspace_id);
    const slug = (wss.find((w) => w.slug === last) ?? chosen ?? wss.find((w) => w.kind === "team") ?? wss[0])?.slug;
    return slug ? defaultWorkspaceHref(slug, me.default_experience) : "/onboarding";
  } catch {
    return "/login";
  }
}

export async function signOutLive() {
  await authPost("logout").catch(() => undefined);
  location.assign("/login");
}
