import type { Schemas } from "@/lib/api";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Popover, PopoverPopup, PopoverTrigger } from "@dotrix/ui/components/chat/ui/popover";
import { useState } from "react";
import { githubRepositoryName, repoOptionId } from "./repositoryLink";

type Repo = Schemas["RepoOption"];

export function RepositorySearch({
  options,
  query,
  onSearch,
  selected,
  onSelect,
  allowDisconnect = false,
}: {
  options: Repo[];
  query: string;
  onSearch: (query: string) => void;
  selected?: string;
  onSelect: (repo: Repo | null) => void;
  allowDisconnect?: boolean;
}) {
  const needle = (githubRepositoryName(query) ?? query.trim()).toLowerCase();
  const matches = options.filter((repo) => repo.full_name.toLowerCase().includes(needle));
  return (
    <>
      <input
        type="search"
        className="input"
        aria-label="Search repositories"
        placeholder="Search by name or GitHub URL"
        value={query}
        onChange={(event) => onSearch(event.currentTarget.value)}
      />
      <div className="repo-search-results" aria-label="Matching repositories" role="group">
        {allowDisconnect && !needle && (
          <ActionButton className="btn btn-ghost" aria-pressed={selected === ""} onClick={() => onSelect(null)}>
            No repository
          </ActionButton>
        )}
        {matches.map((repo) => (
          <ActionButton key={repoOptionId(repo)} className="btn btn-ghost" aria-pressed={selected === repoOptionId(repo)} onClick={() => onSelect(repo)}>
            {repo.full_name}
            {repo.private ? " (private)" : ""}
          </ActionButton>
        ))}
        {!matches.length && (
          <p className="session-list-empty" role="status">
            No matching repositories.
          </p>
        )}
      </div>
    </>
  );
}

export function SearchableRepositoryPicker({
  label,
  options,
  selected,
  fallbackLabel,
  disabled,
  onSelect,
}: {
  label: string;
  options: Repo[];
  selected: string;
  fallbackLabel?: string;
  disabled: boolean;
  onSelect: (repo: Repo | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const current = options.find((repo) => repoOptionId(repo) === selected);
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) setQuery("");
      }}
    >
      <PopoverTrigger render={<ActionButton className="btn btn-secondary btn-sm" disabled={disabled} aria-label={label} />}>
        {current?.full_name ?? fallbackLabel ?? "No repository"} ▾
      </PopoverTrigger>
      <PopoverPopup className="session-tab-popup" align="end" aria-label={label}>
        <RepositorySearch
          options={options}
          query={query}
          onSearch={setQuery}
          selected={selected}
          allowDisconnect={Boolean(current || fallbackLabel)}
          onSelect={(repo) => {
            setOpen(false);
            if ((repo ? repoOptionId(repo) : "") !== selected || (!repo && Boolean(fallbackLabel))) onSelect(repo);
          }}
        />
      </PopoverPopup>
    </Popover>
  );
}
