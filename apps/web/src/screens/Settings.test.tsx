// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

const state = {
  oneAgentAcp: true,
  personal: true,
  sec: "",
  desktop: false,
};

vi.mock("../core/features", () => ({
  personal: () => state.personal,
  tasksLabel: () => (state.personal ? "Tasks" : "My Tasks"),
  useOneAgentAcp: () => state.oneAgentAcp,
  oneAgentAcp: () => state.oneAgentAcp,
  useSwarm: () => false,
}));

vi.mock("../core/can", () => ({
  allowed: () => true,
  canInvite: () => false,
}));

vi.mock("../core/desktop", () => ({
  desktopApp: () => (state.desktop ? {} : null),
  desktopBrowser: () => null,
  desktopDevServers: () => null,
  useBrowserSettings: () => null,
  useDesktopRunners: () => [],
  setBrowserSettings: vi.fn(),
}));

vi.mock("../core/nav", () => ({
  go: vi.fn(),
  useRoute: () => ({ route: "settings", params: state.sec ? { sec: state.sec } : {} }),
}));

vi.mock("../data/live", () => ({
  isLive: () => false,
  live: { ws: null },
}));

vi.mock("../data/lists", () => ({
  useMembers: () => ({ items: [] }),
  useAudit: () => ({ items: [] }),
  useProjects: () => ({ items: [] }),
  useAgents: () => ({ items: [] }),
  useAutomations: () => ({ items: [] }),
}));

vi.mock("../data/store", () => ({
  D: () => ({
    me: "m1",
    ws: { id: "ws1", name: "Personal", url: "personal-1", c: "#2F2E2A", kind: state.personal ? "personal" : "team", plan: "Personal" },
    members: [{ id: "m1", name: "User", email: "user@example.com", role: "Owner", c: "#5A67D8", status: "active" }],
    projects: [],
    sessions: [],
    notifPrefs: {},
    automations: [],
    audit: [],
  }),
  S: {
    prefs: {
      name: "User",
      title: "",
      tz: "(GMT+00:00) London",
      dateFmt: "MMM d",
      weekStart: "1",
      timeFmt: "12",
      accent: "indigo",
      side: "comfortable",
      density: "comfortable",
      motion: "system",
      home: "home",
      openTasks: "drawer",
      confirmDel: true,
    },
    ui: { settings: "", agentSel: null },
  },
  me: () => ({ id: "m1", name: "User", email: "user@example.com", role: "Owner", c: "#5A67D8", status: "active" }),
  mutate: vi.fn(),
  proj: vi.fn(),
  render: vi.fn(),
  save: vi.fn(),
  visibleProjects: () => [],
  who: () => ({ name: "User" }),
}));

vi.mock("../features/settings", () => ({
  ACCENTS: [["indigo", "#4B5BD6"]],
  Agents: () => <div>LegacyAgentsView</div>,
  Approvals: () => <div>ApprovalsView</div>,
  Audit: () => <div>AuditView</div>,
  Automations: () => <div>AutomationsView</div>,
  BrowserSettingsPage: () => <div>BrowserView</div>,
  CodeModeSettings: () => <div>CodeModeView</div>,
  GitHub: () => <div>GitHubView</div>,
  LiveNotifs: () => <div>LiveNotifsView</div>,
  LivePermissions: () => <div>LivePermissionsView</div>,
  LiveSessions: () => <div>LiveSessionsView</div>,
  MyAgents: () => <div>MyAgentsView</div>,
  MyModels: () => <div>MyModelsView</div>,
  NTog: () => <input type="checkbox" />,
  P: () => ({}),
  PTog: () => <input type="checkbox" />,
  Password: () => <div>PasswordView</div>,
  Profile: () => <div>ProfileView</div>,
  RemoteControlSettings: () => <div>RemoteView</div>,
  Rules: () => <div>RulesView</div>,
  SRow: ({ t, children }: { t: string; children?: unknown }) => (
    <div>
      {t}
      {children as never}
    </div>
  ),
  SandboxNetworkSettings: () => <div>SandboxView</div>,
  Seg: () => <div />,
  Sel: () => <div />,
  ThemeCards: () => <div />,
  Tog: () => <input type="checkbox" />,
  Workspace: () => <div>WorkspaceView</div>,
  css: (o: Record<string, unknown>) => o,
}));

