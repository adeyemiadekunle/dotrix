import { expect, test } from "@playwright/test";

import { expectComposerMode, pickSelect, signUp, signUpWithProject } from "./helpers";

test("project agent models can be saved and reset", async ({ page }) => {
  await signUp(page);
  const slug = new URL(page.url()).pathname.split("/")[2]!;
  await page.evaluate(async (workspaceSlug) => {
    const headers = { "Content-Type": "application/json", "X-Requested-With": "e2e" };
    const workspaces = await (await fetch("/v1/workspaces", { headers })).json();
    const workspace = workspaces.find((w: { slug: string }) => w.slug === workspaceSlug);
    const response = await fetch(`/v1/workspaces/${workspace.id}/projects`, {
      method: "POST",
      headers,
      body: JSON.stringify({ key: "ROUTE", name: "Model routing", source: "docs_only" }),
    });
    if (!response.ok) throw new Error(`Project creation failed: ${response.status}`);
  }, slug);
  await page.goto(`/w/${slug}/p/ROUTE/overview`);
  await page.getByRole("button", { name: "Project settings", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Project settings" });
  await expect(dialog.getByLabel("Project model", { exact: true })).toHaveValue("e2e:rules");
  await expect(dialog.getByLabel("Automatic model routing", { exact: true })).not.toBeChecked();
  await dialog.getByLabel("Automatic model routing", { exact: true }).check();
  await dialog.getByLabel("Specialist model").fill("openai:cheap-model");
  await expect(dialog.getByLabel("Default token limit per agent run")).toHaveCount(0); // no project budget
  const saved = page.waitForResponse((r) => r.url().includes("/projects/") && r.request().method() === "PATCH");
  await dialog.getByRole("button", { name: "Save agent models" }).click();
  expect((await saved).status()).toBe(200);
  await expect(page.getByText("Agent model settings saved")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Project settings", exact: true }).click();
  await expect(dialog.getByLabel("Automatic model routing", { exact: true })).toBeChecked();
  await expect(dialog.getByLabel("Specialist model")).toHaveValue("openai:cheap-model");
  await dialog.getByLabel("Specialist model").fill("openai:other-model");
  await dialog.getByLabel("Specialist model").press("Enter");
  await expect(dialog).toHaveCount(0);
  await page.getByRole("button", { name: "Project settings", exact: true }).click();
  await expect(dialog.getByLabel("Specialist model")).toHaveValue("openai:other-model");
  await dialog.getByLabel("Specialist model").fill("unsupported-model");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog.getByRole("alert")).toContainText(/provider/i);
  await dialog.getByLabel("Automatic model routing", { exact: true }).uncheck();
  await dialog.getByLabel("Specialist model").fill("");
  const reset = page.waitForResponse((r) => r.url().includes("/projects/") && r.request().method() === "PATCH");
  await dialog.getByRole("button", { name: "Save agent models" }).click();
  expect((await reset).status()).toBe(200);
  await expect(dialog.getByLabel("Automatic model routing", { exact: true })).not.toBeChecked();
  await expect(dialog.getByLabel("Specialist model")).toHaveValue("");
});

test("a missing provider preserves workspace navigation and shows a non-blocking model notice on Chat", async ({ page }) => {
  let ready = false;
  await page.route("**/model-access", (route) =>
    route.fulfill({
      json: {
        ready,
        providers: ready ? ["xai"] : [],
        models: ready ? ["xai:grok-4.7"] : [],
        can_store_keys: true,
      },
    }),
  );
  const { workspace, key } = await signUpWithProject(page);
  await expect(page.getByRole("navigation", { name: "Main", exact: true })).toBeVisible();
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  await expect(page.getByRole("heading", { name: "Connect a model to continue" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Message", exact: true })).toBeVisible();
  await expect(page.getByText("No model key connected.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Connect a model", exact: true }).click();
  await expect(page).toHaveURL(/\/settings\/my-models$/);
  const xai = page.locator(".srow-wrap").filter({ has: page.getByText("xAI (Grok)", { exact: true }) });
  await xai.getByRole("button", { name: "Connect", exact: true }).click();
  const fakeKey = "test-provider-key-for-setup-only";
  await xai.getByLabel("xAI (Grok) API key", { exact: true }).fill(fakeKey);
  const saved = page.waitForResponse((r) => r.url().endsWith("/me/model-keys/xai") && r.request().method() === "PUT");
  // Only readiness is simulated: saving and encrypted-key metadata use the real API.
  ready = true;
  await xai.getByRole("button", { name: "Save key", exact: true }).click();
  expect((await saved).status()).toBe(200);
  await expect(page.getByText("xAI (Grok)", { exact: true })).toBeVisible();
  await expect(page.getByText(fakeKey, { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Kai's coding engine")).toHaveCount(0);
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  await expect(page.getByText("No model key connected.", { exact: true })).toHaveCount(0);
});

test("every user connects a personal key without shared-key controls", async ({ page }) => {
  await page.route("**/model-access", (route) =>
    route.fulfill({
      json: { ready: false, providers: [], models: [], can_store_keys: true },
    }),
  );
  const { workspace, key } = await signUpWithProject(page);
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  await expect(page.getByRole("textbox", { name: "Message", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Connect a model", exact: true }).click();
  await expect(page).toHaveURL(/\/settings\/my-models$/);
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await expect(page.getByText("Connect a workspace key for everyone")).toHaveCount(0);
});

test("saving a personal key in Settings refreshes the mounted model notice", async ({ page }) => {
  let ready = false;
  let accessChecks = 0;
  await page.route("**/model-access", (route) => {
    accessChecks += 1;
    return route.fulfill({
      json: {
        ready,
        providers: ready ? ["openai"] : [],
        models: ready ? ["openai:gpt-5.5"] : [],
        can_store_keys: true,
      },
    });
  });
  await page.route("**/me/model-keys/openai", async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    const response = await route.fetch();
    if (response.ok()) ready = true;
    await route.fulfill({ response });
  });
  const { workspace, key } = await signUpWithProject(page);
  await expect(page.getByRole("navigation", { name: "Main", exact: true })).toBeVisible();
  await page.goto(`/w/${workspace.slug}/p/${key}/chat`);
  await expect(page.getByText("No model key connected.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Connect a model", exact: true }).click();
  await expect(page).toHaveURL(/\/settings\/my-models$/);
  const openai = page.locator(".srow-wrap").filter({ has: page.getByText("OpenAI", { exact: true }) });
  await openai.getByRole("button", { name: "Connect", exact: true }).click();
  await page.getByLabel("OpenAI API key", { exact: true }).fill("test-personal-provider-key-only");
  const beforeSave = accessChecks;
  await openai.getByRole("button", { name: "Save key", exact: true }).click();
  await expect(page.getByText("Your OpenAI key is saved", { exact: true })).toBeVisible();
  // Client navigation keeps ModelGate mounted: no reload or focus event can rescue a stale query.
  await page.getByRole("navigation", { name: "Main", exact: true }).getByRole("button", { name: "Home", exact: true }).click();
  await expect.poll(() => accessChecks).toBeGreaterThan(beforeSave);
  await page.getByRole("navigation", { name: "Main", exact: true }).getByRole("button", { name: "Chat", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Message", exact: true })).toBeVisible();
  await expect(page.getByText("No model key connected.", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Main", exact: true })).toBeVisible();
});

test("Project Chat in Build mode sends the chosen model without an engine selector", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Model selection", "TOOLS");
  await page.route("**/v1/workspaces/*/models", (route) =>
    route.fulfill({
      json: [
        { id: "openai:gpt-5.5", name: "GPT-5.5" },
        { id: "xai:grok-4.7", name: "grok-4.7" },
      ],
    }),
  );
  const runPath = `/v1/workspaces/${workspace.id}/projects/${project.id}/agent/runs`;
  await page.route("**" + runPath, (route) =>
    route.request().method() === "POST" ? route.fulfill({ status: 409, json: { detail: "Test request captured" } }) : route.continue(),
  );
  await page.goto(`/w/${workspace.slug}/p/${key}/chat?mode=build`);
  await expectComposerMode(page, "Build");
  await expect(page.getByRole("button", { name: /Coding tool/ })).toHaveCount(0);
  const model = page.getByRole("combobox", { name: "Model", exact: true });
  await expect(model).toHaveText("GPT-5.5");
  await pickSelect(page, model, "grok-4.7");
  const sent = page.waitForRequest((request) => request.method() === "POST" && new URL(request.url()).pathname === runPath);
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill("Implement the checked scope");
  await composer.press("Enter");
  expect((await sent).postDataJSON()).toMatchObject({ agent: "auto", model: "xai:grok-4.7", work_mode: "build" });
});
