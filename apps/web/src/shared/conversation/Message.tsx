import { Markdown } from "@/components/markdown";
import type { Run } from "@/lib/agent";
import { useLiveAllTasks, useLiveKnowledgeFiles } from "@/lib/workspace-data";
import { ActionButton } from "@kunl/ui/components/action-button";
import { ChatMessage } from "@kunl/ui/components/chat/chat-message";
import { ChatTranscriptReply } from "@kunl/ui/components/chat/chat-transcript-reply";
import type { ReactNode } from "react";

import { openTask } from "../../core/actions";
import { Ic } from "../../core/icons";
import { CODING_AGENT, CODING_TOOLS } from "../../core/team";
import { ago } from "../../core/utils";
import { useAgents } from "../../data/lists";
import { isLive, live } from "../../data/live";
import { D, me, proj, who } from "../../data/store";
import { openDocument } from "../../screens/Knowledge";
import { Face } from "../../ui/face";
import { Av } from "../../ui/helpers";
import { toast } from "../../ui/toast";
import { ChainOfThought, Citation, ContextUsage, Sources, type Usage } from "./AgentTrace";
import type { PromptReceipt } from "./promptMeta";

const agentName = (h: string) =>
  CODING_TOOLS.some((tool) => tool.id === h || tool.id === `agent:${h}`) ? CODING_AGENT.name : (D().agents.find((a) => a.handle === h)?.name ?? h);

export function copyText(text: string) {
  void navigator.clipboard
    ?.writeText(text)
    .then(() => toast("Copied"))
    .catch(() => toast("It couldn't be copied"));
}

export interface Msg {
  id: string;
  role: "user" | "agent";
  by: string; // member id, or agent handle
  at: number;
  text: string; // Markdown
  activity?: string[];
  tokens?: number;
}

/** Issue keys a reply names, and documents it read: chips that open them. */
function refsOf(
  projectId: string | null,
  text: string,
  activity: string[] = [],
  liveTasks?: { key: string }[],
  liveDocs?: { path: string }[],
): { tasks: string[]; docs: string[] } {
  const tasks = [...new Set(text.match(/\b[A-Z]{2,6}-\d+\b/g) ?? [])].filter((k) => (liveTasks ?? D().tasks).some((t) => t.key === k)).slice(0, 4);
  const docs = projectId
    ? [...new Set(activity.flatMap((a) => a.match(/[\w./-]+\.md\b/g) ?? []))]
        .map(
          (n) =>
            (liveDocs ?? D().knowledge).find(
              (f: { path: string; project?: string }) => (f.project === undefined || f.project === projectId) && (f.path === n || f.path.endsWith(`/${n}`)),
            )?.path,
        )
        .filter((x): x is string => Boolean(x))
        .slice(0, 4)
    : [];
  return { tasks, docs };
}

export function ProjectReplyAuthor({ name, role, color, working = false }: { name: string; role?: string; color?: string; working?: boolean }) {
  return (
    <div className="who project-reply-author">
      <span className="project-reply-avatar" aria-hidden="true">
        <Face c={color ?? "#57544E"} size={20} mood={working ? "working" : "idle"} />
      </span>
      <b>{name}</b>
      {role && <span className="role">{role}</span>}
    </div>
  );
}

