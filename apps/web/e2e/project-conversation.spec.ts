import { expect, test } from "@playwright/test";

import { pickSelect, signUpWithProject } from "./helpers";

test("project conversation keeps the same primary after a newer brief", async ({ page }, testInfo) => {
  const { workspace, key, project } = await signUpWithProject(page, "Launch project", "LCH");
  const home = `/w/${workspace.slug}/p/${key}/conversation`;
  const composer = page.getByLabel("Message", { exact: true });
  const reply = (text: string) => page.locator('[data-sender="assistant"]').getByText(`Test model reply: ${text}`, { exact: true });
  const mainBrief = "What is our launch checklist?";
  const sideBrief = "What is the mobile release plan?";
  const back = page.getByRole("button", { name: "Back to primary conversation", exact: true });
  const history = page.getByRole("combobox", { name: "Conversation history", exact: true });

  const rollout = await page.request.patch(`/v1/workspaces/${workspace.id}/projects/${project.id}`, {
    headers: { "X-Requested-With": "e2e" },
    data: { unified_conversation: true },
  });
  expect(rollout.ok()).toBe(true);
  await page.goto(home);
  await expect(page.getByRole("heading", { name: "Brief Nova on Launch project" })).toBeVisible();
  await composer.fill(mainBrief);
  await composer.press("Enter");
  await expect(reply(mainBrief)).toBeVisible();
  await expect(history).toContainText("Primary");
  const primaryUrl = page.url();

  await page.getByRole("button", { name: "New brief", exact: true }).click();
  await expect(page).toHaveURL(/thread=new/);
  await expect(back).toBeVisible();
  await composer.fill(sideBrief);
  await composer.press("Enter");
  await expect(reply(sideBrief)).toBeVisible();
  await expect(reply(mainBrief)).toHaveCount(0);
  const historyUrl = page.url();
  expect(historyUrl).not.toBe(primaryUrl);

  await back.click();
  await expect(page).toHaveURL((url) => url.pathname === home && !url.searchParams.has("thread"));
  await expect(reply(mainBrief)).toBeVisible();
  await expect(reply(sideBrief)).toHaveCount(0);
  await page.reload();
  await expect(reply(mainBrief)).toBeVisible();
  await expect(history).toContainText("Primary");
  await history.click();
  await page.getByRole("option", { name: /What is the mobile release plan/ }).waitFor();
  await page.screenshot({ path: testInfo.outputPath("project-conversation-primary.png") });
  await page.keyboard.press("Escape");

  await pickSelect(page, history, /What is the mobile release plan/);
  await expect(reply(sideBrief)).toBeVisible();
  await page.goto(historyUrl);
  await expect(reply(sideBrief)).toBeVisible();
  await expect(back).toBeVisible();
});
