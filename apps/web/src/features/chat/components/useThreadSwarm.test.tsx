// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";

import { useThreadSwarm } from "@/lib/agent";

const { get } = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { GET: get },
}));

const scope = { workspaceId: "ws-1", projectId: "project-1" };
const threadId = "thread-1";
const runsKey = ["agent", scope.projectId, "thread", threadId];

function SwarmStatus() {
  const swarm = useThreadSwarm(scope, threadId);
  return <span>{swarm.data?.status ?? "none"}</span>;
}

it.each([null, { status: "completed" }])("discovers a queued swarm when its first response is %j", async (initialSwarm) => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  vi.useFakeTimers();
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
  const container = document.createElement("div");
  const root = createRoot(container);
  let run = { id: "run-1", status: "queued", message: "/swarm Fix the parser" };
  client.setQueryData(runsKey, [run]);
  let swarm = initialSwarm;
  get.mockImplementation(async (path: string) => ({
    data: path.endsWith("/swarm") ? swarm : [run],
    response: { ok: true },
  }));

  try {
    await act(async () =>
      root.render(
        <QueryClientProvider client={client}>
          <SwarmStatus />
        </QueryClientProvider>,
      ),
    );
    await act(async () => vi.advanceTimersByTimeAsync(10));
    expect(container.textContent).toBe(initialSwarm?.status ?? "none");

    swarm = { status: "active" };
    await act(async () => vi.advanceTimersByTimeAsync(1_600));
    expect(container.textContent).toBe("active");

    swarm = { status: "completed" };
    run = { ...run, status: "completed" };
    await act(async () => {
      client.setQueryData(runsKey, [run]);
      await vi.advanceTimersByTimeAsync(10);
    });
    await act(async () => vi.advanceTimersByTimeAsync(10));
    expect(container.textContent).toBe("completed");
  } finally {
    act(() => root.unmount());
    client.clear();
    get.mockReset();
    vi.useRealTimers();
  }
});
