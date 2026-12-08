import { useState } from "react";
import { CloudIcon, FolderGit2Icon, LaptopIcon } from "lucide-react";

import { toast } from "@dotrix/ui/components/sonner";
import {
  ApprovalPicker,
  BackgroundTasks,
  ChangeCard,
  ChoiceCard,
  CiSensitiveNote,
  EmbeddedCodingRunCard,
  LimitNotice,
  SessionTabs,
  SwarmPane,
  type ApprovalPolicy,
  type BackgroundTaskItem,
  type WorkMode,
} from "@dotrix/ui/components/workspace-cards";

import type { ComponentDoc } from "./catalog-types";

function ApprovalPickerDemo() {
  const [mode, setMode] = useState<WorkMode>("plan");
  const [policy, setPolicy] = useState<ApprovalPolicy>("manual");
  return (
    <div style={{ width: "100%", maxWidth: 560, margin: "0 auto" }}>
      <ApprovalPicker workMode={mode} onWorkModeChange={setMode} approval={policy} onApprovalChange={setPolicy} />
    </div>
  );
}

function BackgroundTasksDemo() {
  const [tasks, setTasks] = useState<BackgroundTaskItem[]>([
    {
      key: "ui-primitives",
      status: "completed",
      ownedPaths: ["packages/ui/src/components/changes-diff.tsx"],
      command: "pnpm --filter @dotrix/ui typecheck",
      output: "Scope: @dotrix/ui\nDone in 640ms (0 errors)",
    },
    {
      key: "knip-audit",
      status: "running",
      ownedPaths: ["knip.json"],
      command: "pnpm knip --include files,dependencies",
      output: "Analyzing workspace (packages/ui, apps/web, apps/design-system)…\nWaiting for confirmation to prune unused entry (y/n):",
    },
  ]);

  return (
    <div style={{ width: "100%", maxWidth: 560, margin: "0 auto" }}>
      <BackgroundTasks
        defaultOpen
        tasks={tasks}
        onSendInput={(taskKey, input) => {
          setTasks((prev) =>
            prev.map((t) =>
              t.key === taskKey
                ? {
                    ...t,
                    status: input.toLowerCase() === "y" ? "completed" : t.status,
                    output: `${t.output ?? ""}\n> ${input}\n${input.toLowerCase() === "y" ? "✓ Knip found no issues." : `Sent "${input}" to ${taskKey}.`}`,
                  }
                : t,
            ),
          );
        }}
      />
    </div>
  );
}

function ChangeCardDemo() {
  const [status, setStatus] = useState<"pending" | "approved" | "rejected">("pending");
  return (
    <div style={{ width: "100%", maxWidth: 520, margin: "0 auto" }}>
      <ChangeCard
        title="packages/ui/src/components/agent-elements.tsx"
        kind="create"
        description="Add shared PlanCard, SteerBar, and Queue primitives to @dotrix/ui."
        preview={`+ export { PlanCard, SteerBar, Queue } from "./agent-elements";`}
        status={status}
        onApprove={() => setStatus("approved")}
        onReject={() => setStatus("rejected")}
        onSteer={() => toast.info("Opened steer input for this change")}
      />
    </div>
  );
}

function ChoiceCardDemo() {
  const [picked, setPicked] = useState("local");
  return (
    <div style={{ width: "100%", maxWidth: 380, margin: "0 auto" }}>
      <ChoiceCard
        label="Choose execution environment"
        selectedId={picked}
        onSelect={setPicked}
        choices={[
          { id: "local", label: "Local worktree (macOS)", group: "This computer", icon: <LaptopIcon size={14} />, note: "Ready" },
          { id: "cloud", label: "Cloud sandbox", group: "Cloud", icon: <CloudIcon size={14} />, note: "Isolated" },
          { id: "repo-web", label: "adeyemiadekunle/dotrix (staging)", group: "Repositories", icon: <FolderGit2Icon size={14} /> },
        ]}
      />
    </div>
  );
}

