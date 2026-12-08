import { useState } from "react";

import {
  Lightbox,
  OnboardingStepper,
  RepositorySearch,
  SegmentedControl,
  SettingsRow,
  Splitter,
  StrengthMeter,
  SwitchToggle,
  TaskCard,
} from "@dotrix/ui/components/app-primitives";
import { Button } from "@dotrix/ui/components/button";
import { Input } from "@dotrix/ui/components/input";
import { toast } from "@dotrix/ui/components/sonner";

import type { ComponentDoc } from "./catalog-types";

function LightboxDemo() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        Open Lightbox preview
      </Button>
      <Lightbox open={open} onOpenChange={setOpen} title="design-system-preview.png">
        <div style={{ padding: "40px 32px", width: "100%", minWidth: 340, textAlign: "center", color: "var(--text-2)" }}>
          <strong style={{ display: "block", marginBottom: 8, color: "var(--text)" }}>Dotrix Lightbox Viewport</strong>
          Toggle 100% / Fit above or press Escape to dismiss.
        </div>
      </Lightbox>
    </>
  );
}

function SplitterDemo() {
  const [width, setWidth] = useState(180);
  return (
    <div
      style={{
        display: "flex",
        width: "100%",
        maxWidth: 480,
        height: 110,
        border: "1px solid var(--border)",
        borderRadius: 8,
        overflow: "hidden",
        margin: "0 auto",
      }}
    >
      <div style={{ width, flexShrink: 0, padding: 12, fontSize: 12.5, background: "var(--surface-2)", color: "var(--text-2)" }}>
        Sidebar ({Math.round(width)}px)
      </div>
      <Splitter onResize={(delta) => setWidth((w) => Math.max(100, Math.min(320, w + delta)))} />
      <div style={{ flex: 1, padding: 12, fontSize: 12.5, background: "var(--surface)", color: "var(--text-2)" }}>Drag handle or use Arrow keys</div>
    </div>
  );
}

function StrengthMeterDemo() {
  const [pw, setPw] = useState("dotrix-2026!");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 360, margin: "0 auto" }}>
      <Input type="text" value={pw} onChange={(e) => setPw(e.target.value)} aria-label="Sample password" placeholder="Type to test strength…" />
      <StrengthMeter password={pw} />
    </div>
  );
}

function SettingsAndSwitchDemo() {
  const [enabled, setEnabled] = useState(true);
  const [density, setDensity] = useState<"compact" | "comfortable">("comfortable");
  return (
    <div
      style={{
        width: "100%",
        maxWidth: 480,
        margin: "0 auto",
        padding: "0 14px",
        border: "1px solid var(--border)",
        borderRadius: 8,
        background: "var(--surface)",
      }}
    >
      <SettingsRow title="Stream tool output" description="Show command logs live while Agent runs.">
        <SwitchToggle label="Stream tool output" checked={enabled} onCheckedChange={setEnabled} />
      </SettingsRow>
      <SettingsRow title="Interface density" description="Adjust table and list spacing.">
        <SegmentedControl
          ariaLabel="Interface density"
          value={density}
          onValueChange={setDensity}
          options={[
            { value: "compact", label: "Compact" },
            { value: "comfortable", label: "Comfortable" },
          ]}
        />
      </SettingsRow>
    </div>
  );
}

function SegmentedDemo() {
  const [layout, setLayout] = useState<"board" | "list">("board");
  return (
    <SegmentedControl
      ariaLabel="Project view"
      value={layout}
      onValueChange={setLayout}
      options={[
        { value: "board", label: "Board" },
        { value: "list", label: "List" },
      ]}
    />
  );
}

function SwitchToggleDemo() {
  const [checked, setChecked] = useState(true);
  return <SwitchToggle label="Enable desktop browser preview" checked={checked} onCheckedChange={setChecked} />;
}

function RepositorySearchDemo() {
  const [selectedId, setSelectedId] = useState("r1");
  return (
    <div style={{ width: "100%", maxWidth: 460, margin: "0 auto" }}>
      <RepositorySearch
        selectedId={selectedId}
        onSelect={(repo) => setSelectedId(repo.id)}
        repositories={[
          { id: "r1", fullName: "adeyemiadekunle/dotrix", defaultBranch: "staging", private: true },
          { id: "r2", fullName: "kunemi-group/ui-sdk", defaultBranch: "main", private: false },
          { id: "r3", fullName: "kunemi-group/agent-runner", defaultBranch: "main", private: true },
        ]}
      />
    </div>
  );
}

