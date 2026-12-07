// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const knowledgeState = vi.hoisted(() => ({
  oneAgent: true,
}));

vi.mock("../core/features", () => ({
  oneAgentAcp: () => knowledgeState.oneAgent,
}));
vi.mock("@/lib/graph", () => ({
  useGraphNeighbors: () => ({ data: undefined }),
}));
vi.mock("../data/live", () => ({
  isLive: () => false,
  knowledgeSaved: vi.fn(),
  live: { ws: null },
}));
vi.mock("../../lib/workspace-data", () => ({
  useLiveKnowledgeFile: () => undefined,
  useLiveKnowledgeFiles: () => undefined,
}));
vi.mock("../data/lists", () => ({
  useProjectFiles: () => ({ items: [] }),
}));
vi.mock("@/components/markdown", () => ({
  Markdown: ({ body }: { body: string }) => <div>{body}</div>,
}));
vi.mock("../views/Coverage", () => ({
  Coverage: () => <div />,
}));
vi.mock("../views/Files", () => ({
  Files: () => <div />,
}));
vi.mock("../data/store", () => ({
  D: () => ({
    me: "u-1",
    knowledge: [
      {
        project: "p-1",
        path: "architecture/overview.md",
        title: "Overview",
        content: "# Overview",
        version: 1,
        by: "u-1",
        at: 1700000000000,
      },
      {
        project: "p-1",
        path: "agent-rules/style.md",
        title: "Style Rules",
        content: "# Rules",
        version: 1,
        by: "u-1",
        at: 1700000000000,
      },
    ],
    activity: [],
  }),
  S: { ui: { offline: false } },
  mutate: (fn: () => void) => fn(),
  render: () => {},
  who: () => ({ name: "Alex", handle: "alex", c: "#111", role: "Owner" }),
}));

import { Knowledge } from "./Knowledge";
import type { Project } from "../data/types";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const mounted: ReturnType<typeof createRoot>[] = [];

const PROJECT: Project = {
  id: "p-1",
  key: "PRJ",
  name: "Test Project",
  icon: "folder",
  color: "#4f46e5",
  status: "active",
  lead: "u-1",
  due: "",
  start: "",
  fav: false,
  members: ["u-1"],
  desc: "Build a clean app",
  milestones: [],
  last: 1700000000000,
  repo: undefined,
};

beforeEach(() => {
  knowledgeState.oneAgent = true;
});

afterEach(() => {
  mounted.forEach((root) => act(() => root.unmount()));
  mounted.length = 0;
  document.body.replaceChildren();
});

it("collapses agent-rules by default while keeping other folders expanded and labels Agent updates cleanly", () => {
  const el = document.createElement("div");
  document.body.append(el);
  const root = createRoot(el);
  mounted.push(root);

  act(() => {
    root.render(<Knowledge p={PROJECT} />);
  });

  const archButton = Array.from(el.querySelectorAll("button")).find((b) => b.textContent?.includes("architecture"));
  const rulesButton = Array.from(el.querySelectorAll("button")).find((b) => b.textContent?.includes("agent-rules"));

  expect(archButton?.getAttribute("aria-expanded")).toBe("true");
  expect(rulesButton?.getAttribute("aria-expanded")).toBe("false");
  expect(el.textContent).toContain("Ask Agent to update");

  act(() => {
    rulesButton?.click();
  });

  expect(rulesButton?.getAttribute("aria-expanded")).toBe("true");
});
