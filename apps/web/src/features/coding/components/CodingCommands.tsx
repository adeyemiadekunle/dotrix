import type { Schemas } from "@dotrix/api-client";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@dotrix/ui/components/select";
import { Ic } from "../../../core/icons";

export type ModelEffort = Schemas["ModelEffortRead"];
export type WorkerName = "explorer" | "tester" | "triage" | "reviewer";

export interface SlashCommandItem {
  cmd: string;
  worker?: WorkerName;
  skillId?: string;
  label: string;
  hint: string;
  commands?: boolean;
}

export interface SlashSkillOption {
  id: string;
  name: string;
  description: string;
}

/** Skills from the workspace registry that Kai can run in Code (enabled and either universal or naming `coding`). */
export function codingSlashSkills(
  items: readonly Pick<Schemas["SkillRegistryItemRead"], "id" | "name" | "description" | "enabled" | "agents">[] | undefined,
): SlashSkillOption[] {
  return (items ?? [])
    .filter((s) => s.enabled && (s.agents.length === 0 || s.agents.includes("coding")))
    .map((s) => ({ id: s.id, name: s.name, description: s.description }));
}

/** What `/` offers in Code's message box: Kai's workers, picking an issue, and enabled skills. */
export const SLASH_COMMANDS: SlashCommandItem[] = [
  { cmd: "explore", worker: "explorer", label: "Explore", hint: "Explore codebase (read-only)" },
  { cmd: "test", worker: "tester", label: "Test", hint: "Run tests, linters, and builds", commands: true },
  { cmd: "triage", worker: "triage", label: "Triage", hint: "Reproduce and trace a failure", commands: true },
  { cmd: "review", worker: "reviewer", label: "Review", hint: "Review changes against the issue" },
  { cmd: "issue", label: "Issue", hint: "Link an issue" },
];

const workerLabel = (worker: WorkerName) => SLASH_COMMANDS.find((c) => c.worker === worker)?.label ?? worker;

/** What's being typed at the cursor: `/word` (a command) or `@word` (an issue), as the menu's query. */
export function typedTrigger(text: string): { kind: "command" | "issue"; query: string } | null {
  const m = text.match(/(?:^|\s)([@/])([\w-]*)$/);
  if (!m) return null;
  return { kind: m[1] === "/" ? "command" : "issue", query: m[2]! };
}

/** The commands matching what's typed after `/`; a Plan turn (or a turn that runs no commands) leaves out the workers
 *  that need the shell. Enabled workspace/reviewed skills are also searchable via `/<skill-id>`. */
export function matchingCommands(query: string, { noCommands = false, issues = true, skills = [] as SlashSkillOption[] } = {}): SlashCommandItem[] {
  const q = query.toLowerCase();
  const base = SLASH_COMMANDS.filter(
    (c) => (!noCommands || !c.commands) && (issues || c.worker) && (c.cmd.startsWith(q) || c.label.toLowerCase().startsWith(q)),
  );
  if (!skills.length) return base;
  const taken = new Set(SLASH_COMMANDS.map((c) => c.cmd));
  const skillItems: SlashCommandItem[] = skills
    .filter((s) => !taken.has(s.id) && (!q || s.id.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)))
    .slice(0, 8)
    .map((s) => ({ cmd: s.id, skillId: s.id, label: s.name, hint: s.description }));
  return [...base, ...skillItems];
}

/** Drop the `/word` or `@word` being typed at the end of the text. */
export const withoutTrigger = (text: string) => text.replace(/(^|\s)[@/][\w-]*$/, "$1").replace(/\s+$/, "");

/** The levels a model takes, beside its picker: Default sends none (the provider's own). Hidden when it takes none. */
export function EffortPick({ value, effort, onChange }: { value: string | null; effort?: ModelEffort | null; onChange?: (value: string | null) => void }) {
  if (!effort?.levels.length) return null;
  const label = (name: string | null) => (name ? (effort.levels.find((l) => l.name === name)?.label ?? name) : "Default");
  const fallback = effort.default ? ` (${label(effort.default)})` : "";
  if (!onChange) {
    return (
      <span className="cmp-status-badge" aria-label={`Effort: ${label(value)}`} data-tip="Effort">
        <Ic n="gauge" s={12} />
        <span>{label(value)}</span>
      </span>
    );
  }
  return (
    <span className="cmp-approval-wrap" data-tip="Effort">
      <Select value={value ?? "default"} onValueChange={(next) => onChange(next === "default" ? null : next)}>
        <SelectTrigger size="sm" variant="ghost" aria-label="Effort" className="cmp-approval-trigger cmp-effort-trigger">
          <Ic n="gauge" s={12} />
          <SelectValue />
        </SelectTrigger>
        <SelectContent aria-label="Effort">
          <SelectItem value="default">{`Default${fallback}`}</SelectItem>
          {effort.levels.map((level) => (
            <SelectItem key={level.name} value={level.name}>
              {level.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </span>
  );
}

/** The worker a turn starts with, above the message box; × takes it off. */
export function WorkerChip({ worker, onRemove }: { worker: WorkerName; onRemove: () => void }) {
  return (
    <span className="cmp-chip" title={workerLabel(worker)}>
      <Ic n="users" s={12} />
      <span className="trunc">/{SLASH_COMMANDS.find((c) => c.worker === worker)?.cmd}</span>
      <ActionButton className="ibtn ibtn-xs" onClick={onRemove} aria-label={`Remove /${SLASH_COMMANDS.find((c) => c.worker === worker)?.cmd}`}>
        <Ic n="x" s={11} />
      </ActionButton>
    </span>
  );
}

/** The `/` menu, above the message box. */
export function CommandMenu({
  items,
  highlighted,
  onHighlight,
  onPick,
}: {
  items: ReturnType<typeof matchingCommands>;
  highlighted: number;
  onHighlight: (index: number) => void;
  onPick: (cmd: string) => void;
}) {
  return (
    <div
      className="pop cs-issue-pop"
      id="cs-commands"
      role="listbox"
      aria-label="Commands"
      style={{
        position: "absolute",
        bottom: "calc(100% + 8px)",
        left: 0,
        right: 0,
        overflowY: "auto",
        maxHeight: "min(320px, 40dvh)",
        maxWidth: 520,
        zIndex: 80,
      }}
    >
      <div className="composer-menu-heading">Commands</div>
      {items.length ? (
        items.map((c, i) => (
          <button
            key={c.cmd}
            type="button"
            role="option"
            aria-selected={i === highlighted}
            className={`mi ${i === highlighted ? "hl" : ""}`}
            onMouseEnter={() => onHighlight(i)}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => onPick(c.cmd)}
          >
            <span className="mono" style={{ fontSize: 12, width: 72, flexShrink: 0 }}>
              /{c.cmd}
            </span>
            <span className="trunc faint" style={{ flex: 1 }}>
              {c.hint}
            </span>
          </button>
        ))
      ) : (
        <div className="faint" style={{ padding: "8px 10px", fontSize: 12.5 }}>
          No command matches.
        </div>
      )}
    </div>
  );
}
