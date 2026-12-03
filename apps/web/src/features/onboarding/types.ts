export type Step = "workspace" | "start" | "project" | "github" | "model" | "ready";

export const steps: Step[] = ["start", "project", "github", "model", "ready"];

export const stepNames: Record<Step, string> = {
  workspace: "Profile",
  start: "Starting point",
  project: "Project",
  github: "GitHub",
  model: "AI provider",
  ready: "Ready",
};

export function extractVerifyToken(raw: string): string {
  const trimmed = raw.trim();
  const q = trimmed.indexOf("?");
  if (q >= 0) {
    const token = new URLSearchParams(trimmed.slice(q + 1)).get("token");
    if (token) return token.trim();
  }
  return trimmed;
}
