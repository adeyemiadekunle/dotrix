import { expect, test } from "@playwright/test";

// The workspace on seeded data (apps/web/src): every screen renders, and dotrix's own flows work
// on it (Chat's conversations and coding sessions come from the API: chat.spec.ts). Data lives in the browser, so each test starts from the seed.

test("every screen renders", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const screens: [string, string][] = [
    ["", "Good"],
    ["inbox", "Inbox"],
    ["my-tasks", "My Tasks"],
    ["favorites", "My Tasks"],
    ["notifications", "Inbox"],
    ["overview", "Good"],
    ["chat", "Chat"],
    ["codes", "Code"],
    ["projects", "Projects"],
    ["tasks", "Tasks"],
    ["calendar", "Good"],
    ["timeline", "Good"],
    ["members", "Members"],
    ["teams", "Members"],
    ["activity", "Activity"],
    ["archive", "My Tasks"],
    ["settings/agents", "Agents"],
    ["p/WEB/board", "Website Redesign"],
    ["p/WEB/knowledge", "Website Redesign"],
    ["nowhere", "Page not found"],
  ];
  for (const [path, heading] of screens) {
    await page.goto(`/w/dotrix/${path}`);
    await expect(page.locator("#main-content h1").first(), path).toContainText(heading);
  }
  expect(errors).toEqual([]);
});

test("approve a coding run from the Inbox", async ({ page }) => {
  await page.goto("/w/dotrix/inbox?n=na4");
  await expect(page.getByText("Build the hero component from the wireframes.")).toBeVisible();
  await page.locator("#main-content").getByRole("button", { name: "Approve" }).click();
  await expect(page.locator("#main-content").getByRole("button", { name: "Approve" })).toHaveCount(0);
});

test("the command palette finds a project and opens its Overview", async ({ page }) => {
  await page.goto("/w/dotrix");
  await expect(page.getByRole("button", { name: "Search and commands", exact: true })).toBeVisible();
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "Command menu" });
  await palette.getByRole("combobox").fill("Website Redesign");
  await palette.getByRole("option", { name: /^Website Redesign/ }).click();
  await expect(page).toHaveURL(/\/p\/WEB\/overview$/);
  await expect(page.getByRole("navigation", { name: "Project views" }).getByRole("button", { name: "Chat", exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Project views" }).getByRole("button", { name: "Overview", exact: true })).toHaveAttribute(
    "aria-current",
    "page",
  );
});

test("the agents panel shows who needs you, and approving from it settles the change", async ({ page }) => {
  await page.goto("/w/dotrix");
  const panel = page.getByRole("complementary", { name: "Agents" });
  // Closed by default: the launcher at the bottom right opens it over the page, and Escape closes it.
  await expect(panel).toBeHidden();
  const launcher = page.getByRole("button", { name: /^Agents: \d+ waiting on you$/ });
  await launcher.click();
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(launcher).toHaveAttribute("aria-expanded", "false");
  await launcher.click();
  await expect(panel.getByText("Nova", { exact: true })).toBeVisible();
  const claude = panel.locator(".ap-row", { hasText: "Kai" }); // the coding agent, whichever engine codes
  await expect(claude.getByText("Needs you")).toBeVisible();
  await claude.getByRole("button", { name: "Approve" }).click();
  await expect(claude.getByText("Working")).toBeVisible();

  // Hidden, the same things come as notices in the corner.
  await panel.getByRole("button", { name: "Hide the agents panel" }).click();
  await expect(panel).toBeHidden();
  const notices = page.getByRole("region", { name: "Waiting for you" });
  await expect(notices.getByText("needs your approval").first()).toBeVisible();
  await notices
    .getByRole("button", { name: /Close the notice/ })
    .first()
    .click();
});

test("a conversation stopped at its model's limit offers to continue from the Inbox", async ({ page }) => {
  await page.goto("/w/dotrix/inbox?n=na5");
  await expect(page.getByText("Stopped at the model's limit.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue when it resets" })).toBeVisible();
});

test("a project's files live under Knowledge, and old Files links open them there", async ({ page }) => {
  await page.goto("/w/dotrix/p/WEB/files");
  const knowledgeTabs = page.getByRole("tablist", { name: "Knowledge", exact: true });
  await expect(knowledgeTabs.getByRole("tab", { name: /^Files/ })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByPlaceholder("Search files")).toBeVisible();
  await knowledgeTabs.getByRole("tab", { name: "Documents", exact: true }).click();
  await expect(page.getByPlaceholder("Find a document")).toBeVisible();
});
