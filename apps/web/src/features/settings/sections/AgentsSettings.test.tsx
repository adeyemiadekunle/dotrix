// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

const state = { oneAgentAcp: true };

const mockAgent = {
  handle: "research",
  name: "Vega",
  description: "Researches topics",
  source: "customised",
  version: 2,
  model: "openai:gpt-5.5",
  budget_tokens: 4000,
  tools: ["knowledge"],
  available_tools: ["knowledge"],
  autonomy: {},
  instructions: "Built-in research instructions",
  additional_instructions: "Cite verified sources.",
};

vi.mock("../../../core/features", () => ({
  useOneAgentAcp: () => state.oneAgentAcp,
}));

vi.mock("../../../data/lists", () => ({
  useAgents: () => ({
    items: [
      { handle: "project-manager", name: "Nova", desc: "Coordinates project work.", role: "Project Manager", c: "#57544E", builtIn: true },
      { handle: "research", name: "Vega", desc: "Researches topics.", role: "Research", c: "#57544E", builtIn: true },
    ],
  }),
  useAutomations: () => ({ items: [] }),
}));

vi.mock("../../../data/account", () => {
  const catalogFn = vi.fn();
  const modelsFn = vi.fn();
  const myAgentsFn = vi.fn();
  const rulesFn = vi.fn();
  const skillsFn = vi.fn();
  return {
    agentCatalog: catalogFn,
    agentDetail: vi.fn(),
    agentReset: vi.fn(),
    agentSaved: vi.fn(),
    apiHandle: (h: string) => h,
    approvalCap: vi.fn(),
    fieldsOf: (ag: typeof mockAgent) => ({
      name: ag.name,
      description: ag.description,
      model: ag.model,
      budget_tokens: ag.budget_tokens,
      tools: ag.tools,
      autonomy: ag.autonomy,
      additional_instructions: ag.additional_instructions,
    }),
    models: modelsFn,
    myAgentSaved: vi.fn(),
    myAgents: myAgentsFn,
    myCodeMode: vi.fn(),
    myCodeModeSaved: vi.fn(),
    myDefaultModelSaved: vi.fn(),
    myKeyRemoved: vi.fn(),
    myKeySaved: vi.fn(),
    myModels: vi.fn(),
    ruleSaved: vi.fn(),
    rules: rulesFn,
    skillSaved: vi.fn(),
    skills: skillsFn,
    unattendedPaused: vi.fn(),
    useApi: (fn: unknown) => {
      if (fn === catalogFn) {
        return {
          data: {
            tools: [{ id: "knowledge", label: "Knowledge", description: "Read docs", actions: [] }],
            low_risk_actions: [],
          },
          error: null,
          reload: vi.fn(),
        };
      }
      if (fn === modelsFn) {
        return { data: [{ id: "openai:gpt-5.5", name: "GPT-5.5" }], error: null, reload: vi.fn() };
      }
      if (fn === myAgentsFn) {
        return { data: [], error: null, reload: vi.fn() };
      }
      if (fn === rulesFn) {
        return { data: [{ handle: "base", content: "- Keep copy short.", version: 1 }], error: null, reload: vi.fn() };
      }
      if (fn === skillsFn) {
        return {
          data: [{ name: "write-an-adr", description: "Write an ADR", content: "Description: Write an ADR", version: 1 }],
          error: null,
          reload: vi.fn(),
        };
      }
      return { data: mockAgent, error: null, reload: vi.fn() };
    },
  };
});

vi.mock("../../../data/live", () => ({
  isLive: () => true,
  live: { ws: { id: "ws-1", role: "owner", unattended_paused: false } },
  automationAdded: vi.fn(),
  automationRemoved: vi.fn(),
  automationToggled: vi.fn(),
  reloadAgents: vi.fn(),
}));

import { Approvals, Automations, LiveAgent, MyAgents, Rules } from "./AgentsSettings";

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
});

describe("AgentsSettings retired role read-only behavior", () => {
  it("renders retired role profiles read-only when oneAgentAcp is enabled, and writable on rollback", () => {
    state.oneAgentAcp = true;
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    act(() => {
      root!.render(<LiveAgent handle="research" />);
    });

    expect(container.textContent).toContain("Read-only");
    expect(container.textContent).toContain("Cite verified sources.");
    expect(Array.from(container.querySelectorAll("button")).map((b) => b.textContent?.trim())).not.toContain("Save");
    expect(container.querySelector<HTMLInputElement>('input[aria-label="Token budget per run"]')?.disabled).toBe(true);
    expect(container.querySelector<HTMLTextAreaElement>('textarea[aria-label="Additional instructions"]')?.readOnly).toBe(true);

    state.oneAgentAcp = false;
    act(() => {
      root!.render(<LiveAgent handle="research" />);
    });

    expect(container.textContent).not.toContain("Read-only");
    expect(Array.from(container.querySelectorAll("button")).map((b) => b.textContent?.trim())).toContain("Save");
    expect(container.querySelector<HTMLInputElement>('input[aria-label="Token budget per run"]')?.disabled).toBe(false);
  });

  it("renders retired role preferences read-only in MyAgents while keeping project-manager editable", () => {
    state.oneAgentAcp = true;
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    act(() => {
      root!.render(<MyAgents />);
    });

    const novaBox = container.querySelector<HTMLTextAreaElement>('textarea[aria-label="How you like Nova to work"]');
    const vegaBox = container.querySelector<HTMLTextAreaElement>('textarea[aria-label="How you like Vega to work"]');
    const kaiBox = container.querySelector<HTMLTextAreaElement>('textarea[aria-label="How you like Kai to work"]');
    expect(novaBox?.disabled).toBe(false);
    expect(vegaBox?.disabled).toBe(true);
    expect(kaiBox?.disabled).toBe(true);
    expect(container.textContent).toContain("Read-only");
    expect(Array.from(container.querySelectorAll("button")).filter((b) => b.textContent?.trim() === "Save")).toHaveLength(1);

    state.oneAgentAcp = false;
    act(() => {
      root!.render(<MyAgents />);
    });

    expect(container.querySelector<HTMLTextAreaElement>('textarea[aria-label="How you like Vega to work"]')?.disabled).toBe(false);
    expect(container.textContent).not.toContain("Read-only");
    expect(Array.from(container.querySelectorAll("button")).filter((b) => b.textContent?.trim() === "Save")).toHaveLength(3);
  });

  it("renders Agent preset copy in Automations, links Skills from Rules, and renders Approvals under One-Agent ACP", () => {
    state.oneAgentAcp = true;
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    act(() => {
      root!.render(<Automations />);
    });
    expect(container.textContent).toContain("Triage new tasks");
    expect(container.textContent).not.toContain("Nova");
    expect(container.textContent).not.toContain("Documentation proposes");

    act(() => {
      root!.render(<Rules />);
    });
    expect(container.textContent).toContain("Open Skills");
    expect(container.textContent).not.toContain("write-an-adr");

    act(() => {
      root!.render(<Approvals />);
    });
    expect(container.textContent).toContain("Approval policy");
    expect(container.textContent).toContain("Pause changes without approval");
  });
});
