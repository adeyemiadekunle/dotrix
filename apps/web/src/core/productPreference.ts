import { api } from "@/lib/api";

export type ProductExperience = "code" | "projects";

export function defaultWorkspaceHref(slug: string, defaultExperience?: string | null): string {
  return defaultExperience === "code" ? `/w/${slug}/codes` : `/w/${slug}`;
}

export async function saveProductPreference(experience: ProductExperience): Promise<void> {
  try {
    await api.PATCH("/v1/me", { body: { default_experience: experience } });
  } catch {
    /* keep navigation responsive even if offline or demo */
  }
}
