// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProjectRepositoryDialog } from "./ProjectRepositoryDialog";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("../../data/account", () => ({
  githubRepos: vi.fn(async () => []),
  githubStatus: vi.fn(async () => ({ configured: true, install_url: null, installations: [] })),
  installGitHub: vi.fn(),
  repoConnected: vi.fn(),
}));

vi.mock("../../data/store", () => ({
  D: () => ({ me: "m1" }),
  proj: () => undefined,
  render: vi.fn(),
}));

let root: Root | null = null;

afterEach(async () => {
  if (root) {
    await act(async () => {
      root?.unmount();
    });
    root = null;
  }
  document.body.innerHTML = "";
});

describe("ProjectRepositoryDialog", () => {
  it("calls onClose when Cancel is clicked", async () => {
    const onClose = vi.fn();
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    await act(async () => {
      root!.render(
        <QueryClientProvider client={queryClient}>
          <ProjectRepositoryDialog
            project={{
              id: "p1",
              key: "RPS",
              name: "Repository smoke test",
              icon: "folder",
              color: "blue",
              status: "active",
              lead: "m1",
              due: "",
              start: "",
              desc: "",
              milestones: [],
              last: 0,
              members: [],
              fav: false,
            }}
            workspaceId="ws1"
            hint="adeyemiadekunle/docker-smoke-test"
            onClose={onClose}
          />
        </QueryClientProvider>,
      );
    });

    const cancel = [...document.querySelectorAll("button")].find((b) => b.textContent?.trim() === "Cancel");
    expect(cancel).toBeDefined();
    await act(async () => {
      cancel!.click();
    });

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
