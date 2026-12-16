// Shell: sidebar, top bar, the page, and on phones a
// bottom bar. dotrix adds Chat to the Workspace group; the Inbox holds people's items and the
// agents' (approvals, plans, findings).
import { useEffect, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";

import { openPop, toggleSide } from "../core/actions";
import { PSTAT } from "../core/constants";
import { Ic, WsLogo } from "../core/icons";
import { allowed } from "../core/can";
import { newProject } from "../core/more";
import { go, useRoute, type Route } from "../core/nav";
import { saveProductPreference } from "../core/productPreference";
import { MOD, TODAY, diffD, parse } from "../core/utils";
import { D, S, pColor, projByKey, render, useStudio } from "../data/store";
import { isDemo, isLive } from "../data/live";
import { useMembers, useNotifs, useProjects } from "../data/lists";
import { useAllTasks } from "../data/tasks";
import { isMine, tasksLabel, useOneAgentAcp } from "../core/features";
import { Av } from "../ui/helpers";
import { PopLayer } from "../overlays/PopLayer";
import { Toasts } from "../ui/toast";
import { AgentsLauncher, AgentsPanel, agentsShown, inSessionArea } from "./AgentsPanel";
import { CodeSidebarNav } from "./CodeSidebarNav";
import { desktopApp } from "../core/desktop";
import { UpdateBar, openWhatsNew, useKaiBrowserNotice, useWhatsNewAfterUpdate } from "./DesktopApp";
import { ApprovalBell, Notices } from "./Notices";

export const ROUTE_NAMES: Record<string, string> = {
  home: "Home",
  inbox: "Inbox",
  mytasks: "My Tasks",
  tasks: "Tasks",
  favorites: "Favorites",
  notifications: "Notifications",
  search: "Search",
  overview: "Overview",
  projects: "Projects",
  members: "Members",
  member: "Member",
  teams: "Teams",
  team: "Team",
  activity: "Activity",
  skills: "Skills",
  settings: "Settings",
  archive: "Archive",
  chat: "Chat",
  codes: "Code",
};

/** A page's name. */
export const routeName = (route: string) => (route === "mytasks" ? tasksLabel() : ROUTE_NAMES[route]);

const css = (o: Record<string, string | number>) => o as CSSProperties;

// Below 900px the sidebar is a drawer (280px wide): always with its labels, whatever the
// collapsed setting says (that's for the wide layout).
const NARROW = "(max-width: 900px)";
const PHONE = "(max-width: 640px)";
const narrow = () => typeof window !== "undefined" && window.matchMedia(NARROW).matches;
const isPhone = () => typeof window !== "undefined" && window.matchMedia(PHONE).matches;
/** The sidebar shows icons only: collapsed, on a wide screen. */
const sideCollapsed = () => S.ui.collapsed && !narrow();

/** A collapsed sidebar's labels on hover or focus. They float over the page: the sidebar clips
 * anything that overflows it, so CSS tooltips (`data-tip`) can't show from inside it. */
function SideTip() {
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(null);
  useEffect(() => {
    const side = document.querySelector<HTMLElement>("nav.side");
    if (!side) return;
    const show = (e: Event) => {
      const el = (e.target as HTMLElement).closest<HTMLElement>("[data-tip]");
      if (!el || !side.contains(el) || !sideCollapsed()) return setTip(null);
      const r = el.getBoundingClientRect();
      setTip({ text: el.dataset.tip!, x: r.right + 8, y: r.top + r.height / 2 });
    };
    const hide = () => setTip(null);
    side.addEventListener("pointerover", show);
    side.addEventListener("focusin", show);
    side.addEventListener("pointerleave", hide);
    side.addEventListener("focusout", hide);
    side.addEventListener("click", hide);
    return () => {
      side.removeEventListener("pointerover", show);
      side.removeEventListener("focusin", show);
      side.removeEventListener("pointerleave", hide);
      side.removeEventListener("focusout", hide);
      side.removeEventListener("click", hide);
    };
  }, []);
  return tip ? (
    <div className="side-tip" role="tooltip" style={{ left: tip.x, top: tip.y }}>
      {tip.text}
    </div>
  ) : null;
}

export function Shell({ children }: { children: ReactNode }) {
  const s = useStudio();
  const u = s.ui;
  // Going to another page from anywhere in the drawer (a project, a view) closes it too.
  const { route: here, params: hereParams } = useRoute();
  const at = `${here}/${JSON.stringify(hereParams)}`;
  const navTrigger = useRef<HTMLButtonElement | null>(null);
  const navWasOpen = useRef(false);
  const [browserOffline, setBrowserOffline] = useState(() => typeof navigator !== "undefined" && navigator.onLine === false);
  useEffect(() => {
    const onOffline = () => setBrowserOffline(true);
    const onOnline = () => setBrowserOffline(false);
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
    };
  }, []);
  const isOffline = u.offline || browserOffline;
  useWhatsNewAfterUpdate();
  useKaiBrowserNotice();
  const openNavigation = (e: MouseEvent<HTMLButtonElement>) => {
    navTrigger.current = e.currentTarget;
    S.ui.mnav = true;
    render();
  };
  useEffect(() => {
    if (S.ui.mnav) {
      S.ui.mnav = false;
      render();
    }
  }, [at]);
  // Crossing the narrow/phone breakpoints changes sidebar collapse and launcher placement: re-render.
  useEffect(() => {
    const mqs = [window.matchMedia(NARROW), window.matchMedia(PHONE), window.matchMedia("(min-width: 1200px)")];
    const onChange = () => render();
    mqs.forEach((mq) => mq.addEventListener("change", onChange));
    return () => mqs.forEach((mq) => mq.removeEventListener("change", onChange));
  }, []);
  useEffect(() => {
    if (u.mnav && narrow()) document.querySelector<HTMLButtonElement>('[aria-label="Close menu"]')?.focus();
    else if (navWasOpen.current) navTrigger.current?.focus();
    navWasOpen.current = u.mnav;
  }, [u.mnav]);
  const phone = isPhone();
  const oneAgent = useOneAgentAcp();
  return (
    <>
      <a className="skip" href="#main-content">
        Skip to content
      </a>
      <div className={`shell ${sideCollapsed() ? "collapsed" : ""} ${u.mnav ? "mnav" : ""} ${here === "chat" || here === "codes" ? "no-topbar" : ""}`}>
        <Sidebar />
        <SideTip />
        {u.mnav && <div className="side-scrim" onClick={() => ((S.ui.mnav = false), render())} />}
        <main className="main" id="main">
          <Topbar openNavigation={openNavigation} inlineAgents={phone && !inSessionArea() && !oneAgent} />
          <UpdateBar />
          {isOffline && (
            <div className="offline-bar" role="alert">
              <Ic n="wifi-off" s={15} />
              <span>
                <b>You&apos;re offline.</b> Changes won&apos;t be saved until your connection is back.
              </span>
              <span className="sp" />
              <button
                className="btn btn-sm btn-secondary"
                onClick={() => {
                  S.ui.offline = false;
                  setBrowserOffline(typeof navigator !== "undefined" && navigator.onLine === false);
                  rerender();
                }}
              >
                Try again
              </button>
            </div>
          )}
          <Notices suppressed={!oneAgent && agentsShown()} />
          <div className="content" id="main-content" tabIndex={-1}>
            {children}
          </div>
        </main>
        {!oneAgent && agentsShown() && (
          <>
            <div className="agents-scrim" onClick={() => ((S.ui.agentsSheet = false), rerender())} />
            <AgentsPanel />
          </>
        )}
        {!oneAgent && !inSessionArea() && !phone && <AgentsLauncher />}
        <BottomNav openNavigation={openNavigation} />
      </div>
      <PopLayer />
      <Toasts />
    </>
  );
}

