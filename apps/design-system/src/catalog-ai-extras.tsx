import { useState } from "react";

import {
  ChainOfThought,
  Checkpoint,
  Citation,
  ContextUsage,
  OutputReading,
  PlanCard,
  Queue,
  Reasoning,
  RunFailure,
  Sources,
  SteerBar,
  Subagents,
  ToolCalls,
  type QueueEntry,
  type SourceItem,
  type SteerDeliveryMode,
} from "@dotrix/ui/components/agent-elements";
import { toast } from "@dotrix/ui/components/sonner";

import type { ComponentDoc } from "./catalog-types";

const SAMPLE_SOURCES: SourceItem[] = [
  {
    label: "S1",
    title: "Design tokens & semantic color roles — @dotrix/ui",
    url: "https://dotrix.dev/docs/tokens",
    host: "dotrix.dev",
    tier: "primary",
    published: "2026-12-01",
  },
  {
    label: "S2",
    title: "WAI-ARIA Tabs & Collapsible Disclosure Patterns",
    url: "https://www.w3.org/WAI/ARIA/apg/",
    host: "w3.org",
    tier: "reputable",
    published: "2026-11-18",
  },
];

function SteerAndQueueDemo() {
  const [mode, setMode] = useState<SteerDeliveryMode>("steer");
  const [entries, setEntries] = useState<QueueEntry[]>([
    {
      id: "q1",
      kind: "steer",
      message: "Keep @dotrix/ui components zero-dependency on apps/web.",
      status: "sending",
      statusLabel: "Delivering",
    },
    {
      id: "q2",
      kind: "queue",
      message: "Run pnpm knip and typecheck once finished.",
      status: "waiting",
      statusLabel: "Waiting",
    },
  ]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, width: "100%", maxWidth: 520, margin: "0 auto" }}>
      <Queue
        entries={entries}
        onCancel={(id) => {
          setEntries((prev) => prev.filter((e) => e.id !== id));
          toast.info("Removed queued input");
        }}
      />
      <SteerBar
        mode={mode}
        onModeChange={setMode}
        onSubmit={(msg, delivery) => {
          setEntries((prev) => [
            ...prev,
            {
              id: `q-${Date.now()}`,
              kind: delivery,
              message: msg,
              status: delivery === "steer" ? "sending" : "waiting",
              statusLabel: delivery === "steer" ? "Delivering" : "Waiting",
            },
          ]);
        }}
      />
    </div>
  );
}

