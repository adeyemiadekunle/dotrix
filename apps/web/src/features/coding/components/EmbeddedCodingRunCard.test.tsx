import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import type { CodingRun, CodingSession } from "@/lib/coding";
import { EmbeddedCodingRunCard } from "./EmbeddedCodingRunCard";

const decideMutate = vi.fn();
const stopMutate = vi.fn();

vi.mock("@/components/markdown", () => ({ Markdown: ({ children }: { children: string }) => <div>{children}</div> }));
vi.mock("@/lib/coding", () => ({
  isActive: (run: { status: string }) => ["awaiting_approval", "queued", "running", "changes_ready"].includes(run.status),
  statusLabel: (run: { status: string }) => (run.status === "changes_ready" ? "Changes ready" : run.status),
  useCodingSession: () => ({
    data: [
      {
        id: "run-1",
        turn: 1,
        status: "changes_ready",
        location: "cloud",
        note: "Fix flaky checkout test",
        summary: "Updated async wait cleanly.",
        error: null,
        files_changed: [{ path: "src/checkout.ts", added: 8, removed: 2 }],
        can_decide: true,
        can_stop: false,
        can_recover: false,
        can_revert: false,
        events: [],
      } as unknown as CodingRun,
    ],
    isLoading: false,
    isError: false,
  }),
  useCodingSessionStream: () => "live",
  useCodingLive: () => ({}),
  useCodingDiff: () => ({ data: { diff: "" }, isLoading: false, isError: false, refetch: vi.fn() }),
  useDecideCoding: () => ({ mutate: decideMutate, isPending: false }),
  useStopCoding: () => ({ mutate: stopMutate, isPending: false }),
  useRecoverCoding: () => ({ mutate: vi.fn(), isPending: false }),
  useRevertCoding: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock("../../../core/nav", () => ({
  go: vi.fn(),
  useRoute: () => ({
    route: "project",
    params: { id: "UNI", tab: "conversation" },
    search: new URLSearchParams("coding=sess-1&cpanel=changes"),
  }),
}));

vi.mock("../../../data/live", () => ({
  live: { ws: { id: "ws-1", permissions: ["agents:code", "agents:approve"] } },
  isLive: () => true,
}));

vi.mock("./TurnViews", () => ({
  ChangesView: () => <div data-testid="inline-changes">Changes body</div>,
  TerminalView: () => <div data-testid="inline-terminal">Terminal body</div>,
  FilesView: () => <div data-testid="inline-files">Files body</div>,
}));

it("renders inline approval actions, inspection tabs, and URL-persisted Changes panel when opted in", () => {
  const cs = {
    session_id: "sess-1",
    project_id: "proj-1",
    issue_key: "UNI-12",
    title: "Fix flaky test",
    status: "changes_ready",
    turns: 1,
    branch: "kai/uni-12",
    pr_number: 42,
    pr_url: "https://github.com/example/repo/pull/42",
    updated_at: new Date().toISOString(),
  } as unknown as CodingSession;

  const html = renderToStaticMarkup(<EmbeddedCodingRunCard cs={cs} syncUrl allowInspect />);

  expect(html).toContain("UNI-12");
  expect(html).toContain("kai/uni-12");
  expect(html).toContain("PR #42");
  expect(html).toContain("Discard changes");
  expect(html).toContain("Accept and push");
  expect(html).toContain("Changes");
  expect(html).toContain("Terminal");
  expect(html).toContain("Files");
  expect(html).toContain("Open in Code");
  expect(html).toContain('data-testid="inline-changes"');
});

it("keeps Changes, Terminal, and Files inspection hidden in standard workspace Chat", () => {
  const cs = {
    session_id: "sess-1",
    project_id: "proj-1",
    issue_key: "UNI-12",
    title: "Fix flaky test",
    status: "changes_ready",
    turns: 1,
    branch: "kai/uni-12",
    pr_number: 42,
    pr_url: "https://github.com/example/repo/pull/42",
    updated_at: new Date().toISOString(),
  } as unknown as CodingSession;

  const html = renderToStaticMarkup(<EmbeddedCodingRunCard cs={cs} syncUrl />);

  expect(html).toContain("Accept and push");
  expect(html).toContain("Open in Code");
  expect(html).not.toContain('data-testid="inline-changes"');
  expect(html).not.toContain("embedded-coding-inspect");
  expect(html).not.toContain(">Terminal<");
  expect(html).not.toContain(">Files<");
});
