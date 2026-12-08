// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { swarmRefetchInterval, type SwarmState } from "@/lib/swarm";

declare global {
  var IS_REACT_ACT_ENVIRONMENT: boolean | undefined;
}

const swarmMocks = vi.hoisted(() => ({
  data: null as SwarmState | null,
  stopMutate: vi.fn(),
  killMutate: vi.fn(),
}));

vi.mock("@/lib/swarm", async () => {
  const actual = await vi.importActual<typeof import("@/lib/swarm")>("@/lib/swarm");
  return {
    ...actual,
    useThreadSwarm: () => ({
      data: swarmMocks.data,
      isLoading: false,
      isError: false,
      refetch: vi.fn(),
    }),
    useStopSwarm: () => ({ mutate: swarmMocks.stopMutate, isPending: false }),
    useKillSwarmMember: () => ({ mutate: swarmMocks.killMutate, isPending: false, variables: undefined }),
  };
});

vi.mock("@/lib/agent", async () => {
  const actual = await vi.importActual<typeof import("@/lib/agent")>("@/lib/agent");
  return {
    ...actual,
    useThread: () => ({ data: [] }),
    useScratchDiff: () => ({ data: { diff: "", files: [] }, isLoading: false, isError: false, refetch: vi.fn() }),
    useScratchTree: () => ({ data: { files: [] }, isLoading: false, isError: false, refetch: vi.fn() }),
    useScratchFile: () => ({ data: undefined, isLoading: false, isError: false, refetch: vi.fn() }),
    useThreadWorkspace: () => ({ data: undefined, isLoading: false, isError: false, refetch: vi.fn() }),
    useThreadWorkspaceFile: () => ({ data: undefined, isLoading: false, isError: false, refetch: vi.fn() }),
    useWorkspaceSkills: () => ({
      data: [{ name: "deploy-check", description: "Verify release readiness", content: "", version: 1, updated_by_id: null, updated_at: "" }],
    }),
  };
});

