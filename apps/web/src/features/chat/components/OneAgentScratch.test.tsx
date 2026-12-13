// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { Run } from "@/lib/agent";
import type { Notif, Project } from "../../../data/types";

declare global {
  var IS_REACT_ACT_ENVIRONMENT: boolean | undefined;
}

const mockRouteState = {
  route: "project",
  params: { id: "ONE", tab: "conversation" } as Record<string, string>,
  search: new URLSearchParams("thread=thread-1"),
};

const mockNotifs: Notif[] = [
  {
    id: "n-1",
    type: "approval",
    by: "auto",
    project: "proj-1",
    thread: "thread-1",
    run: "run-1",
    approvalId: "app-1",
    activityId: "act-1",
    text: "Patch notes.md",
    snippet: "Patch notes.md",
    at: Date.now(),
    read: false,
  },
  {
    id: "n-2",
    type: "approval",
    by: "auto",
    project: "proj-1",
    thread: "thread-1",
    run: "run-1",
    approvalId: "app-1",
    activityId: "act-1",
    text: "Patch notes.md",
    snippet: "Patch notes.md",
    at: Date.now() - 1000,
    read: false,
  },
];

const mockProject = {
  id: "proj-1",
  key: "ONE",
  name: "One Agent",
  c: "#4f46e5",
  archived: false,
  unifiedConversation: true,
} as unknown as Project;

const mockRun: Run = {
  id: "run-1",
  parent_run_id: null,
  source: "user",
  review_context: null,
  orchestration: false,
  thread_id: "thread-1",
  kind: "chat",
  status: "completed",
  message: "Create notes.md",
  reply: "Created notes.md in the scratch workspace.",
  agent: "project-manager",
  model: "openai:gpt-5",
  chat_runtime: "fx_acp",
  work_mode: "build",
  approval_mode: "manual",
  requested_by_id: "u1",
  has_trace: true,
  approvals: [
    {
      id: "app-1",
      run_id: "run-1",
      position: 1,
      activity_id: "act-1",
      tool: "scratch_patch",
      agent: null,
      action: "scratch.write",
      target: "notes.md",
      args: { path: "notes.md" },
      diff: null,
      status: "approved",
      reason: null,
      decided_by_id: "u1",
      decided_at: "2026-12-06T12:01:00Z",
      created_at: "2026-12-06T12:00:00Z",
    },
  ],
  tool_receipts: [
    {
      activity_id: "act-1",
      tool: "scratch_patch",
      status: "completed",
      artifacts: [{ kind: "scratch_file", path: "notes.md", sha256: "abc", size_bytes: 20 }],
      check_status: "unrun",
      exit_code: null,
      publication_result: "unpublished",
      summary: "Patched notes.md (20 bytes)",
    },
  ],
  outputs: [],
  sources: [],
  created_at: "2026-12-06T12:00:00Z",
  updated_at: "2026-12-06T12:01:00Z",
  finished_at: "2026-12-06T12:01:00Z",
} as unknown as Run;

const SAMPLE_DIFF = [
  "diff --git a/notes.md b/notes.md",
  "new file mode 100644",
  "--- /dev/null",
  "+++ b/notes.md",
  "@@ -0,0 +1,2 @@",
  "+# Notes",
  "+One agent",
].join("\n");

