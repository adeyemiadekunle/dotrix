import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Project } from "../../../data/types";
import { ProjectConversation } from "./ProjectConversation";

let mockSearch = "thread=thread-1";
let mockThreadError = false;
const mockEscalations: Array<{ run_id: string; escalation: string }> = [];

vi.mock("@/lib/agent", () => ({
  WORK_MODES: [
    ["discuss", "Discuss", "Advice"],
    ["plan", "Plan", "Plan"],
    ["build", "Build", "Build"],
    ["review", "Review", "Review"],
  ],
  ONE_AGENT_WORK_MODES: [
    ["build", "Default", "Answers, builds, and reviews automatically"],
    ["plan", "Plan", "Read-only planning before any edits"],
  ],
  modelName: (id: string) => id,
  isActive: () => false,
  useModels: () => ({ data: [] }),
  useProjectSuggestions: () => ({ data: { prompts: [] } }),
  useSendMessage: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useThread: () => ({ data: [] }),
  useWorkspaceThreads: () => ({
    data: mockThreadError
      ? undefined
      : [
          {
            thread_id: "thread-2",
            project_id: "proj-1",
            title: "Recently active history",
            is_primary: false,
            can_resume: true,
            waiting: false,
            updated_at: "2026-12-05T08:00:00Z",
          },
          {
            thread_id: "thread-1",
            is_primary: true,
            can_resume: true,
            project_id: "proj-1",
            title: "Primary project thread",
            waiting: false,
            updated_at: "2026-12-04T08:00:00Z",
          },
        ],
    isLoading: false,
    isError: mockThreadError,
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

vi.mock("@/lib/swarm", () => ({
  useThreadSwarm: () => ({ data: undefined }),
  isSwarmActive: () => false,
  isSwarmTrigger: () => false,
}));

vi.mock("../../../core/can", () => ({
  defaultApproval: () => "manual",
  allowed: () => true,
}));

vi.mock("../../../core/features", () => ({
  useOneAgentAcp: () => false,
  useSwarmEnabled: () => false,
}));

vi.mock("../../../core/desktop", () => ({
  desktopBrowser: () => null,
}));

vi.mock("../../../core/nav", () => ({
  go: vi.fn(),
  useRoute: () => ({ search: new URLSearchParams(mockSearch) }),
}));

vi.mock("../../../data/lists", () => ({ useAgents: () => ({ items: [] }) }));

vi.mock("../../../data/live", () => ({
  live: { ws: { id: "ws-1", permissions: ["agents:chat"] } },
  isLive: () => true,
}));

vi.mock("../../coding", () => ({
  CODING_VIEWS: [{ id: "changes" }],
  SWARM_PANE_ITEM: { id: "swarm", label: "Swarm", icon: "users" },
  CodePaneAside: ({ children }: { children: React.ReactNode }) => <aside>{children}</aside>,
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
  ConversationView: ({ id, headerExtra, participantsControl }: { id: string; headerExtra?: React.ReactNode; participantsControl?: React.ReactNode }) => (
    <div data-thread={id}>
      {headerExtra}
      {participantsControl}
    </div>
  ),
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

describe("ProjectConversation primary selection", () => {
  it("uses the server-selected home instead of the most recently active history", () => {
    mockSearch = "";
    try {
      const html = renderToStaticMarkup(<ProjectConversation p={baseProject} />);
      expect(html).toContain('data-thread="thread-1"');
      expect(html).toContain("New chat");
    } finally {
      mockSearch = "thread=thread-1";
    }
  });

  it("honors an explicit history link without replacing the primary", () => {
    mockSearch = "thread=thread-2";
    try {
      const html = renderToStaticMarkup(<ProjectConversation p={baseProject} />);
      expect(html).toContain('data-thread="thread-2"');
      expect(html).toContain("New chat");
    } finally {
      mockSearch = "thread=thread-1";
    }
  });

  it("opens a fresh draft when New chat is requested", () => {
    mockSearch = "thread=new";
    try {
      const html = renderToStaticMarkup(<ProjectConversation p={baseProject} />);
      expect(html).not.toContain('data-thread="thread-1"');
      expect(html).toContain("Brief Nova on Unified");
      expect(html).toContain("Chat history");
    } finally {
      mockSearch = "thread=thread-1";
    }
  });

  it("does not offer to create a default thread when loading fails", () => {
    mockSearch = "";
    mockThreadError = true;
    try {
      const html = renderToStaticMarkup(<ProjectConversation p={baseProject} />);
      expect(html).toContain("Couldn’t load the project conversation.");
      expect(html).not.toContain("Brief Nova on");
    } finally {
      mockSearch = "thread=thread-1";
      mockThreadError = false;
    }
  });
});
