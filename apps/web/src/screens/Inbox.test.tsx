// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

const members = [{ id: "m1", name: "Alex", email: "alex@example.com", role: "Owner", c: "#5A67D8", status: "active" }];

vi.mock("../data/store", () => ({
  D: () => ({ members, threads: [], notifs: [], coding: [] }),
  S: { ui: { inboxCat: "all", inboxUnread: false, inboxSel: null } },
  commentsOf: () => [],
  mutate: vi.fn(),
  pColor: () => "#5A67D8",
  proj: () => null,
  render: vi.fn(),
  task: () => null,
  toolName: (x: string) => x,
  who: (id: string | null | undefined) => (id === "m1" ? members[0] : id === "coding-agent" ? { id, name: "Kai" } : null),
}));

import { PROJECT_STARTS } from "../core/projectSetup";
import type { Notif } from "../data/types";
import { cleanNotifText, notifActorName } from "./Inbox";

describe("Inbox & project setup Agent cleanup", () => {
  it("strips generated /dotrix/ knowledge paths while preserving URLs, filesystem paths, and collapsing stray spaces", () => {
    expect(cleanNotifText("Path: /dotrix/decisions/ADR-001.md")).toBe("Path: decisions/ADR-001.md");
    expect(cleanNotifText("/dotrix/vision.md")).toBe("vision.md");
    expect(cleanNotifText("See https://github.com/acme/dotrix/issues/42 for context")).toBe("See https://github.com/acme/dotrix/issues/42 for context");
    expect(cleanNotifText("Edited /workspace/dotrix/src/main.ts")).toBe("Edited /workspace/dotrix/src/main.ts");
    expect(cleanNotifText("Kai's private draft for no Knowledge  is ready")).toBe("Kai's private draft for no Knowledge is ready");
  });

  it("normalizes non-member agent actors to Agent when Agent mode is enabled", () => {
    const codingNotif = { id: "n1", type: "approval", by: "coding-agent", text: "needs approval", at: 0, read: false } as Notif;
    const personNotif = { id: "n2", type: "mention", by: "m1", text: "mentioned you", at: 0, read: false } as Notif;
    expect(notifActorName(codingNotif, true)).toBe("Agent");
    expect(notifActorName(codingNotif, false)).toBe("Kai");
    expect(notifActorName(personNotif, true)).toBe("Alex");
  });

  it("avoids legacy persona wording in PROJECT_STARTS", () => {
    expect(PROJECT_STARTS[0].description).toBe("Turn a rough idea into a plan and tasks. No repository needed.");
  });
});