import { SearchableRepositoryPicker } from "../features/repositories/RepositorySearch";
import { formatAuditAction, formatAuditTarget } from "../features/settings/sections/IntegrationsSettings";
import { getShortcuts } from "../overlays/Modals";
import { Settings } from "./Settings";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

beforeAll(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  Element.prototype.getAnimations ??= () => [];
});

afterEach(async () => {
  if (root) {
    const r = root;
    root = null;
    await act(async () => r.unmount());
  }
  container?.remove();
  container = null;
  state.oneAgentAcp = true;
  state.personal = true;
  state.sec = "";
  state.desktop = false;
});

describe("Settings One-Agent ACP & UI hygiene", () => {
  it("lands on Workspace by default, hides Agents/Browser on web, and exposes Approvals, Rules, Automations under Agent", () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    act(() => {
      root!.render(<Settings />);
    });

    const navText = container.querySelector("nav.set-nav")?.textContent ?? "";
    expect(navText).toContain("Workspace");
    expect(navText).toContain("Agent");
    expect(navText).toContain("Approvals");
    expect(navText).toContain("Rules");
    expect(navText).toContain("Automations");
    expect(navText).not.toContain("Agents");
    expect(navText).not.toContain("Browser");
    expect(container.textContent).toContain("WorkspaceView");

    state.sec = "agents";
    act(() => {
      root!.render(<Settings />);
    });
    expect(container.textContent).toContain("ApprovalsView");
    expect(container.textContent).not.toContain("LegacyAgentsView");

    state.sec = "my-agents";
    act(() => {
      root!.render(<Settings />);
    });
    expect(container.textContent).toContain("MyAgentsView");
    expect(container.textContent).toContain("Agent preferences");
  });

  it("shows Browser in Settings nav on desktop and keeps legacy Agents nav on rollback", () => {
    state.oneAgentAcp = false;
    state.desktop = true;
    state.sec = "agents";
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    act(() => {
      root!.render(<Settings />);
    });

    const navText = container.querySelector("nav.set-nav")?.textContent ?? "";
    expect(navText).toContain("Agents");
    expect(navText).toContain("Browser");
    expect(container.textContent).toContain("LegacyAgentsView");
  });

  it("formats audit actions/targets without raw UUIDs or leading middots", () => {
    expect(formatAuditAction("agent_run.completed")).toBe("Agent run completed");
    expect(formatAuditAction("custom.event_name")).toBe("Custom event name");
    expect(formatAuditTarget("6b1c80d6-52f8-4f4c-9989-24a0f58ad2bf", "Haiku Draft Smoke")).toBe("Haiku Draft Smoke");
    expect(formatAuditTarget("", "Haiku Draft Smoke")).toBe("Haiku Draft Smoke");
    expect(formatAuditTarget("WEB-12", "Website")).toBe("WEB-12 · Website");
  });

  it("uses dynamic task labels in shortcuts and fallbackLabel in SearchableRepositoryPicker", () => {
    state.personal = true;
    const personalNav = getShortcuts().find(([g]) => g === "Navigate")?.[1] ?? [];
    expect(personalNav.map(([label]) => label)).toContain("Go to Tasks");

    state.personal = false;
    const teamNav = getShortcuts().find(([g]) => g === "Navigate")?.[1] ?? [];
    expect(teamNav.map(([label]) => label)).toContain("Go to My Tasks");

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    const onSelect = vi.fn();
    act(() => {
      root!.render(
        <SearchableRepositoryPicker label="Repository" options={[]} selected="" fallbackLabel="acme/demo-repo" disabled={false} onSelect={onSelect} />,
      );
    });
    expect(container.textContent).toContain("acme/demo-repo");
    expect(container.textContent).not.toContain("No repository");

    const trigger = container.querySelector("button");
    expect(trigger).not.toBeNull();
    act(() => {
      trigger!.click();
    });
    const disconnectBtn = Array.from(document.querySelectorAll("button")).find((b) => b.textContent?.trim() === "No repository");
    expect(disconnectBtn).toBeDefined();
    act(() => {
      disconnectBtn!.click();
    });
    expect(onSelect).toHaveBeenCalledWith(null);
  });
});
