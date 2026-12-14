import { ActionButton } from "@kunl/ui/components/action-button";
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { APPROVAL_MODES, type ApprovalMode } from "@/lib/agent";
import { useCreatePrivateSession } from "@/lib/privateCoding";
import { defaultApproval } from "../../../core/can";
import { go } from "../../../core/nav";
import { githubRepos } from "../../../data/account";
import { Pending, SessionHeader } from "../../../shared/conversation";
import { openCoding } from "./SessionShared";

export function NewPrivateSession({ userId, workspaceId }: { userId: string | undefined; workspaceId: string }) {
  const reposQ = useQuery({
    queryKey: ["github-repos", userId ?? "", workspaceId],
    queryFn: () => githubRepos(workspaceId),
    enabled: Boolean(userId && workspaceId),
  });
  const repos = reposQ.data ?? [];

  const [selectedRepo, setSelectedRepo] = useState("");
  const [approvalMode, setApprovalMode] = useState<ApprovalMode>(() => defaultApproval());
  const [model, setModel] = useState("");
  const [title, setTitle] = useState("");

  const create = useCreatePrivateSession(userId, workspaceId);
  const activeRepoValue = selectedRepo || (repos[0] ? `${repos[0].installation_ref}:${repos[0].github_repo_id}` : "");

  if (reposQ.isLoading) {
    return <Pending text="Loading repositories…" loading back={["Back to sessions", () => openCoding("")]} />;
  }

  if (reposQ.isError) {
    return <Pending text="Couldn't load workspace repositories." onRetry={() => void reposQ.refetch()} back={["Back to sessions", () => openCoding("")]} />;
  }

  if (repos.length === 0) {
    return (
      <div className="conv">
        <SessionHeader>
          <span className="cs-title">New private session</span>
        </SessionHeader>
        <div className="chat-scroll" style={{ display: "flex" }}>
          <div className="chat-pending">
            <span>Connect a GitHub repository to start a private coding session.</span>
            <ActionButton className="btn btn-primary btn-sm" onClick={() => go("settings", {}, { search: "tab=integrations" })}>
              Connect GitHub
            </ActionButton>
            <ActionButton className="btn btn-ghost btn-sm" onClick={() => openCoding("")}>
              Cancel
            </ActionButton>
          </div>
        </div>
      </div>
    );
  }

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const match = repos.find((r) => `${r.installation_ref}:${r.github_repo_id}` === activeRepoValue);
    if (!match || create.isPending) return;
    create.mutate(
      {
        installation_ref: match.installation_ref,
        github_repo_id: match.github_repo_id,
        approval_mode: approvalMode,
        model: model.trim() || null,
        title: title.trim() || null,
      },
      {
        onSuccess: (created) => {
          openCoding(`private=${encodeURIComponent(created.session_id)}`);
        },
      },
    );
  };

  return (
    <div className="conv">
      <SessionHeader>
        <span className="cs-title">New private session</span>
        <div className="row" style={{ marginLeft: "auto", gap: 8 }}>
          <ActionButton className="btn btn-ghost btn-sm" onClick={() => openCoding("")}>
            Cancel
          </ActionButton>
        </div>
      </SessionHeader>
      <div className="chat-scroll">
        <form className="chat-col" onSubmit={handleSubmit} style={{ maxWidth: 520, gap: 16, padding: "24px 0" }}>
          <label className="field">
            <span className="field-label">Repository</span>
            <select className="input" aria-label="Repository" value={activeRepoValue} onChange={(e) => setSelectedRepo(e.target.value)}>
              {repos.map((r) => (
                <option key={`${r.installation_ref}:${r.github_repo_id}`} value={`${r.installation_ref}:${r.github_repo_id}`}>
                  {r.full_name}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span className="field-label">Approval mode</span>
            <select className="input" aria-label="Approval mode" value={approvalMode} onChange={(e) => setApprovalMode(e.target.value as ApprovalMode)}>
              {APPROVAL_MODES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span className="field-label">Model (optional)</span>
            <input className="input" aria-label="Model" placeholder="Workspace default" value={model} onChange={(e) => setModel(e.target.value)} />
          </label>

          <label className="field">
            <span className="field-label">Title (optional)</span>
            <input
              className="input"
              aria-label="Session title"
              placeholder="Session title (optional)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>

          <div className="row" style={{ gap: 8 }}>
            <ActionButton type="submit" className="btn btn-primary" disabled={!activeRepoValue || create.isPending}>
              {create.isPending ? "Starting…" : "Start private session"}
            </ActionButton>
            <ActionButton type="button" className="btn btn-ghost" onClick={() => openCoding("")}>
              Cancel
            </ActionButton>
          </div>
        </form>
      </div>
    </div>
  );
}
