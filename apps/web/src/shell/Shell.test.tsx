// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

const state = { oneAgentAcp: true };

vi.mock("../core/features", () => ({
  isMine: () => true,
  personal: () => true,
  tasksLabel: () => "Tasks",
  useOneAgentAcp: () => state.oneAgentAcp,
}));

vi.mock("../core/can", () => ({
  allowed: () => true,
}));

vi.mock("../core/desktop", () => ({
  desktopApp: () => null,
  desktopBrowser: () => null,
}));

vi.mock("../core/nav", () => ({
  go: vi.fn(),
  useRoute: () => ({ route: "home", params: {} }),
}));

vi.mock("../data/live", () => ({
  isDemo: () => false,
}));

vi.mock("../data/lists", () => ({
  useMembers: () => ({ items: [] }),
  useNotifs: () => ({ items: [] }),
  useProjects: () => ({ items: [] }),
}));

vi.mock("../data/tasks", () => ({
  useAllTasks: () => ({ tasks: [] }),
}));

vi.mock("../data/store", () => ({
  D: () => ({ me: "m1", ws: { id: "ws1", name: "Personal", c: "#2F2E2A", brand: false } }),
  S: { ui: { collapsed: false, mnav: false, offline: false, agentsSheet: false, expanded: {} }, prefs: { name: "User" } },
  pColor: () => "#5A67D8",
  projByKey: () => undefined,
  render: vi.fn(),
  who: () => ({ name: "User", c: "#5A67D8" }),
  useStudio: () => ({ ui: { collapsed: false, mnav: false, offline: false, agentsSheet: false, expanded: {} } }),
}));

vi.mock("./AgentsPanel", () => ({
  AgentsLauncher: () => <div data-testid="agents-launcher">AgentsLauncher</div>,
  AgentsPanel: () => <div data-testid="agents-panel">AgentsPanel</div>,
  agentsShown: () => false,
  inSessionArea: () => false,
}));

vi.mock("./DesktopApp", () => ({
  UpdateBar: () => null,
  openWhatsNew: vi.fn(),
  useKaiBrowserNotice: vi.fn(),
  useWhatsNewAfterUpdate: vi.fn(),
}));

vi.mock("./Notices", () => ({
  ApprovalBell: () => null,
  Notices: () => null,
}));

vi.mock("../overlays/PopLayer", () => ({
  PopLayer: () => null,
}));

vi.mock("../ui/toast", () => ({
  Toasts: () => null,
}));

import { Shell } from "./Shell";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

beforeAll(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }),
  });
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
});

describe("Shell One-Agent ACP chrome", () => {
  it("hides AgentsLauncher under One-Agent ACP, deduplicates Projects nav, and removes duplicate desktop header avatar", () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    act(() => {
      root!.render(
        <Shell>
          <div>Body</div>
        </Shell>,
      );
    });

    expect(container.querySelector('[data-testid="agents-launcher"]')).toBeNull();
    expect(container.querySelector('header.topbar [aria-label="Account menu"]')).toBeNull();
    expect(container.querySelector('nav.side [role="group"][aria-label="Experience"]')).not.toBeNull();
    const projectsMatches = (container.querySelector("#side-projects")?.textContent ?? "").match(/Projects/g) ?? [];
    expect(projectsMatches).toHaveLength(1);

    state.oneAgentAcp = false;
    act(() => {
      root!.render(
        <Shell>
          <div>Body</div>
        </Shell>,
      );
    });
    expect(container.querySelector('[data-testid="agents-launcher"]')).not.toBeNull();
  });
});
