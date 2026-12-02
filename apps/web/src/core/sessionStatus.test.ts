import { describe, expect, it } from "vitest";

import { chatInitLabel, codeInitLabel } from "./sessionStatus";

describe("sessionStatus", () => {
  it("computes Chat loading and initializing labels", () => {
    expect(chatInitLabel({ loading: true, submitting: false, queued: false, hasRuns: false })).toBe("Loading session…");
    expect(chatInitLabel({ loading: false, submitting: true, queued: false, hasRuns: false })).toBe("Initializing session…");
    expect(chatInitLabel({ loading: false, submitting: false, queued: true, hasRuns: true })).toBe("Initializing session…");
    expect(chatInitLabel({ loading: false, submitting: false, queued: false, hasRuns: true })).toBeNull();
  });

  it("computes Code local and cloud loading/initializing labels", () => {
    expect(codeInitLabel({ loading: true, submitting: false, queued: false, hasTurns: false, location: "local" })).toBe("Loading local session…");
    expect(codeInitLabel({ loading: false, submitting: true, queued: false, hasTurns: false, location: "cloud" })).toBe("Initializing cloud session…");
    expect(codeInitLabel({ loading: false, submitting: false, queued: true, hasTurns: true, location: "local" })).toBe("Initializing local session…");
    expect(codeInitLabel({ loading: false, submitting: false, queued: false, hasTurns: true, location: "cloud" })).toBeNull();
  });
});
