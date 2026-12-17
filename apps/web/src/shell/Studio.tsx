// The workspace app (the render loop): your preferences on
// <html>, the page title, the shell with the screen for the URL, and the overlay layers.
import { Suspense, lazy, useEffect, useState, type ComponentType, type ReactNode } from "react";

import { hasSession } from "@/lib/api";

import { personal } from "../core/features";
import { applyPrefs } from "../core/theme";
import { DotsLoader, Ic } from "../core/icons";
import { WS, back, currentSlug, go, useRoute, type Route } from "../core/nav";
import { limitToasts } from "../core/agents";
import { live, loadWorkspace, onLoaded } from "../data/live";
import { loadInvites } from "../data/account";
import { D, S, projByKey, useStudio } from "../data/store";
import { Drawer } from "../overlays/Drawer";
import { ModalLayer } from "../overlays/Modals";
import { installDragDrop } from "../core/dragdrop";
import { installKeyboard } from "../core/keyboard";
import { Palette } from "../overlays/Palette";
import { ModelGate } from "../screens/ModelSetup";
import { Home } from "../screens/Home";
import { Search } from "../screens/Search";
import { Empty } from "../ui/helpers";
import { ROUTE_NAMES, Shell, routeName } from "./Shell";

// Code-split secondary workspace screens so the initial bundle stays lean and only loads
// heavy views (Chat, Coding, Settings, Project, Docs/Graph) when navigated to.
const lazyScreen = <T extends Record<string, unknown>, K extends keyof T>(loader: () => Promise<T>, key: K) =>
  lazy(() => loader().then((m) => ({ default: m[key] as ComponentType })));

const Chat = lazyScreen(() => import("../screens/Chat"), "Chat");
const Coding = lazyScreen(() => import("../screens/Coding"), "Coding");
const Members = lazyScreen(() => import("../screens/Members"), "Members");
const MemberPage = lazyScreen(() => import("../screens/Members"), "MemberPage");
const Settings = lazyScreen(() => import("../screens/Settings"), "Settings");
const Inbox = lazyScreen(() => import("../screens/Inbox"), "Inbox");
const Project = lazyScreen(() => import("../screens/Project"), "Project");
const Projects = lazyScreen(() => import("../screens/Projects"), "Projects");
const ActivityPage = lazyScreen(() => import("../screens/Activity"), "ActivityPage");
const Skills = lazyScreen(() => import("../screens/Skills"), "Skills");
const MyTasks = lazyScreen(() => import("../screens/TaskPages"), "MyTasks");
const WorkspaceTasks = lazyScreen(() => import("../screens/TaskPages"), "WorkspaceTasks");

// A real workspace's pending invites join its members once it loads (Members, Settings).
onLoaded.push(() => void loadInvites());
// A run that stopped at its model's limit since: say so, with Continue.
onLoaded.push(limitToasts);

const SCREENS: Partial<Record<Route, ComponentType>> = {
  home: Home,
  mytasks: MyTasks,
  tasks: WorkspaceTasks,
  calendar: ToHome,
  timeline: ToHome,
  favorites: () => <ToMyTasks view="starred" />,
  activity: ActivityPage,
  skills: Skills,
  projects: Projects,
  project: Project,
  overview: ToHome,
  search: Search,
  inbox: Inbox,
  notifications: ToInbox,
  chat: Chat,
  codes: Coding,
  members: () => (personal() ? <ToHome /> : <Members />),
  member: MemberPage,
  teams: ToMembers,
  team: ToMembers,
  archive: () => <ToMyTasks view="archived" />,
  settings: Settings,
};

/** Overview folded into Home: old links open it. */
function ToHome() {
  useEffect(() => go("home", {}, { replace: true }), []);
  return null;
}
/** Favorites and Archive became My Tasks' Starred and Archived views. */
function ToMyTasks({ view }: { view: "starred" | "archived" }) {
  useEffect(() => {
    S.ui.myTab = view;
    go("mytasks", {}, { replace: true });
  }, [view]);
  return null;
}
/** Teams are gone; their links open Settings → Members. */
function ToMembers() {
  useEffect(() => go("settings", { sec: "members" }, { replace: true }), []);
  return null;
}

/** Notifications moved into the Inbox: old links (?n=, ?tab=) open there. */
function ToInbox() {
  const { search } = useRoute();
  const q = search.toString();
  useEffect(() => go("inbox", {}, { replace: true, search: q }), [q]);
  return null;
}

