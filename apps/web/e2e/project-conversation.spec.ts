import { expect, test, type Page } from "@playwright/test";

import { signUpWithProject } from "./helpers";

const writes = { "X-Requested-With": "e2e" };

async function switchOn(page: Page, projectUrl: string) {
  const response = await page.request.patch(projectUrl, { headers: writes, data: { unified_conversation: true } });
  expect(response.ok()).toBe(true);
}

async function sendBeforeRollout(page: Page, projectUrl: string, message: string) {
  const start = await page.request.post(`${projectUrl}/agent/runs`, { headers: writes, data: { message } });
  expect(start.status()).toBe(202);
  const run = (await start.json()) as { id: string; thread_id: string };
  await expect
    .poll(async () => {
      const response = await page.request.get(`${projectUrl}/agent/runs/${run.id}`);
      return (await response.json()).status;
    })
    .toBe("completed");
  return run;
}

test("Project Chat stays in one place, with private history you can resume", async ({ page }, testInfo) => {
  const { workspace, key, project } = await signUpWithProject(page, "Launch project", "LCH");
  const home = `/w/${workspace.slug}/p/${key}/chat`;
  const projectUrl = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  const primary = await sendBeforeRollout(page, projectUrl, "What is our launch checklist?");
  const past = await sendBeforeRollout(page, projectUrl, "What is the mobile release plan?");
  expect(past.thread_id).not.toBe(primary.thread_id);
  await switchOn(page, projectUrl);

  const composer = page.getByLabel("Message", { exact: true });
  const reply = (text: string) => page.locator('[data-sender="assistant"]').getByText(`Test model reply: ${text}`, { exact: true });
  const mainNav = page.getByRole("navigation", { name: "Main" });

  await page.goto(`/w/${workspace.slug}/p/${key}`);
  await expect(reply("What is our launch checklist?")).toBeVisible();
  await expect(page.locator(".project-code-chat .project-code-composer")).toBeVisible();
  await expect(page.locator(".project-code-reply").getByText("Test model reply: What is our launch checklist?")).toBeVisible();
  const author = page.locator(".project-reply-author").first();
  const icon = await author.locator(".project-reply-avatar").boundingBox();
  const name = await author.getByText("Nova", { exact: true }).boundingBox();
  expect(icon && name).not.toBeNull();
  expect(Math.abs(icon!.y + icon!.height / 2 - name!.y - name!.height / 2)).toBeLessThanOrEqual(1);
  expect(icon!.x + icon!.width).toBeLessThan(name!.x);
  await page.getByRole("combobox", { name: "Model", exact: true }).click();
  await expect(page.getByRole("option", { name: /rules/i })).toBeVisible();
  await page.keyboard.press("Escape");

  await expect(reply("What is the mobile release plan?")).toHaveCount(0);
  const chatTab = page.getByRole("navigation", { name: "Project views" }).getByRole("button", { name: "Chat", exact: true });
  await expect(chatTab).toBeVisible();
  await expect(chatTab.locator("svg path")).toHaveCount(2); // Two overlapping Lucide chat bubbles.
  await expect(mainNav.getByRole("button", { name: /^(Expand|Collapse) sidebar$/ }).locator("svg path")).toHaveAttribute("d", "M7 16V8");
  await expect(page.getByRole("button", { name: "Show work panel" }).locator("svg path")).toHaveAttribute("d", "M17 16V8");
  await expect(mainNav.getByRole("button", { name: /^(Chat|Code)$/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^(New brief|Start Kai run|Compact conversation)$/ })).toHaveCount(0);
  // The copy tooltip sits at the right edge of the chat header. Hovering it
  // must not widen any ancestor scroller and put a horizontal bar below the composer.
  const copyLink = page.getByRole("button", { name: "Copy link to conversation" });
  const overflow = () =>
    copyLink.evaluate((element) => {
      let current: Element | null = element;
      const results: number[] = [];
      while (current) {
        results.push(Math.max(0, current.scrollWidth - current.clientWidth));
        current = current.parentElement;
      }
      return results;
    });
  const agentsButton = page.getByRole("button", { name: "Agents in this thread", exact: true });
  const workButton = page.getByRole("button", { name: "Show work panel", exact: true });
  const controls = await Promise.all([copyLink.boundingBox(), agentsButton.boundingBox(), workButton.boundingBox()]);
  const [copyBox, agentsBox, workBox] = controls;
  expect(controls.every(Boolean)).toBe(true);
  expect(copyBox!.x + copyBox!.width).toBeLessThanOrEqual(agentsBox!.x);
  expect(agentsBox!.x + agentsBox!.width).toBeLessThanOrEqual(workBox!.x);

  const beforeHover = await overflow();
  await copyLink.hover();
  await expect.poll(overflow).toEqual(beforeHover);
  await composer.hover();

  await page.getByRole("button", { name: "Show work panel" }).click();
  await expect(page.getByRole("complementary", { name: "Session panes" })).toContainText("Kai’s work will appear here");
  await page.screenshot({ path: testInfo.outputPath("project-chat-work-panel.png"), animations: "disabled" });
  await page.getByRole("button", { name: "Close all panes" }).click();
  await expect(page.getByRole("complementary", { name: "Session panes" })).toHaveCount(0);

  await composer.fill("Add the launch owner to our checklist");
  await composer.press("Enter");
  await expect(reply("Add the launch owner to our checklist")).toBeVisible();
  const agents = page.getByRole("button", { name: "Agents in this thread", exact: true });
  await agents.click();
  const agentPanel = page.getByRole("dialog", { name: "Agents in this thread" });
  const recentActivity = agentPanel.getByRole("region", { name: "Recent activity" });
  await expect(recentActivity.getByRole("button", { name: /What is our launch checklist/ })).toBeVisible();
  await expect(agentPanel.getByText("What is the mobile release plan", { exact: false })).toHaveCount(0);
  await page.keyboard.press("Escape");

  const threads = await page.request.get(`/v1/workspaces/${workspace.id}/threads?project_id=${project.id}`);
  expect((await threads.json()).map((t: { thread_id: string }) => t.thread_id)).toEqual([primary.thread_id, past.thread_id]);

  await page.getByRole("button", { name: "Chat history", exact: true }).click();
  await page.getByRole("button", { name: /^What is the mobile release plan(?: |$)/ }).click();
  await expect(reply("What is the mobile release plan?")).toBeVisible();
  await expect(composer).toBeVisible();
  await agents.click();
  await expect(agentPanel.getByText("What is the mobile release plan", { exact: false })).toBeVisible();
  await expect(agentPanel.getByText("What is our launch checklist", { exact: false })).toHaveCount(0);
  await page.keyboard.press("Escape");

  await expect(composer).toBeVisible();
  const historyLink = `/w/${workspace.slug}/chat?thread=${past.thread_id}&project=${key}`;
  await page.goto(historyLink);
  await expect(page).toHaveURL((url) => url.pathname === home && url.searchParams.get("thread") === past.thread_id);
  await expect(reply("What is the mobile release plan?")).toBeVisible();
  await page.getByRole("button", { name: "Chat history", exact: true }).click();
  await page.getByRole("button", { name: /^What is our launch checklist(?: |$)/ }).click();
  await expect(page).toHaveURL((url) => url.pathname === home && url.searchParams.get("thread") === primary.thread_id);
  await page.reload();
  await expect(reply("Add the launch owner to our checklist")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("one-project-conversation.png"), animations: "disabled" });
  // A copied pre-cutover project URL keeps its thread and anchor.
  await page.goto(`/w/${workspace.slug}/p/${key}/conversation?thread=${past.thread_id}#archive`);
  await expect(page).toHaveURL((url) => url.pathname === home && url.searchParams.get("thread") === past.thread_id && url.hash === "#archive");
  await expect(reply("What is the mobile release plan?")).toBeVisible();
  await page.goto(`/w/${workspace.slug}`);
  await expect(page.getByRole("button", { name: "Agents", exact: true })).toBeVisible();

  const oldPost = await page.request.post(`${projectUrl}/agent/runs`, {
    headers: writes,
    data: { message: "Resume the prior chat", thread_id: past.thread_id },
  });
  expect(oldPost.status()).toBe(202);
  const compact = await page.request.post(`${projectUrl}/agent/threads/${primary.thread_id}/compact`, { headers: writes, data: {} });
  expect(compact.status()).toBe(409);
});

