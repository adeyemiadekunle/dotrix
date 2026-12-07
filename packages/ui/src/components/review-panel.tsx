"use client";

import * as React from "react";
import { ShieldCheckIcon } from "lucide-react";

import { Badge } from "@dotrix/ui/components/badge";
import { Button } from "@dotrix/ui/components/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@dotrix/ui/components/tabs";
import { cn } from "@dotrix/ui/lib/utils";

export type ReviewSeverity = "high" | "medium" | "low";

export interface ReviewFinding {
  id: string;
  title: string;
  detail: string;
  severity: ReviewSeverity;
  state?: "open" | "resolved";
  suggestedFix?: string;
  refs?: string[];
}

export interface ReviewEvidence {
  revision?: string;
  turnId?: string;
  verification?: string;
}

export interface ReviewPanelProps {
  /** Header title, defaults to "Agent · Review". */
  title?: string;
  /** Review status label, e.g. "approved" or "changes requested". */
  status?: string;
  /** True when a newer coding turn superseded this review. */
  superseded?: boolean;
  /** Concise summary prose displayed on the Summary tab. */
  summary: string;
  /** Structured code review findings. */
  findings: ReviewFinding[];
  /** Revision and verification metadata shown on the Evidence tab. */
  evidence?: ReviewEvidence;
  /** Optional handler invoked when clicking a `path:line` reference chip. */
  onSelectReference?: (ref: string) => void;
  /** Optional handler to promote a finding to a tracked issue. */
  onCreateIssue?: (finding: ReviewFinding) => void;
  /** Optional handler to send a finding back to Agent for resolution. */
  onAskFix?: (finding: ReviewFinding) => void;
  className?: string;
}

const SEVERITY_VARIANT: Record<ReviewSeverity, "danger" | "warning" | "secondary"> = {
  high: "danger",
  medium: "warning",
  low: "secondary",
};

/**
 * Structured code-review panel displaying Summary, Findings (with severity badges,
 * suggested fixes, and clickable `path:line` refs), and Evidence metadata.
 */
function ReviewPanel({
  title = "Agent · Review",
  status = "completed",
  superseded = false,
  summary,
  findings,
  evidence,
  onSelectReference,
  onCreateIssue,
  onAskFix,
  className,
}: ReviewPanelProps) {
  const [tab, setTab] = React.useState(findings.length > 0 ? "findings" : "summary");

  return (
    <section data-slot="review-panel" className={cn("overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface)]", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-2)] px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <ShieldCheckIcon className="size-4 text-[var(--acc)]" />
          <b className="text-sm font-semibold text-[var(--text)]">{title}</b>
        </div>
        <div className="flex items-center gap-1.5">
          <Badge variant={status === "approved" || status === "completed" ? "success" : "secondary"}>{status}</Badge>
          {superseded && <Badge variant="warning">Superseded</Badge>}
        </div>
      </div>

      <div className="p-3.5">
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="summary">Summary</TabsTrigger>
            <TabsTrigger value="findings">
              Findings
              {findings.length > 0 && (
                <span className="ml-1 rounded-full bg-[var(--surface-3)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--text-2)]">{findings.length}</span>
              )}
            </TabsTrigger>
            <TabsTrigger value="evidence">Evidence</TabsTrigger>
          </TabsList>

          <TabsContent value="summary" className="pt-3">
            <p className="m-0 text-sm leading-relaxed text-[var(--text-2)]">{summary}</p>
          </TabsContent>

          <TabsContent value="findings" className="flex flex-col gap-3 pt-3">
            {findings.length === 0 ? (
              <p className="text-xs text-[var(--text-3)]">No findings reported.</p>
            ) : (
              findings.map((finding) => (
                <article key={finding.id} className="flex flex-col gap-2 rounded-md border border-[var(--border)] bg-[var(--surface-2)] p-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={SEVERITY_VARIANT[finding.severity]} className="capitalize">
                      {finding.severity}
                    </Badge>
                    {finding.state === "resolved" && <Badge variant="success">Resolved</Badge>}
                  </div>
                  <h4 className="m-0 text-sm font-semibold text-[var(--text)]">{finding.title}</h4>
                  <p className="m-0 text-xs leading-relaxed text-[var(--text-2)]">{finding.detail}</p>
                  {finding.suggestedFix && (
                    <p className="m-0 rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-xs text-[var(--text-2)]">
                      <span className="font-medium text-[var(--text)]">Suggested fix: </span>
                      {finding.suggestedFix}
                    </p>
                  )}
                  {finding.refs && finding.refs.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {finding.refs.map((ref) => (
                        <button
                          key={ref}
                          type="button"
                          onClick={() => onSelectReference?.(ref)}
                          className="rounded border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 font-mono text-[11px] text-[var(--acc)] transition-colors hover:bg-[var(--accent-soft)]"
                        >
                          {ref}
                        </button>
                      ))}
                    </div>
                  )}
                  {(onCreateIssue || onAskFix) && (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {onCreateIssue && (
                        <Button type="button" size="sm" variant="outline" onClick={() => onCreateIssue(finding)}>
                          Create issue
                        </Button>
                      )}
                      {onAskFix && (
                        <Button type="button" size="sm" variant="secondary" onClick={() => onAskFix(finding)}>
                          Ask Agent to fix
                        </Button>
                      )}
                    </div>
                  )}
                </article>
              ))
            )}
          </TabsContent>

          <TabsContent value="evidence" className="pt-3">
            <dl className="grid grid-cols-[140px_1fr] gap-x-3 gap-y-2 text-xs">
              <dt className="text-[var(--text-3)]">Reviewed revision</dt>
              <dd className="m-0 font-mono text-[var(--text)]">{evidence?.revision ?? "Not recorded"}</dd>
              <dt className="text-[var(--text-3)]">Turn</dt>
              <dd className="m-0 font-mono text-[var(--text)]">{evidence?.turnId ?? "Not linked"}</dd>
              <dt className="text-[var(--text-3)]">Verification</dt>
              <dd className="m-0 text-[var(--text-2)]">{evidence?.verification ?? "Not verified independently"}</dd>
            </dl>
          </TabsContent>
        </Tabs>
      </div>
    </section>
  );
}

export { ReviewPanel };
