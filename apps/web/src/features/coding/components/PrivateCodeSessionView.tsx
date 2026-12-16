import { ActionButton } from "@kunl/ui/components/action-button";
import { useMemo, useRef, useState, type FormEvent } from "react";

import { modelName } from "@/lib/agent";
import {
  isPrivateTurnActive,
  useHandoffPrivateTurn,
  usePrivateCloudReadiness,
  usePrivateCodingSession,
  usePrivateSessionHandoffs,
  usePrivateTurn,
  usePrivateTurnDecision,
  usePrivateTurnEvents,
  usePrivateTurns,
  useRecoverPrivateTurn,
  useStartPrivateTurn,
  useStopPrivateTurn,
  type PrivateSession,
  type PrivateTurnSummary,
} from "@/lib/privateCoding";
import { parseDiff } from "../../../core/kaiWork";
import { ago } from "../../../core/utils";
import { useProjects } from "../../../data/lists";
import { ChatComposer, ChatComposerInput, ChatSendButton, Pending, SessionHeader } from "../../../shared/conversation";
import { STATUS, openCoding } from "./SessionShared";
import { ChangeList } from "./TurnViews";

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());

function formatTokens(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

function TurnEvents({
  userId,
  workspaceId,
  sessionId,
  turn,
}: {
  userId: string | undefined;
  workspaceId: string;
  sessionId: string;
  turn: PrivateTurnSummary;
}) {
  const active = isPrivateTurnActive(turn.status);
  const { events, loading, error } = usePrivateTurnEvents(userId, workspaceId, sessionId, turn.run_id, active);

  if (loading && events.length === 0) {
    return (
      <p className="muted" style={{ fontSize: 12 }}>
        Loading activity…
      </p>
    );
  }
  if (error) {
    return (
      <p className="muted" style={{ fontSize: 12 }}>
        Activity unavailable: {error}
      </p>
    );
  }
  if (events.length === 0) {
    return null;
  }

  return (
    <div className="trace-list" style={{ marginTop: 8, fontSize: 12 }}>
      {events.map((ev) => (
        <div key={ev.seq} className="row" style={{ gap: 8, alignItems: "baseline", padding: "2px 0" }}>
          <span className="mono faint">{ev.kind}</span>
          <span>{ev.text}</span>
        </div>
      ))}
    </div>
  );
}

function PrivateTurnCard({
  userId,
  workspaceId,
  sessionId,
  turn,
  isLatest,
}: {
  userId: string | undefined;
  workspaceId: string;
  sessionId: string;
  turn: PrivateTurnSummary;
  isLatest: boolean;
}) {
  const [showEvents, setShowEvents] = useState(isLatest);
  const [showDiff, setShowDiff] = useState(false);
  const [showHandoff, setShowHandoff] = useState(false);
  const [handoffProjectId, setHandoffProjectId] = useState("");
  const [handoffIssueKey, setHandoffIssueKey] = useState("");
  const [handoffTitle, setHandoffTitle] = useState("");
  const [handoffSummary, setHandoffSummary] = useState(turn.summary ?? "");
  const [includeFiles, setIncludeFiles] = useState(false);
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());

  const projects = useProjects().items.filter((p) => p.status !== "complete");
  const decide = usePrivateTurnDecision(userId, workspaceId, sessionId);
  const stop = useStopPrivateTurn(userId, workspaceId, sessionId);
  const recover = useRecoverPrivateTurn(userId, workspaceId, sessionId);
  const handoff = useHandoffPrivateTurn(userId, workspaceId, sessionId);
  const detailQ = usePrivateTurn(userId, workspaceId, sessionId, showDiff || turn.status === "draft_ready" ? turn.run_id : undefined);

  const [label, tone] = STATUS[turn.status];
  const isFirstTurn = turn.turn === 1;
  const diffFiles = useMemo(() => (detailQ.data?.diff ? parseDiff(detailQ.data.diff) : []), [detailQ.data?.diff]);
  const hasMetering = turn.input_tokens > 0 || turn.output_tokens > 0 || turn.cost_usd != null;

  return (
    <article className="card" style={{ padding: 14, display: "flex", flexDirection: "column", gap: 10 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <span style={{ fontWeight: 600 }}>Turn {turn.turn}</span>
        <span className="faint" style={{ fontSize: 12 }}>
          {ago(ms(turn.created_at))}
        </span>
      </div>

      <div style={{ whiteSpace: "pre-wrap" }}>{turn.message}</div>

      <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className={`badge ${tone}`}>{label}</span>
        {turn.location === "local" && <span className="badge">Local</span>}
        {turn.model && (
          <span className="faint" style={{ fontSize: 12 }}>
            {modelName(turn.model)}
          </span>
        )}
        {hasMetering && (
          <span className="faint" style={{ fontSize: 12 }}>
            {formatTokens(turn.input_tokens)} in · {formatTokens(turn.output_tokens)} out
            {turn.cost_usd != null ? ` · $${turn.cost_usd.toFixed(4)}` : ""}
          </span>
        )}
      </div>

      {turn.summary && <div style={{ whiteSpace: "pre-wrap" }}>{turn.summary}</div>}
      {turn.error && (
        <div className="badge red" role="alert" style={{ whiteSpace: "pre-wrap", textAlign: "left" }}>
          {turn.error}
        </div>
      )}

      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {turn.status === "awaiting_approval" && (
          <>
            <ActionButton
              className="btn btn-primary btn-sm"
              disabled={decide.isPending}
              onClick={() => decide.mutate({ runId: turn.run_id, isFirstTurn, decision: "approve" })}
            >
              Approve
            </ActionButton>
            <ActionButton
              className="btn btn-ghost btn-sm"
              disabled={decide.isPending}
              onClick={() => decide.mutate({ runId: turn.run_id, isFirstTurn, decision: "reject" })}
            >
              Reject
            </ActionButton>
          </>
        )}

        {(turn.status === "queued" || turn.status === "running") && (
          <ActionButton
            className="btn btn-secondary btn-sm"
            disabled={turn.stop_requested || stop.isPending}
            onClick={() => stop.mutate({ runId: turn.run_id, isFirstTurn })}
          >
            {turn.stop_requested ? "Stopping…" : "Stop"}
          </ActionButton>
        )}

        {turn.status === "recovery_required" && (
          <ActionButton className="btn btn-primary btn-sm" disabled={recover.isPending} onClick={() => recover.mutate({ runId: turn.run_id })}>
            {recover.isPending ? "Recovering…" : "Recover"}
          </ActionButton>
        )}

        {(turn.event_count > 0 || isPrivateTurnActive(turn.status)) && (
          <ActionButton className="btn btn-ghost btn-sm" onClick={() => setShowEvents((v) => !v)}>
            {showEvents ? "Hide activity" : `Activity (${turn.event_count})`}
          </ActionButton>
        )}

        {turn.status === "draft_ready" && (
          <ActionButton className="btn btn-ghost btn-sm" onClick={() => setShowDiff((v) => !v)}>
            {showDiff ? "Hide changes" : "View changes"}
          </ActionButton>
        )}

        {(turn.status === "draft_ready" || turn.status === "no_changes" || turn.status === "pr_opened") && projects.length > 0 && (
          <ActionButton
            className="btn btn-ghost btn-sm"
            onClick={() => {
              setShowHandoff((v) => {
                if (!v) {
                  setHandoffProjectId((prev) => prev || projects[0]?.id || "");
                  setHandoffSummary((prev) => prev || turn.summary || "");
                  setRequestId(crypto.randomUUID());
                }
                return !v;
              });
            }}
          >
            {showHandoff ? "Close handoff" : "Hand off to Project"}
          </ActionButton>
        )}
      </div>

      {showHandoff && (
        <form
          className="card"
          style={{ padding: 12, display: "flex", flexDirection: "column", gap: 8 }}
          onSubmit={(e) => {
            e.preventDefault();
            const targetProj = handoffProjectId || projects[0]?.id;
            if (!targetProj || !handoffSummary.trim() || (!handoffIssueKey.trim() && !handoffTitle.trim())) return;
            handoff.mutate(
              {
                runId: turn.run_id,
                body: {
                  client_request_id: requestId,
                  destination_project_id: targetProj,
                  destination_issue_key: handoffIssueKey.trim() || null,
                  title: handoffTitle.trim() || null,
                  summary: handoffSummary.trim(),
                  include_diff_summary: includeFiles,
                },
              },
              {
                onSuccess: () => setShowHandoff(false),
              },
            );
          }}
        >
          <select
            className="input"
            aria-label="Destination project"
            value={handoffProjectId || projects[0]?.id || ""}
            onChange={(e) => setHandoffProjectId(e.target.value)}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.key} · {p.name}
              </option>
            ))}
          </select>
          <input
            className="input"
            aria-label="Issue key (optional)"
            placeholder="Issue key (optional, e.g. WEB-12)"
            value={handoffIssueKey}
            onChange={(e) => setHandoffIssueKey(e.target.value)}
          />
          {!handoffIssueKey.trim() && (
            <input
              className="input"
              aria-label="Task title"
              placeholder="Task title"
              maxLength={200}
              value={handoffTitle}
              onChange={(e) => setHandoffTitle(e.target.value)}
              required
            />
          )}
          <textarea
            className="input"
            aria-label="Handoff summary"
            placeholder="Selected evidence summary"
            rows={3}
            value={handoffSummary}
            onChange={(e) => setHandoffSummary(e.target.value)}
            required
          />
          <label className="row" style={{ gap: 6, alignItems: "center", fontSize: 12 }}>
            <input type="checkbox" checked={includeFiles} onChange={(e) => setIncludeFiles(e.target.checked)} />
            <span>Include changed files</span>
          </label>
          <div className="row" style={{ gap: 8 }}>
            <ActionButton type="submit" className="btn btn-primary btn-sm" disabled={handoff.isPending}>
              {handoff.isPending ? "Publishing…" : "Publish handoff"}
            </ActionButton>
          </div>
        </form>
      )}

      {showEvents && <TurnEvents userId={userId} workspaceId={workspaceId} sessionId={sessionId} turn={turn} />}

      {showDiff && detailQ.data?.diff && <ChangeList files={diffFiles} loading={detailQ.isLoading} turn={{ status: turn.status, turn: turn.turn }} />}
    </article>
  );
}