test("the compact composer grows with a draft and fits a phone and the work panel", async ({ page }, testInfo) => {
  const { workspace, key } = await signUpWithProject(page, "Composer project", "COM");
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  const form = page.locator(".project-code-composer");
  const message = page.getByRole("textbox", { name: "Message", exact: true });
  const options = page.getByRole("button", { name: "Chat options", exact: true });
  const send = form.getByRole("button", { name: "Send", exact: true });
  await expect(message).toBeVisible();
  const idle = (await form.boundingBox())!;
  const editor = (await message.boundingBox())!;
  const plus = (await options.boundingBox())!;
  expect(editor.x).toBeGreaterThan(plus.x + plus.width);
  expect(Math.abs(editor.y + editor.height / 2 - plus.y - plus.height / 2)).toBeLessThan(6);
  await options.click();
  await expect(page.getByRole("button", { name: "Plan", exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await message.fill("Compare both options.\nInclude the release impact.\nList what remains open.");
  await expect.poll(async () => (await form.boundingBox())!.height).toBeGreaterThan(idle.height + 35);
  await expect(send).toBeEnabled();
  await message.fill("");
  await expect.poll(async () => (await form.boundingBox())!.height).toBe(idle.height);
  await page.screenshot({ path: testInfo.outputPath("composer-desktop.png"), animations: "disabled" });

  await page.setViewportSize({ width: 390, height: 740 });
  await expect(message).toBeInViewport();
  await expect(options).toBeInViewport();
  await expect(send).toBeInViewport();
  await expect.poll(() => form.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await message.fill("Read the launch notes first.\nThen summarize the tradeoffs.");
  await expect(send).toBeInViewport();
  await page.screenshot({ path: testInfo.outputPath("composer-phone.png"), animations: "disabled" });

  await page.setViewportSize({ width: 1179, height: 812 });
  await page.getByRole("button", { name: "Show work panel" }).click();
  await expect(page.getByRole("complementary", { name: "Session panes" })).toBeVisible();
  await expect(message).toBeInViewport();
  await expect(send).toBeInViewport();
  await expect.poll(() => form.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: testInfo.outputPath("composer-work-panel.png"), animations: "disabled" });
});

test("new replies preserve history reading until you jump to latest", async ({ page }) => {
  const { workspace, key } = await signUpWithProject(page, "Long conversation", "LNG");
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  const message = page.getByRole("textbox", { name: "Message", exact: true });
  await message.fill(Array.from({ length: 24 }, (_, index) => `Note ${index + 1}.`).join("\n\n"));
  await message.press("Enter");
  const reply = page.locator('[data-sender="assistant"]');
  await expect(reply.getByText("Note 24.", { exact: true })).toBeInViewport();
  const viewport = page.locator('.project-code-chat [data-slot="chat-scroller"] > div').first();
  await viewport.evaluate((el) => el.scrollTo({ top: 0 }));
  const jump = page.getByRole("button", { name: "Jump to latest", exact: true });
  await expect(jump).toBeVisible();

  await message.fill("Summarize the launch.");
  await message.press("Enter");
  const latest = reply.getByText("Test model reply: Summarize the launch.", { exact: true });
  await expect(latest).toBeAttached();
  await expect(latest).not.toBeInViewport();
  await expect(jump).toBeVisible();
  await jump.click();
  await expect(latest).toBeInViewport();
});

test("Nova’s document read becomes a saved tool activity row", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Read activity", "RDA");
  const base = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  const saved = await page.request.put(`${base}/knowledge/files/requirements/launch.md`, {
    headers: writes,
    data: { content: "# Launch\nCheck the release checklist." },
  });
  expect(saved.ok()).toBe(true);
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  const message = page.getByRole("textbox", { name: "Message", exact: true });
  await message.fill("Read document: /dotrix/requirements/launch.md");
  await message.press("Enter");
  const activity = page.getByRole("list", { name: "Tool activity" });
  const read = activity.getByRole("listitem").filter({ hasText: "Read project document" });
  await expect(read).toContainText("Completed");
  await expect(read).toHaveCount(1);
  const callId = await read.getAttribute("data-tool-call-id");
  expect(callId).toMatch(/^[a-f0-9]{64}$/);
  await page.reload();
  await expect(read).toHaveAttribute("data-tool-call-id", callId!);
  await expect(read).toContainText("Completed");
});

test("concurrent first messages share one project home", async ({ page }) => {
  const { workspace, project } = await signUpWithProject(page, "Concurrent project", "CON");
  const projectUrl = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  await switchOn(page, projectUrl);
  const send = (message: string) => page.request.post(`${projectUrl}/agent/runs`, { headers: writes, data: { message } });
  const responses = await Promise.all([send("First instruction"), send("Second instruction")]);
  expect(responses.some((response) => response.status() === 202)).toBe(true);
  expect(responses.every((response) => [202, 409].includes(response.status()))).toBe(true);
  const successes = await Promise.all(responses.filter((r) => r.status() === 202).map((r) => r.json()));
  expect(new Set(successes.map((r) => r.thread_id)).size).toBe(1);
  const response = await page.request.get(`/v1/workspaces/${workspace.id}/threads?project_id=${project.id}`);
  const threads = await response.json();
  expect(threads).toHaveLength(1);
  expect(threads[0]).toMatchObject({ thread_id: successes[0].thread_id, is_primary: true });
});

test("New chat starts a fresh prompt and History lists both chats", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "History project", "HST");
  const projectUrl = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  await switchOn(page, projectUrl);
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);

  const history = page.getByRole("button", { name: "Chat history", exact: true });
  const empty = page.getByText("No chats in this project yet.", { exact: true });
  await history.click();
  await expect(empty).toBeVisible();
  await page.keyboard.press("Escape");

  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("What should we start with?");
  await composer.press("Enter");
  await expect(page.locator('[data-sender="assistant"]').getByText("Test model reply: What should we start with?")).toBeVisible();
  const first = new URL(page.url()).searchParams.get("thread");
  await history.click();
  await expect(page.getByRole("button", { name: /^What should we start with(?: |$)/ })).toHaveAttribute("aria-current", "page");
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page).toHaveURL(/thread=new$/);
  await expect(page.locator('[data-sender="assistant"]')).toHaveCount(0);
  const threadsBefore = await page.request.get(`/v1/workspaces/${workspace.id}/threads?project_id=${project.id}`);
  expect(await threadsBefore.json()).toHaveLength(1);
  await composer.fill("A separate question");
  await composer.press("Enter");
  await expect(page.locator('[data-sender="assistant"]').getByText("Test model reply: A separate question")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("thread")).not.toBe(first);
  await expect(page.getByText("Test model reply: What should we start with?")).toHaveCount(0);
  await history.click();
  await expect(page.getByRole("button", { name: /^A separate question(?: |$)/ })).toHaveAttribute("aria-current", "page");
  await page.getByRole("button", { name: /^What should we start with(?: |$)/ }).click();
  await expect(page).toHaveURL((url) => url.searchParams.get("thread") === first);
  await expect(composer).toBeVisible();
});