/** 404. */
function NotFound() {
  return (
    <div className="fullstate">
      <div className="box">
        <div className="empty-state" style={{ padding: 0 }}>
          <div className="glyph">
            <Ic n="file-question" s={20} />
          </div>
        </div>
        <span className="code">ERROR 404</span>
        <h1>Page not found</h1>
        <p>The page you&apos;re looking for was moved, deleted, or never existed. Check the link or head back home.</p>
        <div className="row">
          <button className="btn btn-secondary" onClick={back}>
            <Ic n="arrow-left" s={14} />
            Go back
          </button>
          <button className="btn btn-primary" onClick={() => go("home")}>
            Go to Home
          </button>
        </div>
      </div>
    </div>
  );
}

function Screen() {
  const { route } = useRoute();
  if (route === "notfound") return <NotFound />;
  const C = SCREENS[route];
  if (C) return <C />;
  return (
    <div className="page">
      <Empty icon="hammer" title={ROUTE_NAMES[route] ?? "Coming next"} text="This page isn't built yet." />
    </div>
  );
}

/** A whole-window message in the auth shell's place while a workspace can't be shown. */
function Full({ icon, title, text, children }: { icon: string; title: string; text: string; children?: ReactNode }) {
  return (
    <div className="fullstate" style={{ minHeight: "100svh" }}>
      <div className="box">
        <div className="empty-state" style={{ padding: 0 }}>
          <div className="glyph">
            <Ic n={icon} s={20} />
          </div>
        </div>
        <h1>{title}</h1>
        <p>{text}</p>
        {children && <div className="row">{children}</div>}
      </div>
    </div>
  );
}

export function Studio() {
  useStudio();
  const { route, params } = useRoute();
  const slug = currentSlug();
  const [missing, setMissing] = useState<string | null>(null);
  applyPrefs();
  useEffect(() => {
    installDragDrop();
    installKeyboard();
  }, []);
  // Only /demo or /w/dotrix loads the isolated demo chunk; every other workspace comes from the API.
  useEffect(() => {
    if (slug === WS) {
      void import("../demo/runtime").then((m) => m.mountDemo());
      return;
    }
    if (!hasSession()) return location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
    if (live.slug === slug && live.mode !== "error") return;
    setMissing(null);
    void loadWorkspace(slug).then((found) => !found && setMissing(slug));
  }, [slug]);
  useEffect(() => {
    if (slug === WS && live.mode !== "demo") return void (document.title = "dotrix");
    if (slug !== WS && live.mode !== "live") return void (document.title = "dotrix"); // still loading
    let t = routeName(route) || "Not found";
    if (route === "project") {
      const p = projByKey(params.id);
      const tab = params.tab;
      if (p) t = `${!tab || tab === "overview" ? "Overview" : tab === "conversation" ? "Chat" : tab[0]!.toUpperCase() + tab.slice(1)} · ${p.name}`;
    }
    if (route === "member") t = D().members.find((m) => m.id === params.id)?.name ?? t;
    document.title = `${t} · ${D().ws.name}`;
  });
  if (slug === WS && live.mode !== "demo") {
    return (
      <div className="fullstate" style={{ minHeight: "100svh" }} aria-busy="true">
        <div className="box" role="status">
          <DotsLoader px={44} />
          <span className="faint" style={{ fontSize: 13 }}>
            Loading demo workspace…
          </span>
        </div>
      </div>
    );
  }
  if (slug !== WS) {
    if (missing === slug)
      return (
        <Full icon="file-question" title="Workspace not found" text="It doesn't exist, or you aren't a member of it.">
          <button className="btn btn-primary" onClick={() => location.assign("/")}>
            Go to your workspace
          </button>
        </Full>
      );
    if (live.mode === "error")
      return (
        <Full icon="cloud-alert" title="The workspace didn't load" text={live.error || "Try again in a moment."}>
          <button className="btn btn-primary" onClick={() => void loadWorkspace(slug)}>
            <Ic n="refresh-cw" s={14} />
            Try again
          </button>
        </Full>
      );
    // The bridge fills the directory as its queries land; screens assume members, agents and
    // projects are there (me(), mem(), proj()), so the shell waits for them like loadWorkspace did.
    if (live.mode !== "live" || live.slug !== slug || !live.dirReady)
      return (
        <div className="fullstate" style={{ minHeight: "100svh" }} aria-busy="true">
          <div className="box" role="status">
            <DotsLoader px={44} />
            <span className="faint" style={{ fontSize: 13 }}>
              Loading the workspace…
            </span>
          </div>
        </div>
      );
  }
  return (
    <>
      <Shell>
        <ModelGate>
          <Suspense fallback={null}>
            <Screen />
          </Suspense>
        </ModelGate>
      </Shell>
      <Drawer />
      <ModalLayer />
      <Palette />
    </>
  );
}
