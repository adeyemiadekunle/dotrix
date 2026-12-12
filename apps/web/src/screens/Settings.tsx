import { PRODUCT_NAME } from "@dotrix/ui/lib/brand";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
// Settings: a left nav of sections, each a set of rows.
// dotrix adds the agents' sections (owners and admins): Agents, Rules and skills, Automations,
// GitHub, What members can do, Audit log; and Devices and tokens (the CLI) under Security.

import { openPop, setPref } from "../core/actions";
import { allowed, canInvite, type Perm } from "../core/can";
import { desktopApp } from "../core/desktop";
import { personal, tasksLabel, useOneAgentAcp } from "../core/features";
import { Ic } from "../core/icons";
import { invite, restoreProject } from "../core/more";
import { go, useRoute } from "../core/nav";
import { dOff, fmtDate } from "../core/utils";

import { isLive } from "../data/live";
import { D, S, mutate } from "../data/store";
import { useMembers } from "../data/lists";
import { getShortcuts } from "../overlays/Modals";
import { Av, Empty, PIcon } from "../ui/helpers";
import { toast } from "../ui/toast";
import { PermsTable } from "./Members";
import {
  ACCENTS,
  Agents,
  Approvals,
  Audit,
  Automations,
  BrowserSettingsPage,
  CodeModeSettings,
  GitHub,
  LiveNotifs,
  LivePermissions,
  LiveSessions,
  MyAgents,
  MyModels,
  NTog,
  P,
  PTog,
  Password,
  Profile,
  RemoteControlSettings,
  Rules,
  SRow,
  SandboxNetworkSettings,
  Seg,
  Sel,
  ThemeCards,
  Tog,
  Workspace,
  css,
} from "../features/settings";

type NavItem = [string, string, string];
type NavGroup = [string, NavItem[], boolean?];

function buildSetNav(oneAgent: boolean, isDesktop: boolean): NavGroup[] {
  return [
    [
      "Workspace",
      [
        ["workspace", "Workspace", "building-2"],
        ["projects", "Projects", "folder-kanban"],
        ["members", "Members", "users"],
        ["permissions", "Permissions", "shield"],
      ],
    ],
    oneAgent
      ? [
          "Agent",
          [
            ["approvals", "Approvals", "shield-check"],
            ["rules", "Rules", "scroll-text"],
            ["automations", "Automations", "zap"],
            ["integrations", "Integrations", "plug"],
            ["sandbox", "Environments", "container"],
            ["audit", "Audit log", "list-checks"],
          ],
          true,
        ]
      : [
          "Agents",
          [
            ["agents", "Agents", "bot"],
            ["integrations", "Integrations", "plug"],
            ["sandbox", "Environments", "shield-check"],
            ["audit", "Audit log", "list-checks"],
          ],
          true,
        ],
    ["Notifications", [["notif-email", "Notifications", "bell"]]],
    [
      "Personal",
      [
        ["profile", "Profile", "user"],
        ["my-models", "Your models", "key-round"],
        ["datetime", "Date & time", "clock"],
        ...(isDesktop ? ([["browser", "Browser", "globe"]] as NavItem[]) : []),
        ["remote", "Remote control", "smartphone"],
        ["preferences", "Preferences", "sliders-horizontal"],
      ],
    ],
    [
      "Security",
      [
        ["password", "Password", "key-round"],
        ["sessions", "Sessions", "monitor-smartphone"],
      ],
    ],
  ];
}

/* ---------- sections ---------- */

/** Uploaded documents and task attachments against the workspace's limit; the seeded workspace shows a sample figure. */

