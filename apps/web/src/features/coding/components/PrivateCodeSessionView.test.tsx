// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";

beforeAll(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
});

const decideMutate = vi.fn();
const stopMutate = vi.fn();
const recoverMutate = vi.fn();
const startMutate = vi.fn();
const handoffMutate = vi.fn();

const mockState = {
  session: {
    data: {
      session_id: "sess-1",
      workspace_id: "ws-1",
      github_repo_id: 9001,
      title: "Fix auth",
      initial_branch: "main",
      initial_sha: "abcdef1234567890",
      model: "openai:gpt-5.5",
      approval_mode: "manual",
      state: "active",
      last_active_at: "2026-12-14T10:00:00Z",
    },
    isLoading: false,
    isError: false,
  },
  readiness: {
    data: { repository: "kunemi/api", model: "openai:gpt-5.5", approval_mode: "manual", base_branch: "main", base_sha: "abcdef1234567890" },
    isError: false,
  },
  turns: {
    data: [] as Record<string, unknown>[],
    isLoading: false,
  },
  turnDetail: {
    data: { diff: "" },
    isLoading: false,
  },
  events: {
    events: [{ seq: 0, at: "2026-12-14T10:00:01Z", kind: "step", text: "Reading repository" }],
    loading: false,
    error: null as string | null,
  },
};

vi.mock("@/lib/agent", () => ({
  modelName: (m: string) => m,
}));

vi.mock("../../../data/lists", () => ({
  useProjects: () => ({ items: [{ id: "proj-1", key: "WEB", name: "Web", status: "active" }] }),
}));

vi.mock("@/lib/privateCoding", () => ({
  isPrivateTurnActive: (s: string) => ["awaiting_approval", "queued", "running", "changes_ready"].includes(s),
  usePrivateCodingSession: () => mockState.session,
  usePrivateCloudReadiness: () => mockState.readiness,
  usePrivateTurns: () => mockState.turns,
  usePrivateTurn: () => mockState.turnDetail,
  usePrivateTurnEvents: () => mockState.events,
  usePrivateTurnDecision: () => ({ mutate: decideMutate, isPending: false }),
  useStopPrivateTurn: () => ({ mutate: stopMutate, isPending: false }),
  useRecoverPrivateTurn: () => ({ mutate: recoverMutate, isPending: false }),
  useStartPrivateTurn: () => ({ mutate: startMutate, isPending: false }),
  usePrivateSessionHandoffs: () => ({ data: [{ handoff_id: "h-1", destination_issue_key: "WEB-4" }] }),
  useHandoffPrivateTurn: () => ({ mutate: handoffMutate, isPending: false }),
}));

import { PrivateCodeSessionView } from "./PrivateCodeSessionView";

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient();
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

describe("PrivateCodeSessionView", () => {
  it("renders unavailable message on 404/error", () => {
    mockState.session = { ...mockState.session, isError: true, data: null as never };
    const html = renderToStaticMarkup(wrap(<PrivateCodeSessionView userId="u1" workspaceId="ws-1" sessionId="sess-1" />));
    expect(html).toContain("This private session is unavailable or access was revoked.");
  });

  it("renders metering, events, and triggers Approve/Stop/Recover actions", async () => {
    mockState.session = {
      data: {
        session_id: "sess-1",
        workspace_id: "ws-1",
        github_repo_id: 9001,
        title: "Fix auth",
        initial_branch: "main",
        initial_sha: "abcdef1234567890",
        model: "openai:gpt-5.5",
        approval_mode: "manual",
        state: "active",
        last_active_at: "2026-12-14T10:00:00Z",
      },
      isLoading: false,
      isError: false,
    };
    mockState.turns = {
      isLoading: false,
      data: [
        {
          turn: 3,
          run_id: "run-3",
          status: "recovery_required",
          model: "openai:gpt-5.5",
          message: "Recover me",
          summary: null,
          error: "Worker lost",
          stop_requested: false,
          event_count: 1,
          input_tokens: 1500,
          output_tokens: 500,
          cost_usd: 0.0425,
          created_at: "2026-12-14T10:02:00Z",
        },
        {
          turn: 2,
          run_id: "run-2",
          status: "running",
          model: "openai:gpt-5.5",
          message: "Run tests",
          summary: null,
          error: null,
          stop_requested: false,
          event_count: 1,
          input_tokens: 0,
          output_tokens: 0,
          cost_usd: null,
          created_at: "2026-12-14T10:01:00Z",
        },
        {
          turn: 1,
          run_id: "run-1",
          status: "awaiting_approval",
          model: "openai:gpt-5.5",
          message: "Add tests",
          summary: null,
          error: null,
          stop_requested: false,
          event_count: 0,
          input_tokens: 0,
          output_tokens: 0,
          cost_usd: null,
          created_at: "2026-12-14T10:00:00Z",
        },
      ],
    };

    const host = document.createElement("div");
    const root = createRoot(host);
    await act(async () => {
      root.render(wrap(<PrivateCodeSessionView userId="u1" workspaceId="ws-1" sessionId="sess-1" />));
    });

    expect(host.textContent).toContain("Fix auth");
    expect(host.textContent).toContain("Handed off: WEB-4");
    expect(host.textContent).toContain("1.5k in · 500 out · $0.0425");
    expect(host.textContent).toContain("Reading repository");

    const buttons = Array.from(host.querySelectorAll("button"));
    const approveBtn = buttons.find((b) => b.textContent?.trim() === "Approve");
    const stopBtn = buttons.find((b) => b.textContent?.trim() === "Stop");
    const recoverBtn = buttons.find((b) => b.textContent?.trim() === "Recover");

    expect(approveBtn).toBeTruthy();
    expect(stopBtn).toBeTruthy();
    expect(recoverBtn).toBeTruthy();

    await act(async () => {
      approveBtn?.click();
      stopBtn?.click();
      recoverBtn?.click();
    });

    expect(decideMutate).toHaveBeenCalledWith({ runId: "run-1", isFirstTurn: true, decision: "approve" });
    expect(stopMutate).toHaveBeenCalledWith({ runId: "run-2", isFirstTurn: false });
    expect(recoverMutate).toHaveBeenCalledWith({ runId: "run-3" });

    act(() => root.unmount());
  });
});