function SessionTabsDemo() {
  const [activeId, setActiveId] = useState("s1");
  const [tabs, setTabs] = useState([
    { id: "s1", title: "Design System showcase", waiting: false },
    { id: "s2", title: "Bundle & Vite code-split", waiting: true },
    { id: "s3", title: "Onboarding SEO cleanup", waiting: false },
  ]);

  return (
    <div style={{ width: "100%", maxWidth: 620, margin: "0 auto" }}>
      <SessionTabs
        area="code"
        tabs={tabs}
        activeId={activeId}
        onSelect={setActiveId}
        onNew={() => {
          const next = { id: `s-${Date.now()}`, title: "New session", waiting: false };
          setTabs((prev) => [next, ...prev]);
          setActiveId(next.id);
        }}
        onCopyLink={() => toast.success("Copied session link")}
      />
    </div>
  );
}

function SwarmPaneDemo() {
  const [status, setStatus] = useState<"active" | "completed" | "stopped">("active");
  return (
    <div style={{ width: "100%", maxWidth: 640, margin: "0 auto" }}>
      <SwarmPane
        title="Workspace UI consolidation"
        status={status}
        wakeups={4}
        maxWakeups={20}
        onStopSwarm={() => setStatus("stopped")}
        members={[
          { name: "coordinator", roleKind: "coordinator", model: "Claude Sonnet", state: "waiting", lastSummary: "Coordinating 2 sharded workers." },
          {
            name: "ui-author",
            roleKind: "worker",
            model: "Claude Sonnet",
            state: "working",
            ownedPaths: ["packages/ui/src/components/"],
            lastSummary: "Extracting shared agent and workspace cards.",
          },
          {
            name: "verifier",
            roleKind: "reviewer",
            model: "Claude Sonnet",
            state: "waiting",
            lastSummary: "Waiting on ui-author handoff to run typecheck & knip.",
          },
        ]}
        messages={[
          {
            id: "m1",
            seq: 1,
            sender: "coordinator",
            mentions: ["ui-author"],
            kind: "brief",
            timeAgo: "2m ago",
            body: "Own packages/ui/src/components/ using @dotrix/ui tokens only and report once typecheck passes.",
          },
          {
            id: "m2",
            seq: 2,
            sender: "ui-author",
            mentions: ["verifier"],
            kind: "message",
            timeAgo: "just now",
            body: "Published agent-elements, workspace-cards, and app-primitives modules for verification.",
          },
        ]}
      />
    </div>
  );
}