function Body({ sec, oneAgent }: { sec: string; oneAgent: boolean }) {
  if (sec === "appearance" || sec === "shortcuts") sec = "preferences";
  const d = D();
  const Pr = S.prefs;
  if (isLive() && sec.startsWith("notif-")) return <LiveNotifs sec={sec} />;
  switch (sec) {
    case "workspace":
      return <Workspace />;
    case "datetime":
      return (
        <>
          <SRow t="Time zone">
            <Sel
              k="tz"
              v={Pr.tz}
              opts={[
                "(GMT-08:00) Pacific Time",
                "(GMT-07:00) Pacific Time",
                "(GMT-05:00) Eastern Time",
                "(GMT+00:00) London",
                "(GMT+01:00) Berlin",
                "(GMT+08:00) Singapore",
              ]}
            />
          </SRow>
          <SRow
            t="Date format"
            d={
              <>
                Preview: <b>{fmtDate(dOff(8))}</b>
              </>
            }
          >
            <Sel
              k="dateFmt"
              v={Pr.dateFmt}
              opts={[
                ["MMM d", "Oct 1"],
                ["d/M", "1/10"],
                ["M/d", "10/1"],
                ["yyyy-MM-dd", "2026-10-01"],
              ]}
            />
          </SRow>
          <SRow t="Start week on">
            <Sel
              k="weekStart"
              v={Pr.weekStart}
              opts={[
                ["1", "Monday"],
                ["0", "Sunday"],
                ["6", "Saturday"],
              ]}
            />
          </SRow>
          <SRow t="Time format">
            <Sel
              k="timeFmt"
              v={P().timeFmt ?? "12"}
              opts={[
                ["12", "12-hour (2:30 PM)"],
                ["24", "24-hour (14:30)"],
              ]}
            />
          </SRow>
        </>
      );
    case "members":
      return (
        <>
          <div className="row" style={{ marginBottom: 12 }}>
            {canInvite() && (
              <ActionButton className="btn btn-primary" onClick={invite}>
                <Ic n="user-plus" s={14} />
                Invite member
              </ActionButton>
            )}
            <ActionButton className="btn btn-secondary" onClick={() => go("members")}>
              Open member directory
            </ActionButton>
            {allowed("workspace:manage") && (
              <ActionButton className="btn btn-secondary" onClick={() => go("settings", { sec: "permissions" })}>
                <Ic n="shield" s={14} />
                Manage permissions
              </ActionButton>
            )}
          </div>
          <div className="panel" style={{ overflow: "hidden" }}>
            {d.members.map((m) => (
              <div key={m.id} className="mini" style={{ minHeight: 52, cursor: "default" }}>
                <Av id={m.id} cls="md" tip={false} />
                <div className="grow">
                  <div style={{ fontWeight: 500 }}>{m.name}</div>
                  <div className="faint" style={{ fontSize: 12 }}>
                    {m.email}
                  </div>
                </div>
                {m.status === "invited" && <span className="badge amber">Invited</span>}
                {m.role === "Owner" || m.id === d.me ? (
                  <span className="pillbtn">
                    {m.role === "Owner" && <Ic n="crown" s={13} />}
                    {m.role}
                  </span>
                ) : (
                  <button className="pillbtn bordered" onClick={(e) => openPop(e.currentTarget, "role", { id: m.id })}>
                    {m.role}
                    <Ic n="chevron-down" s={12} />
                  </button>
                )}
                <ActionButton className="ibtn ibtn-sm" onClick={(e) => openPop(e.currentTarget, "ctx", { ctx: "member", id: m.id })} aria-label="Options">
                  <Ic n="ellipsis" s={14} />
                </ActionButton>
              </div>
            ))}
          </div>
        </>
      );
    case "projects": {
      const arch = d.projects.filter((p) => p.archived);
      return (
        <>
          <SRow t="Default project view">
            <Sel
              k="defaultTab"
              v={P().defaultTab ?? "board"}
              opts={[
                ["board", "Board"],
                ["list", "List"],
                ["overview", "Overview"],
              ]}
            />
          </SRow>
          <SRow t="Show completed tasks on boards">
            <PTog k="showDoneBoard" />
          </SRow>
          <div className="sblock">
            <h2>Archived projects</h2>
            {arch.length ? (
              arch.map((p) => (
                <div key={p.id} className="srow">
                  <div className="row">
                    <PIcon p={p} s={14} />
                    <b style={{ fontWeight: 500 }}>{p.name}</b>
                  </div>
                  <div className="row">
                    <ActionButton className="btn btn-secondary btn-sm" onClick={() => restoreProject(p.id)}>
                      Restore
                    </ActionButton>
                  </div>
                </div>
              ))
            ) : (
              <p className="faint" style={{ padding: "12px 0" }}>
                No archived projects.
              </p>
            )}
          </div>
        </>
      );
    }
    case "permissions":
      if (isLive()) return <LivePermissions roleTable={<PermsTable />} />;
      return (
        <>
          <SRow t="Members can create projects">
            <PTog k="permCreate" />
          </SRow>
          <SRow t="Members can invite guests" d="Guests only see projects they are added to.">
            <PTog k="permGuests" />
          </SRow>
          <div className="sblock">
            <h2>What members can do with the agents</h2>
            <SRow t="Edit documents">
              <PTog k="mEditDocs" def={false} />
            </SRow>
            <SRow t="Approve agents' changes">
              <PTog k="mApprove" def={false} />
            </SRow>
            <SRow t="Start coding">
              <PTog k="mCoding" def={false} />
            </SRow>
            <SRow t="Choose the agents' model">
              <PTog k="mModel" def={false} />
            </SRow>
          </div>
          <div className="sblock">
            <h2>Role permissions</h2>
            <div style={{ marginTop: 12 }}>
              <PermsTable />
            </div>
          </div>
        </>
      );
    case "approvals":
      return <Approvals />;
    case "agents":
      return <Agents />;
    case "models":
      return <MyModels />;
    case "my-models":
      return <MyModels />;
    case "my-agents":
      return <MyAgents />;
    case "rules":
      return <Rules />;
    case "automations":
      return <Automations />;
    case "integrations":
    case "github":
      return (
        <>
          <div className="row" style={{ gap: 8, marginBottom: 14 }}>
            <Ic n="github" s={18} />
            <h2 style={{ margin: 0, fontSize: 16 }}>GitHub</h2>
          </div>
          <GitHub />
        </>
      );
    case "sandbox":
      return <SandboxNetworkSettings />;
    case "audit":
      return <Audit />;
    case "notif-email":
      return (
        <>
          <SRow t="Mentions">
            <NTog k="email_mention" />
          </SRow>
          <SRow t="Assignments">
            <NTog k="email_assign" />
          </SRow>
          <SRow t="Comments">
            <NTog k="email_comment" />
          </SRow>
          <SRow t={oneAgent ? "Agent changes" : "Agents' changes"}>
            <NTog k="email_approval" def />
          </SRow>
          <SRow t="Daily digest">
            <NTog k="email_digest" />
          </SRow>
        </>
      );
    case "notif-mentions":
      return (
        <>
          <SRow t="@mentions in comments, chat, and descriptions">
            <NTog k="mention_all" />
          </SRow>
          <SRow t="@workspace mentions">
            <NTog k="mention_ws" />
          </SRow>
        </>
      );
    case "notif-assign":
      return (
        <>
          <SRow t="When I'm assigned a task">
            <NTog k="assign_self" />
          </SRow>
          <SRow t="When my task changes status">
            <NTog k="assign_status" def />
          </SRow>
          <SRow t="When my task is overdue">
            <NTog k="assign_over" def />
          </SRow>
          <SRow t="When I'm watching a task and it changes">
            <NTog k="watching" def />
          </SRow>
        </>
      );
    case "notif-agents":
      return (
        <>
          <SRow t="Changes waiting for approval" d="Always on">
            <Tog on disabled set={() => {}} label="Approvals" />
          </SRow>
          <SRow t="Plans to steer" d="Always on">
            <Tog on disabled set={() => {}} label="Checkpoints" />
          </SRow>
          <SRow t="Findings">
            <NTog k="findings" def />
          </SRow>
          <SRow t="Decisions on my requests">
            <NTog k="decided" def />
          </SRow>
          <SRow t={oneAgent ? "Agent turns" : "Kai's turns"}>
            <NTog k="coding" def />
          </SRow>
        </>
      );
    case "profile":
      return <Profile />;
    case "preferences":
      return (
        <>
          <h2 style={{ margin: "0 0 4px", fontSize: 16 }}>Appearance</h2>
          <div className="sblock" style={{ marginTop: 12 }}>
            <h2>Theme</h2>
            <ThemeCards />
          </div>
          <div className="sblock">
            <h2>Accent color</h2>
            <SRow t="Accent">
              <div className="swatches" role="radiogroup" aria-label="Accent color">
                {ACCENTS.map(([k, c]) => (
                  <button
                    key={k}
                    className={`sw ${Pr.accent === k ? "on" : ""}`}
                    style={css({ "--c": c })}
                    role="radio"
                    aria-checked={Pr.accent === k}
                    onClick={() => setPref("accent", k)}
                    aria-label={k}
                    data-tip={k[0]!.toUpperCase() + k.slice(1)}
                  >
                    {Pr.accent === k && <Ic n="check" s={13} />}
                  </button>
                ))}
              </div>
            </SRow>
          </div>
          <div className="sblock">
            <h2>Density</h2>
            <SRow t="Sidebar density">
              <Seg k="side" opts={["comfortable", "compact"]} />
            </SRow>
            <SRow t="Task display">
              <Seg k="density" opts={["comfortable", "compact"]} />
            </SRow>
            <SRow t="Motion">
              <Sel
                k="motion"
                v={Pr.motion}
                opts={[
                  ["system", "Follow system"],
                  ["reduce", "Reduce motion"],
                ]}
              />
            </SRow>
          </div>
          <h2 style={{ margin: "28px 0 4px", fontSize: 16 }}>Personal defaults</h2>
          <CodeModeSettings />
          <SRow t="Open on launch">
            <Sel
              k="home"
              v={Pr.home}
              opts={[
                ["home", "Home"],
                ["mytasks", tasksLabel()],
                ["inbox", "Inbox"],
                ["chat", "Chat"],
              ]}
            />
          </SRow>
          <SRow t="Open tasks in">
            <Sel
              k="openTasks"
              v={Pr.openTasks}
              opts={[
                ["drawer", "Side panel"],
                ["full", "Full page"],
              ]}
            />
          </SRow>
          <SRow t="Confirm before deleting tasks">
            <PTog k="confirmDel" />
          </SRow>
          <h2 style={{ margin: "28px 0 4px", fontSize: 16 }}>Keyboard shortcuts</h2>
          {getShortcuts().map(([g, list]) => (
            <div key={g} className="sblock" style={{ marginTop: 18 }}>
              <h2>{g}</h2>
              {list.map(([n, k]) => (
                <div key={n} className="srow" style={{ padding: "9px 0" }}>
                  <span>{n}</span>
                  <span className="row" style={{ gap: 4 }}>
                    {k.map((x, i) => (
                      <span key={i} className="row" style={{ gap: 4 }}>
                        {i > 0 && k[0] === "G" && (
                          <span className="faint" style={{ fontSize: 11 }}>
                            then
                          </span>
                        )}
                        <kbd>{x}</kbd>
                      </span>
                    ))}
                  </span>
                </div>
              ))}
            </div>
          ))}
        </>
      );
    case "password":
      return <Password />;
    case "browser":
      return <BrowserSettingsPage />;
    case "remote":
      return <RemoteControlSettings />;
    case "sessions":
      if (isLive()) return <LiveSessions />;
      return (
        <>
          {d.sessions.map((s) => (
            <SRow
              key={s.id}
              t={
                <span className="row" style={{ gap: 8 }}>
                  <Ic n={s.dev.includes("iPhone") ? "smartphone" : "monitor"} s={15} />
                  {s.dev}
                  {s.cur && <span className="badge green">This device</span>}
                </span>
              }
              d={`${s.loc} · ${s.at}`}
            >
              {!s.cur && (
                <ActionButton
                  className="btn btn-secondary btn-sm"
                  onClick={() => (mutate(() => (d.sessions = d.sessions.filter((x) => x !== s))), toast("Signed out"))}
                >
                  Sign out
                </ActionButton>
              )}
            </SRow>
          ))}
          <div style={{ marginTop: 16 }}>
            <ActionButton
              className="btn btn-danger-ghost"
              disabled={d.sessions.length < 2}
              data-agent-confirm="Signs out of all other active sessions"
              onClick={() => (mutate(() => (d.sessions = d.sessions.filter((x) => x.cur))), toast("Signed out of all other sessions"))}
            >
              Sign out of all other sessions
            </ActionButton>
          </div>
          <div className="sblock">
            <h2>Tokens</h2>
            {[
              ["terminal", `${PRODUCT_NAME} CLI on MacBook Pro`, "last used 2 hours ago · expires Jan 3"],
              ["key-round", "CI (dtx_…7f3a)", "last used yesterday · expires Dec 11"],
            ].map(([i, t, dd]) => (
              <SRow
                key={t}
                t={
                  <span className="row" style={{ gap: 8 }}>
                    <Ic n={i!} s={15} />
                    {t}
                  </span>
                }
                d={dd}
              >
                <ActionButton className="btn btn-secondary btn-sm" onClick={() => toast("Revoked")}>
                  Revoke
                </ActionButton>
              </SRow>
            ))}
          </div>
        </>
      );
  }
  return <Empty icon="file-question" title="Page not found" text="That settings page doesn't exist." />;
}