vi.mock("@/lib/agent", () => ({
  APPROVAL_MODES: [
    ["manual", "Manual", "Manual approvals"],
    ["accept_edits", "Accept edits", "Accept edits"],
    ["auto", "Auto", "Auto"],
  ],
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
  MODE_ICONS: { discuss: "message-circle", plan: "list-checks", build: "hammer", review: "eye" },
  isActive: () => false,
  modelName: (id: string) => id,
  providerName: (id: string) => (id.includes(":") ? id.split(":")[0]! : ""),
  runTitle: (r: { message: string }) => r.message,
  wasStopped: () => false,
  useModels: () => ({ data: [{ id: "openai:gpt-5", name: "GPT-5" }] }),
  useProjectSuggestions: () => ({ data: { prompts: [] } }),
  useSendMessage: () => ({ mutateAsync: vi.fn(), mutate: vi.fn(), isPending: false }),
  useCompactThread: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useContinueRun: () => ({ mutate: vi.fn(), isPending: false }),
  useStopRun: () => ({ mutate: vi.fn(), isPending: false }),
  useDecide: () => ({ mutate: vi.fn(), isPending: false }),
  useChatInputs: () => ({ data: [] }),
  useSubmitChatInput: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCancelChatInput: () => ({ mutate: vi.fn(), isPending: false }),
  useThread: () => ({ data: [mockRun], isLoading: false, isError: false, isSuccess: true }),
  useRunStream: () => ({ text: "", activity: null, tools: [], thinking: "", connection: "live" }),
  useRunSteps: () => ({
    data: {
      tools: [{ tool_call_id: "act-1", label: "Patch notes.md", status: "completed", seq: 1 }],
      steps: [],
      thinking: "",
    },
    isLoading: false,
    isError: false,
  }),
  useThreadPlans: () => ({
    data: [
      {
        id: "plan-1",
        run_id: "run-1",
        version: 1,
        title: "Old Plan Card",
        summary: "Should stay hidden in oneAgent mode",
        tasks: [],
        acceptance_criteria: [],
        open_questions: [],
        created_at: "2026-12-06T12:00:00Z",
      },
    ],
  }),
  useWorkspaceThreads: () => ({
    data: [
      {
        thread_id: "thread-1",
        project_id: "proj-1",
        title: "One agent chat",
        is_primary: true,
        can_resume: true,
        waiting: false,
        updated_at: "2026-12-06T12:01:00Z",
      },
    ],
    isLoading: false,
    isError: false,
  }),
  useThreadUnifiedRuns: () => ({ data: { thread_id: "thread-1", runs: [], active_escalations: [] } }),
  useWorkspaceApprovals: () => ({
    data: [
      {
        id: "app-1",
        run_id: "run-1",
        project_id: "proj-1",
        tool: "scratch_patch",
        status: "pending",
      },
    ],
  }),
  useScratchDiff: () => ({
    data: { allocated: true, revision: 1, diff: SAMPLE_DIFF, files: [{ path: "notes.md", status: "added", additions: 2, deletions: 0 }] },
    isLoading: false,
    isError: false,
  }),
  useScratchTree: () => ({
    data: { allocated: true, revision: 1, files: [{ path: "notes.md", status: "added", size: 20 }] },
    isLoading: false,
    isError: false,
  }),
  useScratchFile: () => ({
    data: { path: "notes.md", content: "# Notes\nOne agent\n", sha256: "abc", size_bytes: 20 },
    isLoading: false,
    isError: false,
  }),
  useThreadWorkspace: () => ({
    data: {
      allocated: true,
      kind: "repo",
      location: "local",
      runner_name: "macbook-runner",
      repo_full_name: "acme/demo",
      base_branch: "main",
      base_sha: "deadbeef",
      revision: 2,
      diff: SAMPLE_DIFF,
      files: [{ path: "notes.md", status: "added", additions: 2, deletions: 0 }],
      tree: [{ path: "notes.md", status: "added", size: 20 }],
      terminal: [
        {
          command_id: "cmd-1",
          run_id: "run-1",
          command: "pytest -q",
          exit_code: 0,
          stdout: "2 passed",
          stderr: "",
          timed_out: false,
          cancelled: false,
          duration_ms: 42,
        },
      ],
      review: {
        summary: "Added notes.md and ran checks.",
        verdict: "ready",
        independent: false,
        reviewer_note: "Private assistant self-review (not an independent review)",
        findings: [
          {
            severity: "low",
            file: "notes.md",
            line: 2,
            title: "Expand README note",
            detail: "Follow up later.",
          },
        ],
        checks: [{ command: "pytest -q", exit_code: 0, status: "passed" }],
      },
    },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useThreadWorkspaceFile: () => ({
    data: { path: "notes.md", content: "# Notes\nOne agent\n", sha256: "abc", size_bytes: 20 },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
  useWorkspaceSkills: () => ({ data: [] }),
}));

vi.mock("@/lib/coding", () => ({
  useCodingSessions: () => ({ data: [] }),
  useCodingRun: () => ({ data: undefined }),
  useCodingAvailability: () => ({
    data: { available: true, cloud_environment_name: "Docker Cloud", local_available: true, local_runner: "macbook-runner" },
  }),
}));

vi.mock("@/lib/conversations", () => ({
  useCrossStream: () => ({ text: "", activity: null, tools: [], thinking: "", connection: "live" }),
  useCrossThread: () => ({ data: [], isLoading: false, isError: false, isSuccess: true }),
  useSendCross: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useStopCross: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock("@/lib/team", () => ({
  useConversationTasks: () => [
    {
      id: "child-1",
      parent_run_id: "run-1",
      agent: "research",
      status: "completed",
      message: "Legacy specialist brief",
      task_result: null,
    },
  ],
  useReviewRuns: () => [],
}));

vi.mock("@/lib/workspace-data", () => ({
  useLiveAllTasks: () => [],
  useLiveKnowledgeFiles: () => [],
  useLiveNotifications: () => mockNotifs,
}));

vi.mock("@/components/markdown", () => ({
  Markdown: ({ children }: { children: string }) => <div>{children}</div>,
}));

vi.mock("../../../core/features", () => ({
  useOneAgentAcp: () => true,
  oneAgentAcp: () => true,
  useSwarmEnabled: () => false,
  swarmEnabled: () => false,
  useTeams: () => false,
  teams: () => false,
}));

vi.mock("../../../core/can", () => ({
  approvalModes: () => ["manual", "accept_edits", "auto"],
  defaultApproval: () => "manual",
  allowed: () => true,
  canApplyAgentApproval: () => true,
}));

vi.mock("../../../core/desktop", () => ({
  desktop: () => null,
  desktopApp: () => null,
  desktopBrowser: () => null,
  desktopNotify: () => null,
  useDesktopRunners: () => [],
  worktreeHere: () => null,
}));

vi.mock("../../../core/nav", () => ({
  go: vi.fn(),
  useRoute: () => mockRouteState,
}));

vi.mock("../../../data/lists", () => ({
  useAgents: () => ({
    items: [{ handle: "auto", name: "Dotrix", role: "Product Lead", c: "#E0A92E", builtIn: true }],
    loading: false,
  }),
  useNotifs: () => ({ items: mockNotifs, loading: false }),
  useProjects: () => ({ items: [mockProject], loading: false }),
}));

vi.mock("../../../data/live", () => ({
  live: { ws: { id: "ws-1", permissions: ["agents:chat"] } },
  isLive: () => true,
  codingRunDecided: vi.fn(),
  codingSessionDecided: vi.fn(),
  runChangesDecided: vi.fn(),
}));

vi.mock("../../../data/store", () => ({
  D: () => ({
    me: "u1",
    projects: [mockProject],
    agents: [{ handle: "auto", name: "Dotrix", role: "Assistant", c: "#E0A92E", builtIn: true }],
    members: [{ id: "u1", name: "Ada", role: "Owner" }],
    tasks: [],
    knowledge: [],
    threads: [],
    coding: [],
    notifs: [],
    files: [],
    views: [],
    activity: [],
  }),
  S: { prefs: { density: "balanced" }, ui: { noticesShut: [], offline: false } },
  proj: () => mockProject,
  who: () => ({ id: "u1", name: "Ada", role: "Owner" }),
  me: () => ({ id: "u1", name: "Ada", role: "Owner" }),
  task: () => null,
  render: vi.fn(),
  demoRuntime: () => null,
}));

import { ContextUsage } from "../../../shared/conversation";
import { ConversationView } from "./ConversationView";
import { ProjectConversation } from "./ProjectConversation";
import { ScratchWorkPanel } from "./ScratchWorkPanel";
import { ApprovalBell, Notices } from "../../../shell/Notices";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

beforeAll(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: () => ({
      matches: false,
      media: "",
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  });
  HTMLElement.prototype.showPopover = function () {};
  HTMLElement.prototype.hidePopover = function () {};
  Element.prototype.getAnimations = () => [];
  Element.prototype.scrollIntoView = function () {};
  Element.prototype.scrollTo = function () {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(async () => {
  if (root) {
    const r = root;
    root = null;
    await act(async () => r.unmount());
  }
  container?.remove();
  container = null;
});

function mount(node: ReactNode): HTMLDivElement {
  container = document.createElement("div");
  document.body.appendChild(container);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(container);
  act(() => {
    root!.render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  });
  return container;
}

describe("OneAgent ACP clean chat UX & ScratchWorkPanel", () => {
  it("renders a writable clean chat thread without role badges, inline cards, or View changes buttons", () => {
    const el = mount(<ConversationView id="thread-1" projectId="proj-1" embeddedInProject singleProjectThread oneAgent />);

    expect(el.textContent).not.toContain("Past conversation · read only");
    expect(el.querySelector(".project-reply-author")).toBeNull();
    expect(el.querySelector("textarea")?.getAttribute("placeholder")).toBe("Ask Nova about One Agent");
    expect(el.querySelector("textarea")).not.toBeNull();

    // Clean thread: no role badge, no default work-mode tag, no legacy cards, no inline View changes button.
    expect(el.querySelector(".role")).toBeNull();
    expect(el.querySelector('[aria-label="Work mode: Build"]')).toBeNull();
    expect(el.querySelector('[aria-label="Work mode: Discuss"]')).toBeNull();
    expect(el.textContent).not.toContain("Legacy specialist brief");
    expect(el.textContent).not.toContain("Old Plan Card");
    expect(el.textContent).not.toContain("View changes");
    expect(el.textContent).not.toContain("Download patch");

    // Collapsed-by-default tool disclosure: trigger shows summary, list stays collapsed initially, and appears before reply text.
    const trigger = el.querySelector<HTMLButtonElement>(".agent-trace button[aria-expanded]");
    expect(trigger).not.toBeNull();
    expect(trigger!.getAttribute("aria-expanded")).toBe("false");
    const trace = el.querySelector(".agent-trace");
    const reply = el.querySelector(".project-code-reply");
    expect(trace).not.toBeNull();
    expect(reply).not.toBeNull();
    expect(Boolean(trace!.compareDocumentPosition(reply!) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(trigger!.textContent).toContain("1 tool call");
  });

  it("shows only Default and Plan in oneAgent composer options and toggles the Plan lock badge", () => {
    const el = mount(<ConversationView id="thread-1" projectId="proj-1" embeddedInProject singleProjectThread oneAgent />);

    const plus = el.querySelector<HTMLButtonElement>('button[aria-label="Chat options"]');
    expect(plus).not.toBeNull();
    act(() => plus!.click());

    expect(document.body.textContent).toContain("Default");
    expect(document.body.textContent).toContain("Plan");
    expect(document.body.textContent).not.toContain("Discuss");
    expect(document.body.textContent).not.toContain("Review");

    const planOption = Array.from(document.body.querySelectorAll<HTMLButtonElement>("button.composer-menu-option")).find((btn) =>
      btn.textContent?.includes("Plan"),
    );
    expect(planOption).not.toBeUndefined();
    act(() => planOption!.click());

    const planBadge = el.querySelector<HTMLButtonElement>('button[aria-label="Work mode: Plan"]');
    expect(planBadge).not.toBeNull();
    act(() => planBadge!.click());
    expect(el.querySelector('button[aria-label="Work mode: Plan"]')).toBeNull();
  });

  it("renders on-demand ScratchWorkPanel Changes and Files without Download patch", () => {
    const el = mount(
      <ScratchWorkPanel
        scope={{ workspaceId: "ws-1", projectId: "proj-1" }}
        threadId="thread-1"
        active="changes"
        views={["changes", "files"]}
        onAdd={vi.fn()}
        onSelect={vi.fn()}
        onClose={vi.fn()}
        onCloseAll={vi.fn()}
      />,
    );

    expect(el.querySelector("aside.side-panel.panes")).not.toBeNull();
    expect(el.textContent).toContain("notes.md");
    expect(el.textContent).toContain("+2");
    expect(el.textContent).not.toContain("Download patch");
    expect(el.querySelector('a[href*="draft.patch"]')).toBeNull();
  });

  it("renders Terminal and private Self-review tabs in ScratchWorkPanel on desktop and 390px mobile sheet", () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = ((query: string) => ({
      matches: query.includes("max-width: 900px"),
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    })) as typeof window.matchMedia;
    try {
      const el = mount(
        <ScratchWorkPanel
          scope={{ workspaceId: "ws-1", projectId: "proj-1" }}
          threadId="thread-1"
          active="terminal"
          views={["changes", "files", "terminal", "review"]}
          onAdd={vi.fn()}
          onSelect={vi.fn()}
          onClose={vi.fn()}
          onCloseAll={vi.fn()}
        />,
      );

      expect(el.textContent).toContain("acme/demo");
      expect(el.textContent).toContain("Local (macbook-runner)");
      expect(el.textContent).toContain("$ pytest -q");
      expect(el.textContent).toContain("2 passed");
      expect(el.textContent).toContain("Passed");

      act(() => {
        root!.render(
          <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
            <ScratchWorkPanel
              scope={{ workspaceId: "ws-1", projectId: "proj-1" }}
              threadId="thread-1"
              active="review"
              views={["changes", "files", "terminal", "review"]}
              onAdd={vi.fn()}
              onSelect={vi.fn()}
              onClose={vi.fn()}
              onCloseAll={vi.fn()}
            />
          </QueryClientProvider>,
        );
      });

      expect(el.textContent).toContain("Self-review");
      expect(el.textContent).toContain("Expand README note");
      expect(el.textContent).toContain("passed");
      expect(el.textContent).not.toContain("Independent review");
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("opens the Open a pane chooser from ScratchWorkPanel and adds the picked pane", () => {
    const onAdd = vi.fn();
    const el = mount(
      <ScratchWorkPanel
        scope={{ workspaceId: "ws-1", projectId: "proj-1" }}
        threadId="thread-1"
        active="changes"
        views={["changes"]}
        onAdd={onAdd}
        onSelect={vi.fn()}
        onClose={vi.fn()}
        onCloseAll={vi.fn()}
      />,
    );

    const openPaneBtn = el.querySelector<HTMLButtonElement>('button[aria-label="Open a pane"]');
    expect(openPaneBtn).not.toBeNull();
    act(() => {
      openPaneBtn!.click();
    });

    const body = el.querySelector(".ptabs-content-body");
    expect(body?.hasAttribute("hidden")).toBe(true);
    const chooser = el.querySelector("section.ptabs-chooser");
    expect(chooser).not.toBeNull();
    expect(chooser?.textContent).toContain("Open a pane");

    const terminalChoice = chooser!.querySelector<HTMLButtonElement>('button[aria-label="Terminal"]');
    expect(terminalChoice).not.toBeNull();
    act(() => {
      terminalChoice!.click();
    });

    expect(onAdd).toHaveBeenCalledWith("terminal");
    expect(el.querySelector("section.ptabs-chooser")).toBeNull();
    expect(el.querySelector(".ptabs-content-body")?.hasAttribute("hidden")).toBe(false);
  });

  it("shows environment picker in oneAgent ProjectConversation without inline cards", () => {
    mockRouteState.route = "project";
    mockRouteState.params = { id: "ONE", tab: "conversation" };
    mockRouteState.search = new URLSearchParams("thread=thread-1");

    const el = mount(<ProjectConversation p={mockProject} />);
    expect(el.querySelector('[aria-label^="Nova environment:"]')).not.toBeNull();
    expect(el.textContent).not.toContain("Legacy specialist brief");
    expect(el.textContent).not.toContain("Old Plan Card");
    expect(el.textContent).not.toContain("Waiting on specialists");
    expect(el.querySelector('[aria-label="Project participants"]')).toBeNull();
  });

  it("deduplicates canonical approvals in ApprovalBell and suppresses duplicate floating overlay on active thread", () => {
    mockRouteState.route = "project";
    mockRouteState.params = { id: "ONE", tab: "conversation" };
    mockRouteState.search = new URLSearchParams("thread=thread-1");

    const el = mount(
      <>
        <ApprovalBell />
        <Notices />
      </>,
    );

    // Floating overlay suppressed while viewing the active thread inline.
    expect(el.querySelector('[aria-label="Waiting for you"]')).toBeNull();

    // Open ApprovalBell popup: two duplicate notifications sharing app-1/act-1 collapse to 1 item.
    const bell = el.querySelector<HTMLButtonElement>('button[aria-label="Notifications"]');
    expect(bell).not.toBeNull();
    act(() => bell!.click());
    expect(document.body.querySelectorAll(".approval-bell-item")).toHaveLength(1);
    expect(document.body.textContent).toContain("Needs you (1)");

    // Navigating away (e.g. home) shows the floating overlay for the same pending decision.
    mockRouteState.route = "home";
    mockRouteState.params = {};
    mockRouteState.search = new URLSearchParams();
    act(() => {
      root!.render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <ApprovalBell />
          <Notices />
        </QueryClientProvider>,
      );
    });
    expect(el.querySelector('[aria-label="Waiting for you"]')).not.toBeNull();
  });

  it("opens ContextUsage breakdown only when clicked rather than on hover", () => {
    const el = mount(<ContextUsage usage={{ input: 1200, output: 300, calls: 2, model: "Haiku 5.5" }} />);
    const trigger = el.querySelector<HTMLButtonElement>('button[aria-label="1.5k tokens: details"]');
    expect(trigger).not.toBeNull();
    expect(document.body.textContent).not.toContain("Model calls");

    act(() => trigger!.click());
    expect(document.body.textContent).toContain("Model calls");
    expect(document.body.textContent).toContain("Haiku 5.5 · on your key");
  });

  it("renders preserved reply alongside the token budget notice when a run stops at its token budget", () => {
    const originalStatus = mockRun.status;
    const originalReply = mockRun.reply;
    const originalError = (mockRun as { error?: string | null }).error;
    const originalErrorKind = (mockRun as { error_kind?: string | null }).error_kind;
    try {
      (mockRun as { status: string }).status = "failed";
      (mockRun as { reply: string | null }).reply = "DEMO-2 config complete — run npm install locally.";
      (mockRun as { error?: string | null }).error = "Stopped: this run reached its token budget (2,000,100 of 2,000,000 tokens).";
      (mockRun as { error_kind?: string | null }).error_kind = "token_budget";

      const el = mount(<ConversationView id="thread-1" projectId="proj-1" embeddedInProject singleProjectThread oneAgent />);
      expect(el.textContent).toContain("DEMO-2 config complete — run npm install locally.");
      expect(el.textContent).toContain("reached its token budget");
    } finally {
      (mockRun as { status: string }).status = originalStatus;
      (mockRun as { reply: string | null }).reply = originalReply;
      (mockRun as { error?: string | null }).error = originalError;
      (mockRun as { error_kind?: string | null }).error_kind = originalErrorKind;
    }
  });
});
