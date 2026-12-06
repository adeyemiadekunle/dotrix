import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { pickSelect } from "./helpers";

const date = "2026-01-01T00:00:00Z";
const path = "src/components/Navigation.tsx";
const session = {
  session_id: "session1",
  project_id: "p1",
  project_key: "TEST",
  project_name: "Test project",
  issue_key: "TEST-1",
  issue_title: "Update navigation",
  title: "Update navigation",
  agent: "codex",
  status: "pr_opened",
  state: "idle",
  turns: 2,
  location: "cloud",
  started_at: date,
  updated_at: date,
  pinned: false,
  archived: false,
};

const turn = (number: number) => ({
  id: `turn${number}`,
  session_id: session.session_id,
  project_id: "p1",
  issue_key: "TEST-1",
  turn: number,
  agent: "codex",
  status: "pr_opened",
  location: "cloud",
  base_sha: "a4c18d2",
  branch: "test-branch",
  files_changed: [{ path, added: 1, removed: 1 }],
  screenshots: number === 2 ? [{ index: 0, name: "pricing.png", content_type: "image/png", size: 68 }] : [],
  events: [],
  summary: "Updated the navigation.",
  review_run_id: `review${number}`,
  created_at: date,
  updated_at: date,
});

const review = (number: number) => ({
  id: `review${number}`,
  agent: "reviewer",
  status: "completed",
  created_at: `2026-01-0${number}T00:00:00Z`,
  reply: `Review of turn ${number}`,
  sources: [],
  review_context: { coding_run_id: `turn${number}`, session_id: session.session_id, revision: `revision${number}` },
  outputs: [
    {
      id: `output${number}`,
      kind: "finding",
      items: [
        {
          index: 0,
          state: "open",
          data: {
            title: number === 2 ? "Keyboard focus is difficult to see" : "Earlier finding",
            detail: "The link needs a visible focus indicator.",
            suggested_fix: "Add a focus style.",
            severity: "medium",
            refs: [`${path}:2`],
          },
        },
      ],
    },
  ],
});

/** The active pane beside the session. Its sibling tabs stay open. */
const pane = (page: Page, name: string) => page.locator(`.side-panel section.pane[aria-label="${name}"]`);
const paneTab = (page: Page, name: string) => page.getByRole("tablist", { name: "Panes" }).getByRole("tab", { name, exact: true });

async function openPane(page: Page, name: string) {
  await page.getByRole("button", { name: "Open a pane", exact: true }).click();
  await page.getByRole("button", { name, exact: true }).click();
}

async function mockWorkspace(
  page: Page,
  context: BrowserContext,
  baseURL: string,
  search = "codes?session=session1",
  openPanel = true,
  reviewAvailable = () => true,
  before: () => Promise<void> = async () => {},
) {
  await context.addCookies([{ name: "dx_session", value: "1", url: baseURL }]);
  await page.route("**/v1/**", async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    let data: unknown = [];
    if (pathname === "/v1/me") data = { id: "u1", display_name: "Test User", email: "test@example.com" };
    else if (pathname === "/v1/workspaces")
      data = [{ id: "w1", slug: "test-workspace", name: "Test workspace", kind: "personal", role: "owner", permissions: ["agents:code", "agents:chat"] }];
    else if (pathname.endsWith("/members"))
      data = [{ user_id: "u1", display_name: "Test User", email: "test@example.com", role: "owner", sees_all_projects: true, project_ids: [] }];
    else if (pathname.endsWith("/projects"))
      data = [{ id: "p1", key: "TEST", name: "Test project", status: "active", access: "open", created_at: date, updated_at: date }];
    else if (pathname.endsWith("/model-access")) data = { ready: true };
    else if (pathname.endsWith("/coding/sessions/session1")) data = [turn(1), turn(2)];
    else if (pathname.endsWith("/coding/sessions")) data = [session];
    else if (pathname.endsWith("/diff"))
      data = {
        diff: `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}\n@@ -1,3 +1,3 @@\n const nav = true;\n-const href = '/plans';\n+const href = '#plans';\n export { href };`,
      };
    else if (pathname.endsWith("/tree")) data = { base_sha: "a4c18d2", entries: [{ path, status: "modified", size: 50 }], truncated: false };
    else if (pathname.endsWith("/file"))
      data = {
        path,
        status: "modified",
        before: "const nav = true;\nconst href = '/plans';",
        after: "const nav = true;\nconst href = '#plans';",
        binary: false,
        too_large: false,
      };
    else if (pathname.endsWith("/events"))
      data = {
        events: [
          { kind: "tool", text: "Ran pnpm test", ref: "cmd1", at: date },
          { kind: "output", text: "24 tests passed", ref: "cmd1", at: date },
        ],
        next: null,
      };
    else if (pathname.endsWith("/agent/runs/review1")) data = review(1);
    else if (pathname.endsWith("/agent/runs/review2")) {
      if (!reviewAvailable()) {
        await route.fulfill({ status: 503, json: { detail: "Review unavailable" } });
        return;
      }
      data = review(2);
    } else if (pathname.includes("/screenshots/")) {
      await route.fulfill({
        status: 200,
        contentType: "image/png",
        body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg==", "base64"),
      });
      return;
    }
    await route.fulfill({ status: 200, json: data });
  });
  await before(); // routes added here win over the ones above
  await page.goto(`/w/test-workspace/${search}`);
  if (openPanel) await page.getByRole("button", { name: "Show the panes", exact: true }).click();
}

