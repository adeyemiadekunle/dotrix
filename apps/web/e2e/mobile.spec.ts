import { devices, expect, test } from "@playwright/test";

import { createTask, signUpWithProject } from "./helpers";

// A phone: the sidebar is a sheet behind "Open navigation", and a task and Chat's message box
// stay on the screen.
test.use({ ...devices["Pixel 7"], viewport: { width: 390, height: 844 } });

test("on a phone the board, a task and Chat fit the screen, and the sidebar opens as a sheet", async ({ page }) => {
  const { workspace, project } = await signUpWithProject(page);
  await createTask(page, workspace.id, project.id, { title: "Draft the pricing page" });
  await page.reload();

  // Nothing is wider than the phone.
  const card = page.getByRole("region", { name: "To Do", exact: true }).getByRole("button", { name: "Draft the pricing page" });
  await expect(card).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await card.click();
  const drawer = page.getByRole("dialog", { name: "Task: Draft the pricing page" });
  await expect(drawer.getByRole("textbox", { name: "Task title" })).toBeInViewport();
  // It slides in, so wait for it to settle inside the screen.
  await expect
    .poll(async () => {
      const size = await drawer.boundingBox();
      return size !== null && size.x >= 0 && size.x + size.width <= 390;
    })
    .toBe(true);
  await drawer.getByRole("button", { name: "Close" }).click();
  await expect(drawer).toBeHidden();

  // The mobile sidebar opens a project directly into Overview, then closes.
  const nav = page.getByRole("dialog", { name: "Main", exact: true });
  await page.getByRole("button", { name: "Open navigation" }).click();
  const projectLink = nav.getByRole("link", { name: /Kumove/ });
  await expect(projectLink).toBeInViewport();
  await projectLink.click();
  await expect(page).toHaveURL(/\/p\/KUM\/overview/);
  await expect(nav).not.toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("New Chat stays above the bottom navigation and can scroll on short screens", async ({ page }) => {
  await page.setViewportSize({ width: 518, height: 812 });
  const { workspace, key } = await signUpWithProject(page, "Docker UI Smoke Test", "SMOKE");
  const draft = `/w/${workspace.slug}/p/${key}/chat?thread=new`;
  await page.goto(draft);

  const nav = page.getByRole("navigation", { name: "Primary" });
  const editor = page.getByRole("textbox", { name: "Message" });
  const submit = page.getByRole("button", { name: "Send", exact: true });
  const model = page.getByRole("combobox", { name: "Model", exact: true });
  const composer = page.locator("form.project-code-composer");
  const aboveNavigation = async () => {
    const [form, bottom] = await Promise.all([composer.boundingBox(), nav.boundingBox()]);
    return Boolean(form && bottom && form.y + form.height <= bottom.y);
  };
  await expect(editor).toBeVisible();
  await expect.poll(aboveNavigation).toBe(true);
  await model.click();
  await expect(model).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Escape");

  await page.setViewportSize({ width: 375, height: 370 });
  await editor.fill(Array.from({ length: 12 }, (_, i) => `Draft line ${i + 1}`).join("\n"));
  const scroller = page.locator(".project-code-chat .ns");
  await scroller.evaluate((el) => (el.scrollTop = 0));
  await expect.poll(() => scroller.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true);
  const bounds = (await scroller.boundingBox())!;
  await page.mouse.move(bounds.x + 2, bounds.y + 12);
  await page.mouse.wheel(0, 600);
  await expect.poll(() => scroller.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  await expect.poll(aboveNavigation).toBe(true);
  await submit.click({ trial: true });
  await expect(editor).toContainText("Draft line 12");
  await expect(page).toHaveURL((url) => url.searchParams.get("thread") === "new");
});
