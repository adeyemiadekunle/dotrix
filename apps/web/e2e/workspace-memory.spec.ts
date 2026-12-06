import { expect, test } from "@playwright/test";
import { signUp } from "./helpers";

test("remember, edit and forget a private project correction", async ({ page }) => {
  await signUp(page);
  const slug = new URL(page.url()).pathname.split("/")[2]!;
  await page.evaluate(async () => {
    const [workspace] = await (await fetch("/v1/workspaces")).json();
    for (const key of ["MEM", "OTHER"]) {
      const result = await fetch(`/v1/workspaces/${workspace.id}/projects`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "e2e" },
        body: JSON.stringify({ key, name: key, source: "docs_only" }),
      });
      if (!result.ok) throw new Error(await result.text());
    }
  });
  const project = (key: string) => `/w/${slug}/p/${key}/overview`;
  const panel = page.getByRole("region", { name: "Workspace Memory" });
  const note = panel.getByLabel("Your private project note");
  const open = () => panel.getByRole("button", { name: "Manage", exact: true }).click();
  const save = () => panel.getByRole("button", { name: "Save", exact: true }).click();

  await page.goto(project("MEM"));
  await open();
  await note.fill("Only update Knowledge when I ask.");
  await save();
  await expect(panel.getByRole("status")).toHaveText("Saved for future project chats.");
  await page.reload();
  await open();
  await expect(note).toHaveValue("Only update Knowledge when I ask.");
  await note.fill("Check with me before editing Knowledge.");
  await save();
  await expect(panel.getByRole("status")).toHaveText("Saved for future project chats.");

  await page.goto(project("OTHER"));
  await open();
  await expect(note).toHaveValue("");

  await page.goto(project("MEM"));
  await open();
  await expect(note).toHaveValue("Check with me before editing Knowledge.");
  await panel.getByRole("button", { name: "Forget note" }).click();
  await expect(panel.getByRole("status")).toHaveText("Forgot your note for future project chats.");
  await page.reload();
  await open();
  await expect(note).toHaveValue("");
});
