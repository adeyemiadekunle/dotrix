import { expect, test, type Page, type Response } from "@playwright/test";

import { expectComposerMode, pickSelect, signUp } from "./helpers";

// Chat on the API: conversations in a project and across projects, and Kai's coding sessions in the same list.
// The e2e backend runs the agents on a rule-based model: "Create issue: <title>" asks to create
// that issue (which waits for approval); anything else is echoed back.

const slugOf = (page: Page) => new URL(page.url()).pathname.split("/")[2]!;

/** A docs-only project, made through the API. */
async function addProject(page: Page, name: string, key: string) {
  await page.evaluate(
    async ({ slug, name, key }) => {
      const h = { "Content-Type": "application/json", "X-Requested-With": "e2e" };
      const ws = (await (await fetch("/v1/workspaces", { headers: h })).json()) as { id: string; slug: string }[];
      const w = ws.find((x) => x.slug === slug)!;
      const r = await fetch(`/v1/workspaces/${w.id}/projects`, {
        method: "POST",
        headers: h,
        body: JSON.stringify({ key, name, source: "docs_only", description: "", access: "workspace" }),
      });
      if (!r.ok) throw new Error(`project: ${r.status}`);
    },
    { slug: slugOf(page), name, key },
  );
}

async function openChat(page: Page, search = "?project=KUM") {
  const params = new URLSearchParams(search);
  const project = params.get("project") ?? "KUM";
  await page.goto(`/w/${slugOf(page)}/chat?project=${encodeURIComponent(project)}`);
  await expect(page.getByRole("textbox", { name: "Message", exact: true })).toBeVisible();
}

async function pickChatOption(page: Page, label: "Approvals", name: string | RegExp) {
  const picker = page.getByRole("combobox", { name: label, exact: true });
  await picker.click();
  // Each picker under the message box keeps its own list.
  const menu = page.getByRole("listbox", { name: label, exact: true });
  const option = menu.getByRole("option", { name, exact: true });
  const selected = (await option.innerText()).trim();
  await option.click();
  await expect(picker).toContainText(selected);
  await expect(menu).toBeHidden();
  return selected;
}

