// A link is only a local search hint. Never fetch the URL or treat it as an authorization.
export function githubRepositoryName(value: string): string | null {
  const match = /^https:\/\/github\.com\/([a-z\d][a-z\d-]*)\/([a-z\d_.-]+)\/?$/i.exec(value.trim());
  if (!match) return null;
  const [, owner, slug] = match;
  const repo = slug!.replace(/\.git$/i, "");
  return repo && repo !== "." && repo !== ".." ? `${owner}/${repo}` : null;
}

export function repositoryLinkHint(text: string): string | null {
  const names = new Set(
    (text.match(/https:\/\/[^\s<>"')\]]+/gi) ?? [])
      .map((part) => githubRepositoryName(part.replace(/[.,;!?]+$/, ""))?.toLowerCase())
      .filter((name): name is string => Boolean(name)),
  );
  return names.size === 1 ? [...names][0]! : null;
}

export const repoOptionId = (repo: { installation_ref: string; github_repo_id: number }) => `${repo.installation_ref}:${repo.github_repo_id}`;