// Keep every Kai action in the current Project Chat, with a real thread association
// and the same session/turn contracts that the read-only workspace archive uses.
async function mockProjectKai(page: Page, context: BrowserContext, baseURL: string, status: string, before: () => Promise<void>) {
  const threadId = "project-home-thread";
  await mockWorkspace(page, context, baseURL, `p/TEST/chat?thread=${threadId}`, false, undefined, async () => {
    await page.route("**/knowledge", (route) => route.fulfill({ json: { files: [] } }));
    await page.route("**/v1/workspaces/w1/threads?**", (route) =>
      route.fulfill({ json: [{ thread_id: threadId, project_id: "p1", title: "Ship navigation", updated_at: date, can_resume: true }] }),
    );
    await page.route(`**/agent/threads/${threadId}/runs`, (route) => route.fulfill({ json: { thread_id: threadId, active_escalations: [], runs: [] } }));
    await page.route("**/coding/sessions", (route) => route.fulfill({ json: [{ ...session, agent: "fx", status, thread_id: threadId }] }));
    await page.route("**/agent/runs?**", (route) =>
      route.fulfill({
        json: [
          {
            id: "nova1",
            thread_id: threadId,
            requested_by_id: "u1",
            source: "user",
            kind: "chat",
            chat_runtime: "fx",
            status: "completed",
            message: "Ship navigation",
            reply: "Kai is working on it.",
            work_mode: "build",
            created_at: date,
            updated_at: date,
            finished_at: date,
            approvals: [],
            sources: [],
          },
        ],
      }),
    );
    await before();
  });
}