// Every mode lives in the + menu; the selected mode is marked when it is reopened.
async function pickMode(page: Page, name: "Discuss" | "Plan" | "Build" | "Review") {
  const plus = page.getByRole("button", { name: /^(Chat options|Project and mode|Mode)$/ });
  const menu = page.getByRole("dialog", { name: /^(Chat options|Project and mode|Mode)$/ });
  if (!(await menu.isVisible())) await plus.click();
  await menu.getByRole("button", { name, exact: true }).click();
  await expect(menu).toBeHidden();
  await plus.click();
  await expect(menu.getByRole("button", { name, exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");
}

test("project chat has no runtime selector and runs in every mode", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await page.route("**/v1/workspaces/*/models", (route) =>
    route.fulfill({
      json: [
        { id: "anthropic:test", provider: "anthropic", name: "Anthropic test", source: "personal" },
        { id: "openai:test", provider: "openai", name: "OpenAI test", source: "personal" },
      ],
    }),
  );
  await openChat(page, "?project=KUM");
  await page.getByRole("button", { name: /^(Chat options|Project and mode|Mode)$/ }).click();
  await expect(page.getByRole("combobox", { name: "Chat runtime", exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await pickMode(page, "Plan");
  await expect(page.getByRole("combobox", { name: "Model", exact: true })).toBeVisible();
  await pickMode(page, "Build");
  await page.route("**/v1/workspaces/*/projects/*/agent/runs", (route) => route.fulfill({ status: 422, json: { detail: "Test only" } }));
  const submitted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/agent/runs"));
  await page.getByLabel("Message", { exact: true }).fill("What is in the project?");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  const body = (await submitted).postDataJSON();
  expect(body).toMatchObject({ model: "anthropic:test", work_mode: "build", agent: "auto" });
  expect(body.chat_runtime ?? null).toBeNull();
});

test("the agents answer, and a change waits for approval before it happens", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await openChat(page, "?project=KUM");

  const box = page.getByLabel("Message", { exact: true });
  await box.fill("What's open?");
  await box.press("Enter");
  await expect(page).toHaveURL((url) => url.pathname.endsWith("/chat") && url.searchParams.get("project") === "KUM" && Boolean(url.searchParams.get("thread")));
  await expect(page.locator('[data-sender="assistant"] [data-slot="chat-message-bubble"]').getByText("Test model reply: What's open?")).toBeVisible({
    timeout: 30_000,
  });
  const ask = page.locator('[data-sender="user"]');
  await expect(ask.getByRole("img", { name: "Read by Nova", exact: true })).toBeVisible();
  await expect(ask.getByText("Read by Nova", { exact: true })).toHaveCount(0);
  await expect(ask.getByText("Discuss", { exact: true })).toHaveCount(0);
  await expectComposerMode(page, "Discuss");
  await expect(page.getByRole("button", { name: "Steps", exact: true })).toHaveCount(0);

  await page.getByRole("button", { name: "Chat history", exact: true }).click();
  const history = page.getByLabel("Chat history", { exact: true }).filter({ has: page.locator("time") });
  await expect(history.locator("time")).toHaveAttribute("datetime", /^\d{4}-\d{2}-\d{2}T/);
  await page.keyboard.press("Escape");

  // A second instruction continues in the same project thread.
  await openChat(page, "?project=KUM");
  await expect(page.getByText("Test model reply: What's open?", { exact: true })).toBeVisible();
  await pickChatOption(page, "Approvals", "Manual"); // a personal workspace starts on Accept edits
  await page.getByLabel("Message", { exact: true }).fill("Create issue: Add dark mode");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await expect(page.getByText("1 change waits for your approval")).toBeVisible();
  const dock = page.getByRole("region", { name: "Pending decisions" });
  const change = dock.locator(".change", { hasText: "Create issue" });
  await expect(box).toBeInViewport();
  await expect(change.getByText("Waiting for your decision")).toBeVisible();
  const projectChat = page.url();
  const tool = page.getByRole("list", { name: "Tool activity" }).getByRole("listitem").filter({ hasText: "Create issue" });
  await expect(tool).toContainText("Waiting for approval");
  const callId = await tool.getAttribute("data-tool-call-id");
  expect(callId).toMatch(/^[a-f0-9]{64}$/);
  await page.reload();
  await expect(tool).toContainText("Waiting for approval");
  await expect(tool).toHaveAttribute("data-tool-call-id", callId!);
  await page.goto(`/w/${slugOf(page)}`);
  const notice = page.getByRole("region", { name: "Waiting for you" });
  await expect(notice.getByRole("button", { name: /Nova needs your approval.*Add dark mode/ })).toBeVisible();
  await notice.getByRole("button", { name: /Nova needs your approval.*Add dark mode/ }).click();
  await expect(page).toHaveURL(/\/inbox\?n=/);
  await expect(page.getByRole("tab", { name: "Needs you 1" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open Project Chat" })).toBeVisible();
  const inboxChange = page.locator(".change", { hasText: "Create issue" });
  await expect(inboxChange.getByText("Waiting for your decision")).toBeVisible();
  const decision = page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/decisions"));
  await inboxChange.getByRole("button", { name: "Approve" }).click();
  expect((await decision).ok()).toBe(true);
  await page.goto(projectChat);
  await expect(page.getByText("Create issue: Add dark mode", { exact: true })).toBeVisible();
  await expect(page.getByText("Waiting for your decision", { exact: true })).toHaveCount(0);
  await expect(tool).toContainText("Completed");
  await expect(tool).toHaveAttribute("data-tool-call-id", callId!);
  await expect(tool).toHaveCount(1);

  // The run resumes in the background and creates the issue; the board shows it once it exists.
  await expect(async () => {
    await page.goto(`/w/${slugOf(page)}/p/KUM/board`);
    await expect(page.getByRole("region", { name: "Backlog", exact: true })).toBeVisible();
    await expect(page.getByText("Add dark mode")).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
});

test("Echo’s live approval appears in Inbox, opens the exact Chat card and clears after decision", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Approval parity", "PAR");
  await openChat(page, "?project=PAR");
  await pickMode(page, "Build");
  await pickChatOption(page, "Approvals", "Manual");
  const message = page.getByRole("textbox", { name: "Message", exact: true });
  await message.fill("Involve documentation: approval parity fixture");
  await message.press("Enter");
  const specialist = page.locator("[data-specialist-task]").filter({ hasText: "Echo" });
  await expect(specialist).toContainText("Waiting for approval", { timeout: 30_000 });
  const childAnchor = await specialist.getAttribute("id");
  expect(childAnchor).toMatch(/^chat-run-/);
  const approval = page.locator(".change", { hasText: "docs/approval-parity.md" });
  await expect(approval.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
  const overlay = page.getByRole("region", { name: "Waiting for you" });
  await expect(overlay).toHaveCSS("position", "fixed");
  await expect(async () => {
    const alert = await overlay.boundingBox();
    const composer = await message.boundingBox();
    expect(alert && composer && alert.y + alert.height < composer.y).toBe(true);
  }).toPass();

  await page.getByRole("navigation", { name: "Main", exact: true }).getByRole("button", { name: "Home", exact: true }).click();
  const bell = page.locator(".topbar").getByRole("button", { name: "Notifications", exact: true });
  const popover = page.getByRole("dialog", { name: "Notifications", exact: true });
  await bell.click();
  await expect(popover).toContainText("Approval parity");
  await expect(popover).toContainText("Write the approval parity fixture");
  await expect(popover.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
  await popover.getByRole("button", { name: "Open Inbox", exact: true }).click();
  const needs = page.getByRole("tab", { name: "Needs you 1" });
  await needs.click();
  const row = page.locator("#inbox-list").getByRole("button", { name: /Echo needs your approval/ });
  await row.click();
  await expect(approval.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
  await expect(approval.getByText("A verified document change.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Open Project Chat", exact: true }).click();
  await expect(page).toHaveURL(/focusRun=/);
  await expect(specialist).toBeFocused();
  const decided = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/decisions"));
  await approval.getByRole("button", { name: "Approve", exact: true }).click();
  expect((await decided).ok()).toBe(true);
  await expect(specialist).toContainText("Done");
  await page.getByRole("navigation", { name: "Main", exact: true }).getByRole("button", { name: "Home", exact: true }).click();
  await bell.click();
  await expect(popover.getByText("Nothing needs your approval.")).toBeVisible();
  await popover.getByRole("button", { name: "Open Inbox", exact: true }).click();
  await page.getByRole("tab", { name: "Needs you", exact: true }).click();
  await expect(page.locator("#inbox-list").getByRole("button", { name: /Echo needs your approval|Echo approval resolved/ })).toHaveCount(0);
  await page.getByRole("tab", { name: "All", exact: true }).click();
  await expect(page.locator("#inbox-list").getByRole("button", { name: /Echo approval resolved/ })).toBeVisible();
});

test("a specialist card shows authorized details on its originating turn", async ({ page }, testInfo) => {
  await signUp(page);
  await addProject(page, "Specialist activity", "SPA");
  await openChat(page, "?project=SPA");

  const childId = "54a029b5-0837-4e1b-a767-b2d09dcfe8e6";
  let redacted = false;
  await page.route("**/agent/runs/*/tasks", (route) => {
    const parentId = new URL(route.request().url()).pathname.split("/").at(-2);
    return route.fulfill({
      json: [
        {
          id: childId,
          parent_run_id: parentId,
          agent: "reviewer",
          status: "completed",
          message: redacted ? "Specialist details are unavailable" : "Review the release plan",
          task_result: redacted
            ? null
            : {
                summary: "The release checklist covers rollback.",
                findings: ["A rollback owner is named."],
                risks: ["The on-call handoff remains open."],
                evidence: ["requirements/release.md:12"],
              },
        },
      ],
    });
  });

  const message = page.getByRole("textbox", { name: "Message", exact: true });
  await message.fill("Check the release assumptions.");
  await message.press("Enter");
  const turn = page.locator(".thread-run-anchor").filter({ has: page.getByText("Check the release assumptions.", { exact: true }) });
  const card = turn.locator("[data-specialist-task]");
  const trigger = card.getByRole("button", { name: /Juno.*Review the release plan/ });
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await expect(card.getByRole("status")).toHaveText("Done");
  await expect(card.getByText("The release checklist covers rollback.")).toBeHidden();
  await trigger.click();
  await expect(card.getByText("The release checklist covers rollback.")).toBeVisible();
  await expect(card.getByRole("list", { name: "Findings", exact: true })).toContainText("A rollback owner is named.");
  await expect(card.getByRole("list", { name: "Risks", exact: true })).toContainText("The on-call handoff remains open.");
  await expect(card.getByRole("list", { name: "Evidence", exact: true })).toContainText("requirements/release.md:12");

  await page.setViewportSize({ width: 390, height: 740 });
  await expect.poll(() => card.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await card.screenshot({ path: testInfo.outputPath("specialist-card-phone.png"), animations: "disabled" });
  redacted = true;
  const link = new URL(page.url());
  link.searchParams.set("focusRun", childId);
  await page.goto(link.toString());
  await expect(card).toBeFocused();
  await expect(card.getByRole("button", { name: "Juno", exact: true })).toHaveAttribute("aria-expanded", "true");
  await expect(card.getByRole("status")).toHaveText("Done");
  await expect(card.locator(".specialist-card-details").getByText("Specialist details are unavailable")).toBeVisible();
  await expect(card.getByText("Review the release plan")).toHaveCount(0);
  await expect(card.getByRole("list", { name: "Evidence", exact: true })).toHaveCount(0);
});

test("in Accept edits what you ask for goes through, approved by you", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await openChat(page, "?project=KUM");
  await expect(page.getByRole("combobox", { name: "Approvals", exact: true })).toContainText("Accept edits");
  await page.getByLabel("Message", { exact: true }).fill("Create issue: Add search");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await expect(page.getByText(/Done\./)).toBeVisible();
  await expect(page.getByText("1 change waits for your approval")).toHaveCount(0);
  await expect(async () => {
    await page.goto(`/w/${slugOf(page)}/p/KUM/board`);
    await expect(page.getByRole("region", { name: "Backlog", exact: true })).toBeVisible();
    await expect(page.getByText("Add search")).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
});

test("a specialist mention keeps Nova as the adviser", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await openChat(page, "?project=KUM");
  await page.getByLabel("Message", { exact: true }).fill("@Vega Who else ships multi-zone?");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await expect(page.getByText(/Who else ships multi-zone/).last()).toBeVisible();
  await expect(page.locator('.kunl-message[data-sender="assistant"] .who b').last()).toHaveText("Nova", { timeout: 30_000 });
});

test("the + menu opens and cancels without touching the draft", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await openChat(page, "?project=KUM");

  const box = page.getByLabel("Message", { exact: true });
  const plus = page.getByRole("button", { name: "Chat options", exact: true });
  const menu = page.getByRole("dialog", { name: /^(Chat options|Project and mode|Mode)$/ });

  await plus.click();
  await expect(menu).toBeVisible();
  // Clicking where the pill is cancels (the veil catches it) and an empty box stays empty.
  const r = (await plus.boundingBox())!;
  await page.mouse.click(r.x + r.width / 2, r.y + r.height / 2);
  await expect(menu).toBeHidden();
  await expect(box).toHaveText("");

  await box.fill("Ship it");
  await plus.click();
  await expect(menu).toBeVisible();
  await page.mouse.click(600, 20); // a click away cancels, and the draft is untouched
  await expect(menu).toBeHidden();
  await expect(box).toHaveText("Ship it");

  // A typed @ still opens the same list, and a pick removes the trigger.
  await box.fill("Ship it @");
  const suggestions = page.getByRole("listbox", { name: "Modes" });
  await expect(suggestions).toBeVisible();
  await suggestions.getByRole("option", { name: "Plan", exact: true }).click();
  await expect(box).toHaveText("Ship it ");
  await expectComposerMode(page, "Plan");
});

test("one conversation moves from Discuss to Plan to Build, and the plan is kept to build from", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await openChat(page, "?project=KUM");

  const recorded: Response[] = [];
  page.on("response", (response) => {
    if (response.request().method() === "POST" && response.url().endsWith("/agent/runs") && response.status() === 202) recorded.push(response);
  });
  await expectComposerMode(page, "Discuss");
  await page.getByLabel("Message", { exact: true }).fill("How would refunds work?");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await expect(page.getByText("Test model reply: How would refunds work?")).toBeVisible({ timeout: 30_000 });
  // Sent at once: the reply can show before the page sees the run end; the message still goes as a new one.

  await pickMode(page, "Plan");
  await page.getByLabel("Message", { exact: true }).fill("Save plan: Refunds; Add refund(); Test it");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  const card = page.getByRole("group", { name: "Plan version 1" });
  await expect(card.getByText("Refunds", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(card.getByText("Test it")).toBeVisible();
  await expect(card.getByText("after 1")).toBeVisible();
  await expect(page.getByText("Saved the plan; switch to Build to carry it out.")).toBeVisible();

  // Building from the plan says which version, in Build mode; the conversation then stays in Build.
  await card.getByRole("button", { name: "Build this plan" }).click();
  await expect(page.getByText("Test model reply: Build plan version 1: Refunds")).toBeVisible({ timeout: 30_000 });
  const runs = await Promise.all(recorded.map((response) => response.json()));
  expect(runs.map((run) => run.work_mode)).toEqual(["discuss", "plan", "build"]);
  expect(runs[0]?.thread_id).toBeTruthy();
  expect(runs.map((run) => run.thread_id)).toEqual([runs[0].thread_id, runs[0].thread_id, runs[0].thread_id]);
  await expect(page.locator('.kunl-message[data-sender="user"] .badge')).toHaveCount(0);
  await expectComposerMode(page, "Build");
});

test("workspace Chat requires a project while Code opens standalone private session setup", async ({ page }) => {
  await signUp(page);
  const slug = slugOf(page);
  await page.goto(`/w/${slug}/chat`);
  await expect(page.getByText("Start a project to chat")).toBeVisible();
  await page.goto(`/w/${slug}/codes?new=1`);
  await expect(page.getByText("New private session")).toBeVisible();
  await expect(page.getByRole("main").getByRole("button", { name: "New session", exact: true })).toHaveCount(1);
});

test("active project chat can queue, cancel, and steer without losing a failed draft", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Kumove", "KUM");
  await openChat(page, "?project=KUM");
  await page.getByLabel("Message", { exact: true }).fill("Check the project");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await expect(page.getByText("Test model reply: Check the project")).toBeVisible({ timeout: 30_000 });
  const location = page.url();
  let entries: Record<string, unknown>[] = [];
  let reject = false;
  const runsResponse = await page.request.get(
    new URL(
      await page.evaluate(async () => {
        const [ws] = await (await fetch("/v1/workspaces")).json();
        const projects = await (await fetch(`/v1/workspaces/${ws.id}/projects`)).json();
        return `/v1/workspaces/${ws.id}/projects/${projects.find((p: { key: string }) => p.key === "KUM").id}/agent/runs`;
      }),
      page.url(),
    ).toString(),
  );
  const runs = (await runsResponse.json()) as { id: string; status: string }[];
  await page.route("**/agent/runs?**", (route) => route.fulfill({ json: runs.map((run) => ({ ...run, status: "running", reply: null })) }));
  await page.route("**/agent/runs/*/stream", (route) =>
    route.fulfill({ contentType: "text/event-stream", body: 'event: activity\ndata: {"text":"Reading evidence"}\n\n' }),
  );
  await page.route("**/agent/threads/*/inputs**", async (route) => {
    const request = route.request();
    if (request.method() === "GET") return route.fulfill({ json: entries });
    if (request.method() === "DELETE") {
      const id = request.url().split("/").at(-1);
      entries = entries.map((item) => (item.id === id ? { ...item, status: "cancelled" } : item));
      return route.fulfill({ json: entries.find((item) => item.id === id) });
    }
    if (reject) return route.fulfill({ status: 409, json: { detail: "The turn has just finished" } });
    const body = request.postDataJSON() as { message: string; kind: string; client_id: string };
    const item = {
      ...body,
      id: body.client_id,
      status: "pending",
      run_id: crypto.randomUUID(),
      delivered_run_id: null,
      error: null,
      created_at: new Date().toISOString(),
    };
    entries = [item, ...entries];
    return route.fulfill({ status: 202, json: item });
  });
  try {
    await page.goto(location);
    const delivery = page.getByLabel("Delivery action", { exact: true });
    const box = page.getByLabel("Message", { exact: true });
    const stop = page.getByRole("button", { name: "Stop" });
    await expect(stop).toBeVisible();
    await expect(delivery).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Send", exact: true })).toHaveCount(0);
    await box.fill("  ");
    await expect(delivery).toHaveCount(0);
    await box.fill("Compare the alternatives afterward");
    await expect(delivery).toHaveAttribute("data-value", "queue");
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeEnabled();
    await expect(stop).toBeVisible();
    await box.press("Enter");
    await expect(box).toHaveText("");
    await expect(delivery).toHaveCount(0);
    await expect(page.getByRole("list", { name: "Queued and steering" }).getByText("Compare the alternatives afterward")).toBeVisible();
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(page.getByText("Compare the alternatives afterward")).toBeHidden();
    await box.fill("Only consider self-hosted options");
    await pickSelect(page, delivery, "Steer this turn");
    await box.fill("");
    await expect(delivery).toHaveCount(0);
    await box.fill("Only consider self-hosted options");
    await expect(delivery).toHaveAttribute("data-value", "steer");
    reject = true;
    await box.press("Enter");
    await expect(page.getByRole("region", { name: "Notifications" }).getByText("The turn has just finished")).toBeVisible();
    await expect(box).toHaveText("Only consider self-hosted options");
    reject = false;
    await expect(box).toBeEnabled();
    await box.press("Enter");
    await expect(page.locator(".chat-input-message", { hasText: "Only consider self-hosted options" })).toBeVisible();
    await expect(delivery).toHaveCount(0);
    expect(entries[0]?.kind).toBe("steer");
  } finally {
    // Polling may leave a route.fetch response active when the assertions finish.
    await page.unrouteAll({ behavior: "wait" });
  }
});

test("selected chat outcomes preview project visibility, retry safely and retain private provenance", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Publication", "PUB");
  await openChat(page, "?project=PUB");
  await page.getByLabel("Message", { exact: true }).fill("Private discussion about database choices");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await page.getByRole("button", { name: "Save reply to project", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Save reply to project", exact: true });
  await expect(dialog).toBeVisible();
  const panel = dialog.getByRole("region", { name: "Publish selected outcome", exact: true });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const desktop = page.viewportSize()!;
  for (const viewport of [desktop, { width: 390, height: 740 }]) {
    await page.setViewportSize(viewport);
    await expect
      .poll(() =>
        dialog.evaluate((el) => {
          const bounds = el.getBoundingClientRect();
          const heading = el.querySelector("h2")!.getBoundingClientRect();
          const destination = el.querySelector('[aria-label="Destination"]')!.getBoundingClientRect();
          const title = el.querySelector("input")!.getBoundingClientRect();
          return {
            padded: heading.x - bounds.x >= 16,
            aligned: Math.abs(heading.x - destination.x) < 1,
            spaced: title.y - destination.bottom >= 14,
            fits: bounds.left >= 8 && bounds.right <= window.innerWidth - 8 && el.scrollWidth <= el.clientWidth + 1,
          };
        }),
      )
      .toEqual({ padded: true, aligned: true, spaced: true, fits: true });
  }
  await page.setViewportSize(desktop);
  await panel.getByLabel("Outcome title", { exact: true }).fill("Database decision");
  await panel.getByLabel("Selected content", { exact: true }).fill("Use PostgreSQL. Rationale: transactions. Open question: hosting.");
  await panel.getByRole("button", { name: "Preview publication", exact: true }).click();
  await expect(panel).toContainText("People with access to this project");
  await expect(panel.getByLabel("Publication preview", { exact: true })).not.toContainText("Private discussion");
  const publish = panel.getByRole("button", { name: "Publish to project", exact: true });
  await expect(publish).toBeDisabled();
  await panel.getByRole("checkbox").check();
  const requests: { request_id: string; content: string }[] = [];
  await page.route("**/agent/runs/*/publications", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    requests.push(route.request().postDataJSON());
    // Simulate a lost response after the real service committed the publication.
    if (requests.length === 1) {
      await route.fetch();
      return route.abort("failed");
    }
    return route.continue();
  });
  await publish.click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel).toContainText("Use PostgreSQL");
  await publish.click();
  await expect(panel).toBeHidden();
  expect(requests).toHaveLength(2);
  expect(requests[0]).toEqual(requests[1]);
  await expect(page.getByRole("button", { name: "Open shared requirements", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Open shared requirements", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save reply to project", exact: true }).click();
  await pickSelect(page, panel.getByLabel("Destination", { exact: true }), "Task");
  await panel.getByLabel("Outcome title", { exact: true }).fill("Implement database");
  await panel.getByLabel("Selected content", { exact: true }).fill("Add the schema. Acceptance: migrations run. Hosting remains open.");
  await panel.getByRole("button", { name: "Preview publication", exact: true }).click();
  await expect(panel).toContainText("A new unassigned task, To do");
  await panel.getByRole("checkbox").check();
  await publish.click();
  await expect(page.getByRole("button", { name: "Open shared task PUB-1", exact: true })).toBeVisible();
});

test("decision publication pins the reviewed predecessor and shares versioned supersession links", async ({ page }) => {
  await signUp(page);
  await addProject(page, "Decisions", "DEC");
  const base = await page.evaluate(async () => {
    const h = { "Content-Type": "application/json", "X-Requested-With": "e2e" };
    const [ws] = await (await fetch("/v1/workspaces")).json();
    const projects = await (await fetch(`/v1/workspaces/${ws.id}/projects`)).json();
    const project = projects.find((item: { key: string }) => item.key === "DEC");
    const root = `/v1/workspaces/${ws.id}/projects/${project.id}`;
    const saved = await fetch(`${root}/knowledge/files/decisions/original.md`, {
      method: "PUT",
      headers: h,
      body: JSON.stringify({ content: "# Original choice\n\nHuman rationale v1", base_version: 0 }),
    });
    if (!saved.ok) throw new Error(`knowledge: ${saved.status}`);
    const task = await fetch(`${root}/issues`, { method: "POST", headers: h, body: JSON.stringify({ title: "Implementation task" }) });
    if (!task.ok) throw new Error(`task: ${task.status}`);
    return root;
  });
  await openChat(page, "?project=DEC");
  await page.getByLabel("Message", { exact: true }).fill("Discuss a replacement decision");
  await page.getByLabel("Message", { exact: true }).press("Enter");
  await page.getByRole("button", { name: "Save reply to project", exact: true }).click();
  const panel = page.getByRole("region", { name: "Publish selected outcome", exact: true });
  await pickSelect(page, panel.getByLabel("Destination", { exact: true }), "Decisions");
  await panel.getByLabel("Outcome title", { exact: true }).fill("Replacement choice");
  await panel.getByLabel("Selected content", { exact: true }).fill("Replacement rationale and scope");
  await panel.getByLabel("Supersede decision", { exact: true }).click();
  await expect(page.getByRole("option", { name: "decisions/original.md", exact: true })).toHaveCount(1);
  await page.getByRole("option", { name: "decisions/original.md", exact: true }).click();
  await pickSelect(page, panel.getByLabel("Link existing task", { exact: true }), /^DEC-1\b/);
  await panel.getByRole("button", { name: "Preview publication", exact: true }).click();
  await expect(panel).toContainText("Human rationale v1");
  await expect(panel).toContainText("The previous decision's text is retained");
  // Another person's correction invalidates this preview; no automatic new-version admission.
  await page.evaluate(async (root) => {
    const r = await fetch(`${root}/knowledge/files/decisions/original.md`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", "X-Requested-With": "e2e" },
      body: JSON.stringify({ content: "# Original choice\n\nHuman correction v2", base_version: 1 }),
    });
    if (!r.ok) throw new Error(`correction: ${r.status}`);
  }, base);
  await panel.getByRole("checkbox").check();
  await panel.getByRole("button", { name: "Publish to project", exact: true }).click();
  await expect(panel.getByRole("alert")).toContainText("Linked knowledge changed");
  await expect(panel).toContainText("Human rationale v1");
  await panel.getByRole("button", { name: "Edit selection", exact: true }).click();
  await panel.getByRole("button", { name: "Preview publication", exact: true }).click();
  await expect(panel).toContainText("Human correction v2");
  await expect(panel.getByRole("button", { name: "Publish to project", exact: true })).toBeDisabled();
  await panel.getByRole("checkbox").check();
  await panel.getByRole("button", { name: "Publish to project", exact: true }).click();
  await expect(panel).toBeHidden();
  await page.getByRole("button", { name: "Open shared decisions", exact: true }).click();
  const links = page.getByRole("region", { name: "Shared document relationships", exact: true });
  await expect(links.getByRole("button", { name: /Supersedes.*decisions\/original.md/ })).toBeVisible();
  await links.getByRole("button", { name: /Supersedes.*decisions\/original.md/ }).click();
  await expect(links.getByRole("button", { name: /Superseded by/ })).toBeVisible();
  await expect(page.locator(".kn-grid")).toContainText("Human correction v2");
});
