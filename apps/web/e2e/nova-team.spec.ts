import { expect, test } from "@playwright/test";

test("the fixed team is listed without standalone agent launch controls", async ({ page }) => {
  await page.goto("/w/dotrix");
  await page.getByRole("button", { name: /^Agents/ }).click(); // the launcher at the bottom right
  const agents = page.getByRole("complementary", { name: "Agents" });
  await expect(agents.locator(".ap-row")).toHaveCount(7);
  await expect(agents.getByText("Kai", { exact: true })).toHaveCount(1);
  await expect(agents.getByRole("button", { name: /Juno Review/ })).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Main" }).getByRole("group", { name: "Experience" }).getByRole("button", { name: "Code", exact: true }),
  ).toBeVisible();
});

test("Kai's instructions stay protected and additional guidance is editable", async ({ page }) => {
  await page.goto("/w/dotrix/settings/agents");
  await expect(page.getByText(/^7 built-in agents/)).toBeVisible();
  await page.getByRole("button", { name: /Kai Coding/ }).click();
  await expect(page.getByLabel("Built-in instructions")).toHaveAttribute("readonly", "");
  await page.getByLabel("Additional instructions").fill("Explain the changes clearly.");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Customised", { exact: true })).toBeVisible();
});
