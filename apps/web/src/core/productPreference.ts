export type ProductExperience = "code" | "projects";

const KEY_PREFIX = "kunl.productExperience";

function keyFor(userId?: string | null): string {
  return userId ? `${KEY_PREFIX}.${userId}` : KEY_PREFIX;
}

export function getProductPreference(userId?: string | null): ProductExperience {
  try {
    const raw = (userId ? localStorage.getItem(keyFor(userId)) : null) ?? localStorage.getItem(KEY_PREFIX);
    return raw === "code" ? "code" : "projects";
  } catch {
    return "projects";
  }
}

export function setProductPreference(experience: ProductExperience, userId?: string | null): void {
  try {
    if (userId) localStorage.setItem(keyFor(userId), experience);
    localStorage.setItem(KEY_PREFIX, experience);
  } catch {
    /* ignore storage errors */
  }
}

export function defaultWorkspaceHref(slug: string, userId?: string | null): string {
  return getProductPreference(userId) === "code" ? `/w/${slug}/codes` : `/w/${slug}`;
}