async function openKaiControls(page: Page) {
  await page.getByRole("group", { name: "Kai on TEST-1" }).getByRole("button", { name: "Work with Kai", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Work with Kai", exact: true });
  await expect(dialog).toBeVisible();
  await expect(page).toHaveURL(/\/p\/TEST\/chat/);
  return dialog;
}

test("the session bar opens tabbed panes beside it, and Juno's findings show on their lines", async ({ page, context, baseURL }) => {
  await mockWorkspace(page, context, baseURL!);
  const changes = pane(page, "Changes");
  await expect(paneTab(page, "Changes")).toHaveAttribute("aria-selected", "true");
  await expect(changes.getByText(path, { exact: true })).toBeVisible();
  // Juno's finding on line 2 sits under that line in the diff, and opens the review beside it.
  await changes.getByRole("button", { name: /Juno's finding on line 2: Keyboard focus is difficult to see/ }).click();
  const review = pane(page, "Review");
  await expect(review).toBeVisible();
  await expect(changes).toBeHidden();
  await expect(paneTab(page, "Changes")).toBeVisible();
  await openPane(page, "Files");
  const files = pane(page, "Files");
  await files.getByRole("treeitem", { name: /Navigation.tsx/ }).click();
  await expect(files.getByRole("button", { name: "Back to the files" })).toBeVisible();
  await page.getByRole("button", { name: "Open a pane", exact: true }).click();
  const addPane = page.getByRole("region", { name: "Open a pane", exact: true });
  await expect(addPane.getByRole("button", { name: "Browser", exact: true })).toHaveCount(0);
  await addPane.getByRole("button", { name: "Terminal", exact: true }).click();
  await openPane(page, "Terminal");
  await expect(paneTab(page, "Terminal 2")).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "Close Terminal 2", exact: true }).click();
  await expect(paneTab(page, "Terminal")).toHaveAttribute("aria-selected", "true");
  const terminal = pane(page, "Terminal");
  await expect(terminal.getByText("Recorded output · read-only")).toBeVisible();
  await expect(terminal.getByText("24 tests passed")).toBeVisible();
  await paneTab(page, "Review").click();
  await expect(review.getByText("Keyboard focus is difficult to see")).toBeVisible();
  // Juno's review details are keyboard tabs.
  await review.getByRole("tab", { name: /^Findings/ }).click();
  await review.getByRole("tab", { name: /^Findings/ }).press("ArrowRight");
  await expect(review.getByRole("tab", { name: "Evidence" })).toHaveAttribute("aria-selected", "true");
  await review.getByRole("tab", { name: "Summary" }).click();
  await review.getByRole("tab", { name: /^Findings/ }).click();
  // The archived review still shows its evidence and links, without a composer action.
  await expect(review.getByRole("button", { name: "Ask Kai to fix" })).toHaveCount(0);
  // A reference in the review opens its line in Files.
  await page.getByRole("button", { name: "Close Terminal", exact: true }).click();
  await review.getByRole("button", { name: `${path}:2` }).click();
  await expect(files.locator(".kp-line-reference")).toContainText("const href = '#plans'");
  await files.getByRole("button", { name: "Back to the files" }).click();
  await paneTab(page, "Review").click();
  await review.getByRole("button", { name: `${path}:2` }).click();
  await expect(files.locator(".kp-line-reference")).toBeVisible();
  // A turn's changes chip in the transcript shows that turn in every pane.
  await page.locator(".kt").first().locator(".kt-lines").first().click();
  await paneTab(page, "Review").click();
  await expect(review.getByText("Earlier finding")).toBeVisible();
  await expect(review.getByText("Superseded by a later coding turn")).toBeVisible();
  // A pane's close button closes just that pane; "Close all panes" the rest; the shortcut opens Changes again.
  await page.getByRole("button", { name: "Close Review", exact: true }).click();
  await expect(review).toHaveCount(0);
  await expect(paneTab(page, "Changes")).toBeVisible();
  await page.getByRole("button", { name: "Close all panes", exact: true }).click();
  await expect(page.locator(".side-panel")).toHaveCount(0);
  await page.keyboard.press("Control+Shift+D");
  await expect(paneTab(page, "Changes")).toHaveAttribute("aria-selected", "true");
});

test("a pane expands to the whole column and back", async ({ page, context, baseURL }) => {
  await mockWorkspace(page, context, baseURL!);
  await openPane(page, "Files");
  await page.getByRole("button", { name: "Expand the panes over Code" }).click();
  await expect(page.getByRole("complementary", { name: "Session panes" })).toHaveClass(/\bwide\b/);
  await expect(paneTab(page, "Changes")).toBeVisible();
  await page.getByRole("button", { name: "Restore the panes" }).click();
  await expect(page.getByRole("complementary", { name: "Session panes" })).not.toHaveClass(/\bwide\b/);
  await expect(pane(page, "Files")).toBeVisible();
  await expect(page).toHaveURL(/panel=changes%2Cfiles|panel=changes,files/);
});

test("the session shows Kai, never the engine underneath", async ({ page, context, baseURL }) => {
  await mockWorkspace(page, context, baseURL!, undefined, false);
  const main = page.locator(".conv-main");
  await expect(main.getByText("Kai", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Follow-up mode", exact: true })).toHaveCount(0);
  await expect(page.getByText("Past coding session · read only")).toBeVisible();
  await expect(page.getByRole("button", { name: "Code options", exact: true })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Follow-up", exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Code tabs" })).not.toContainText("Codex");
  await expect(main).not.toContainText("Codex");
});

test("a file in the session's details opens it in Files", async ({ page, context, baseURL }) => {
  await mockWorkspace(page, context, baseURL!, undefined, false);
  await page.getByRole("button", { name: "Session details", exact: true }).click();
  const details = page.getByRole("dialog", { name: "Session details" });
  await expect(details.getByText("Cloud")).toBeVisible();
  await expect(details.getByRole("heading", { name: "Background tasks" })).toBeVisible();
  await details.getByRole("button", { name: `Open ${path} in Files` }).click();
  await expect(paneTab(page, "Files")).toHaveAttribute("aria-selected", "true");
  await expect(pane(page, "Files").getByRole("button", { name: "Back to the files" })).toBeVisible();
  await expect(page).toHaveURL(/file=/);
});

test("a linked review reference opens its turn and file directly, from an older Chat link too", async ({ page, context, baseURL }) => {
  // Links from before Coding had its own page (chat?tab=coding&session=…) open the session in Coding.
  const search = new URLSearchParams({ tab: "coding", session: "session1", turn: "turn2", file: path, line: "2" });
  await mockWorkspace(page, context, baseURL!, `chat?${search}`, false);
  await expect(page).toHaveURL(/\/codes\?session=session1/);
  const files = pane(page, "Files");
  await expect(paneTab(page, "Files")).toHaveAttribute("aria-selected", "true");
  await expect(files.locator(".kp-line-reference")).toContainText("const href = '#plans'");
  await page.getByRole("button", { name: "Close Files", exact: true }).click();
  await expect(page.locator(".side-panel")).toHaveCount(0);
  await expect(page).not.toHaveURL(/file=/);
});

test("an unavailable review can be retried without showing a different turn's review", async ({ page, context, baseURL }) => {
  let available = false;
  await mockWorkspace(page, context, baseURL!, undefined, true, () => available);
  await openPane(page, "Review");
  const review = pane(page, "Review");
  await expect(review.getByText("Some reviews couldn't be loaded.")).toBeVisible({ timeout: 20_000 });
  await expect(review.getByText("Earlier finding")).toHaveCount(0);
  available = true;
  await review.getByRole("button", { name: "Try again" }).click();
  await expect(review.getByText("Keyboard focus is difficult to see")).toBeVisible();
});

test("the panes are closeable and keyboard accessible on mobile", async ({ page, context, baseURL }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockWorkspace(page, context, baseURL!);
  const panel = page.locator(".side-panel");
  await expect(panel).toBeVisible();
  await expect(paneTab(page, "Changes")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Show the panes", exact: true })).toBeFocused();
  await page.getByRole("button", { name: "Show the panes", exact: true }).click();
  await openPane(page, "Review");
  await expect(pane(page, "Review").getByText("Keyboard focus is difficult to see")).toBeVisible();
  await expect(pane(page, "Review").getByRole("button", { name: "Ask Kai to fix" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Show the panes", exact: true })).toBeFocused();
});

test("live session menus still pin using the current workspace and project scope", async ({ page, context, baseURL }) => {
  await mockWorkspace(page, context, baseURL!, "codes", false);
  await page.route("**/coding/sessions/session1", (route) =>
    route.request().method() === "PATCH" ? route.fulfill({ json: { ...session, pinned: true } }) : route.fallback(),
  );
  await page.getByRole("button", { name: "Browse sessions" }).click();
  await page.getByRole("navigation", { name: "Sessions", exact: true }).getByRole("button", { name: "More for TEST-1", exact: true }).click();
  const pin = page.getByRole("menu").getByRole("button", { name: "Pin", exact: true });
  await expect(pin).toBeEnabled();
  const submitted = page.waitForRequest((request) => request.method() === "PATCH" && new URL(request.url()).pathname.endsWith("/coding/sessions/session1"));
  await pin.click();
  const request = await submitted;
  expect(new URL(request.url()).pathname).toBe("/v1/workspaces/w1/projects/p1/coding/sessions/session1");
  expect(request.postDataJSON()).toEqual({ pinned: true });
});

test("a working turn is followed over a stream: what Kai does appears without polling", async ({ page, context, baseURL }) => {
  const working = { ...turn(2), status: "running", summary: null, files_changed: [], review_run_id: null, event_count: 1 };
  const said = (text: string) => ({ seq: 0, kind: "text", text, at: date });
  let reads = 0;
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await mockWorkspace(page, context, baseURL!, "codes?session=session1", false, undefined, async () => {
    await page.route("**/coding/sessions/session1", async (route) => {
      reads += 1;
      await route.fulfill({ status: 200, json: [turn(1), { ...working, events: [said("Reading the navigation")] }] });
    });
    // The stream: the turn as it works, then (once the test lets it) finished, and the end.
    await page.route("**/coding/sessions/session1/stream", async (route) => {
      await held;
      const frame = (turns: unknown) => `event: turns\ndata: ${JSON.stringify(turns)}\n\n`;
      const done = { ...turn(2), summary: "Pointed the plans link at the page's own section.", events: [said("Reading the navigation")] };
      await route.fulfill({ status: 200, contentType: "text/event-stream", body: frame([turn(1), done]) + "event: end\ndata: {}\n\n" });
    });
  });
  await expect(page.getByText("Kai is working")).toBeVisible();
  release();
  await expect(page.getByText("Pointed the plans link at the page's own section.")).toBeVisible();
  // The finished turn came over the stream: the page didn't ask for the session again.
  expect(reads).toBe(1);
});

test("file/diff text, line annotations, syntax colors and path copying survive both themes", async ({ page, context, baseURL }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: baseURL! });
  await page.emulateMedia({ colorScheme: "light" });
  await mockWorkspace(page, context, baseURL!);
  const changes = pane(page, "Changes");
  await expect(changes.locator(".kp-line.del .kp-text")).toHaveText("const href = '/plans';");
  await expect(changes.locator(".kp-line.add .kp-text")).toHaveText("const href = '#plans';");
  await expect(changes.locator(".kp-line.add .kp-no")).toHaveText(["", "2"]);
  await expect(changes.locator(".kp-line.del .kp-no")).toHaveText(["2", ""]);
  const finding = changes.getByRole("button", { name: /Juno's finding on line 2:/ });
  await expect(finding).toBeVisible();
  expect(await finding.evaluate((el) => el.previousElementSibling?.classList.contains("add"))).toBe(true);
  const token = changes.locator(".kp-line.add .kp-tok").first();
  await expect(token).toBeVisible();
  const light = await token.evaluate((el) => getComputedStyle(el).color);
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(token).not.toHaveCSS("color", light);
  await openPane(page, "Files");
  const files = pane(page, "Files");
  await files.getByRole("treeitem", { name: /Navigation.tsx/ }).click();
  await expect(files.locator(".kp-source .kp-text")).toHaveText(["const nav = true;", "const href = '#plans';"]);
  await expect(files.getByRole("rowheader")).toHaveText(["1", "2"]);
  await files.getByRole("button", { name: "Copy the path", exact: true }).click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(path);
});

test("unknown-language files keep whitespace/escaped text and scroll inside the mobile pane", async ({ page, context, baseURL }) => {
  const source = '\t<not-an-element> & "literal"\n' + "long_" + "x".repeat(700) + "\n";
  const rawPath = "raw.unknown-dotrix-language";
  await page.setViewportSize({ width: 390, height: 844 });
  await mockWorkspace(page, context, baseURL!, `codes?session=session1&file=${rawPath}&line=2`, false, undefined, async () => {
    await page.route("**/coding/runs/*/file?**", (route) =>
      route.fulfill({ json: { path: rawPath, status: "modified", after: source, binary: false, too_large: false } }),
    );
  });
  const files = pane(page, "Files");
  const viewer = files.locator(".kp-source");
  await expect.poll(() => viewer.locator(".kp-text").allTextContents()).toEqual(source.split("\n").slice(0, -1));
  await expect(viewer.locator("not-an-element, .kp-tok")).toHaveCount(0);
  await expect(viewer.locator(".kp-line-reference")).toContainText("long_");
  expect(await viewer.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const state of ["binary", "too_large", "deleted"] as const) {
  test(`file viewer protects the ${state} state without displaying hidden content`, async ({ page, context, baseURL }) => {
    await mockWorkspace(page, context, baseURL!, `codes?session=session1&file=${path}`, false, undefined, async () => {
      await page.route("**/coding/runs/*/file?**", (route) =>
        route.fulfill({
          json: {
            path,
            status: state === "deleted" ? "deleted" : "modified",
            after: "must not be rendered",
            binary: state === "binary",
            too_large: state === "too_large",
          },
        }),
      );
    });
    const files = pane(page, "Files");
    await expect(
      files.getByText(state === "binary" ? "A binary file: not shown." : state === "too_large" ? "Over 1 MB: not shown." : "The turn deleted this file.", {
        exact: true,
      }),
    ).toBeVisible();
    await expect(files.locator(".kp-source")).toHaveCount(0);
    await expect(files.getByText("must not be rendered")).toHaveCount(0);
  });
}

for (const width of [390, 1440]) {
  test(`new Project Chat keeps the model before Send at ${width}px`, async ({ page, context, baseURL }) => {
    await page.setViewportSize({ width, height: 900 });
    let submitted: Record<string, unknown> | undefined;
    await mockWorkspace(page, context, baseURL!, "p/TEST/chat?thread=new", false, undefined, async () => {
      await page.route("**/models", (route) =>
        route.fulfill({
          json: [
            { id: "openai:gpt-5.4", name: "GPT-5.4", provider: "openai", source: "personal" },
            { id: "anthropic:claude-sonnet-5-5", name: "Sonnet 5.5", provider: "anthropic", source: "personal" },
          ],
        }),
      );
      await page.route("**/projects/p1/agent/runs", (route) => {
        submitted = route.request().postDataJSON();
        return route.fulfill({ status: 422, json: { detail: "Test only" } });
      });
    });
    const model = page.locator(".composer-model").getByRole("combobox", { name: "Model", exact: true });
    await expect(model).toContainText("GPT-5.4");
    await model.click();
    await page.getByRole("option", { name: "Sonnet 5.5", exact: true }).click();
    await expect(model).toContainText("Sonnet 5.5");
    const send = page.getByRole("button", { name: "Send", exact: true });
    const bounds = (await model.boundingBox())!;
    expect(bounds.x + bounds.width).toBeLessThanOrEqual((await send.boundingBox())!.x);
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width);
    const input = page.getByLabel("Message", { exact: true });
    await input.fill("Review this draft");
    await input.press("End");
    await input.press("Shift+Enter");
    await page.keyboard.insertText("Keep this second line");
    await send.click();
    await expect
      .poll(() => submitted)
      .toMatchObject({
        model: "anthropic:claude-sonnet-5-5",
        message: "Review this draft\nKeep this second line",
        new_thread: true,
      });
  });

  test(`Project Chat shows Kai’s pinned model beside Stop at ${width}px`, async ({ page, context, baseURL }) => {
    await page.setViewportSize({ width, height: 900 });
    await mockProjectKai(page, context, baseURL!, "running", async () => {
      await page.route("**/coding/sessions/session1", (route) =>
        route.fulfill({ json: [{ ...turn(1), status: "running", can_stop: true, model: "openai:gpt-5.4" }] }),
      );
      await page.route("**/coding/runs/turn1/stop", (route) => route.fulfill({ json: { ...turn(1), status: "stopped" } }));
    });
    const card = page.getByRole("group", { name: "Kai on TEST-1" });
    await expect(card.getByRole("button", { name: "Stop", exact: true })).toBeEnabled();
    const dialog = await openKaiControls(page);
    const model = dialog.locator(".composer-model");
    await expect(model).toContainText("GPT-5.4");
    const stop = dialog.locator(".dotrix-composer").getByRole("button", { name: "Stop coding turn", exact: true });
    await expect(stop).toBeEnabled();
    const modelBounds = (await model.boundingBox())!;
    const stopBounds = (await stop.boundingBox())!;
    expect(modelBounds.x + modelBounds.width).toBeLessThanOrEqual(stopBounds.x);
    expect(stopBounds.x + stopBounds.width).toBeLessThanOrEqual(width);
    const halted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/coding/runs/turn1/stop"));
    await stop.click();
    await halted;
    await expect(page).toHaveURL(/\/p\/TEST\/chat/);
  });
}

test("old Code start links cannot compose or start a new session", async ({ page, context, baseURL }) => {
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (!["GET", "HEAD"].includes(request.method()) && new URL(request.url()).pathname.includes("/coding/")) mutations.push(request.url());
  });
  await mockWorkspace(page, context, baseURL!, "codes?new=1", false);
  for (const query of ["new=1", "new=1&issue=TEST-1"]) {
    await page.goto(`/w/test-workspace/codes?${query}`);
    await expect(page.getByRole("navigation", { name: "Code tabs" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Start coding", exact: true })).toHaveCount(0);
    await expect(page.getByRole("combobox", { name: "Repository", exact: true })).toHaveCount(0);
    await expect(page.getByLabel("Starting branch", { exact: true })).toHaveCount(0);
  }
  expect(mutations).toEqual([]);
});

test("a running archive session has no queue, steer or Stop composer action", async ({ page, context, baseURL }) => {
  const working = { ...turn(2), status: "running", summary: null, files_changed: [], review_run_id: null, can_stop: true, accepts_steering: true };
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (!["GET", "HEAD"].includes(request.method()) && new URL(request.url()).pathname.includes("/coding/")) mutations.push(request.url());
  });
  await mockWorkspace(page, context, baseURL!, "codes?session=session1", false, undefined, async () => {
    await page.route("**/coding/sessions/session1", (route) => route.fulfill({ json: [turn(1), working] }));
    await page.route("**/coding/sessions/session1/stream", (route) => route.fulfill({ status: 204, body: "" }));
  });
  await expect(page.getByText("Past coding session · read only")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Follow-up", exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Delivery action")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Stop coding turn", exact: true })).toHaveCount(0);
  expect(mutations).toEqual([]);
});

test("while Kai works, a message steers the turn or waits for the next, and one not yet sent can be taken back", async ({ page, context, baseURL }) => {
  const working = { ...turn(2), status: "running", summary: null, files_changed: [], review_run_id: null, can_stop: true, accepts_steering: true };
  const sent: Record<string, unknown>[] = [];
  const inputs: Record<string, unknown>[] = [];
  const cancelled: string[] = [];
  await mockProjectKai(page, context, baseURL!, "running", async () => {
    await page.route("**/coding/sessions/session1", (route) => route.fulfill({ status: 200, json: [turn(1), working] }));
    await page.route("**/coding/sessions/session1/stream", (route) => route.fulfill({ status: 204, body: "" }));
    await page.route("**/coding/sessions/session1/inputs", async (route) => {
      if (route.request().method() === "POST") {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        sent.push(body);
        const item = {
          id: `in${sent.length}`,
          session_id: "session1",
          run_id: "turn2",
          delivered_run_id: null,
          note: null,
          kind: body.kind,
          status: "pending",
          message: body.message,
          created_at: date,
          updated_at: date,
        };
        inputs.unshift(item);
        await route.fulfill({ status: 201, json: item });
      } else await route.fulfill({ status: 200, json: inputs });
    });
    await page.route("**/coding/sessions/session1/inputs/in2", async (route) => {
      cancelled.push(route.request().method());
      inputs[0] = { ...inputs[0], status: "cancelled" };
      await route.fulfill({ status: 200, json: inputs[0] });
    });
  });
  const dialog = await openKaiControls(page);
  const box = dialog.getByRole("textbox", { name: "Follow-up" });
  await expect(box).toHaveAttribute("placeholder", "Tell Kai something while it works");
  await box.fill("Use the refunds table");
  await box.press("Enter");
  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toMatchObject({ kind: "steer", message: "Use the refunds table" });
  await expect(page.getByText("Waiting for Kai's next step")).toBeVisible();
  await pickSelect(page, page.getByLabel("Delivery action"), "Queue for the next turn");
  await expect(box).toHaveAttribute("placeholder", "Queue a message for Kai's next turn");
  await box.fill("Then update the changelog");
  await box.press("Enter");
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1]).toMatchObject({ kind: "queue", message: "Then update the changelog" });
  await expect(page.getByText("Waiting for this turn to end")).toBeVisible();
  // An empty box keeps Stop; a pending message can be taken back.
  await expect(page.getByRole("button", { name: /stop/i }).first()).toBeVisible();
  // Straight from typing: the message box keeps its focus, so the click lands.
  await expect(box).toBeFocused();
  await page
    .getByRole("listitem")
    .filter({ hasText: "Then update the changelog" })
    .getByRole("button", { name: /cancel/i })
    .click();
  await expect.poll(() => cancelled).toEqual(["DELETE"]);
  await expect(page.getByText("Then update the changelog")).toBeHidden();
});

test("a saved plan can be built one task a turn", async ({ page, context, baseURL }) => {
  const plan = {
    title: "Refunds",
    summary: "Refund payments.",
    acceptance_criteria: ["Refunds work"],
    open_questions: [],
    tasks: [
      { title: "Add the refunds table", detail: "A migration", depends_on: [] },
      { title: "Add the refund call", detail: "In payments.py", depends_on: [1] },
    ],
  };
  const planned = { ...turn(2), status: "no_changes", work_mode: "plan", plan_result: plan, files_changed: [], review_run_id: null };
  const asked: Record<string, unknown>[] = [];
  await mockProjectKai(page, context, baseURL!, "no_changes", async () => {
    await page.route("**/coding/sessions/session1", (route) => route.fulfill({ status: 200, json: [turn(1), planned] }));
    await page.route("**/coding/sessions/session1/turns", async (route) => {
      asked.push(route.request().postDataJSON() as Record<string, unknown>);
      await route.fulfill({ status: 201, json: { ...turn(3), status: "awaiting_approval" } });
    });
  });
  const dialog = await openKaiControls(page);
  await dialog.getByRole("button", { name: "Build step by step" }).click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toMatchObject({ work_mode: "build", source_plan_id: "turn2", step_by_step: true });
});

test("when Kai stops to ask, its questions show and the box asks for the answer", async ({ page, context, baseURL }) => {
  const asking = { ...turn(2), status: "no_changes", files_changed: [], review_run_id: null, questions: ["Should partial refunds be allowed?"] };
  await mockProjectKai(page, context, baseURL!, "no_changes", async () => {
    await page.route("**/coding/sessions/session1", (route) => route.fulfill({ status: 200, json: [turn(1), asking] }));
  });
  const dialog = await openKaiControls(page);
  const card = dialog.getByLabel("Kai's questions");
  await expect(card.getByText("Should partial refunds be allowed?")).toBeVisible();
  await card.getByRole("button", { name: "Answer" }).click();
  const box = dialog.getByRole("textbox", { name: "Follow-up" });
  await expect(box).toBeFocused();
  await expect(box).toHaveAttribute("placeholder", "Answer Kai's questions");
});

test("Kai's background commands and workers are listed at their latest state", async ({ page, context, baseURL }) => {
  const at = date;
  const events = [
    { kind: "tool", text: "Ran npm run dev", ref: "c0", at },
    { kind: "background-running", text: "npm run dev", ref: "command:shell-1", at },
    { kind: "background-running", text: "finder: Where is the router?", ref: "worker:finder", at },
    { kind: "background-done", text: "finder: Where is the router?", ref: "worker:finder", at },
  ];
  const working = { ...turn(2), status: "running", summary: null, files_changed: [], review_run_id: null, events, can_stop: true };
  await mockWorkspace(page, context, baseURL!, "codes?session=session1", false, undefined, async () => {
    await page.route("**/coding/sessions/session1", (route) => route.fulfill({ status: 200, json: [turn(1), working] }));
    await page.route("**/coding/sessions/session1/stream", (route) => route.fulfill({ status: 204, body: "" }));
    await page.route(/\/coding\/runs\/turn2\/events(?:\?.*)?$/, (route) => route.fulfill({ json: { events, next: null } }));
  });
  await page.getByRole("button", { name: "Session details", exact: true }).click();
  const list = page.getByRole("dialog", { name: "Session details", exact: true });

  await expect(list.getByText("1 running")).toBeVisible();
  const rows = list.locator(".sd-bg-item");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText("npm run dev");
  await expect(rows.nth(0)).toContainText("Command · Running");
  await expect(rows.nth(1)).toContainText("Worker · Done");
});

test("a command Kai left running that finished between turns shows with what it printed", async ({ page, context, baseURL }) => {
  const at = date;
  const events = [
    { kind: "background-running", text: "make ci", ref: "command:shell-1", at },
    { kind: "background-done", text: "make ci", ref: "command:shell-1", at },
    { kind: "background-output", text: "all 9 checks passed", ref: "command:shell-1", at },
    { kind: "background-running", text: "npm run e2e", ref: "command:shell-2", at },
    { kind: "background-ended", text: "npm run e2e", ref: "command:shell-2", at },
  ];
  const finished = { ...turn(2), status: "no_changes", files_changed: [], review_run_id: null, events };
  await mockProjectKai(page, context, baseURL!, "no_changes", async () => {
    await page.route("**/coding/sessions/session1", (route) => route.fulfill({ status: 200, json: [turn(1), finished] }));
  });
  const dialog = await openKaiControls(page);
  const list = dialog.getByLabel("Kai's background tasks");
  await expect(list.getByText("2 finished")).toBeVisible();
  const rows = list.getByRole("listitem");
  await expect(rows.nth(0)).toContainText("Command · Done");
  await expect(rows.nth(0)).toContainText("all 9 checks passed");
  await expect(rows.nth(1)).toContainText("Command · Ended");
});

test("project Chat opens Kai changes and files without leaving the conversation", async ({ page, context, baseURL }, testInfo) => {
  const threadId = "project-home-thread";
  await mockWorkspace(page, context, baseURL!, "p/TEST/conversation", false, undefined, async () => {
    await page.route("**/knowledge", (route) => route.fulfill({ json: { files: [] } }));
    await page.route("**/v1/workspaces/w1/threads?**", (route) =>
      route.fulfill({ json: [{ thread_id: threadId, project_id: "p1", title: "Ship navigation", updated_at: date, is_primary: true, can_resume: true }] }),
    );
    await page.route("**/coding/sessions", (route) => route.fulfill({ json: [{ ...session, agent: "fx", thread_id: threadId }] }));
    await page.route(`**/agent/threads/${threadId}/runs`, (route) => {
      const kai = {
        run_id: "turn2",
        session_id: session.session_id,
        agent: "kai",
        executor_kind: "coding",
        status: "waiting_for_approval",
        escalation: "approval.required",
        title: "Update navigation",
      };
      return route.fulfill({
        json: {
          thread_id: threadId,
          active_escalations: [kai],
          runs: [
            kai,
            {
              run_id: "reviewer1",
              parent_run_id: "nova1",
              agent: "reviewer",
              executor_kind: "conversation",
              status: "running",
              title: "Review the navigation",
            },
            {
              run_id: "restricted",
              parent_run_id: "nova1",
              agent: "research",
              executor_kind: "conversation",
              status: "running",
              redacted: true,
              title: "Hidden task title",
            },
          ],
        },
      });
    });
    await page.route("**/agent/runs?**", (route) =>
      route.fulfill({
        json: [
          {
            id: "nova1",
            thread_id: threadId,
            requested_by_id: "u1",
            source: "user",
            kind: "chat",
            chat_runtime: "fx",
            status: "completed",
            message: "Ship navigation",
            reply: "Kai is reviewing the navigation.",
            work_mode: "build",
            created_at: date,
            updated_at: date,
            finished_at: date,
            approvals: [],
            sources: [],
          },
        ],
      }),
    );
  });

  const card = page.getByRole("group", { name: "Kai on TEST-1" });
  await expect(card).toBeVisible();
  await page.getByRole("button", { name: "Agents in this thread" }).click();
  const agents = page.getByRole("dialog", { name: "Agents in this thread" });
  await expect(agents.getByRole("region", { name: "Needs attention" })).toContainText("Approval needed");
  await expect(agents.getByText("Review the navigation")).toBeVisible();
  await expect(agents.getByText("Hidden task title")).toHaveCount(0);
  await expect(agents.getByRole("region", { name: "Working and queued" })).toContainText("Juno");
  await expect(agents).toHaveCSS("opacity", "1");
  await page.screenshot({ path: testInfo.outputPath("thread-agents-panel.png") });
  await agents.getByRole("button", { name: /Kai.*Approval needed/ }).click();
  await expect(agents).toBeHidden();
  await expect(card).toBeInViewport();
  await card.getByRole("button", { name: "Changes", exact: true }).click();
  const dock = page.getByRole("complementary", { name: "Session panes" });
  await expect(dock).toBeVisible();
  await expect(dock.getByText(path, { exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/p\/TEST\/chat\?.*coding=session1/);
  await card.getByRole("button", { name: "Files", exact: true }).click();
  await expect(paneTab(page, "Files")).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Kai is reviewing the navigation.", { exact: true })).toBeVisible();
  await expect(card.getByRole("button", { name: "Open in Code", exact: true })).toBeVisible();

  // The archive can't write, but the attached session can turn a review finding
  // into a draft without leaving Project Chat or changing its open Work Panel.
  const chatLink = page.url();
  const trigger = card.getByRole("button", { name: "Work with Kai", exact: true });
  const dialog = await openKaiControls(page);
  await dialog.getByRole("button", { name: "Show the panes", exact: true }).click();
  await openPane(page, "Review");
  const review = dialog.locator('.side-panel section.pane[aria-label="Review"]');
  await review.getByRole("button", { name: "Ask Kai to fix", exact: true }).click();
  await expect(dialog.getByRole("textbox", { name: "Follow-up", exact: true })).toHaveValue(/Keyboard focus is difficult to see/);
  await expect(page).toHaveURL(chatLink);
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(trigger).toBeFocused();

  // Keep the Code dock, but do not show the previous chat’s repository contents in a new draft.
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(paneTab(page, "Files")).toHaveAttribute("aria-selected", "true");
  await expect(dock.getByRole("tabpanel")).toContainText("Kai’s work will appear here");
  await expect(dock.getByText(path, { exact: true })).toHaveCount(0);
  await expect(page).toHaveURL((next) => next.searchParams.get("thread") === "new" && !next.searchParams.has("coding"));
});

test("Inbox focuses Kai's inline activity and leaves the work panel closed", async ({ page, context, baseURL }) => {
  const threadId = "project-home-thread";
  await mockProjectKai(page, context, baseURL!, "pr_opened", async () => {
    await page.route(/\/v1\/workspaces\/w1\/notifications(?:\?|$)/, (route) =>
      route.fulfill({
        json: [
          {
            id: "kai-activity",
            kind: "coding",
            title: "Kai updated navigation",
            project_id: "p1",
            coding_run_id: "turn2",
            coding_session_id: session.session_id,
            created_at: date,
            read: true,
          },
        ],
      }),
    );
    await page.route("**/coding/runs/turn2", (route) => route.fulfill({ json: { ...turn(2), thread_id: threadId, requested_by_id: "u1" } }));
  });
  await page.goto("/w/test-workspace/inbox?n=kai-activity");
  await page.getByRole("button", { name: "View activity", exact: true }).click();

  await expect(page).toHaveURL(/\/p\/TEST\/chat\?thread=project-home-thread&focusCoding=session1$/);
  const card = page.getByRole("group", { name: "Kai on TEST-1" });
  await expect(page.locator(".thread-run-anchor").filter({ has: card }).last()).toBeFocused();
  await expect(card.getByText("Updated the navigation.")).toBeVisible();
  await expect(card.getByRole("button", { name: "Open in Code", exact: true })).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Session panes" })).toBeHidden();
});
