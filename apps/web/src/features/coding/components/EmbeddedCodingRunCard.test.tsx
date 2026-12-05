import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import type { CodingRun, CodingSession } from "@/lib/coding";
import { EmbeddedCodingRunCard } from "./EmbeddedCodingRunCard";

const decideMutate = vi.fn();
const stopMutate = vi.fn();
const draftMode = vi.hoisted(() => ({ active: false }));

vi.mock("@/components/markdown", () => ({ Markdown: ({ children }: { children: string }) => <div>{children}</div> }));
vi.mock("@/lib/coding", () => ({
  codingDraftHref: () => "/v1/draft.patch",
  isActive: (run: { status: string }) => ["awaiting_approval", "queued", "running", "changes_ready"].includes(run.status),
  statusLabel: (run: { status: string }) => (run.status === "changes_ready" ? "Changes ready" : run.status === "draft_ready" ? "Draft ready" : run.status),
  useCodingSession: () => ({
    data: [
      {
        id: "run-1",
        turn: 1,
        status: draftMode.active ? "draft_ready" : "changes_ready",
        draft_workspace: draftMode.active,
        location: "cloud",
        note: "Fix flaky checkout test",
        summary: "Updated async wait cleanly.",
        error: null,
        files_changed: [{ path: "src/checkout.ts", added: 8, removed: 2 }],
        can_decide: !draftMode.active,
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
  useDecideCoding: () => ({ mutate: decideMutate, isPending: false }),
  useStopCoding: () => ({ mutate: stopMutate, isPending: false }),
  useRecoverCoding: () => ({ mutate: vi.fn(), isPending: false }),
  useRevertCoding: () => ({ mutate: vi.fn(), isPending: false }),
}));

vi.mock("../../../data/live", () => ({
  live: { ws: { id: "ws-1", permissions: ["agents:code", "agents:approve"] } },
  isLive: () => true,
}));

const sampleSession = {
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

it("renders compact file rows and right-panel inspection triggers when opted in", () => {
  const html = renderToStaticMarkup(<EmbeddedCodingRunCard cs={sampleSession} onInspect={vi.fn()} inspected />);

  expect(html).toContain("UNI-12");
  expect(html).toContain("kai/uni-12");
  expect(html).toContain("PR #42");
  expect(html).toContain("src/checkout.ts");
  expect(html).toContain("Discard changes");
  expect(html).toContain("Accept and push");
  expect(html).toContain("Changes");
  expect(html).toContain("Files");
  expect(html).toContain("Terminal");
  expect(html).toContain("Review");
  expect(html).not.toContain("View session details");
  expect(html).toContain("is-inspected");
});

it("keeps approval actions and a details link when there is no inline inspector", () => {
  const html = renderToStaticMarkup(<EmbeddedCodingRunCard cs={sampleSession} />);

  expect(html).toContain("Accept and push");
  expect(html).toContain("View session details");
  expect(html).not.toContain("src/checkout.ts");
  expect(html).not.toContain(">Terminal<");
  expect(html).not.toContain(">Review<");
});

it("lets the requester download a draft without offering a push or a follow-up", () => {
  draftMode.active = true;
  try {
    const html = renderToStaticMarkup(
      <EmbeddedCodingRunCard
        cs={{ ...sampleSession, status: "draft_ready", branch: null, pr_number: null, pr_url: null }}
        onInspect={vi.fn()}
        onWorkWithKai={vi.fn()}
      />,
    );

    expect(html).toContain("Draft ready");
    expect(html).toContain("Download patch");
    expect(html).toContain('href="/v1/draft.patch"');
    expect(html).not.toContain("Accept and push");
    expect(html).not.toContain("Work with Kai");
  } finally {
    draftMode.active = false;
  }
});