test("the collapsed sidebar project icon opens Project Chat", async ({ page }) => {
  const { workspace, key } = await signUpWithProject(page, "Sidebar project", "SIDE");
  await page.goto(`/w/${workspace.slug}`);
  await page.getByRole("button", { name: "Collapse sidebar", exact: true }).click();
  const project = page.getByRole("link", { name: "Sidebar project", exact: true });
  await project.locator(".pico").click();
  await expect(page).toHaveURL(new RegExp(`/p/${key}/chat$`));
  await expect(page.getByRole("heading", { name: "Sidebar project", exact: true })).toBeVisible();
});

test("Nova suggestions use completed project chats and draft prompts without sending", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Suggestions project", "SUG");
  const base = `/v1/workspaces/${workspace.id}/projects/${project.id}/agent`;
  const chat = `/w/${workspace.slug}/p/${key}/chat`;
  const panel = page.getByRole("region", { name: "Suggested by Nova" });
  let sends = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith(base + "/runs")) sends++;
  });
  await page.goto(chat);
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await expect(composer).toBeVisible();
  await expect(panel).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Summarise the project" })).toHaveCount(0);
  expect(sends).toBe(0);
  await composer.fill("Suggest follow-ups: release sign-off");
  await composer.press("Enter");
  await expect(page.getByRole("button", { name: "New chat", exact: true })).toBeVisible();
  const prompt = "What is the next decision for release sign-off?";
  await expect
    .poll(async () => {
      const response = await page.request.get(base + "/chat-suggestions");
      return (await response.json()).prompts;
    })
    .toEqual([prompt]);
  await expect(page.getByRole("button", { name: prompt, exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  const suggestion = panel.getByRole("button", { name: prompt, exact: true });
  await expect(suggestion).toBeVisible();
  await suggestion.click();
  await expect(composer).toHaveText(prompt);
  await expect(panel).toHaveCount(0);
  expect(sends).toBe(1);
  await composer.press("End");
  await composer.press("Backspace");
  await expect(composer).toHaveText(prompt.slice(0, -1));
  expect(sends).toBe(1);
});

test("New Chat opens the Code dock before Kai has a session", async ({ page }) => {
  await page.setViewportSize({ width: 924, height: 812 });
  const { workspace, key } = await signUpWithProject(page, "Launch project", "LCH");
  const url = `/w/${workspace.slug}/p/${key}/chat?thread=new`;
  await page.goto(`${url}&panel=changes`);
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  const dock = page.getByRole("complementary", { name: "Session panes" });
  await expect(dock.getByRole("tab", { name: "Changes" })).toHaveAttribute("aria-selected", "true");
  await expect(dock.getByRole("tabpanel")).toContainText("Kai’s work will appear here");
  await expect(composer).toBeVisible();

  for (const name of ["Files", "Terminal", "Review"]) {
    await dock.getByRole("button", { name: "Open a pane" }).click();
    await dock.getByRole("button", { name, exact: true }).click();
    await expect(dock.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
    await expect(dock.getByRole("tabpanel")).toContainText("Kai’s work will appear here");
  }
  await dock.getByRole("button", { name: "Close Review", exact: true }).click();
  await expect(dock.getByRole("tab", { name: "Terminal" })).toHaveAttribute("aria-selected", "true");
  await expect(page).toHaveURL((next) => next.searchParams.get("thread") === "new" && !next.searchParams.has("coding"));
  await dock.getByRole("button", { name: "Close all panes" }).click();
  await expect(dock).toHaveCount(0);

  await page.goto(`${url}&panel=files&coding=unavailable`);
  await expect(dock.getByRole("tab", { name: "Files" })).toBeVisible();
  await expect(dock.getByRole("tabpanel")).toContainText("This session is unavailable here.");

  await composer.fill("What should we launch first?");
  await composer.press("Enter");
  await expect(page.getByText("Test model reply: What should we launch first?", { exact: true })).toBeVisible();
  await expect(dock.getByRole("tab", { name: "Files" })).toHaveAttribute("aria-selected", "true");
  await expect(dock.getByRole("tabpanel")).toContainText("Kai’s work will appear here");
  await expect(page).toHaveURL((next) => next.searchParams.get("thread") !== "new" && !next.searchParams.has("coding"));
});

test("project chrome is compact and the project title scales down on phones", async ({ page }) => {
  const name = "Docker UI Smoke Test";
  const { workspace, project, key } = await signUpWithProject(page, name, "SMOKE");
  const run = await sendBeforeRollout(page, `/v1/workspaces/${workspace.id}/projects/${project.id}`, "Show the project");
  const home = `/w/${workspace.slug}/p/${key}/chat`;
  await page.setViewportSize({ width: 924, height: 812 });
  await page.goto(`${home}?thread=${run.thread_id}`);
  const title = page.getByRole("heading", { name, exact: true });
  const header = page.locator(".proj-h");
  const toolbar = page.locator(".project-chat-toolbar");
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await expect(title).toHaveCSS("font-size", "19px");
  await expect(toolbar).toBeVisible();
  expect((await header.boundingBox())!.height).toBeLessThan(90);
  const wideToolbarHeight = (await toolbar.boundingBox())!.height;
  expect(wideToolbarHeight).toBeLessThan(38);
  await expect(toolbar).toHaveCSS("column-gap", "4px");

  for (const width of [518, 320]) {
    await page.setViewportSize({ width, height: 812 });
    await expect(title).toHaveCSS("font-size", "16px");
    await expect(composer).toBeVisible();
    const layout = await toolbar.evaluate((el) => {
      const buttons = [...el.querySelectorAll("button")].filter((button) => button.getBoundingClientRect().width > 0);
      return {
        rightEdge: el.getBoundingClientRect().right,
        rightmostButton: Math.max(...buttons.map((button) => button.getBoundingClientRect().right)),
        pageWidth: document.documentElement.scrollWidth,
      };
    });
    expect(layout.rightmostButton).toBeLessThanOrEqual(layout.rightEdge);
    expect(layout.pageWidth).toBeLessThanOrEqual(width);
  }
  const mobileToolbarHeight = (await toolbar.boundingBox())!.height;
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(toolbar.getByRole("button", { name: "Show work panel", exact: true })).toBeVisible();
  expect((await toolbar.boundingBox())!.height).toBe(mobileToolbarHeight);
});

test("Project Chat saves the Kai environment without starting a coding session", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Environment picker", "ENV");
  const projectUrl = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  await switchOn(page, projectUrl);
  await page.route(`**${projectUrl}/coding`, (route) =>
    route.fulfill({
      json: { available: true, cloud_environment_name: "Preview Linux", local_available: true, local_runner: "Studio Mac" },
    }),
  );
  // The mobile toolbar should still fit when both the model and environment are selectable.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  const env = (choice: string) => page.getByRole("combobox", { name: `Kai environment: ${choice}`, exact: true });
  await env("Auto").click();
  const environments = page.getByRole("listbox", { name: "Kai environment" });
  await expect(environments.getByRole("option", { name: "Cloud" })).toContainText("Preview Linux");
  const computer = environments.getByRole("option", { name: "This computer" });
  await expect(computer).toContainText("Studio Mac");
  await computer.click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("What is the release checklist?");
  const sent = page.waitForResponse((response) => response.url().endsWith(`${projectUrl}/agent/runs`) && response.request().method() === "POST");
  await composer.press("Enter");
  expect((await (await sent).json()).coding_location).toBe("local");
  await expect(page.getByText("Test model reply: What is the release checklist?", { exact: true })).toBeVisible();
  await expect(env("This computer")).toBeVisible();
  await page.reload();
  await expect(env("This computer")).toBeVisible();
  expect(await (await page.request.get(`${projectUrl}/coding/runs`)).json()).toEqual([]);
  const geometry = await page.locator(".project-code-composer").evaluate((el) => ({
    width: el.clientWidth,
    scroll: el.scrollWidth,
    bottom: el.getBoundingClientRect().bottom,
  }));
  expect(geometry.scroll).toBeLessThanOrEqual(geometry.width + 1);
  expect(geometry.bottom).toBeLessThan(844);
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(env("Auto")).toBeVisible();
});

test("switching Nova's model on idle Chat applies to the next message in the same thread", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Model switching", "MODEL");
  const projectUrl = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  await switchOn(page, projectUrl);
  const first = await sendBeforeRollout(page, projectUrl, "Start in the original model.");
  await page.goto(`/w/${workspace.slug}/p/${key}/chat?thread=${first.thread_id}`);

  const model = page.getByRole("combobox", { name: "Model", exact: true });
  await expect(model).toContainText(/rules/i);
  await model.click();
  await page.getByRole("option", { name: /alternate/i }).click();
  await expect(model).toContainText(/alternate/i);
  const response = await page.request.get(`${projectUrl}/agent/runs/${first.id}`);
  expect((await response.json()).conversation_model).toBe("e2e:rules");

  const sent = page.waitForResponse((r) => r.url().endsWith(`${projectUrl}/agent/runs`) && r.request().method() === "POST");
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("Reply in the newly selected model.");
  await composer.press("Enter");
  const next = await (await sent).json();
  expect(next.thread_id).toBe(first.thread_id);
  expect(next.conversation_model).toBe("e2e:alternate");
  await expect(page.getByText("Test model reply: Reply in the newly selected model.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(model).toContainText(/alternate/i);
});

test("Nova chooses a hidden work mode and respects an explicitly selected Plan", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Routing project", "RTE");
  const projectUrl = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  await switchOn(page, projectUrl);
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);

  const composer = page.getByLabel("Message", { exact: true });
  const send = async (message: string) => {
    await composer.fill(message);
    const started = page.waitForResponse((response) => response.url().endsWith("/agent/runs") && response.request().method() === "POST");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    const response = await started;
    expect(response.ok()).toBe(true);
    const run = await response.json();
    await expect.poll(async () => (await (await page.request.get(`${projectUrl}/agent/runs/${run.id}`)).json()).status).toBe("completed");
    return await (await page.request.get(`${projectUrl}/agent/runs/${run.id}`)).json();
  };

  const plan = await send("Save plan: Keyboard navigation; Add a focus indicator");
  expect(plan).toMatchObject({ automatic_work_mode: true, work_mode: "plan" });
  await expect(page.getByText("Keyboard navigation", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Work mode: Plan")).toHaveCount(0);
  const build = await send("Implement the keyboard navigation change");
  expect(build).toMatchObject({ thread_id: plan.thread_id, automatic_work_mode: true, work_mode: "build" });
  await expect(page.getByLabel("Work mode: Build")).toHaveCount(0);

  await page.getByRole("button", { name: "Chat options" }).click();
  await page.getByRole("button", { name: "Plan", exact: true }).click();
  await expect(page.getByLabel("Work mode: Plan")).toBeVisible();
  const explicit = await send("Implement the keyboard navigation change carefully");
  expect(explicit).toMatchObject({ thread_id: plan.thread_id, automatic_work_mode: false, work_mode: "plan" });
});
