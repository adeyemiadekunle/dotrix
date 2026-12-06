import { ActionButton } from "@dotrix/ui/components/action-button";

import { useKillSwarmMember, useStopThreadSwarm, useThreadSwarm, type SwarmMember } from "@/lib/agent";
import type { Scope } from "@/lib/issues";

import { Ic } from "../../../core/icons";
import { ago } from "../../../core/utils";

function memberStateLabel(state: string): string {
  if (state === "waiting") return "waiting · 0 tokens";
  if (state === "awaiting_approval") return "awaiting approval";
  return state;
}

function memberStateClass(state: string): string {
  return state === "working" ? "pill accent" : "pill";
}

function SwarmMemberRow({ member, canKill, killing, onKill }: { member: SwarmMember; canKill: boolean; killing: boolean; onKill: (name: string) => void }) {
  return (
    <div style={{ marginBottom: 8 }}>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <span className="mono">@{member.name}</span>
        {member.role_kind !== "author" && <span className="pill">{member.role_kind}</span>}
        {member.workspace_status && member.workspace_status !== "shared" && (
          <span className={member.workspace_status === "conflict" ? "pill accent" : "pill"} title={member.slice_branch ?? undefined}>
            {member.workspace_status}
          </span>
        )}
        <span className={memberStateClass(member.state)}>{memberStateLabel(member.state)}</span>
        <span className="sp" />
        {canKill && (
          <ActionButton className="btn btn-xs btn-ghost" disabled={killing} onClick={() => onKill(member.name)}>
            Kill
          </ActionButton>
        )}
      </div>
      {(member.owned_paths ?? []).length > 0 && (
        <div className="row faint" style={{ gap: 6, marginTop: 4, flexWrap: "wrap", fontSize: 12 }}>
          {(member.owned_paths ?? []).map((p) => (
            <span key={p} className="mono">
              {p}
            </span>
          ))}
        </div>
      )}
      {member.last_error && (
        <p className="muted" style={{ margin: "4px 0 0", fontSize: 12 }}>
          {member.last_error}
        </p>
      )}
    </div>
  );
}

/** Swarm roster, wakeup controls, and public board timeline inside the project work panel. */
export function SwarmPanelTab({ scope, threadId, active }: { scope: Scope | undefined; threadId: string | null; active: boolean }) {
  const swarmQuery = useThreadSwarm(scope, threadId, active && Boolean(scope && threadId));
  const stopSwarm = useStopThreadSwarm(scope);
  const killMember = useKillSwarmMember(scope);
  const swarm = swarmQuery.data ?? null;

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
        <p className="muted">Couldn’t load swarm.</p>
        <ActionButton className="btn btn-xs btn-ghost" onClick={() => void swarmQuery.refetch()}>
          Retry
        </ActionButton>
      </div>
    );
  }
  if (!swarm) {
    return (
      <div className="side-panel-body">
        <p className="muted">No swarm in this thread.</p>
      </div>
    );
  }

  const isActiveSwarm = swarm.status === "active";

  return (
    <div className="side-panel-body">
      <div className="row" style={{ gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
        <strong className="grow trunc">{swarm.title || "Swarm"}</strong>
        <span className={isActiveSwarm ? "pill accent" : "pill"}>{swarm.status}</span>
        <span className="faint" style={{ fontSize: 12 }}>
          {swarm.wakeup_count}/{swarm.max_wakeups}
        </span>
        {isActiveSwarm && threadId && (
          <ActionButton className="btn btn-xs btn-ghost" disabled={stopSwarm.isPending} onClick={() => stopSwarm.mutate(threadId)}>
            Stop
          </ActionButton>
        )}
      </div>

      {swarm.stall_notice && (
        <div className="row muted" style={{ gap: 6, marginBottom: 10, fontSize: 12 }} role="status">
          <Ic n="triangle-alert" s={14} />
          <span>{swarm.stall_notice}</span>
        </div>
      )}

      <div style={{ marginBottom: 14 }}>
        <div className="faint" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 6 }}>
          Roster
        </div>
        {swarm.members.map((member) => (
          <SwarmMemberRow
            key={member.name}
            member={member}
            canKill={isActiveSwarm && Boolean(threadId) && member.role_kind !== "coordinator" && member.state !== "killed"}
            killing={killMember.isPending && killMember.variables?.name === member.name}
            onKill={(name) => {
              if (threadId) killMember.mutate({ threadId, name });
            }}
          />
        ))}
      </div>

      <div>
        <div className="faint" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 6 }}>
          Board
        </div>
        {swarm.messages.length === 0 ? (
          <p className="muted">No messages yet.</p>
        ) : (
          swarm.messages.map((msg) => {
            const mentions = (msg.mentions ?? []).map((m) => `@${m}`).join(" ");
            return (
              <div key={msg.id} style={{ marginBottom: 10 }}>
                <div className="row" style={{ gap: 6, marginBottom: 2, flexWrap: "wrap" }}>
                  <span className="mono">@{msg.sender}</span>
                  {mentions && <span className="faint mono">→ {mentions}</span>}
                  {msg.kind !== "message" && <span className="pill">{msg.kind}</span>}
                  <span className="sp" />
                  <span className="faint" style={{ fontSize: 11 }}>
                    {ago(new Date(msg.created_at).getTime())}
                  </span>
                </div>
                <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{msg.body}</p>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
