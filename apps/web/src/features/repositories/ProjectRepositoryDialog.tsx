import type { Schemas } from "@/lib/api";
import { ActionButton } from "@kunl/ui/components/action-button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@kunl/ui/components/dialog";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { githubRepos, githubStatus, installGitHub, repoConnected } from "../../data/account";
import { D, proj, render } from "../../data/store";
import type { Project } from "../../data/types";
import { toast } from "../../ui/toast";
import { RepositorySearch } from "./RepositorySearch";
import { repoOptionId } from "./repositoryLink";

export function ProjectRepositoryDialog({ project, workspaceId, hint, onClose }: { project: Project; workspaceId: string; hint: string; onClose: () => void }) {
  const [query, setQuery] = useState(hint);
  const [selection, setSelection] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const viewer = D().me;
  const status = useQuery({ queryKey: ["project-repo-status", workspaceId, viewer], queryFn: () => githubStatus(workspaceId) });
  const repos = useQuery({
    queryKey: ["project-repo-options", workspaceId, viewer],
    queryFn: () => githubRepos(workspaceId),
    enabled: Boolean(status.data?.configured && status.data.installations.some((installation) => !installation.suspended)),
  });
  const options = (repos.data ?? []).filter((repo) => !repo.project_key || repo.project_key === project.key);
  const selected = options.find((repo) =>
    selection ? repoOptionId(repo) === selection : query === hint && Boolean(hint) && repo.full_name.toLowerCase() === hint,
  );
  const unchanged = selected?.project_key === project.key;
  const connect = async (repo: Schemas["RepoOption"]) => {
    if (busy || unchanged) return;
    setBusy(true);
    setError("");
    try {
      const result = await repoConnected(project.id, repo, workspaceId);
      const cached = proj(project.id);
      if (cached && result) {
        cached.repo = result.html_url;
        render();
      }
      toast(`Connected ${repo.full_name} to ${project.name}`);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The repository could not be connected.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && !busy && onClose()}>
      <DialogContent showCloseButton={!busy}>
        <DialogHeader>
          <DialogTitle>Connect repository</DialogTitle>
          <DialogDescription>Choose a GitHub repository for {project.name}. Connecting enables code access for this project.</DialogDescription>
        </DialogHeader>
        {project.repo && <p className="faint">Current repository: {project.repo}</p>}
        {status.isPending ? (
          <p role="status">Checking GitHub setup…</p>
        ) : status.isError ? (
          <p role="alert">
            Couldn’t check GitHub setup.{" "}
            <button type="button" className="link" onClick={() => void status.refetch()}>
              Retry
            </button>
          </p>
        ) : !status.data.configured ? (
          <p role="status">The GitHub App isn’t set up on this server.</p>
        ) : !status.data.installations.some((installation) => !installation.suspended) ? (
          <div>
            <p>Connect a GitHub account to this workspace first.</p>
            {status.data.install_url && (
              <ActionButton
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  const next = new URL(location.href);
                  next.searchParams.set("repository", "1");
                  installGitHub(status.data, workspaceId, next.pathname + next.search);
                }}
              >
                Add GitHub account
              </ActionButton>
            )}
          </div>
        ) : repos.isPending ? (
          <p role="status">Loading repositories…</p>
        ) : repos.isError ? (
          <p role="alert">
            Couldn’t load repositories.{" "}
            <button type="button" className="link" onClick={() => void repos.refetch()}>
              Retry
            </button>
          </p>
        ) : (
          <>
            <RepositorySearch
              options={options}
              query={query}
              onSearch={(next) => {
                setQuery(next);
                setSelection(undefined);
              }}
              selected={selected && repoOptionId(selected)}
              onSelect={(repo) => setSelection(repo ? repoOptionId(repo) : undefined)}
            />
            {!selected && hint && query === hint && (
              <p className="faint">If this repo is yours, check that the GitHub App can access it and that it isn’t already connected to another project.</p>
            )}
          </>
        )}
        {selected && (
          <p role="status">
            {unchanged ? "Already connected: " : "Selected: "}
            <strong>{selected.full_name}</strong>
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <DialogFooter>
          <DialogClose asChild>
            <button type="button" className="btn btn-secondary" disabled={busy}>
              Cancel
            </button>
          </DialogClose>
          <ActionButton className="btn btn-primary" disabled={busy || !selected || unchanged} onClick={() => selected && void connect(selected)}>
            {busy ? "Connecting…" : project.repo ? "Replace repository" : "Connect to project"}
          </ActionButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
