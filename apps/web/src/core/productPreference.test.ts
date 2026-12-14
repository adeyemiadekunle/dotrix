// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";

import { defaultWorkspaceHref, getProductPreference, setProductPreference } from "./productPreference";

describe("productPreference", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("defaults to projects when unset", () => {
    expect(getProductPreference("u1")).toBe("projects");
    expect(defaultWorkspaceHref("acme", "u1")).toBe("/w/acme");
  });

  it("persists per-user preference and routes to /codes when set to code", () => {
    setProductPreference("code", "user-a");
    expect(getProductPreference("user-a")).toBe("code");
    expect(defaultWorkspaceHref("acme", "user-a")).toBe("/w/acme/codes");

    setProductPreference("projects", "user-b");
    expect(getProductPreference("user-b")).toBe("projects");
    expect(getProductPreference("user-a")).toBe("code");
  });

  it("falls back safely when localStorage throws", () => {
    const orig = Storage.prototype.getItem;
    Storage.prototype.getItem = () => {
      throw new Error("blocked");
    };
    try {
      expect(getProductPreference("u1")).toBe("projects");
      expect(defaultWorkspaceHref("acme", "u1")).toBe("/w/acme");
    } finally {
      Storage.prototype.getItem = orig;
    }
  });
});
