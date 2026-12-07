import { ActionButton } from "@dotrix/ui/components/action-button";

import { isActive, modelName, useThread } from "@/lib/agent";
import type { Scope } from "@/lib/issues";
import { isSwarmActive, useKillSwarmMember, useStopSwarm, useThreadSwarm, type SwarmMember } from "@/lib/swarm";

import { Ic } from "../../../core/icons";
import { ago } from "../../../core/utils";

function memberStateLabel(state: string): string {
  if (state === "waiting") return "waiting · 0 tokens";
  if (state === "awaiting_approval") return "awaiting approval";
  return state;
}

function SwarmMemberCard({ member, canKill, killing, onKill }: { member: SwarmMember; canKill: boolean; killing: boolean; onKill: (name: string) => void }) {
  return (
    <article className="swarm-member">
      <div className="row swarm-member-top">
        <span className="mono swarm-member-name">@{member.name}</span>
        <span className="pill">{member.role_kind}</span>
        <span className="faint swarm-member-model">{modelName(member.model)}</span>
        <span className="sp" />
        <span className="pill swarm-state" data-state={member.state}>
          {memberStateLabel(member.state)}
        </span>
        {canKill && (
          <ActionButton
            className="btn btn-xs btn-ghost swarm-kill-btn"
            aria-label={`Kill @${member.name}`}
            disabled={killing}
            onClick={() => onKill(member.name)}
          >
            {killing ? "Killing…" : "Kill"}
          </ActionButton>
        )}
      </div>
      {member.owned_paths && member.owned_paths.length > 0 && (
        <div className="row swarm-paths">
          {member.owned_paths.map((path) => (
            <code key={path} className="mono swarm-path-chip">
              {path}
            </code>
          ))}
        </div>
      )}
      {member.last_error ? (
        <p className="swarm-member-error">{member.last_error}</p>
      ) : member.last_summary ? (
        <p className="muted swarm-member-summary">{member.last_summary}</p>
      ) : null}
    </article>
  );
}

/** Right-dock Swarm panel showing thread coordinator/worker roster (`waiting · 0 tokens`) and public message board. */
export function SwarmPane({ scope, threadId, active }: { scope: Scope | undefined; threadId: string | null; active: boolean }) {
  const thread = useThread(active && scope ? scope : undefined, threadId);
  const threadBusy = (thread.data ?? []).some(isActive);
  const swarmQuery = useThreadSwarm(scope, threadId, active && Boolean(scope && threadId), threadBusy);
  const stopSwarm = useStopSwarm(scope, threadId);
  const killMember = useKillSwarmMember(scope, threadId);
  const swarm = swarmQuery.data;

  if (!scope || !threadId) {
    return (
      <div className="side-panel-body">
        <p className="muted">No swarm in this chat.</p>
      </div>
    );
  }
  if (swarmQuery.isLoading && !swarm) {
    return (
      <div className="side-panel-body">
        <p className="muted">Loading swarm…</p>
      </div>
    );
  }
  if (swarmQuery.isError && !swarm) {
    return (
      <div className="side-panel-body">
        <p className="muted">
          Couldn’t load swarm.{" "}
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void swarmQuery.refetch()}>
            Try again
          </button>
        </p>
      </div>
    );
  }
  if (!swarm) {
    return (
      <div className="side-panel-body">
        <p className="muted">No swarm in this chat.</p>
      </div>
    );
  }

  const activeSwarm = isSwarmActive(swarm);

  return (
    <div className="side-panel-body swarm-pane">
      <div className="swarm-head">
        <div className="row swarm-head-row">
          <strong className="trunc grow">{swarm.title}</strong>
          <span className="pill swarm-state" data-state={swarm.status}>
            {swarm.status}
          </span>
          <span className="pill">
            {swarm.wakeup_count}/{swarm.max_wakeups} wakeups
          </span>
          {activeSwarm && (
            <ActionButton
              className="btn btn-xs btn-ghost swarm-stop-btn"
              aria-label="Stop swarm"
              disabled={stopSwarm.isPending}
              onClick={() => stopSwarm.mutate()}
            >
              {stopSwarm.isPending ? "Stopping…" : "Stop swarm"}
            </ActionButton>
          )}
        </div>
        {swarm.stall_notice && (
          <div className="row swarm-stall" role="status">
            <Ic n="triangle-alert" s={13} />
            <span>{swarm.stall_notice}</span>
          </div>
        )}
      </div>

      <section className="swarm-section" aria-label="Swarm roster">
        <div className="swarm-section-title">Roster ({swarm.members.length})</div>
        <div className="swarm-roster">
          {swarm.members.map((member) => (
            <SwarmMemberCard
              key={member.name}
              member={member}
              canKill={activeSwarm && member.role_kind !== "coordinator" && member.state !== "killed"}
              killing={killMember.isPending && killMember.variables === member.name}
              onKill={(name) => killMember.mutate(name)}
            />
          ))}
        </div>
      </section>

      <section className="swarm-section" aria-label="Swarm board">
        <div className="swarm-section-title">Board ({swarm.messages.length})</div>
        {swarm.messages.length === 0 ? (
          <p className="muted">No board messages yet.</p>
        ) : (
          <div className="swarm-board">
            {swarm.messages.map((msg) => (
              <article key={msg.id} className="swarm-msg">
                <div className="row swarm-msg-head">
                  <span className="faint mono">#{msg.seq}</span>
                  <span className="mono swarm-msg-sender">@{msg.sender}</span>
                  {(msg.mentions ?? []).map((mention) => (
                    <span key={mention} className="pill mono">
                      @{mention}
                    </span>
                  ))}
                  {msg.kind !== "message" && <span className="pill">{msg.kind}</span>}
                  <span className="sp" />
                  <time className="faint" dateTime={msg.created_at} title={new Date(msg.created_at).toLocaleString()}>
                    {ago(new Date(msg.created_at).getTime())}
                  </time>
                </div>
                <div className="swarm-msg-body">{msg.body}</div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
