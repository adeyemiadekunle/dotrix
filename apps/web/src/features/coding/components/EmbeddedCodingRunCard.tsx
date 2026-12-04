import { Markdown } from "@/components/markdown";
import {
  isActive as isOpenTurn,
  statusLabel,
  useCodingDiff,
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
import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useMemo, useState } from "react";

import { defaultApproval } from "../../../core/can";
import { Ic } from "../../../core/icons";
import { parseDiff } from "../../../core/kaiWork";
import { go, useRoute } from "../../../core/nav";
import { CODING_AGENT } from "../../../core/team";
import { ago } from "../../../core/utils";
import { live } from "../../../data/live";
import { InlineCode } from "../../../shared/conversation";
import { LineCounts } from "./CodingSessionView";
import { STATUS, openCoding } from "./SessionShared";
import { ChangesView, FilesView, TerminalView } from "./TurnViews";

export type EmbeddedCodingTab = "changes" | "terminal" | "files";

const VALID_TABS: EmbeddedCodingTab[] = ["changes", "terminal", "files"];
const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());

/** Kai's coding run card embedded in a conversation, with inline approvals and optional inspection tabs. */
export function EmbeddedCodingRunCard({ cs, syncUrl = false, allowInspect = false }: { cs: CodingSession; syncUrl?: boolean; allowInspect?: boolean }) {
  const ws = live.ws?.id;
  const scope = useMemo(() => (ws ? { workspaceId: ws, projectId: cs.project_id } : undefined), [ws, cs.project_id]);
  const { route, params, search } = useRoute();
  const turnsQuery = useCodingSession(scope, cs.session_id);
  const turns = turnsQuery.data ?? [];
  const latest = turns.at(-1);
  const liveRun = turns.find(isOpenTurn) ?? (isOpenTurn(cs) ? latest : undefined);
  useCodingSessionStream(scope, cs.session_id, Boolean(liveRun));
  const liveReplies = useCodingLive(cs.session_id);

  const urlTabRaw = allowInspect && syncUrl && search.get("coding") === cs.session_id ? search.get("cpanel") : null;
  const urlTab = VALID_TABS.includes(urlTabRaw as EmbeddedCodingTab) ? (urlTabRaw as EmbeddedCodingTab) : null;
  const urlTurn = allowInspect && syncUrl && search.get("coding") === cs.session_id ? search.get("cturn") : null;

  const [openTab, setOpenTab] = useState<EmbeddedCodingTab | null>(() => urlTab);
  const [pickedTurnId, setPickedTurnId] = useState<string | null>(() => urlTurn);
  const [showTurns, setShowTurns] = useState(false);

  useEffect(() => {
    if (!allowInspect) {
      setOpenTab(null);
      return;
    }
    if (urlTab) setOpenTab(urlTab);
    if (urlTurn) setPickedTurnId(urlTurn);
  }, [allowInspect, urlTab, urlTurn]);

  const selectedTurn = turns.find((t) => t.id === pickedTurnId) ?? latest;
  const diff = useCodingDiff(scope, openTab === "changes" ? selectedTurn : undefined);
  const diffFiles = useMemo(() => parseDiff(diff.data?.diff ?? ""), [diff.data?.diff]);

  const decide = useDecideCoding(scope, cs.issue_key);
  const stop = useStopCoding(scope, cs.issue_key);
  const recover = useRecoverCoding(scope, cs.issue_key);
  const revert = useRevertCoding(scope, cs.issue_key, defaultApproval());

  const [label0, color] = STATUS[cs.status];
  const label = latest ? statusLabel(latest) : label0;
  const files = latest?.files_changed ?? [];
  const ready = latest?.status === "changes_ready";
  const streamingReply = latest ? liveReplies[latest.id] : undefined;

  const updateUrl = (tab: EmbeddedCodingTab | null, turnId: string | null) => {
    if (!syncUrl || route === "notfound") return;
    const next = new URLSearchParams(search);
    if (tab) {
      next.set("coding", cs.session_id);
      next.set("cpanel", tab);
      if (turnId) next.set("cturn", turnId);
      else next.delete("cturn");
    } else if (next.get("coding") === cs.session_id) {
      next.delete("coding");
      next.delete("cpanel");
      next.delete("cturn");
    }
    go(route, params, { replace: true, search: next.toString() });
  };

  const toggleTab = (tab: EmbeddedCodingTab) => {
    if (!allowInspect) return;
    const next = openTab === tab ? null : tab;
    setOpenTab(next);
    updateUrl(next, pickedTurnId);
  };

  const openCodeSearch = new URLSearchParams({ session: cs.session_id });
  if (selectedTurn) openCodeSearch.set("turn", selectedTurn.id);
  if (allowInspect && openTab) openCodeSearch.set("panel", openTab);

  return (
    <div
      className="change embedded-coding-card"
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
              onClick={allowInspect ? () => toggleTab("changes") : () => openCoding(openCodeSearch.toString())}
              tip={allowInspect ? "Inspect changes inline" : "Open changes in Code"}
            />
          </span>
        )}
      </div>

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

      {allowInspect && openTab && (
        <div className="embedded-coding-inspect" role="region" aria-label={`${openTab} for ${cs.issue_key || cs.session_id}`}>
          <div className="embedded-coding-inspect-bar row" style={{ gap: 8 }}>
            <b style={{ fontSize: 12.5, textTransform: "capitalize" }}>{openTab}</b>
            {turns.length > 1 && selectedTurn && (
              <SelectField
                size="sm"
                aria-label="Select turn"
                value={selectedTurn.id}
                onValueChange={(value) => {
                  setPickedTurnId(value);
                  updateUrl(openTab, value);
                }}
                options={turns.map((t) => ({ value: t.id, label: `Turn ${t.turn}` }))}
              />
            )}
            <span className="sp" />
            <ActionButton className="ibtn ibtn-xs" aria-label={`Close ${openTab}`} onClick={() => toggleTab(openTab)}>
              <Ic n="x" s={13} />
            </ActionButton>
          </div>
          <div className="embedded-coding-inspect-body">
            {!selectedTurn ? (
              <p className="muted" style={{ fontSize: 12.5 }}>
                {turnsQuery.isLoading ? "Loading turn details…" : turnsQuery.isError ? "Could not load turn details." : "No turn details yet."}
              </p>
            ) : openTab === "changes" ? (
              <ChangesView run={selectedTurn} files={diffFiles} loading={diff.isLoading} error={diff.isError} onRetry={() => void diff.refetch()} />
            ) : openTab === "terminal" ? (
              <TerminalView scope={scope} run={selectedTurn} enabled />
            ) : (
              <FilesView scope={scope} run={selectedTurn} enabled />
            )}
          </div>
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
        {allowInspect && (
          <div className="row" style={{ gap: 4 }}>
            {(
              [
                ["changes", "Changes", "git-compare"],
                ["terminal", "Terminal", "square-terminal"],
                ["files", "Files", "folder-tree"],
              ] as const
            ).map(([tab, tabLabel, icon]) => (
              <ActionButton
                key={tab}
                className={`btn btn-xs ${openTab === tab ? "btn-secondary" : "btn-ghost"}`}
                aria-pressed={openTab === tab}
                onClick={() => toggleTab(tab)}
              >
                <Ic n={icon} s={12} />
                {tabLabel}
              </ActionButton>
            ))}
          </div>
        )}
        <span className="sp" />
        <ActionButton className="btn btn-sm btn-ghost" onClick={() => openCoding(openCodeSearch.toString())}>
          Open in Code
          <Ic n="arrow-right" s={12} />
        </ActionButton>
      </div>
    </div>
  );
}