export const APP_EXTRA_DOCS: ComponentDoc[] = [
  {
    id: "lightbox",
    section: "components",
    name: "Lightbox",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Accessible media and screenshot preview overlay with zoom toggle and Escape dismissal.",
    code: `import { Lightbox } from "@dotrix/ui/components/app-primitives";\n\n<Lightbox open={open} onOpenChange={setOpen} src={imageUrl} title="Screenshot" />`,
    render: () => <LightboxDemo />,
  },
  {
    id: "onboarding-stepper",
    section: "components",
    name: "OnboardingStepper",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Labelled horizontal onboarding step indicator displaying done, active, and upcoming stages.",
    code: `import { OnboardingStepper } from "@dotrix/ui/components/app-primitives";\n\n<OnboardingStepper steps={[{ id: "profile", label: "Profile", status: "done" }, { id: "project", label: "Project", status: "active" }]} />`,
    render: () => (
      <OnboardingStepper
        steps={[
          { id: "profile", label: "Profile", status: "done" },
          { id: "project", label: "Project", status: "active" },
          { id: "github", label: "GitHub", status: "upcoming" },
        ]}
      />
    ),
  },
  {
    id: "repository-search",
    section: "components",
    name: "RepositorySearch",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Filterable GitHub repository picker with branch badge and private indicator.",
    column: true,
    code: `import { RepositorySearch } from "@dotrix/ui/components/app-primitives";\n\n<RepositorySearch repositories={repos} selectedId={selectedId} onSelect={selectRepo} />`,
    render: () => <RepositorySearchDemo />,
  },
  {
    id: "segmented-control",
    section: "components",
    name: "SegmentedControl",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Compact pill radiogroup switcher for Board/List views and density preferences.",
    code: `import { SegmentedControl } from "@dotrix/ui/components/app-primitives";\n\n<SegmentedControl ariaLabel="View" value={view} onValueChange={setView} options={options} />`,
    render: () => <SegmentedDemo />,
  },
  {
    id: "settings-row",
    section: "components",
    name: "SettingsRow",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Aligned preference row combining title, description, and trailing toggle/control slot.",
    column: true,
    code: `import { SettingsRow, SwitchToggle } from "@dotrix/ui/components/app-primitives";\n\n<SettingsRow title="Stream output"><SwitchToggle ... /></SettingsRow>`,
    render: () => <SettingsAndSwitchDemo />,
  },
  {
    id: "splitter",
    section: "components",
    name: "Splitter",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Pointer-drag and Arrow-key accessible panel resize separator.",
    column: true,
    code: `import { Splitter } from "@dotrix/ui/components/app-primitives";\n\n<Splitter onResize={(delta) => setWidth((w) => w + delta)} />`,
    render: () => <SplitterDemo />,
  },
  {
    id: "strength-meter",
    section: "components",
    name: "StrengthMeter",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Four-segment password strength bar driven by semantic error, warning, and success tokens.",
    column: true,
    code: `import { StrengthMeter } from "@dotrix/ui/components/app-primitives";\n\n<StrengthMeter password={password} />`,
    render: () => <StrengthMeterDemo />,
  },
  {
    id: "switch-toggle",
    section: "components",
    name: "SwitchToggle",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Accessible switch button styled with --acc and --surface-3 tokens.",
    code: `import { SwitchToggle } from "@dotrix/ui/components/app-primitives";\n\n<SwitchToggle label="Enable preview" checked={checked} onCheckedChange={setChecked} />`,
    render: () => <SwitchToggleDemo />,
  },
  {
    id: "task-card",
    section: "components",
    name: "TaskCard",
    importPath: "@dotrix/ui/components/app-primitives",
    summary: "Issue row/card displaying status token dot, key, title, subtask ratio, priority, and assignee.",
    column: true,
    code: `import { TaskCard } from "@dotrix/ui/components/app-primitives";\n\n<TaskCard issueKey="DOT-460" title="Design system" status="in_review" priority="high" />`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%", maxWidth: 540, margin: "0 auto" }}>
        <TaskCard
          issueKey="DOT-460"
          title="Consolidate Agent workspace components in @dotrix/ui"
          status="in_review"
          priority="high"
          assignee="Agent"
          subtasksDone={6}
          subtasksTotal={7}
          onClick={() => toast.info("Opened DOT-460")}
        />
        <TaskCard
          issueKey="DOT-459"
          title="Add prerendered sitemap and JSON-LD metadata"
          status="done"
          priority="medium"
          assignee="Adeyemi"
          onClick={() => toast.info("Opened DOT-459")}
        />
      </div>
    ),
  },
];