export const WORKSPACE_EXTRA_DOCS: ComponentDoc[] = [
  {
    id: "approval-picker",
    section: "workspace",
    name: "ApprovalPicker",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Segmented work mode (Discuss / Plan / Build) and approval policy (Manual / Accept edits / Auto) switcher.",
    column: true,
    code: `import { ApprovalPicker } from "@dotrix/ui/components/workspace-cards";\n\n<ApprovalPicker workMode={mode} onWorkModeChange={setMode} approval={policy} onApprovalChange={setPolicy} />`,
    render: () => <ApprovalPickerDemo />,
  },
  {
    id: "background-tasks",
    section: "workspace",
    name: "BackgroundTasks",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Collapsible turn background jobs card displaying command run, live output result, and process input.",
    column: true,
    code: `import { BackgroundTasks } from "@dotrix/ui/components/workspace-cards";\n\n<BackgroundTasks defaultOpen tasks={tasks} onSendInput={sendInput} />`,
    render: () => <BackgroundTasksDemo />,
  },
  {
    id: "change-card",
    section: "workspace",
    name: "ChangeCard",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Approval-gated proposed change card supporting Approve, Reject, and Steer decisions.",
    column: true,
    code: `import { ChangeCard } from "@dotrix/ui/components/workspace-cards";\n\n<ChangeCard title="button.tsx" kind="edit" description="..." onApprove={approve} onReject={reject} />`,
    render: () => <ChangeCardDemo />,
  },
  {
    id: "choice-card",
    section: "workspace",
    name: "ChoiceCard",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Compact quick-pick environment and repository selector with searchable popover list.",
    column: true,
    code: `import { ChoiceCard } from "@dotrix/ui/components/workspace-cards";\n\n<ChoiceCard label="Choose environment" choices={choices} selectedId={picked} onSelect={setPicked} />`,
    render: () => <ChoiceCardDemo />,
  },
  {
    id: "ci-sensitive-note",
    section: "workspace",
    name: "CiSensitiveNote",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Security banner calling out modified CI workflows or container definitions in a change set.",
    column: true,
    code: `import { CiSensitiveNote } from "@dotrix/ui/components/workspace-cards";\n\n<CiSensitiveNote files={[".github/workflows/ci.yml", "Dockerfile"]} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 520, margin: "0 auto" }}>
        <CiSensitiveNote files={[".github/workflows/ci.yml", "infra/coding/Dockerfile"]} />
      </div>
    ),
  },
  {
    id: "embedded-coding-run-card",
    section: "workspace",
    name: "EmbeddedCodingRunCard",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Compact coding-session status card embedded inside Project Chat with changed files and quick pane launchers.",
    column: true,
    code: `import { EmbeddedCodingRunCard } from "@dotrix/ui/components/workspace-cards";\n\n<EmbeddedCodingRunCard title="Add Design System primitives" status="changes_ready" turnCount={3} updatedLabel="2m ago" files={files} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 580, margin: "0 auto" }}>
        <EmbeddedCodingRunCard
          issueKey="DOT-460"
          title="Design System workspace primitives"
          status="changes_ready"
          turnCount={3}
          updatedLabel="2m ago"
          model="Claude Sonnet"
          branch="feat/perf-trim-and-design-system"
          files={[
            { path: "packages/ui/src/components/changes-diff.tsx", added: 196, removed: 0 },
            { path: "apps/design-system/src/catalog.tsx", added: 420, removed: 2 },
          ]}
          onInspectPane={(pane, file) => toast.info(file ? `Open ${file} in ${pane}` : `Open ${pane} pane`)}
        />
      </div>
    ),
  },
  {
    id: "limit-notice",
    section: "workspace",
    name: "LimitNotice",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Concise warning banner for turn caps, concurrent run limits, or provider quotas.",
    column: true,
    code: `import { LimitNotice } from "@dotrix/ui/components/workspace-cards";\n\n<LimitNotice title="Turn limit reached" detail="Approve continuation to run more steps." actionLabel="Continue" onAction={resume} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 540, margin: "0 auto" }}>
        <LimitNotice
          title="Workspace concurrency limit reached"
          detail="Two background coding runs are active. Wait for one to finish or pause before starting another."
          actionLabel="View runs"
          onAction={() => toast.info("Navigated to active runs")}
        />
      </div>
    ),
  },
  {
    id: "session-tabs",
    section: "workspace",
    name: "SessionTabs",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Top recent-session tab bar with attention dot, new-session button, and searchable history dropdown.",
    column: true,
    code: `import { SessionTabs } from "@dotrix/ui/components/workspace-cards";\n\n<SessionTabs area="code" tabs={tabs} activeId={activeId} onSelect={setActiveId} />`,
    render: () => <SessionTabsDemo />,
  },
  {
    id: "swarm-pane",
    section: "workspace",
    name: "SwarmPane",
    importPath: "@dotrix/ui/components/workspace-cards",
    summary: "Coordinator/worker roster with token-idle states and shared public Swarm message board.",
    column: true,
    code: `import { SwarmPane } from "@dotrix/ui/components/workspace-cards";\n\n<SwarmPane title="Refactor" status="active" wakeups={4} maxWakeups={20} members={members} messages={messages} />`,
    render: () => <SwarmPaneDemo />,
  },
];
