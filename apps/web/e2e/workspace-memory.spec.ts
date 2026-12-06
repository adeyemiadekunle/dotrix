import { expect, test } from "@playwright/test";
import { createOrganisation, newUser, signUp } from "./helpers";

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

test("teammates in the same project cannot see or overwrite each other's memory", async ({ page, browser }) => {
  await signUp(page, newUser("Memory Owner"));
  const team = await createOrganisation(page, "Workspace Memory test");
  const created = await page.request.post(`/v1/workspaces/${team.id}/projects`, {
    headers: { "X-Requested-With": "e2e" },
    data: { key: "MEM", name: "Shared memory test", source: "docs_only" },
  });
  expect(created.status()).toBe(201);

  const invitation = await page.request.post(`/v1/workspaces/${team.id}/invites/links`, {
    headers: { "X-Requested-With": "e2e" },
    data: { role: "member", max_uses: 1, expires_in_days: 1 },
  });
  expect(invitation.status()).toBe(201);
  const invite = new URL((await invitation.json()).url, page.url());
  const partner = await browser.newContext();
  try {
    const teammate = await partner.newPage();
    await signUp(teammate, newUser("Memory Member"));
    await teammate.goto(invite.pathname + invite.search);
    await teammate.getByRole("button", { name: "Accept and join" }).click();
    await expect(teammate).toHaveURL(new RegExp(`/w/${team.slug}`));

    const project = `/w/${team.slug}/p/MEM/overview`;
    const panel = (view: typeof page) => view.getByRole("region", { name: "Workspace Memory" });
    const note = (view: typeof page) => panel(view).getByLabel("Your private project note");
    async function open(view: typeof page) {
      await view.goto(project);
      await panel(view).getByRole("button", { name: "Manage", exact: true }).click();
    }
    async function save(view: typeof page, text: string) {
      await note(view).fill(text);
      await panel(view).getByRole("button", { name: "Save", exact: true }).click();
      await expect(panel(view).getByRole("status")).toHaveText("Saved for future project chats.");
    }
    await open(page);
    await save(page, "Owner-only project preference");
    await open(teammate);
    await expect(note(teammate)).toHaveValue("");
    await save(teammate, "Member-only project preference");
    await open(page);
    await expect(note(page)).toHaveValue("Owner-only project preference");
    await panel(page).getByRole("button", { name: "Forget note" }).click();
    await expect(note(page)).toHaveValue("");
    await open(teammate);
    await expect(note(teammate)).toHaveValue("Member-only project preference");
  } finally {
    await partner.close();
  }
});
