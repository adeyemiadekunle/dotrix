import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@dotrix/ui/components/select";
import type { ReactNode } from "react";

import type { ApprovalMode } from "@/lib/agent";
import { Ic } from "../../core/icons";
import { Selector } from "./chat-ui";

export function Pick({
  value,
  onChange,
  options,
  label,
  lead,
  plain = false,
  variant = "default",
  groupOf,
}: {
  value: string;
  onChange: (v: string) => void;
  options: [string, string][];
  label: string;
  lead?: ReactNode;
  /** Compact text trigger for the composer and its options menu. */
  plain?: boolean;
  variant?: "default" | "ghost";
  /** Options under headings (the Model Selector's providers): each option's group, "" for none. */
  groupOf?: (value: string) => string;
}) {
  const grouped = groupsOf(options, groupOf);
  const choices = grouped.map(([title, rows]) => ({
    type: "section" as const,
    title: title || undefined,
    options: rows.map(([value, label]) => ({ value, label })),
  }));
  return (
    <span className={plain ? "dotrix-inline-picker" : undefined} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
      {lead}
      <Selector label={label} isLabelHidden value={value} onChange={onChange} options={choices} hasSearch={options.length > 8} size="sm" variant={variant} />
    </span>
  );
}

/** Standalone Approval mode selector rendered directly in the composer toolbar (not inside +). */
export function ApprovalPick({
  value,
  onChange,
  options,
}: {
  value: ApprovalMode;
  onChange: (value: ApprovalMode) => void;
  options: [ApprovalMode, string, string][];
}) {
  const tip = options.find(([v]) => v === value)?.[2];
  return (
    <span className="cmp-approval-wrap" data-tip={tip}>
      <Select value={value} onValueChange={(next) => onChange(next as ApprovalMode)}>
        <SelectTrigger size="sm" variant="ghost" aria-label="Approvals" className={`cmp-approval-trigger ${value === "auto" ? "amber" : ""}`}>
          <Ic n="shield-check" s={12} />
          <SelectValue />
        </SelectTrigger>
        <SelectContent aria-label="Approvals">
          {options.map(([val, label]) => (
            <SelectItem key={val} value={val}>
              {label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </span>
  );
}

/** Options in their groups, in the order each group first appears; one unnamed group without `groupOf`. */
export function groupsOf(options: [string, string][], groupOf?: (value: string) => string): [string, [string, string][]][] {
  if (!groupOf) return [["", options]];
  const out = new Map<string, [string, string][]>();
  for (const o of options) {
    const g = groupOf(o[0]);
    out.set(g, [...(out.get(g) ?? []), o]);
  }
  return out.size > 1 ? [...out] : [["", options]];
}
