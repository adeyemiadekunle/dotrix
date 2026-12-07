// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

const state = {
  oneAgentAcp: true,
  threads: [{ id: "th-1", project: "p-1", title: "Review project plan", at: Date.now() - 60_000 }],
};

vi.mock("../core/features", () => ({
  personal: () => true,
  tasksLabel: () => "Tasks",
  useOneAgentAcp: () => state.oneAgentAcp,
}));

vi.mock("../core/can", () => ({
  allowed: () => true,
}));

vi.mock("../core/actions", () => ({
  openPop: vi.fn(),
}));

vi.mock("../core/more", () => ({
  editProject: vi.fn(),
  share: vi.fn(),
}));

vi.mock("../core/nav", () => ({
  go: vi.fn(),
}));

vi.mock("../data/live", () => ({
  isLive: () => false,
  live: { ws: null },
  liveCommentsOf: () => [],
}));

vi.mock("../data/lists", () => ({
  useProjectActivity: () => ({ items: [] }),
  useThreads: () => ({ items: state.threads }),
}));

vi.mock("../data/tasks", () => ({
  useProjectTasks: () => ({ tasks: [] }),
}));

vi.mock("../data/store", () => ({
  D: () => ({ threads: [], tasks: [], comments: [] }),
  isOver: () => false,
  mem: () => undefined,
  pColor: () => "#5A67D8",
  progressOf: () => 0,
  task: () => undefined,
}));

vi.mock("./ProjectReadiness", () => ({
  ProjectReadiness: () => <div>ProjectReadiness</div>,
}));

vi.mock("./WorkspaceMemory", () => ({
  WorkspaceMemory: () => <div>WorkspaceMemory</div>,
}));

import { toActivity } from "../../lib/view-models";
import type { Project } from "../data/types";
import { ProjectOverview } from "./ProjectOverview";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

beforeAll(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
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

describe("ProjectOverview & toActivity", () => {
  it("hydrates threads via useThreads(), shows Chat under One-Agent ACP, and deduplicates empty purpose edit buttons", () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    const project = {
      id: "p-1",
      key: "SMOKE",
      name: "Docker UI Smoke Test",
      status: "active",
      icon: "folder",
      color: "indigo",
      members: [],
      desc: "",
      milestones: [],
      start: "2026-12-01",
      due: null,
      lead: "m-1",
      fav: false,
      archived: false,
      last: 0,
    } as unknown as Project;

    act(() => {
      root!.render(<ProjectOverview p={project} />);
    });

    expect(container.textContent).toContain("Chat");
    expect(container.textContent).toContain("Review project plan");
    expect(container.textContent).not.toContain("Ask the agents");
    expect(container.textContent).not.toContain("No conversations yet.");

    const purpose = container.querySelector("#project-purpose");
    expect(purpose?.textContent).toContain("Add project purpose");
    expect(Array.from(purpose?.querySelectorAll("button") ?? []).filter((b) => b.textContent?.trim() === "Edit")).toHaveLength(0);
  });

  it("formats activity without duplicated project names or raw /dotrix/ prefixes", () => {
    const runAct = toActivity({
      kind: "run.started",
      actor_user_id: "u-1",
      actor_agent: null,
      project_id: "p-1",
      project_key: "SMOKE",
      project_name: "Docker UI Smoke Test",
      target: "Docker UI Smoke Test",
      issue_key: null,
      path: null,
      decision: null,
      at: "2026-12-07T00:00:00Z",
    });
    expect(runAct.verb).toBe("started a chat in");
    expect(runAct.extra).toBe("");

    const docAct = toActivity({
      kind: "document.changed",
      actor_user_id: "u-1",
      actor_agent: null,
      project_id: "p-1",
      project_key: "SMOKE",
      project_name: "Docker UI Smoke Test",
      target: null,
      issue_key: null,
      path: "/dotrix/decisions/ADR-001.md",
      decision: null,
      at: "2026-12-07T00:00:00Z",
    });
    expect(docAct.extra).toBe("decisions/ADR-001.md");
  });
});
