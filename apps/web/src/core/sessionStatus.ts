/** Session initialization and loading labels for Chat and Code (local and cloud). */

export function chatInitLabel({
  loading,
  submitting,
  queued,
  hasRuns,
}: {
  loading: boolean;
  submitting: boolean;
  queued: boolean;
  hasRuns: boolean;
}): string | null {
  if (loading && !hasRuns) return "Loading session…";
  if (submitting && !hasRuns) return "Initializing session…";
  if (queued) return "Initializing session…";
  return null;
}

export function codeInitLabel({
  loading,
  submitting,
  queued,
  hasTurns,
  location,
}: {
  loading: boolean;
  submitting: boolean;
  queued: boolean;
  hasTurns: boolean;
  location: "local" | "cloud" | string | undefined;
}): string | null {
  const scope = location === "local" ? "local" : "cloud";
  if (loading && !hasTurns) return `Loading ${scope} session…`;
  if (submitting && !hasTurns) return `Initializing ${scope} session…`;
  if (queued) return `Initializing ${scope} session…`;
  return null;
}