export const AI_EXTRA_DOCS: ComponentDoc[] = [
  {
    id: "chain-of-thought",
    section: "ai",
    name: "ChainOfThought",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Collapsible step summary showing worked steps and optional nested Reasoning trace.",
    column: true,
    code: `import { ChainOfThought } from "@dotrix/ui/components/agent-elements";\n\n<ChainOfThought steps={["Audited tokens", "Built components"]} running />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 500, margin: "0 auto" }}>
        <ChainOfThought
          defaultOpen
          thinking="Checked packages/ui exports and knip entry globs before adding new component primitives."
          steps={["Audited @dotrix/ui design tokens", "Generated typed component exports", "Running production Vite build"]}
          running
        />
      </div>
    ),
  },
  {
    id: "checkpoint",
    section: "ai",
    name: "Checkpoint",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Inline commit separator marking a turn checkpoint with optional action button.",
    column: true,
    code: `import { Checkpoint } from "@dotrix/ui/components/agent-elements";\n\n<Checkpoint label="Turn 3 saved" sha="f5968da" actionLabel="View diff" onAction={viewDiff} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 500, margin: "0 auto" }}>
        <Checkpoint label="Turn 3 committed" sha="f5968da" actionLabel="View diff" onAction={() => toast.info("Opened diff at f5968da")} />
      </div>
    ),
  },
  {
    id: "citation",
    section: "ai",
    name: "Citation",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Inline source citation pill revealing a HoverCard with host, tier, and publish date.",
    code: `import { Citation } from "@dotrix/ui/components/agent-elements";\n\n<Citation source={source} />`,
    render: () => (
      <div className="row" style={{ gap: 8, fontSize: 13.5, color: "var(--text-2)" }}>
        <span>Semantic roles follow</span>
        <Citation source={SAMPLE_SOURCES[0]!} />
        <span>and accessible tabs follow</span>
        <Citation source={SAMPLE_SOURCES[1]!} />
      </div>
    ),
  },
  {
    id: "context-usage",
    section: "ai",
    name: "ContextUsage",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Interactive token-usage pill opening a breakdown popover for read, cached, written, and cost metrics.",
    code: `import { ContextUsage } from "@dotrix/ui/components/agent-elements";\n\n<ContextUsage usage={{ input: 34200, cached: 18400, output: 8600, calls: 4 }} />`,
    render: () => (
      <ContextUsage
        usage={{
          input: 34200,
          cached: 18400,
          output: 8600,
          calls: 4,
          cost: 0.142,
          model: "Claude Sonnet",
        }}
      />
    ),
  },
  {
    id: "output-reading",
    section: "ai",
    name: "OutputReading",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Parsed Test Results summary card and clickable Stack Trace frame reader for command output.",
    column: true,
    code: `import { OutputReading } from "@dotrix/ui/components/agent-elements";\n\n<OutputReading tests={parsedTests} stack={parsedStack} onSelectPath={openFile} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 560, margin: "0 auto" }}>
        <OutputReading
          tests={{
            framework: "vitest",
            passed: 41,
            failed: 1,
            skipped: 0,
            cases: [
              { name: "renders Button contrast variant", status: "passed" },
              { name: "preserves Focus trap on Escape", status: "failed" },
            ],
          }}
          stack={{
            title: "AssertionError: expected button to receive focus",
            frames: [{ label: "at verifyFocusOrder", path: "packages/ui/src/components/workspace-pane-tabs.tsx", line: 74 }],
          }}
          onSelectPath={(path, line) => toast.info(`Open ${path}${line ? `:${line}` : ""}`)}
        />
      </div>
    ),
  },
  {
    id: "plan-card",
    section: "ai",
    name: "PlanCard",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Inline versioned Agent plan with summary, numbered tasks, acceptance criteria, open questions, and follow-up question.",
    column: true,
    code: `import { PlanCard } from "@dotrix/ui/components/agent-elements";\n\n<PlanCard title="Modularize workspace UI" version={2} summary="..." steps={steps} followUpQuestion="Should I start with Step 1?" />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 560, margin: "0 auto" }}>
        <PlanCard
          title="Consolidate Agent workspace primitives"
          version={2}
          summary="Promote shared diff, file explorer, terminal, and queue controls into @dotrix/ui before enabling across web and design-system."
          steps={[
            { title: "Extract reusable UI modules in packages/ui", note: "3 files", detail: "Keep zero hardcoded hex values and reuse @dotrix/ui tokens." },
            { title: "Showcase every primitive in Design System", note: "after Step 1" },
          ]}
          acceptanceCriteria={["Zero knip unused dependency warnings", "Zero boundary violations across apps"]}
          openQuestions={["Merge directly to staging once CI checks pass?"]}
          followUpQuestion="Should I start with Step 1, or would you like to adjust the scope first?"
        />
      </div>
    ),
  },
  {
    id: "queue",
    section: "ai",
    name: "Queue",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Collapsible list of queued and steering inputs submitted while Agent is working, with cancel controls.",
    column: true,
    code: `import { Queue } from "@dotrix/ui/components/agent-elements";\n\n<Queue entries={entries} onCancel={cancelInput} />`,
    render: () => <SteerAndQueueDemo />,
  },
  {
    id: "reasoning",
    section: "ai",
    name: "Reasoning",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Collapsible Thinking / Thought disclosure block with live shimmer state and duration.",
    column: true,
    code: `import { Reasoning } from "@dotrix/ui/components/agent-elements";\n\n<Reasoning text={thought} seconds={3} />`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 480, margin: "0 auto" }}>
        <Reasoning live text="Scanning @dotrix/ui token variables to ensure light and dark theme parity…" />
        <Reasoning seconds={4} text="Verified all components consume --surface, --border, and --acc without hardcoded values." />
      </div>
    ),
  },
  {
    id: "run-failure",
    section: "ai",
    name: "RunFailure",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Inline alert surfacing a failed Agent turn with plain-text error detail and retry action.",
    column: true,
    code: `import { RunFailure } from "@dotrix/ui/components/agent-elements";\n\n<RunFailure message="Provider rate limit reached (429)." onRetry={retry} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 500, margin: "0 auto" }}>
        <RunFailure message="Upstream model rate limit exceeded (429). Retry in a few seconds." onRetry={() => toast.info("Retrying turn…")} />
      </div>
    ),
  },
  {
    id: "sources",
    section: "ai",
    name: "Sources",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Collapsible source disclosure listing deduplicated external references used by an Agent reply.",
    column: true,
    code: `import { Sources } from "@dotrix/ui/components/agent-elements";\n\n<Sources sources={sources} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 480, margin: "0 auto" }}>
        <Sources sources={SAMPLE_SOURCES} />
      </div>
    ),
  },
  {
    id: "steer-bar",
    section: "ai",
    name: "SteerBar",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Active-turn delivery bar switching between Steer this turn and Queue after this turn.",
    column: true,
    code: `import { SteerBar } from "@dotrix/ui/components/agent-elements";\n\n<SteerBar mode={mode} onModeChange={setMode} onSubmit={send} />`,
    render: () => <SteerAndQueueDemo />,
  },
  {
    id: "subagents",
    section: "ai",
    name: "Subagents",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Lightweight collapsible Trace timeline for delegated subagent runs, nested tool calls, and results.",
    column: true,
    code: `import { Subagents } from "@dotrix/ui/components/agent-elements";\n\n<Subagents tasks={tasks} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 540, margin: "0 auto" }}>
        <Subagents
          tasks={[
            {
              id: "sa-1",
              name: "the research subagent",
              brief: "Audit @dotrix/ui exports against knip entry rules",
              status: "completed",
              duration: "14s",
              steps: [
                {
                  label: "Ran grep -rn @dotrix/ui packages/ui/src",
                  status: "done",
                  output: "packages/ui/src/components/agent-elements.tsx:876\npackages/ui/src/components/trace.tsx:106",
                },
                { label: "Ran pnpm knip --include files,dependencies", status: "done" },
              ],
              result: "All 32 component modules resolve via @dotrix/ui/components/* with zero unused dependencies.",
              sourcesCount: 4,
            },
            {
              id: "sa-2",
              name: "the accessibility verifier",
              brief: "Checking keyboard focus order on WorkspacePaneTabs…",
              status: "running",
            },
          ]}
          onInspectSource={(t) => toast.info(`Inspecting outputs from ${t.name}`)}
        />
      </div>
    ),
  },
  {
    id: "tool-calls",
    section: "ai",
    name: "ToolCalls",
    importPath: "@dotrix/ui/components/agent-elements",
    summary: "Expandable tool and command execution trace rows pairing each call with captured stdout/stderr.",
    column: true,
    code: `import { ToolCalls } from "@dotrix/ui/components/agent-elements";\n\n<ToolCalls calls={calls} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 520, margin: "0 auto" }}>
        <ToolCalls
          calls={[
            { id: "tc-1", kind: "read", label: "Read packages/ui/src/styles/globals.css", summary: "251 lines", status: "done" },
            {
              id: "tc-2",
              kind: "test",
              label: "Run pnpm --filter @dotrix/ui typecheck",
              summary: "0 errors",
              status: "done",
              output: "Scope: @dotrix/ui\n$ tsc --noEmit (passed cleanly)",
            },
            { id: "tc-3", kind: "command", label: "Build @dotrix/design-system", status: "running" },
          ]}
        />
      </div>
    ),
  },
];