const LEADS: Record<string, string> = {
  members: `people have access to this workspace.`,
};

// Old sec ids fold into a page: Agents holds Rules and Automations, Notifications holds the
// four notif- pages, Preferences holds Appearance and Shortcuts (normalized inside Body).
const LEGACY_SEC_PAGE: Record<string, string> = {
  rules: "agents",
  automations: "agents",
  "notif-mentions": "notif-email",
  "notif-assign": "notif-email",
  "notif-agents": "notif-email",
  appearance: "preferences",
  shortcuts: "preferences",
};
const ONE_AGENT_SEC_PAGE: Record<string, string> = {
  "notif-mentions": "notif-email",
  "notif-assign": "notif-email",
  "notif-agents": "notif-email",
  appearance: "preferences",
  shortcuts: "preferences",
};
const LEGACY_SEC_TABS: Record<string, [string, string][]> = {
  agents: [
    ["agents", "Agents"],
    ["rules", "Rules and skills"],
    ["automations", "Automations"],
  ],
  "notif-email": [
    ["notif-email", "Email"],
    ["notif-mentions", "Mentions"],
    ["notif-assign", "Task assignments"],
    ["notif-agents", "Agents"],
  ],
};
const ONE_AGENT_SEC_TABS: Record<string, [string, string][]> = {
  "notif-email": [
    ["notif-email", "Email"],
    ["notif-mentions", "Mentions"],
    ["notif-assign", "Task assignments"],
    ["notif-agents", "Agent"],
  ],
};

