// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getMock = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    GET: (...args: unknown[]) => getMock(...args),
    POST: vi.fn(),
  },
  unwrap: async <T,>(promise: Promise<{ data?: T; error?: unknown }>) => {
    const res = await promise;
    if (res.error) throw res.error;
    return res.data as T;
  },
  errorMessage: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

vi.mock("../../../ui/toast", () => ({ toast: vi.fn() }));

import { privateCodingKeys, privateSessionHref, usePrivateTurnEvents } from "@/lib/privateCoding";

describe("privateCoding", () => {
  beforeEach(() => {
    getMock.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("scopes cache keys by userId and workspaceId", () => {
    const k1 = privateCodingKeys.sessions("user-a", "ws-1");
    const k2 = privateCodingKeys.sessions("user-b", "ws-1");
    const k3 = privateCodingKeys.sessions("user-a", "ws-2");
    expect(k1).not.toEqual(k2);
    expect(k1).not.toEqual(k3);
    expect(privateCodingKeys.turn("u1", "w1", "s1", "r1")).toEqual(["private-coding", "turn", "u1", "w1", "s1", "r1"]);
  });

  it("builds private session URLs", () => {
    expect(privateSessionHref("acme", "sess-1")).toBe("/w/acme/codes?private=sess-1");
  });

  it("replays cursor-paged events and drops late frames after scope switch", async () => {
    let resolveSlow!: (v: unknown) => void;
    const slowPromise = new Promise((r) => {
      resolveSlow = r;
    });

    getMock
      .mockImplementationOnce(() =>
        Promise.resolve({
          data: {
            events: [
              { seq: 0, at: "2026-12-14T00:00:00Z", kind: "step", text: "Starting" },
              { seq: 1, at: "2026-12-14T00:00:01Z", kind: "tool", text: "Read README.md" },
            ],
            next: 1,
          },
        }),
      )
      .mockImplementationOnce(() =>
        Promise.resolve({
          data: {
            events: [
              { seq: 1, at: "2026-12-14T00:00:01Z", kind: "tool", text: "Read README.md" },
              { seq: 2, at: "2026-12-14T00:00:02Z", kind: "text", text: "Done" },
            ],
            next: null,
          },
        }),
      )
      .mockImplementationOnce(() => slowPromise)
      .mockImplementationOnce(() =>
        Promise.resolve({
          data: {
            events: [{ seq: 0, at: "2026-12-14T00:00:03Z", kind: "step", text: "New user session" }],
            next: null,
          },
        }),
      );

    function Harness({ userId, sessionId }: { userId: string; sessionId: string }) {
      const { events } = usePrivateTurnEvents(userId, "ws-1", sessionId, "run-1", false);
      return <div data-events={JSON.stringify(events.map((e) => `${e.seq}:${e.text}`))} />;
    }

    const host = document.createElement("div");
    const root = createRoot(host);

    await act(async () => {
      root.render(<Harness userId="user-a" sessionId="sess-1" />);
    });
    await act(async () => {
      await Promise.resolve();
    });

    const first = JSON.parse(host.firstElementChild?.getAttribute("data-events") ?? "[]");
    expect(first).toEqual(["0:Starting", "1:Read README.md", "2:Done"]);

    // Switch to sess-2 (slow), then immediately switch userId to user-b before slow resolves.
    await act(async () => {
      root.render(<Harness userId="user-a" sessionId="sess-2" />);
    });
    await act(async () => {
      root.render(<Harness userId="user-b" sessionId="sess-2" />);
    });
    await act(async () => {
      resolveSlow({
        data: {
          events: [{ seq: 99, at: "2026-12-14T00:00:04Z", kind: "error", text: "LEAKED" }],
          next: null,
        },
      });
      await Promise.resolve();
    });

    const afterSwitch = JSON.parse(host.firstElementChild?.getAttribute("data-events") ?? "[]");
    expect(afterSwitch).toEqual(["0:New user session"]);
    expect(afterSwitch).not.toContain("99:LEAKED");

    act(() => root.unmount());
  });

  it("clears a transient polling error on a subsequent empty successful response", async () => {
    vi.useFakeTimers();
    getMock.mockRejectedValueOnce(new Error("Temporary network error")).mockResolvedValueOnce({ data: { events: [], next: null } });

    function Harness() {
      const { error } = usePrivateTurnEvents("u1", "ws-1", "sess-1", "run-1", true);
      return <div data-error={error ?? ""} />;
    }

    const host = document.createElement("div");
    const root = createRoot(host);

    await act(async () => {
      root.render(<Harness />);
    });
    expect(host.firstElementChild?.getAttribute("data-error")).toBe("Temporary network error");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(host.firstElementChild?.getAttribute("data-error")).toBe("");

    act(() => root.unmount());
  });

  it("continues replaying remaining pages beyond 10 pages for inactive turns", async () => {
    vi.useFakeTimers();
    for (let i = 0; i < 11; i += 1) {
      getMock.mockResolvedValueOnce({
        data: {
          events: [{ seq: i, at: "2026-12-14T00:00:00Z", kind: "step", text: `Ev ${i}` }],
          next: i < 10 ? i : null,
        },
      });
    }

    function Harness() {
      const { events } = usePrivateTurnEvents("u1", "ws-1", "sess-1", "run-1", false);
      return <div data-count={String(events.length)} />;
    }

    const host = document.createElement("div");
    const root = createRoot(host);

    await act(async () => {
      root.render(<Harness />);
    });
    expect(host.firstElementChild?.getAttribute("data-count")).toBe("10");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(host.firstElementChild?.getAttribute("data-count")).toBe("11");

    act(() => root.unmount());
  });
});
