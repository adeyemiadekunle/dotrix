export type Step = "workspace" | "project" | "github";

export const steps: Step[] = ["project", "github"];

export const stepNames: Record<Step, string> = {
  workspace: "Profile",
  project: "Project",
  github: "GitHub",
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