export function PrivateCodeSessionView({
  userId,
  workspaceId,
  sessionId,
  initialSession,
}: {
  userId: string | undefined;
  workspaceId: string;
  sessionId: string;
  initialSession?: PrivateSession | null;
}) {
  const [draft, setDraft] = useState("");
  const [location, setLocation] = useState<"cloud" | "local">("cloud");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const sessionQ = usePrivateCodingSession(userId, workspaceId, sessionId, initialSession);
  const readinessQ = usePrivateCloudReadiness(userId, workspaceId, sessionId);
  const turnsQ = usePrivateTurns(userId, workspaceId, sessionId);
  const handoffsQ = usePrivateSessionHandoffs(userId, workspaceId, sessionId);
  const startTurn = useStartPrivateTurn(userId, workspaceId, sessionId);

  if (sessionQ.isLoading && !sessionQ.data) {
    return <Pending text="Loading private session…" loading back={["Back to sessions", () => openCoding("")]} />;
  }

  if (sessionQ.isError || !sessionQ.data) {
    return <Pending text="This private session is unavailable or access was revoked." back={["Back to sessions", () => openCoding("")]} />;
  }

  const session = sessionQ.data;
  const turnsDesc = turnsQ.data ?? [];
  const turns = turnsDesc.slice().reverse();
  const latestTurn = turns.length > 0 ? turns[turns.length - 1] : null;
  const busy = turns.some((t) => isPrivateTurnActive(t.status));

  const handleSend = (event?: FormEvent) => {
    event?.preventDefault();
    const message = draft.trim();
    if (!message || busy || startTurn.isPending) return;
    startTurn.mutate(
      { message, afterRunId: latestTurn?.run_id ?? null, location },
      {
        onSuccess: () => setDraft(""),
      },
    );
  };

  return (
    <div className="conv">
      <SessionHeader>
        <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap", minWidth: 0 }}>
          <span className="cs-title">{session.title || `Repo #${session.github_repo_id}`}</span>
          <span className="badge">Private</span>
          {session.initial_branch && (
            <span className="mono faint" style={{ fontSize: 12 }}>
              {session.initial_branch}
              {session.initial_sha ? `@${session.initial_sha.slice(0, 7)}` : ""}
            </span>
          )}
          <span className="faint" style={{ fontSize: 12 }}>
            {session.approval_mode}
          </span>
          {session.model && (
            <span className="faint" style={{ fontSize: 12 }}>
              {modelName(session.model)}
            </span>
          )}
          {readinessQ.data && <span className="badge green">Cloud ready</span>}
          {readinessQ.isError && <span className="badge amber">Not ready</span>}
          {(handoffsQ.data ?? []).map((h) => (
            <span key={h.handoff_id} className="badge">
              Handed off: {h.destination_issue_key}
            </span>
          ))}
        </div>
        <div className="row" style={{ marginLeft: "auto", gap: 8 }}>
          <ActionButton className="btn btn-ghost btn-sm" onClick={() => openCoding("")}>
            Sessions
          </ActionButton>
        </div>
      </SessionHeader>

      <div className="chat-scroll">
        <div className="chat-col" style={{ gap: 12, padding: "16px 0" }}>
          {turnsQ.isLoading ? (
            <p className="muted">Loading turns…</p>
          ) : turns.length === 0 ? (
            <p className="muted">Send a prompt to start the first private turn.</p>
          ) : (
            turns.map((turn, index) => (
              <PrivateTurnCard
                key={turn.run_id}
                userId={userId}
                workspaceId={workspaceId}
                sessionId={sessionId}
                turn={turn}
                isLatest={index === turns.length - 1}
              />
            ))
          )}
        </div>
      </div>

      <ChatComposer
        onSubmit={handleSend}
        value={draft}
        input={
          <ChatComposerInput
            textareaRef={textareaRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={busy ? "Turn in progress…" : "Describe what to change in this repository…"}
            disabled={busy || startTurn.isPending || session.state === "closed"}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
          />
        }
        sendButton={<ChatSendButton disabled={!draft.trim() || busy || startTurn.isPending || session.state === "closed"} aria-label="Send prompt" />}
        footerActions={
          <select
            className="input"
            aria-label="Execution location"
            value={location}
            onChange={(e) => setLocation(e.target.value as "cloud" | "local")}
            disabled={busy || startTurn.isPending || session.state === "closed"}
            style={{ width: "auto", minWidth: 96, height: 28, fontSize: 12, padding: "0 8px" }}
          >
            <option value="cloud">Cloud</option>
            <option value="local">Local</option>
          </select>
        }
      />
    </div>
  );
}