vi.mock("@/lib/conversations", () => ({
  useCrossStream: () => ({ text: "", activity: null, tools: [], thinking: "", connection: "live" }),
  useCrossThread: () => ({ data: [], isLoading: false, isError: false, isSuccess: true }),
  useSendCross: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useStopCross: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock("../../../core/features", () => ({
  useOneAgentAcp: () => true,
  oneAgentAcp: () => true,
  useSwarmEnabled: () => true,
  swarmEnabled: () => true,
}));

vi.mock("../../../core/can", () => ({
  approvalModes: () => ["manual", "accept_edits", "auto"],
  defaultApproval: () => "manual",
  allowed: () => true,
}));

vi.mock("../../../data/lists", () => ({
  useAgents: () => ({
    items: [{ handle: "auto", name: "Dotrix", role: "Assistant", c: "#E0A92E", builtIn: true }],
    loading: false,
  }),
  useProjects: () => ({
    items: [{ id: "proj-1", key: "PRJ", name: "Preview Project", status: "active" }],
    loading: false,
  }),
}));

vi.mock("../../../data/store", () => ({
  D: () => ({
    me: "u1",
    agents: [{ handle: "auto", name: "Dotrix", role: "Assistant", c: "#E0A92E", builtIn: true }],
    members: [{ id: "u1", name: "Ada", role: "Owner" }],
    projects: [],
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
  proj: () => null,
  who: () => ({ id: "u1", name: "Ada", role: "Owner" }),
  render: vi.fn(),
}));

import { ConversationComposer } from "./ConversationView";
import { ScratchWorkPanel } from "./ScratchWorkPanel";
import { SwarmPane } from "./SwarmPane";

const SAMPLE_SWARM: SwarmState = {
  session_id: "swarm-1",
  thread_id: "thread-1",
  title: "Ship Auth Refactor",
  goal: "Split parser and API tests",
  status: "active",
  wakeup_count: 2,
  max_wakeups: 30,
  max_active_workers: 5,
  stall_notice: "No board activity for 125s while workers wait.",
  members: [
    {
      name: "coordinator",
      role_kind: "coordinator",
      model: "anthropic:claude-opus-4-6",
      brief: "Coordinate",
      owned_paths: null,
      state: "waiting",
      wakeup_count: 1,
      last_summary: "Delegated @parser and @verifier",
      last_error: null,
      last_active_at: "2026-12-07T07:00:00Z",
    },
    {
      name: "parser",
      role_kind: "author",
      model: "openai:gpt-5.4",
      brief: "Update parser",
      owned_paths: ["src/parser.ts"],
      state: "working",
      wakeup_count: 1,
      last_summary: "Editing token scanner",
      last_error: null,
      last_active_at: "2026-12-07T07:01:00Z",
    },
    {
      name: "verifier",
      role_kind: "verifier",
      model: "openai:gpt-5.4",
      brief: "Run pytest",
      owned_paths: null,
      state: "killed",
      wakeup_count: 1,
      last_summary: "Checks passed",
      last_error: null,
      last_active_at: "2026-12-07T07:02:00Z",
    },
  ],
  messages: [
    {
      id: "msg-1",
      seq: 1,
      sender: "coordinator",
      mentions: ["parser"],
      kind: "brief",
      body: "@parser Update tokenizer edge cases.",
      created_at: "2026-12-07T07:00:00Z",
    },
  ],
  created_at: "2026-12-07T07:00:00Z",
  updated_at: "2026-12-07T07:02:00Z",
  finished_at: null,
};

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function mount(node: ReactNode): HTMLDivElement {
  container = document.createElement("div");
  document.body.appendChild(container);
  const nextRoot = createRoot(container);
  root = nextRoot;
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  act(() => {
    nextRoot.render(<QueryClientProvider client={queryClient}>{node}</QueryClientProvider>);
  });
  return container;
}

function setTextareaValue(el: HTMLTextAreaElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
  setter?.call(el, value);
  el.setSelectionRange(value.length, value.length);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

describe("Swarm Slice 2 web UI", () => {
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
  });

  beforeEach(() => {
    swarmMocks.data = SAMPLE_SWARM;
    swarmMocks.stopMutate.mockReset();
    swarmMocks.killMutate.mockReset();
  });

  afterEach(() => {
    if (root) {
      act(() => root?.unmount());
      root = null;
    }
    container?.remove();
    container = null;
  });

  it("keeps Swarm discovery polling active while the chat run is queued or running even before creation", () => {
    expect(swarmRefetchInterval(null, true)).toBe(2000);
    expect(swarmRefetchInterval(null, false)).toBe(false);
    expect(swarmRefetchInterval(SAMPLE_SWARM, false)).toBe(2000);
    expect(swarmRefetchInterval({ ...SAMPLE_SWARM, status: "completed" }, false)).toBe(false);
  });

  it("renders Swarm roster, waiting · 0 tokens pill, board messages, and triggers Stop and Kill controls", () => {
    const el = mount(<SwarmPane scope={{ workspaceId: "ws-1", projectId: "proj-1" }} threadId="thread-1" active />);

    expect(el.textContent).toContain("Ship Auth Refactor");
    expect(el.textContent).toContain("2/30 wakeups");
    expect(el.textContent).toContain("No board activity for 125s while workers wait.");
    expect(el.textContent).toContain("waiting · 0 tokens");
    expect(el.textContent).toContain("working");
    expect(el.textContent).toContain("killed");
    expect(el.textContent).toContain("src/parser.ts");
    expect(el.textContent).toContain("@parser Update tokenizer edge cases.");

    // Coordinator and already-killed members do not expose Kill buttons.
    expect(el.querySelector('button[aria-label="Kill @coordinator"]')).toBeNull();
    expect(el.querySelector('button[aria-label="Kill @verifier"]')).toBeNull();

    const killParser = el.querySelector<HTMLButtonElement>('button[aria-label="Kill @parser"]');
    expect(killParser).not.toBeNull();
    act(() => killParser!.click());
    expect(swarmMocks.killMutate).toHaveBeenCalledWith("parser");

    const stopBtn = el.querySelector<HTMLButtonElement>('button[aria-label="Stop swarm"]');
    expect(stopBtn).not.toBeNull();
    act(() => stopBtn!.click());
    expect(swarmMocks.stopMutate).toHaveBeenCalledTimes(1);
  });

  it("mounts the Swarm tab inside ScratchWorkPanel when swarmEnabled is true", () => {
    const el = mount(
      <ScratchWorkPanel
        scope={{ workspaceId: "ws-1", projectId: "proj-1" }}
        threadId="thread-1"
        active="swarm"
        views={["changes", "swarm"]}
        swarmEnabled
        onAdd={vi.fn()}
        onSelect={vi.fn()}
        onClose={vi.fn()}
        onCloseAll={vi.fn()}
      />,
    );

    expect(el.textContent).toContain("Swarm");
    expect(el.textContent).toContain("Ship Auth Refactor");
  });

  it("offers /swarm autocomplete, shows the active Swarm badge, and notifies onSwarmStart on submit", async () => {
    const onSend = vi.fn().mockResolvedValue(undefined);
    const onSwarmStart = vi.fn();

    const el = mount(<ConversationComposer codeLayout oneAgent swarmAvailable onSwarmStart={onSwarmStart} placeholder="Ask" agent="auto" onSend={onSend} />);

    const textarea = el.querySelector<HTMLTextAreaElement>('textarea[aria-label="Message"]');
    expect(textarea).not.toBeNull();

    act(() => {
      setTextareaValue(textarea!, "/sw");
    });

    const commandList = el.querySelector('[role="listbox"][aria-label="Commands"]');
    expect(commandList).not.toBeNull();
    expect(commandList?.textContent).toContain("/swarm");

    act(() => {
      textarea!.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true }));
    });

    expect(textarea!.value).toBe("/swarm ");
    expect(el.querySelector('button[aria-label="Swarm mode"]')).not.toBeNull();

    act(() => {
      setTextareaValue(textarea!, "/swarm Ship auth");
    });

    await act(async () => {
      textarea!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    });

    expect(onSend).toHaveBeenCalledWith("/swarm Ship auth", "auto");
    expect(onSwarmStart).toHaveBeenCalledTimes(1);
  });

  it("shows Issues, Project, File, and Folder in + without Swarm, and surfaces tools and workspace skills in / commands", () => {
    const setMode = vi.fn();
    const el = mount(
      <ConversationComposer codeLayout oneAgent swarmAvailable mode="build" setMode={setMode} placeholder="Ask" agent="auto" onSend={vi.fn()} />,
    );
    const plus = el.querySelector<HTMLButtonElement>('button[aria-label="Chat options"]');
    expect(plus).not.toBeNull();
    act(() => {
      plus!.click();
    });
    const menuText = document.body.textContent ?? "";
    expect(menuText).toContain("Issues");
    expect(menuText).toContain("Project");
    expect(menuText).toContain("File");
    expect(menuText).toContain("Folder");
    expect(menuText).not.toContain("Swarm (/swarm)");

    const textarea = el.querySelector<HTMLTextAreaElement>('textarea[aria-label="Message"]');
    expect(textarea).not.toBeNull();
    act(() => {
      setTextareaValue(textarea!, "/");
    });
    const commandList = el.querySelector('[role="listbox"][aria-label="Commands"]');
    expect(commandList?.textContent).toContain("/swarm");
    expect(commandList?.textContent).toContain("/plan");
    expect(commandList?.textContent).toContain("/build");
    expect(commandList?.textContent).toContain("/deploy-check");
  });
});
