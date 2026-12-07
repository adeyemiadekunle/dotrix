// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const coverageState = vi.hoisted(() => ({
  data: undefined as Record<string, unknown> | undefined,
  pages: [] as Array<Record<string, unknown>>,
}));

vi.mock("@/lib/repo-knowledge", () => ({
  useExplainRepository: () => ({ mutate: vi.fn(), isPending: false }),
  useRepoCoverage: () => ({ data: coverageState.data, isError: false }),
  useRepoDependencies: () => ({ data: undefined }),
  useRepoPages: () => ({ data: { pages: coverageState.pages } }),
  useRepoPaths: () => ({ data: undefined }),
  useTakeInventory: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock("../core/can", () => ({ allowed: () => true }));
vi.mock("../data/live", () => ({ live: { ws: { id: "ws-1" } } }));
vi.mock("../data/store", () => ({ proj: () => ({ id: "p-1", key: "PRJ" }) }));
vi.mock("./RepositoryBaseline", () => ({
  BaselineReview: ({ projectKey }: { projectKey: string }) => <div data-testid="baseline-review">{projectKey}</div>,
}));

import { Coverage } from "./Coverage";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const mounted: ReturnType<typeof createRoot>[] = [];

beforeEach(() => {
  coverageState.data = undefined;
  coverageState.pages = [];
});

afterEach(() => {
  mounted.forEach((root) => act(() => root.unmount()));
  mounted.length = 0;
  document.body.replaceChildren();
});

it("hides BaselineReview when there is no repository snapshot", () => {
  coverageState.data = { snapshot: null, counts: {}, domains: [] };
  const el = document.createElement("div");
  document.body.append(el);
  const root = createRoot(el);
  mounted.push(root);

  act(() => {
    root.render(<Coverage pid="p-1" />);
  });

  expect(el.querySelector('[data-testid="baseline-review"]')).toBeNull();
  expect(el.textContent).toContain("No inventory yet");
});

it("renders BaselineReview with a snapshot and labels knowledge pages cleanly", () => {
  coverageState.data = {
    snapshot: {
      id: "snap-1",
      repo_full_name: "acme/app",
      commit_sha: "abc1234deadbeef",
      path_count: 4,
      created_at: "2026-12-07T00:00:00Z",
    },
    statuses: { analyzed: 4 },
    domains: [],
  };
  coverageState.pages = [
    {
      path: "architecture/overview.md",
      stale: [],
      citations: 2,
    },
  ];

  const el = document.createElement("div");
  document.body.append(el);
  const root = createRoot(el);
  mounted.push(root);

  act(() => {
    root.render(<Coverage pid="p-1" />);
  });

  expect(el.querySelector('[data-testid="baseline-review"]')?.textContent).toBe("PRJ");
  expect(el.querySelector('[aria-label="Knowledge pages"]')).not.toBeNull();
  expect(el.querySelector('[aria-label="Wiki pages"]')).toBeNull();
});
