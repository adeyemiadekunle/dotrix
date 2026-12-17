import { expect, test } from "@playwright/test";
import { signUpWithProject } from "./helpers";

test("search GitHub repositories and require confirmation for a link in Project Chat", async ({ page }) => {
  const { workspace, key, project } = await signUpWithProject(page, "Repository smoke test", "RPS");
  const projectApi = `/v1/workspaces/${workspace.id}/projects/${project.id}`;
  const patch = await page.request.patch(projectApi, { headers: { "X-Requested-With": "e2e" }, data: { unified_conversation: true } });
  expect(patch.ok()).toBe(true);
  const repo = {
    installation_ref: "fake-installation",
    github_repo_id: 42,
    full_name: "adeyemiadekunle/docker-smoke-test",
    private: false,
    default_branch: "main",
    html_url: "https://github.com/adeyemiadekunle/docker-smoke-test",
    project_key: null,
  };
  const another = { ...repo, github_repo_id: 43, full_name: "adeyemiadekunle/another-repo" };
  const used = { ...repo, github_repo_id: 44, full_name: "adeyemiadekunle/already-connected", project_key: "OTHER" };
  await page.route("**/github", (route) =>
    route.fulfill({
      json: {
        configured: true,
        install_url: null,
        installations: [
          { id: repo.installation_ref, account_login: "adeyemiadekunle", account_type: "User", suspended: false, created_at: "2026-12-05T08:00:00Z" },
        ],
      },
    }),
  );
  await page.route("**/github/repos", (route) => route.fulfill({ json: [another, repo, used] }));
  const writes: unknown[] = [];
  await page.route(`**${projectApi}/repository`, (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    writes.push(route.request().postDataJSON());
    return route.fulfill({ json: { ...repo, connected_at: "2026-12-05T08:00:00Z", account_login: "adeyemiadekunle" } });
  });

  await page.goto(`/w/${workspace.slug}/settings/integrations`);
  await page.getByRole("button", { name: "Repository for Repository smoke test", exact: true }).click();
  const filter = page.getByRole("searchbox", { name: "Search repositories" });
  await filter.fill("docker-smoke");
  await expect(page.getByRole("button", { name: repo.full_name, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: another.full_name, exact: true })).toHaveCount(0);
  expect(writes).toEqual([]);

  const overview = `/w/${workspace.slug}/p/${key}/overview`;
  await page.goto(overview);
  const headerAction = page.locator(".proj-h").getByRole("button", { name: "Link repo", exact: true });
  const headerButton = await headerAction.boundingBox();
  await headerAction.click();
  const dialog = page.getByRole("dialog", { name: "Connect repository", exact: true });
  await dialog.getByRole("searchbox", { name: "Search repositories" }).fill("already-connected");
  await expect(dialog.getByRole("status").filter({ hasText: "No matching repositories" })).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();

  const chat = `/w/${workspace.slug}/p/${key}/chat`;
  await page.goto(chat);
  const message = page.getByLabel("Message", { exact: true });
  const link = repo.html_url + ".git";
  await message.fill(link);
  const proposal = page.getByRole("button", { name: `Link repo: ${repo.full_name}`, exact: true });
  await expect(proposal).toBeVisible();
  await expect(proposal).toHaveText("Link repo");
  const draftButton = await proposal.boundingBox();
  expect(draftButton!.width).toBeLessThan(104);
  expect(draftButton!.height).toBe(headerButton!.height);
  await proposal.click();
  await expect(dialog.getByRole("status").filter({ hasText: `Selected: ${repo.full_name}` })).toBeVisible();
  expect(writes).toEqual([]);
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(message).toHaveValue(link);
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText(`Test model reply: ${link}`, { exact: true })).toBeVisible({ timeout: 30_000 });
  await proposal.click();
  await expect(dialog.getByRole("status").filter({ hasText: `Selected: ${repo.full_name}` })).toBeVisible();
  expect(writes).toEqual([]);
  await dialog.getByRole("button", { name: "Connect to project", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  expect(writes).toEqual([{ installation_ref: repo.installation_ref, github_repo_id: repo.github_repo_id }]);
});
