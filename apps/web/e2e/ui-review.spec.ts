import { expect, test } from "@playwright/test";

import { signUpWithProject } from "./helpers";

test("new Project Chat is visible and preserves the full approval mode", async ({ page }) => {
  const { workspace, key } = await signUpWithProject(page, "Composer review", "COMP");
  await page.goto(`/w/${workspace.slug}/p/${key}/chat?thread=new`);
  await expect(page.getByRole("textbox", { name: "Message", exact: true })).toBeVisible();
  const approval = page.getByRole("combobox", { name: "Approvals", exact: true });
  await expect(approval).toBeVisible();
  expect(await approval.evaluate((el) => el.clientWidth >= el.scrollWidth)).toBe(true);
  await page.getByRole("button", { name: "Chat options", exact: true }).click();
  const options = page.getByRole("dialog", { name: "Chat options", exact: true });
  await expect(options).toBeVisible();
  await expect(options.getByRole("button", { name: "Composer review", exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");
  const history = page.getByRole("button", { name: "Chat history", exact: true });
  await history.click();
  await expect(page.getByText("No chats in this project yet.", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(history).toBeFocused();
});

test("mobile Home keeps decisions and notices visible, and keyboard navigation works", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/w/dotrix");
  const heading = page.getByRole("heading", { level: 1 });
  const notice = page.getByRole("region", { name: "Waiting for you" });
  const decision = page.getByRole("heading", { name: "Waiting for a decision" });
  const stats = page.getByRole("button", { name: /Active projects/ });
  await expect(notice).toHaveCSS("position", "absolute");
  await expect(heading).toBeVisible();
  await expect(decision).toBeVisible();
  const bottomNav = page.getByRole("navigation", { name: "Primary", exact: true });
  const overlay = (await notice.boundingBox())!;
  const nav = (await bottomNav.boundingBox())!;
  expect(overlay.y + overlay.height).toBeLessThanOrEqual((await heading.boundingBox())!.y);
  expect(overlay.y + overlay.height).toBeLessThanOrEqual(nav.y);
  expect(overlay.x).toBeGreaterThanOrEqual(0);
  expect(overlay.x + overlay.width).toBeLessThanOrEqual(390);
  expect((await decision.boundingBox())!.y).toBeLessThan((await stats.boundingBox())!.y);
  await expect(page.getByRole("navigation", { name: "Main", exact: true })).toBeHidden();
  const opener = page.getByRole("button", { name: "Open navigation" });
  await opener.click();
  await expect.poll(() => page.getByRole("dialog").evaluate((el) => el.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await expect(page.getByRole("navigation", { name: "Main", exact: true })).toBeHidden();
  const upcoming = page.getByRole("tab", { name: /Upcoming/ });
  await upcoming.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: /Overdue/ })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tab", { name: /Overdue/ })).toBeFocused();
  await page.getByRole("region", { name: "Waiting for you" }).getByRole("button", { name: "Open", exact: true }).click();
  await expect(page).toHaveURL(/\/inbox\?n=na1/);
  await page.goto("/w/dotrix/chat");
  await expect(page.getByText("Past conversations. Open a project to brief Nova.")).toBeVisible();
  await expect(page.getByRole("button", { name: "New chat", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Browse conversations" }).click();
  await expect(page.getByRole("navigation", { name: "Conversations" })).toBeVisible();
  await page.getByRole("textbox", { name: "Find a conversation" }).fill("Offline sync");
  await page
    .getByRole("navigation", { name: "Conversations" })
    .getByRole("button", { name: /Offline sync/ })
    .click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/chat\?thread=/);
  await expect(page.getByRole("heading", { name: "Mobile App", exact: true })).toBeVisible();
  await expect(page.getByText("Sample conversation · Sign in to work with Nova.")).toBeVisible();
});

test("demo decisions open Inbox details and their sample conversations are readable", async ({ page }) => {
  await page.goto("/w/dotrix");
  await page.getByRole("button", { name: /Nova wants to change/ }).click();
  await expect(page).toHaveURL(/\/inbox\?n=na1/);
  await expect(page.getByText("requirements/navigation.md").first()).toBeVisible();
  await page.goto("/w/dotrix/chat?thread=th1");
  await expect(page.getByText("Sample conversation · Sign in to work with Nova.")).toBeVisible();
  await expect(page.locator(".dotrix-message").first()).toBeVisible();
  await page.goto("/w/dotrix/inbox?tab=needs");
  await expect(page).toHaveURL(/\/inbox\?tab=needs/);
  const needs = page.getByRole("tab", { name: /Needs you/ });
  await expect(needs).toHaveAttribute("aria-selected", "true");
  await needs.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: /Mentions/ })).toHaveAttribute("aria-selected", "true");
});

test("a live conversation shows the transcript skeleton, then an actionable failure", async ({ page, context, baseURL }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await context.addCookies([{ name: "dx_session", value: "1", url: baseURL! }]);
  let release!: () => void;
  const pending = new Promise<void>((resolve) => (release = resolve));
  let runCalls = 0;
  await page.route("**/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    let data: unknown = [];
    if (path === "/v1/me") data = { id: "u1", display_name: "Test User", email: "test@example.com" };
    else if (path === "/v1/workspaces") data = [{ id: "w1", slug: "test-workspace", name: "Test workspace", kind: "personal", permissions: ["agents:chat"] }];
    else if (path.endsWith("/members"))
      data = [{ user_id: "u1", display_name: "Test User", email: "test@example.com", role: "owner", sees_all_projects: true, project_ids: [] }];
    else if (path.endsWith("/projects"))
      data = [
        {
          id: "p1",
          key: "TEST",
          name: "Test project",
          status: "active",
          access: "open",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ];
    else if (path.endsWith("/model-access")) data = { ready: true };
    else if (path.endsWith("/knowledge")) data = { files: [] };
    else if (path.endsWith("/threads")) {
      data = [
        {
          thread_id: "thread1",
          project_id: "p1",
          project_key: "TEST",
          title: "Test chat",
          updated_at: "2026-01-01T00:00:00Z",
          is_primary: true,
          can_resume: true,
        },
      ];
    } else if (path.endsWith("/agent/threads/thread1/runs")) {
      data = { thread_id: "thread1", active_escalations: [], runs: [] };
    } else if (path.endsWith("/agent/runs") && url.searchParams.get("thread_id") === "thread1") {
      runCalls += 1;
      if (runCalls === 1) {
        await pending;
        await route.fulfill({ status: 400, json: { detail: "Unavailable" } });
        return;
      }
    }
    await route.fulfill({ status: 200, json: data });
  });
  await page.goto("/w/test-workspace/p/TEST/chat?thread=thread1");
  const loading = page.getByRole("status").filter({ hasText: "Loading the conversation" });
  await expect(loading).toBeVisible();
  const incoming = loading.locator('[data-slot="chat-message"][data-align="start"]').first();
  const outgoing = loading.locator('[data-slot="chat-message"][data-align="end"]').first();
  await expect(incoming).toHaveAttribute("aria-hidden", "true");
  await expect(outgoing).toBeVisible();
  const skeleton = incoming.locator('[data-slot="chat-message-content"] [data-slot="skeleton"]').first();
  await expect(skeleton).toBeVisible();
  await expect(skeleton).toHaveCSS("animation-name", "shimmer");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(skeleton).toHaveCSS("animation-name", "none");
  release();
  await expect(page.getByText("The conversation couldn't be loaded.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("This conversation isn't here: it was deleted, or isn't one you can see.")).toBeVisible();
});