/** A UI-only change: re-render, nothing to save. */
const rerender = () => render();

function SItem({
  route,
  label,
  icon,
  params,
  ct,
  dot,
  kbd,
  on,
  onClick,
}: {
  route?: Route;
  label: string;
  icon: string;
  params?: Record<string, string>;
  ct?: number | string;
  dot?: boolean;
  kbd?: string;
  on?: boolean;
  onClick?: (e: MouseEvent<HTMLButtonElement>) => void;
}) {
  const { route: cur, params: curParams } = useRoute();
  const active = on ?? (route === cur && (!params?.id || params.id === curParams.id));
  return (
    <button
      className={`sitem ${active ? "on" : ""}`}
      onClick={(e) => {
        if (onClick) return onClick(e);
        if (!route) return;
        go(route, params);
        // On a narrow window the sidebar is a drawer: picking a page closes it, the page you're on too.
        if (narrow() && S.ui.mnav) {
          S.ui.mnav = false;
          render();
        }
      }}
      data-tip={sideCollapsed() ? label : undefined}
      data-tip-pos="right"
      aria-label={sideCollapsed() ? label : undefined}
      aria-current={active ? "page" : undefined}
    >
      <Ic n={icon} s={16} />
      <span className="trunc">{label}</span>
      {ct ? <span className={`ct ${dot ? "dotc" : ""}`}>{ct}</span> : null}
      {kbd && (
        <span className="ct hide-m">
          <kbd>{kbd}</kbd>
        </span>
      )}
    </button>
  );
}

