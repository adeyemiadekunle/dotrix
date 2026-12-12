import { Markdown } from "@/components/markdown";
import { modelName } from "@/lib/agent";
import {
  codingDraftHref,
  isActive as isOpenTurn,
  statusLabel,
  useCodingLive,
  useCodingSession,
  useCodingSessionStream,
  useDecideCoding,
  useRecoverCoding,
  useRevertCoding,
  useStopCoding,
  type CodingSession,
} from "@/lib/coding";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { useMemo, useState } from "react";

import { defaultApproval } from "../../../core/can";
import { desktopBrowser } from "../../../core/desktop";
import { Ic } from "../../../core/icons";
import { CODING_AGENT } from "../../../core/team";
import { ago } from "../../../core/utils";
import { live } from "../../../data/live";
import { InlineCode } from "../../../shared/conversation";
import { LineCounts } from "./CodingSessionView";
import { STATUS, openCoding } from "./SessionShared";
import type { CodingView } from "./SidePanel";

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());
const PREVIEW_FILES = 5;

/** Quiet inline coding run card; opens full Changes/Files/Terminal/Review/Browser in the right <aside> when available. */
export function EmbeddedCodingRunCard({
  cs,
  onInspect,
  onWorkWithKai,
  inspected = false,
  followedInDialog = false,
}: {
  cs: CodingSession;
  onInspect?: (cs: CodingSession, view: CodingView, extra?: Record<string, string>) => void;
  onWorkWithKai?: (cs: CodingSession) => void;
  inspected?: boolean;
  followedInDialog?: boolean;
}) {
  const ws = live.ws?.id;
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: cs.project_id } : undefined), [ws, cs.project_id]);
  const turnsQuery = useCodingSession(scope, cs.session_id);
  const turns = turnsQuery.data ?? [];
  const latest = turns.at(-1);
  const liveRun = turns.find(isOpenTurn) ?? (isOpenTurn(cs) ? latest : undefined);
  useCodingSessionStream(scope, cs.session_id, Boolean(liveRun) && !followedInDialog);
  const liveReplies = useCodingLive(cs.session_id);
  const [showTurns, setShowTurns] = useState(false);

  const decide = useDecideCoding(scope, cs.issue_key);
  const stop = useStopCoding(scope, cs.issue_key);
  const recover = useRecoverCoding(scope, cs.issue_key);
  const revert = useRevertCoding(scope, cs.issue_key, defaultApproval());

  const [label0, color] = STATUS[cs.status];
  const label = latest ? statusLabel(latest) : label0;
  const files = latest?.files_changed ?? [];
  const ready = latest?.status === "changes_ready";
  const draft = latest?.draft_workspace ?? cs.draft_workspace;
  const streamingReply = latest ? liveReplies[latest.id] : undefined;

  const openCodeSearch = new URLSearchParams({ session: cs.session_id });
  if (latest) openCodeSearch.set("turn", latest.id);

  const openChangesInCode = () => {
    const next = new URLSearchParams(openCodeSearch);
    next.set("panel", "changes");
    openCoding(next.toString());
  };

  const openFileInCode = (path: string) => {
    const next = new URLSearchParams(openCodeSearch);
    next.set("panel", "files");
    next.set("file", path);
    openCoding(next.toString());
  };

  const panelButtons: readonly (readonly [CodingView, string, string])[] = [
    ["changes", "Changes", "git-compare"],
    ["files", "Files", "folder-tree"],
    ["terminal", "Terminal", "square-terminal"],
    ["review", "Review", "shield-check"],
    ...(desktopBrowser() ? ([["browser", "Browser", "globe"]] as const) : []),
  ];

  return (
    <div
      className={`change embedded-coding-card${inspected ? " is-inspected" : ""}`}
      role="group"
      aria-label={`Kai on ${cs.issue_key || cs.title || "coding session"}`}
      style={{ margin: "4px 0 12px" }}
    >
      <div className="change-h">
        <Ic n="code" s={14} />
        <b style={{ fontWeight: 500 }}>
          {CODING_AGENT.name} · {cs.issue_key && <span className="mono">{cs.issue_key}</span>} {cs.title || cs.issue_title}
        </b>
        <span className="sp" />
        <span className={`badge ${color}`}>{label}</span>
      </div>
      <div className="change-b row muted" style={{ gap: 10, flexWrap: "wrap", fontSize: 12.5 }}>
        <span>
          Turn {cs.turns} · {ago(ms(cs.updated_at))}
        </span>
        {latest?.model && <span aria-label="Kai model">{modelName(latest.model)}</span>}
        {cs.branch && (
          <span className="row" style={{ gap: 4 }}>
            <Ic n="git-branch" s={12} />
            <InlineCode>{cs.branch}</InlineCode>
          </span>
        )}
        {cs.pr_url && cs.pr_number && (
          <a href={cs.pr_url} target="_blank" rel="noreferrer" style={{ color: "var(--acc)" }}>
            PR #{cs.pr_number}
          </a>
        )}
        {files.length > 0 && latest && (
          <span className="row" style={{ gap: 6 }}>
            {files.length} file{files.length === 1 ? "" : "s"} changed
            <LineCounts
              files={files}
              onClick={onInspect ? () => onInspect(cs, "changes", { turn: latest.id }) : openChangesInCode}
              tip={onInspect ? "Open Changes panel" : "Open session changes"}
            />
          </span>
        )}
      </div>

      {onInspect && !draft && files.length > 0 && (
        <div className="change-b embedded-coding-files" aria-label="Changed files">
          {files.slice(0, PREVIEW_FILES).map((file) => {
            const path = typeof file.path === "string" ? file.path : "";
            if (!path) return null;
            const added = typeof file.added === "number" ? file.added : 0;
            const removed = typeof file.removed === "number" ? file.removed : 0;
            return (
              <button
                key={path}
                type="button"
                className="embedded-coding-file"
                onClick={() => (onInspect ? onInspect(cs, "files", { file: path, ...(latest ? { turn: latest.id } : {}) }) : openFileInCode(path))}
              >
                <Ic n="file-code" s={12} />
                <span className="mono trunc">{path}</span>
                <span className="sp" />
                {(added > 0 || removed > 0) && (
                  <span className="embedded-coding-diffstat mono">
                    {added > 0 && <span className="plus">+{added}</span>}
                    {removed > 0 && <span className="minus">−{removed}</span>}
                  </span>
                )}
              </button>
            );
          })}
          {files.length > PREVIEW_FILES && (
            <button
              type="button"
              className="link muted"
              style={{ fontSize: 12, textAlign: "left", padding: "2px 4px" }}
              onClick={() => onInspect(cs, "changes", latest ? { turn: latest.id } : undefined)}
            >
              +{files.length - PREVIEW_FILES} more in Changes…
            </button>
          )}
        </div>
      )}

      {streamingReply && (
        <div className="change-b embedded-coding-live" aria-live="polite" style={{ fontSize: 13 }}>
          <Markdown>{streamingReply}</Markdown>
        </div>
      )}

      {turns.some((t) => t.note || t.summary || t.error) && (
        <div className="change-b embedded-coding-turns" style={{ fontSize: 13 }}>
          {(showTurns ? turns : turns.slice(-1)).map((t) => (
            <div key={t.id} className="embedded-coding-turn">
              {t.note && (
                <div className="muted">
                  <b style={{ fontWeight: 500 }}>Turn {t.turn}:</b> {t.note}
                </div>
              )}
              {t.summary && <Markdown>{t.summary}</Markdown>}
              {t.error && <div style={{ color: "var(--red)" }}>{t.error}</div>}
            </div>
          ))}
          {turns.length > 1 && (
            <button type="button" className="link" style={{ fontSize: 12, marginTop: 4 }} onClick={() => setShowTurns((cur) => !cur)}>
              {showTurns ? "Show latest turn only" : `Show all ${turns.length} turns`}
            </button>
          )}
        </div>
      )}

      <div className="change-f row" style={{ gap: 6, flexWrap: "wrap" }}>
        {latest?.can_decide && (
          <>
            <ActionButton className="btn btn-sm btn-ghost" disabled={decide.isPending} onClick={() => decide.mutate({ runId: latest.id, decision: "reject" })}>
              {ready ? "Discard changes" : "Reject"}
            </ActionButton>
            <ActionButton
              className="btn btn-sm btn-primary"
              disabled={decide.isPending}
              onClick={() => decide.mutate({ runId: latest.id, decision: "approve" })}
            >
              {ready ? "Accept and push" : "Approve"}
            </ActionButton>
          </>
        )}
        {latest?.can_revert && (
          <ActionButton className="btn btn-sm btn-ghost" disabled={revert.isPending} onClick={() => revert.mutate(latest.id)}>
            Revert this turn
          </ActionButton>
        )}
        {latest?.can_stop && (
          <ActionButton className="btn btn-sm btn-secondary" disabled={stop.isPending} onClick={() => stop.mutate(latest.id)}>
            Stop
          </ActionButton>
        )}
        {latest?.can_recover && (
          <ActionButton className="btn btn-sm btn-secondary" disabled={recover.isPending} onClick={() => recover.mutate({ runId: latest.id, action: "check" })}>
            Check and recover
          </ActionButton>
        )}
        {onInspect && (
          <div className="row" style={{ gap: 4 }}>
            {panelButtons
              .filter(([view]) => !draft || view !== "files")
              .map(([view, tabLabel, icon]) => (
                <ActionButton key={view} className="btn btn-xs btn-ghost" onClick={() => onInspect(cs, view, latest ? { turn: latest.id } : undefined)}>
                  <Ic n={icon} s={12} />
                  {tabLabel}
                </ActionButton>
              ))}
          </div>
        )}
        <span className="sp" />
        {latest?.status === "draft_ready" && scope && (
          <a className="btn btn-sm btn-secondary" href={codingDraftHref(scope, latest.id)}>
            Download patch
          </a>
        )}
        {onWorkWithKai && !draft && (
          <ActionButton className="btn btn-sm btn-secondary" onClick={() => onWorkWithKai(cs)}>
            Work with Kai
          </ActionButton>
        )}
        {!onInspect && (
          <ActionButton className="btn btn-sm btn-ghost" onClick={() => openCoding(openCodeSearch.toString())}>
            View session details
            <Ic n="arrow-right" s={12} />
          </ActionButton>
        )}
      </div>
    </div>
  );
}
