import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Project } from "../../../data/types";
import { ProjectConversation } from "./ProjectConversation";

const mockEscalations: Array<{ run_id: string; escalation: string }> = [];

vi.mock("@/lib/agent", () => ({
  WORK_MODES: [
    { id: "discuss", label: "Discuss" },
    { id: "plan", label: "Plan" },
    { id: "build", label: "Build" },
    { id: "review", label: "Review" },
  ],
  modelName: (id: string) => id,
  useChatRuntimeOptions: () => ({ data: { fx_available: false, fx_providers: [] } }),
  useModels: () => ({ data: [] }),
  useSendMessage: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useWorkspaceThreads: () => ({
    data: [
      {
        thread_id: "thread-1",
        project_id: "proj-1",
        title: "Primary project thread",
        waiting: false,
        updated_at: "2026-12-04T08:00:00Z",
      },
    ],
    isLoading: false,
  }),
  useThreadUnifiedRuns: () => ({
    data: {
      thread_id: "thread-1",
      runs: [],
      active_escalations: mockEscalations,
    },
  }),
}));

vi.mock("@/lib/coding", () => ({
  useCodingSessions: () => ({ data: [] }),
}));

vi.mock("../../../core/can", () => ({
  defaultApproval: () => "manual",
}));

vi.mock("../../../core/desktop", () => ({
  desktopBrowser: () => null,
}));

vi.mock("../../../core/nav", () => ({
  go: vi.fn(),
  useRoute: () => ({ search: new URLSearchParams("thread=thread-1") }),
}));

vi.mock("../../../data/live", () => ({
  live: { ws: { id: "ws-1", permissions: ["agents:chat"] } },
  isLive: () => true,
}));

vi.mock("../../coding", () => ({
  CODING_VIEWS: [],
  CodingPanes: () => null,
  EmbeddedCodingRunCard: () => null,
  InlineCodingLauncher: () => null,
  SAMPLE_COMPOSER_MODELS: [],
  codingPaneType: (v: string) => v,
  newCodingPane: (v: string) => v,
  useActivePane: () => ["changes", vi.fn()],
}));

vi.mock("./ConversationView", () => ({
  ConversationComposer: () => null,
  ConversationView: ({ headerExtra }: { headerExtra?: React.ReactNode }) => <div data-testid="conv-view">{headerExtra}</div>,
  DemoConversation: () => null,
}));

const baseProject = {
  id: "proj-1",
  key: "UNI",
  name: "Unified",
  unifiedConversation: true,
} as unknown as Project;

describe("ProjectConversation unified escalations", () => {
  it("hides the escalation pill when no blockers are active", () => {
    mockEscalations.length = 0;
    const html = renderToStaticMarkup(<ProjectConversation p={baseProject} />);
    expect(html).not.toContain("unified-escalation-badge");
    expect(html).not.toContain("need attention");
  });

  it("renders a quiet attention pill when escalations are active without leaking engine names", () => {
    mockEscalations.length = 0;
    mockEscalations.push({ run_id: "r1", escalation: "approval.required" }, { run_id: "r2", escalation: "check.failed" });
    const html = renderToStaticMarkup(<ProjectConversation p={baseProject} />);
    expect(html).toContain("unified-escalation-badge");
    expect(html).toContain("2 need attention");
    expect(html).not.toMatch(/claude-code|codex|opencode|\bfx\b/i);
  });
});
