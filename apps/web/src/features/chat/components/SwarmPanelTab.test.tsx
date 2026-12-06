// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { SwarmState } from "@/lib/agent";

import { SwarmPanelTab } from "./SwarmPanelTab";

declare global {
  var IS_REACT_ACT_ENVIRONMENT: boolean | undefined;
}

let mockSwarm: SwarmState | null = null;
const stopMutate = vi.fn();
const killMutate = vi.fn();

vi.mock("@/lib/agent", () => ({
  useThreadSwarm: () => ({
    data: mockSwarm,
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useStopThreadSwarm: () => ({ mutate: stopMutate, isPending: false }),
  useKillSwarmMember: () => ({ mutate: killMutate, isPending: false, variables: undefined }),
}));

beforeAll(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
});

describe("SwarmPanelTab", () => {
  let root: Root | null = null;
  let container: HTMLDivElement | null = null;

  const renderTab = () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    act(() => {
      root!.render(
        <QueryClientProvider client={qc}>
          <SwarmPanelTab scope={{ workspaceId: "ws-1", projectId: "proj-1" }} threadId="thread-1" active />
        </QueryClientProvider>,
      );
    });
    return container;
  };

  afterEach(() => {
    if (root) act(() => root!.unmount());
    container?.remove();
    root = null;
    container = null;
    mockSwarm = null;
    stopMutate.mockReset();
    killMutate.mockReset();
  });

  it("renders empty state when thread has no swarm", () => {
    mockSwarm = null;
    const el = renderTab();
    expect(el.textContent).toContain("No swarm in this thread.");
  });

  it("renders roster states, stall notice, public board messages, and triggers Stop and Kill", () => {
    mockSwarm = {
      session_id: "swarm-1",
      thread_id: "thread-1",
      title: "Fix parser and add API tests",
      goal: "Fix parser and add API tests",
      status: "active",
      wakeup_count: 3,
      max_wakeups: 30,
      max_active_workers: 5,
      stall_notice: "No board activity for 120s while waiting on @api-tests.",
      members: [
        {
          name: "coordinator",
          role_kind: "coordinator",
          model: "openai:gpt-5",
          brief: "Coordinate swarm",
          owned_paths: null,
          workspace_status: "shared",
          state: "working",
          wakeup_count: 0,
          last_summary: null,
          last_error: null,
          last_active_at: "2026-12-06T12:00:00Z",
        },
        {
          name: "api-tests",
          role_kind: "author",
          model: "openai:gpt-5",
          brief: "Own tests/api.py",
          owned_paths: ["tests/api.py"],
          slice_branch: "swarm/swarm-1/api-tests",
          workspace_status: "isolated",
          state: "working",
          wakeup_count: 2,
          last_summary: null,
          last_error: null,
          last_active_at: "2026-12-06T12:01:00Z",
        },
        {
          name: "verifier",
          role_kind: "verifier",
          model: "openai:gpt-5",
          brief: "Verify diffs",
          owned_paths: null,
          workspace_status: "shared",
          state: "waiting",
          wakeup_count: 1,
          last_summary: "Checked once",
          last_error: null,
          last_active_at: "2026-12-06T12:01:00Z",
        },
      ],
      messages: [
        {
          id: "msg-1",
          seq: 1,
          sender: "coordinator",
          mentions: ["api-tests"],
          kind: "handoff",
          body: "@api-tests Own tests/api.py and report when passing.",
          created_at: "2026-12-06T12:00:00Z",
        },
        {
          id: "msg-2",
          seq: 2,
          sender: "api-tests",
          mentions: ["verifier"],
          kind: "verification",
          body: "@verifier Please inspect tests/api.py.",
          created_at: "2026-12-06T12:01:00Z",
        },
      ],
      created_at: "2026-12-06T12:00:00Z",
      updated_at: "2026-12-06T12:01:00Z",
      finished_at: null,
    };

    const el = renderTab();
    expect(el.textContent).toContain("Fix parser and add API tests");
    expect(el.textContent).toContain("3/30");
    expect(el.textContent).toContain("No board activity for 120s while waiting on @api-tests.");
    expect(el.textContent).toContain("working");
    expect(el.textContent).toContain("isolated");
    expect(el.textContent).toContain("waiting · 0 tokens");
    expect(el.textContent).toContain("tests/api.py");
    expect(el.textContent).toContain("→ @api-tests");
    expect(el.textContent).toContain("→ @verifier");

    // Coordinator does not get a Kill button; @api-tests and @verifier do (2 total).
    const buttons = Array.from(el.querySelectorAll("button"));
    const killButtons = buttons.filter((b) => b.textContent?.trim() === "Kill");
    const stopButton = buttons.find((b) => b.textContent?.trim() === "Stop");
    expect(killButtons).toHaveLength(2);
    expect(stopButton).toBeDefined();

    act(() => killButtons[0]!.click());
    expect(killMutate).toHaveBeenCalledWith({ threadId: "thread-1", name: "api-tests" });

    act(() => stopButton!.click());
    expect(stopMutate).toHaveBeenCalledWith("thread-1");
  });
});
