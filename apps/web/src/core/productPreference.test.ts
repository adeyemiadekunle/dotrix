import { beforeEach, describe, expect, it, vi } from "vitest";

const patchMock = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    PATCH: (...args: unknown[]) => patchMock(...args),
  },
}));

import { defaultWorkspaceHref, saveProductPreference } from "./productPreference";

describe("productPreference", () => {
  beforeEach(() => {
    patchMock.mockReset();
  });

  it("defaults to /w/{slug} unless default_experience is code", () => {
    expect(defaultWorkspaceHref("acme")).toBe("/w/acme");
    expect(defaultWorkspaceHref("acme", null)).toBe("/w/acme");
    expect(defaultWorkspaceHref("acme", "projects")).toBe("/w/acme");
    expect(defaultWorkspaceHref("acme", "code")).toBe("/w/acme/codes");
  });

  it("persists default_experience via PATCH /v1/me and ignores failures", async () => {
    patchMock.mockResolvedValueOnce({ data: { default_experience: "code" } });
    await saveProductPreference("code");
    expect(patchMock).toHaveBeenCalledWith("/v1/me", { body: { default_experience: "code" } });

    patchMock.mockRejectedValueOnce(new Error("offline"));
    await expect(saveProductPreference("projects")).resolves.toBeUndefined();
  });
});
