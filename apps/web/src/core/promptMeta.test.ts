import { describe, expect, it } from "vitest";

import { chatPromptReceipt, codePromptReceipt } from "./promptMeta";

describe("promptMeta", () => {
  it("computes Chat read receipts for queued vs active/completed runs", () => {
    expect(chatPromptReceipt("queued", "Nova")).toEqual({ label: "Queued for Nova", read: false });
    expect(chatPromptReceipt("running", "Nova")).toEqual({ label: "Read by Nova", read: true });
    expect(chatPromptReceipt("completed", "Orion")).toEqual({ label: "Read by Orion", read: true });
    expect(chatPromptReceipt("failed", "Nova", { started: false })).toBeNull();
    expect(chatPromptReceipt("failed", "Nova", { started: true })).toEqual({ label: "Read by Nova", read: true });
    expect(chatPromptReceipt(undefined, "Nova")).toBeNull();
  });

  it("computes Code read receipts for approval/queued/running/completed/rejected turns", () => {
    expect(codePromptReceipt("awaiting_approval")).toEqual({ label: "Waiting for approval", read: false });
    expect(codePromptReceipt("queued")).toEqual({ label: "Queued for Kai", read: false });
    expect(codePromptReceipt("running")).toEqual({ label: "Read by Kai", read: true });
    expect(codePromptReceipt("pr_opened")).toEqual({ label: "Read by Kai", read: true });
    expect(codePromptReceipt("stopped", "Kai", { started: false })).toBeNull();
    expect(codePromptReceipt("stopped", "Kai", { started: true })).toEqual({ label: "Read by Kai", read: true });
    expect(codePromptReceipt("rejected")).toBeNull();
  });
});