/** Pages only a Team workspace has. */
const TEAM_ONLY = new Set(["members", "permissions"]);

const ITEM_NEEDS: Record<string, Perm> = {
  workspace: "workspace:manage",
  permissions: "workspace:manage",
  sandbox: "workspace:manage",
};

export function Settings() {
  const { items: members } = useMembers();
  const { params } = useRoute();
  const oneAgent = useOneAgentAcp();
  const isDesktop = Boolean(desktopApp());
  const nav = buildSetNav(oneAgent, isDesktop);
  const asked = params.sec || S.ui.settings || (allowed("workspace:manage") ? "workspace" : "profile");
  let renamed = asked === "devices" ? "sessions" : asked === "models" ? "my-models" : asked === "github" ? "integrations" : asked;
  if (oneAgent && renamed === "agents") renamed = "approvals";
  const admin = allowed("workspace:manage");
  const unavailable = (personal() && TEAM_ONLY.has(renamed)) || (renamed === "permissions" && !admin);
  const defaultSec = admin ? "workspace" : "profile";
  const sec = unavailable ? defaultSec : renamed;
  // Pages only some people may open: shown to them alone (the API refuses the rest anyway).
  const shown = (k: string) => (ITEM_NEEDS[k] ? allowed(ITEM_NEEDS[k]) : true) && !(personal() && TEAM_ONLY.has(k));
  const pageMap = oneAgent ? ONE_AGENT_SEC_PAGE : LEGACY_SEC_PAGE;
  const tabMap = oneAgent ? ONE_AGENT_SEC_TABS : LEGACY_SEC_TABS;
  const page = pageMap[sec] ?? sec;
  const title =
    nav.flatMap((g) => g[1]).find((x) => x[0] === page) ?? (sec === "my-agents" ? ["my-agents", "Agent preferences", "sliders-horizontal"] : undefined);
  const lead = sec === "members" ? `${members.length} ${LEADS.members}` : LEADS[page];
  const groups = nav.filter(([, items, adminOnly]) => (!adminOnly || admin) && items.some(([k]) => shown(k)));
  const openSection = (section: string) => {
    S.ui.settings = section;
    S.ui.agentSel = null;
    go("settings", { sec: section });
  };
  return (
    <div className="set">
      <div className="set-section-picker">
        <span className="label">Settings section</span>
        <SelectField
          id="settings-section"
          aria-label="Settings section"
          className="w-full"
          value={page}
          onValueChange={openSection}
          options={groups
            .map(([group, items]) => ({
              label: group,
              options: items
                .filter(([key]) => shown(key))
                .map(([key, name]) => ({
                  value: key,
                  label: name,
                })),
            }))
            .filter((g) => g.options.length > 0)}
        />
      </div>
      <nav className="set-nav" aria-label="Settings">
        {groups.map(([g, items]) => (
          <div key={g} style={{ display: "contents" }}>
            <div className="gh">{g}</div>
            {items
              .filter(([k]) => shown(k))
              .map(([k, n, i]) => (
                <button
                  key={k}
                  className={`sitem ${sec === k || page === k ? "on" : ""}`}
                  aria-current={sec === k || page === k ? "page" : undefined}
                  onClick={() => openSection(k)}
                >
                  <Ic n={i} s={15} />
                  <span>{n}</span>
                </button>
              ))}
          </div>
        ))}
      </nav>
      <div className="set-body">
        <div className="set-in" key={sec}>
          {title && (
            <>
              <h1 style={lead ? undefined : { marginBottom: 20 }}>{title[1]}</h1>
              {lead && <p className="lead">{lead}</p>}
            </>
          )}
          {tabMap[page] && (
            <div className="seg" style={{ marginBottom: 14 }}>
              {tabMap[page].map(([k, n]) => (
                <button key={k} className={sec === k ? "on" : ""} onClick={() => ((S.ui.settings = k), go("settings", { sec: k }))}>
                  {n}
                </button>
              ))}
            </div>
          )}
          <Body sec={sec} oneAgent={oneAgent} />
        </div>
      </div>
    </div>
  );
}