export function Message({
  m,
  projectId,
  tag,
  receipt,
  sources,
  usage,
  codeLayout = false,
  hideRole = false,
  oneAgent = false,
  beforeBody,
  footerActions,
  children,
}: {
  m: Msg;
  projectId: string | null;
  tag?: string;
  receipt?: PromptReceipt | null;
  /** The pages a reply read (S1, S2, …): its "[S1]" become inline citations, and they're listed under it. */
  sources?: Run["sources"];
  /** A reply's tokens, shown to whoever asked for it (and owners and admins). */
  usage?: Usage & { mine: boolean };
  codeLayout?: boolean;
  hideRole?: boolean;
  oneAgent?: boolean;
  beforeBody?: ReactNode;
  footerActions?: ReactNode;
  children?: ReactNode;
}) {
  const w = who(m.by);
  const { items: agents } = useAgents();
  const agent = m.role === "agent" ? agents.find((a) => a.handle === m.by) : null;
  const liveTasks = useLiveAllTasks(live.ws?.id, isLive());
  const liveDocs = useLiveKnowledgeFiles(isLive() && live.ws && projectId ? { workspaceId: live.ws.id, projectId } : undefined, isLive() && m.role === "agent");
  const refs =
    m.role === "agent" ? refsOf(projectId, m.text, m.activity, isLive() ? liveTasks : undefined, isLive() ? liveDocs : undefined) : { tasks: [], docs: [] };
  const p = proj(projectId ?? "");
  const admin = me()?.role === "Owner" || me()?.role === "Admin";
  if (m.role === "user")
    return (
      <>
        <ChatMessage
          data-sender="user"
          side="outgoing"
          className="chat-msg dotrix-message"
          footer={
            <div className="chat-ask-meta">
              {!codeLayout && tag && <span className="badge">{tag}</span>}
              {m.by !== D().me && <span>{w?.name ?? "Someone"} ·</span>}
              <time>{ago(m.at)}</time>
              {receipt && (
                <span className="row" style={{ gap: 3 }} role="img" aria-label={receipt.label} title={receipt.label}>
                  <Ic n={receipt.read ? "check-check" : "clock"} s={12} />
                  {!codeLayout && receipt.label}
                </span>
              )}
              <ActionButton
                className="ibtn ibtn-xs"
                onClick={() => copyText(m.text)}
                aria-label={m.by === D().me ? "Copy prompt" : "Copy message"}
                data-tip="Copy prompt"
              >
                <Ic n="copy" s={13} />
              </ActionButton>
              <Av id={m.by} cls="sm" tip={false} />
            </div>
          }
        >
          {m.text}
        </ChatMessage>
        {children}
      </>
    );
  const displayName = oneAgent ? "Nova" : (agent?.name ?? agentName(m.by));
  const displayColor = oneAgent ? undefined : agent?.c;
  return (
    <ChatTranscriptReply
      data-sender="assistant"
      className={codeLayout ? "chat-msg dotrix-message project-reply" : "chat-msg dotrix-message"}
      avatar={codeLayout ? undefined : <Face c={displayColor ?? "#57544E"} size={24} mood="idle" />}
      author={
        codeLayout ? (
          oneAgent ? undefined : (
            <ProjectReplyAuthor name={displayName} role={hideRole ? undefined : agent?.role} color={displayColor} />
          )
        ) : (
          <div className="who">
            <b>{displayName}</b>
            {!hideRole && agent && <span className="role">{agent.role}</span>}
            <time>{ago(m.at)}</time>
            {tag && <span className="badge">{tag}</span>}
            {usage && (usage.mine || admin) ? (
              <ContextUsage usage={usage} />
            ) : m.tokens && admin ? (
              <span className="faint">{(m.tokens / 1000).toFixed(1)}k tokens</span>
            ) : null}
          </div>
        )
      }
      beforeBody={
        m.activity?.length || beforeBody ? (
          <>
            {m.activity?.length ? <ChainOfThought steps={m.activity} /> : null}
            {beforeBody}
          </>
        ) : undefined
      }
      bubbleProps={{ className: codeLayout ? "md kt-markdown project-code-reply" : "md" }}
      body={
        m.text ? (
          <Markdown
            cite={
              sources?.length
                ? (label) => {
                    const source = sources.find((x) => x.label === label);
                    return source ? <Citation source={source} /> : undefined;
                  }
                : undefined
            }
          >
            {m.text}
          </Markdown>
        ) : undefined
      }
    >
      {m.role === "agent" && sources?.length ? <Sources sources={sources} /> : null}
      {(refs.tasks.length > 0 || refs.docs.length > 0) && (
        <div className="chat-refs">
          {refs.tasks.map((k) => (
            <button key={k} className="ref" onClick={() => openTask(isLive() ? k : D().tasks.find((t) => t.key === k)!.id)}>
              <Ic n="square-check" s={12} />
              {k}
            </button>
          ))}
          {p &&
            refs.docs.map((d) => (
              <button key={d} className="ref" onClick={() => openDocument(p, d)}>
                <Ic n="file-text" s={12} />
                {d}
              </button>
            ))}
        </div>
      )}
      {children}
      {codeLayout && m.text && (
        <div className="kt-actions">
          <ActionButton className="ibtn ibtn-xs" onClick={() => copyText(m.text)} aria-label="Copy reply" data-tip="Copy">
            <Ic n="copy" s={13} />
          </ActionButton>
          {footerActions}
          <time>{ago(m.at)}</time>
          {usage && (usage.mine || admin) && <ContextUsage usage={usage} />}
        </div>
      )}
    </ChatTranscriptReply>
  );
}