function Sidebar() {
  const { route, params } = useRoute();
  const u = S.ui;
  const d = D();
  const unreadInbox = useNotifs().items.filter((n) => !n.read).length;
  const myOpen = useAllTasks().tasks.filter((t) => isMine(t) && t.status !== "done" && t.due && diffD(parse(t.due)!, TODAY) <= 0).length;
  const projs = useProjects().items.filter((p) => p.status !== "complete");
  const inProj = route === "project" ? projByKey(params.id)?.id : null;
  return (
    <nav
      id="main-navigation"
      className="side"
      role={narrow() && u.mnav ? "dialog" : undefined}
      aria-label="Main"
      aria-hidden={narrow() && !u.mnav ? true : undefined}
      inert={narrow() && !u.mnav ? true : undefined}
    >
      <div className="side-top">
        {sideCollapsed() ? (
          <div className="row" role="group" aria-label="Experience" style={{ justifyContent: "center", marginBottom: 6 }}>
            <button
              type="button"
              className="ibtn ibtn-sm"
              data-tip={route === "codes" ? "Switch to Projects" : "Switch to Code"}
              data-tip-pos="right"
              aria-label={route === "codes" ? "Switch to Projects" : "Switch to Code"}
              onClick={() => {
                const next = route === "codes" ? "projects" : "code";
                if (isLive()) void saveProductPreference(next);
                go(next === "code" ? "codes" : "projects", {}, { search: "" });
              }}
            >
              <Ic n={route === "codes" ? "terminal" : "folder-kanban"} s={15} />
            </button>
          </div>
        ) : (
          <div className="row" role="group" aria-label="Experience" style={{ gap: 4, marginBottom: 6 }}>
            <button
              type="button"
              className={`btn btn-sm ${route !== "codes" ? "btn-secondary" : "btn-ghost"}`}
              style={{ flex: 1, justifyContent: "center" }}
              aria-pressed={route !== "codes"}
              onClick={() => {
                if (isLive()) void saveProductPreference("projects");
                go("projects", {}, { search: "" });
                if (narrow()) {
                  S.ui.mnav = false;
                  render();
                }
              }}
            >
              Projects
            </button>
            <button
              type="button"
              className={`btn btn-sm ${route === "codes" ? "btn-secondary" : "btn-ghost"}`}
              style={{ flex: 1, justifyContent: "center" }}
              aria-pressed={route === "codes"}
              onClick={() => {
                if (isLive()) void saveProductPreference("code");
                go("codes", {}, { search: "" });
                if (narrow()) {
                  S.ui.mnav = false;
                  render();
                }
              }}
            >
              Code
            </button>
          </div>
        )}
        <div className="row" style={{ gap: 2 }}>
          <button
            className="ws grow"
            onClick={(e) => {
              const el = e.currentTarget;
              // Collapsed to icons: the workspace button opens the sidebar again, then its menu.
              if (sideCollapsed()) {
                toggleSide();
                requestAnimationFrame(() => openPop(el, "ws"));
                return;
              }
              openPop(el, "ws");
            }}
            aria-haspopup="menu"
            aria-label="Switch workspace"
          >
            <WsLogo w={d.ws} px={22} />
            <span className="ws-name trunc">{d.ws.name}</span>
            {isDemo() && !sideCollapsed() && (
              <span className="badge gray" style={{ fontSize: 10, height: 18, padding: "0 6px", flexShrink: 0 }}>
                Demo
              </span>
            )}
            <span className="chev-d faint">
              <Ic n="chevrons-up-down" s={13} />
            </span>
          </button>
          {sideCollapsed() ? (
            <button className="ibtn ibtn-sm side-expand-btn" onClick={toggleSide} data-tip="Expand sidebar  [" data-tip-pos="right" aria-label="Expand sidebar">
              <Ic n="square-padding-left" s={15} />
            </button>
          ) : (
            // In the drawer (narrow screens) it closes the drawer; collapsing to icons is for wide screens.
            <button
              className="ibtn ibtn-sm"
              onClick={() => (narrow() ? ((S.ui.mnav = false), render()) : toggleSide())}
              data-tip={narrow() ? "Close menu" : "Collapse sidebar  ["}
              aria-label={narrow() ? "Close menu" : "Collapse sidebar"}
            >
              <Ic n="square-padding-left" s={15} />
            </button>
          )}
        </div>
      </div>
      <div className="side-scroll">
        {route === "codes" ? (
          <CodeSidebarNav
            collapsed={sideCollapsed()}
            unreadInbox={unreadInbox}
            onNavigate={() => {
              if (narrow() && S.ui.mnav) {
                S.ui.mnav = false;
                render();
              }
            }}
          />
        ) : (
          <>
            <SItem route="home" label="Home" icon="house" />
            <SItem route="inbox" label="Inbox" icon="inbox" ct={unreadInbox || ""} dot />
            <SItem route="chat" label="Chat" icon="messages-square" />
            <SItem route="mytasks" label={tasksLabel()} icon="circle-check" ct={myOpen || ""} />
            {sideCollapsed() && <SItem route="projects" label="Projects" icon="folder-kanban" />}
            <SItem route="activity" label="Activity" icon="activity" />
            <SItem route="skills" label="Skills" icon="scroll-text" />
            <div className="sgroup" id="side-projects">
              <div className="sgroup-h">
                <button
                  type="button"
                  className="link"
                  style={{
                    color: route === "projects" ? "var(--text)" : "inherit",
                    fontWeight: "inherit",
                    fontSize: "inherit",
                    textDecoration: "none",
                  }}
                  onClick={() => {
                    go("projects");
                    if (narrow() && S.ui.mnav) {
                      S.ui.mnav = false;
                      render();
                    }
                  }}
                >
                  Projects
                </button>
                <span className="sp" />
                {allowed("projects:manage") && (
                  <button className="ibtn ibtn-xs" onClick={newProject} data-tip="New project  P" aria-label="New project">
                    <Ic n="plus" s={14} />
                  </button>
                )}
              </div>
              {projs.map((p) => {
                const open = Boolean(u.expanded[p.id]);
                const on = inProj === p.id;
                return (
                  <div className="sproj" key={p.id}>
                    <div
                      className={`sitem ${on ? "on" : ""}`}
                      role="link"
                      tabIndex={0}
                      onClick={() => go("project", { id: p.key })}
                      onKeyDown={(e) => e.key === "Enter" && go("project", { id: p.key })}
                      onContextMenu={(e) => {
                        e.preventDefault();
                        openPop(e.currentTarget, "ctx", { ctx: "project", id: p.id });
                      }}
                      data-tip={sideCollapsed() ? p.name : undefined}
                      data-tip-pos="right"
                      aria-label={sideCollapsed() ? p.name : undefined}
                    >
                      <span className="pico" style={css({ "--c": pColor(p) })} aria-hidden="true">
                        <Ic n={p.icon} s={12} />
                      </span>
                      <span className="trunc">{p.name}</span>
                      {p.fav && (
                        <span className="fav">
                          <Ic n="star" s={11} />
                        </span>
                      )}
                      {p.private && (
                        <span className="faint" style={{ marginLeft: 4 }}>
                          <Ic n="lock" s={11} />
                        </span>
                      )}
                      <span className="sdot" style={{ background: PSTAT[p.status].c }} title={PSTAT[p.status].name} />
                      <span className="hov">
                        <span
                          className="ibtn ibtn-xs"
                          onClick={(e) => {
                            e.stopPropagation();
                            openPop(e.currentTarget, "ctx", { ctx: "project", id: p.id });
                          }}
                          aria-label="Project options"
                        >
                          <Ic n="ellipsis" s={14} />
                        </span>
                        <span
                          className="ibtn ibtn-xs"
                          onClick={(e) => {
                            e.stopPropagation();
                            u.expanded[p.id] = !open;
                            rerender();
                          }}
                          aria-label="Expand"
                        >
                          <Ic n="chevron-right" s={13} cls={`chev ${open ? "open" : ""}`} />
                        </span>
                      </span>
                    </div>
                    <div className={`sub ${open && !sideCollapsed() ? "open" : ""}`}>
                      {(
                        [
                          ["overview", "Overview", "layout-dashboard"],
                          ["board", "Board", "square-kanban"],
                          ["list", "List", "list"],
                          ["knowledge", "Knowledge", "book-open"],
                        ] as const
                      ).map(([tab, n, i]) => (
                        <button key={tab} className={`sitem ${on && params.tab === tab ? "on" : ""}`} onClick={() => go("project", { id: p.key, tab })}>
                          <Ic n={i} s={14} />
                          <span>{n}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </div>
      <div className="side-bot">
        {desktopApp() && (
          <button
            className="sitem"
            onClick={openWhatsNew}
            data-tip={sideCollapsed() ? "What's new" : undefined}
            data-tip-pos="right"
            aria-label={sideCollapsed() ? "What's new" : undefined}
          >
            <Ic n="gift" s={16} />
            <span>What&apos;s new</span>
          </button>
        )}
        <button
          className="sitem"
          onClick={(e) => openPop(e.currentTarget, "help")}
          data-tip={sideCollapsed() ? "Help" : undefined}
          data-tip-pos="right"
          aria-label={sideCollapsed() ? "Help & resources" : undefined}
        >
          <Ic n="circle-help" s={16} />
          <span>Help &amp; resources</span>
        </button>
        <SItem route="settings" label="Settings" icon="settings" />
        <button
          className="sitem"
          onClick={(e) => openPop(e.currentTarget, "user")}
          style={{ height: 36 }}
          data-tip={sideCollapsed() ? "Profile" : undefined}
          data-tip-pos="right"
          aria-label={sideCollapsed() ? `Account menu for ${S.prefs.name}` : undefined}
        >
          <Av id={d.me} cls="presence" tip={false} />
          <span className="trunc" style={{ color: "var(--text)", fontWeight: 500 }}>
            {S.prefs.name}
          </span>
          <span className="ct">
            <Ic n="chevrons-up-down" s={13} />
          </span>
        </button>
      </div>
    </nav>
  );
}

function Crumbs() {
  const { items: members } = useMembers();
  const { route, params } = useRoute();
  const out: ReactNode[] = [];
  const c = (label: string, onClick?: () => void, cur = false, icon?: ReactNode) => (
    <button key={label} className={cur ? "cur" : ""} onClick={onClick}>
      {icon}
      {label}
    </button>
  );
  if (route === "project") {
    const p = projByKey(params.id);
    out.push(c("Projects", () => go("projects")));
    if (p)
      out.push(
        c(
          p.name,
          () => go("project", { id: p.key }),
          true,
          <span
            className="pico"
            style={css({
              "--c": pColor(p),
              width: 16,
              height: 16,
              borderRadius: 4,
              display: "grid",
              placeItems: "center",
              color: pColor(p),
            })}
          >
            <Ic n={p.icon} s={11} />
          </span>,
        ),
      );
  } else if (route === "member") {
    out.push(c("Members", () => go("members")));
    out.push(c(members.find((m) => m.id === params.id)?.name || "Member", undefined, true));
  } else out.push(c(routeName(route) || "Not found", undefined, true));
  return (
    <nav className="crumbs trunc" aria-label="Breadcrumb">
      {out.flatMap((x, i) =>
        i
          ? [
              <span key={`s${i}`} className="sep">
                /
              </span>,
              x,
            ]
          : [x],
      )}
    </nav>
  );
}

function Topbar({ openNavigation, inlineAgents }: { openNavigation: (e: MouseEvent<HTMLButtonElement>) => void; inlineAgents: boolean }) {
  return (
    <header className="topbar">
      <button className="ibtn mnav-btn" onClick={openNavigation} aria-label="Open navigation" aria-controls="main-navigation" aria-expanded={S.ui.mnav}>
        <Ic n="menu" s={17} />
      </button>
      <Crumbs />
      <span className="sp" />
      <button className="topsearch" onClick={() => openPaletteSoon()} aria-label="Search and commands">
        <Ic n="search" s={14} />
        <span className="lbltxt">Search or jump to…</span>
        <span className="kbd">{MOD}K</span>
      </button>
      {inlineAgents && <AgentsLauncher inline />}
      <ApprovalBell />
      <button className="btn btn-secondary btn-sm" onClick={(e) => openPop(e.currentTarget, "create")} aria-haspopup="menu" aria-label="Create new">
        <Ic n="plus" s={14} />
        <span className="hide-m">New</span>
        <Ic n="chevron-down" s={12} cls="hide-m" />
      </button>
    </header>
  );
}

/** The command palette opens through overlays/Palette; set at startup. */
export let openPaletteSoon: () => void = () => {};
export function setPaletteOpener(f: () => void) {
  openPaletteSoon = f;
}

function BottomNav({ openNavigation }: { openNavigation: (e: MouseEvent<HTMLButtonElement>) => void }) {
  const { route } = useRoute();
  const unread = useNotifs().items.some((n) => !n.read);
  const b = (r: Route, label: string, icon: string, extra?: ReactNode) => (
    <button className={route === r ? "on" : ""} onClick={() => go(r)}>
      <Ic n={icon} s={19} />
      <span>{label}</span>
      {extra}
    </button>
  );
  return (
    <nav className="bottomnav" aria-label="Primary">
      {b("home", "Home", "house")}
      {b("chat", "Chat", "messages-square")}
      {b("mytasks", tasksLabel(), "circle-check")}
      {b("projects", "Projects", "folder-kanban")}
      {b("inbox", "Inbox", "inbox", unread ? <span className="bdot" /> : null)}
      <button onClick={openNavigation} aria-controls="main-navigation" aria-expanded={S.ui.mnav}>
        <Ic n="ellipsis" s={19} />
        <span>More</span>
      </button>
    </nav>
  );
}
