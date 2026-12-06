import { expect, test } from "@playwright/test";

const at = "2026-11-13T10:00:00Z";
const cases: {
  name: string;
  listed: boolean;
  linked: boolean;
  approval: boolean;
  continuation?: "answer" | "steer" | "archived" | "closed" | "retired";
}[] = [
  { name: "uses the notified session when another session has the same task", listed: true, linked: true, approval: false },
  { name: "loads the notified run when its session is absent from the list", listed: false, linked: true, approval: false },
  { name: "loads the notified run when the API has no session back-reference", listed: true, linked: false, approval: false },
  { name: "keeps changes-ready approval controls for the notified run", listed: true, linked: true, approval: true },
  { name: "can answer Kai in an existing unlinked session", listed: true, linked: true, approval: false, continuation: "answer" },
  { name: "can steer Kai in an existing unlinked session", listed: true, linked: true, approval: false, continuation: "steer" },
  { name: "keeps an archived session read-only", listed: true, linked: true, approval: false, continuation: "archived" },
  { name: "keeps a closed session read-only", listed: true, linked: true, approval: false, continuation: "closed" },
  { name: "keeps a retired-engine session read-only", listed: true, linked: true, approval: false, continuation: "retired" },
];

for (const scenario of cases) {
  test(`coding notification ${scenario.name}`, async ({ page, context, baseURL }) => {
    await context.addCookies([{ name: "dx_session", value: "1", url: baseURL! }]);
    const { continuation } = scenario;
    const status = scenario.approval ? "changes_ready" : continuation === "steer" ? "running" : continuation ? "no_changes" : "failed";
    const older = {
      session_id: "older-session",
      project_id: "p1",
      project_key: "TEST",
      project_name: "Test project",
      issue_key: "TEST-1",
      issue_title: "Fix navigation",
      title: "Original session",
      agent: continuation && continuation !== "retired" ? "fx" : "codex",
      status,
      state: continuation === "closed" ? "closed" : "idle",
      thread_id: null,
      turns: 1,
      location: "cloud",
      started_at: at,
      updated_at: at,
      pinned: false,
      archived: continuation === "archived",
    };
    const newer = { ...older, session_id: "newer-session", title: "Newer session", status: "queued" };
    const run = {
      id: "original-run",
      session_id: older.session_id,
      project_id: "p1",
      issue_key: "TEST-1",
      turn: 1,
      agent: older.agent,
      status,
      accepts_steering: continuation === "steer",
      questions: continuation && continuation !== "steer" ? ["Which branch should I use?"] : [],
      location: "cloud",
      note: "The original coding turn",
      summary: "Original result",
      files_changed: [],
      events: [],
      screenshots: [],
      ci_sensitive: [],
      can_decide: scenario.approval,
      created_at: at,
      updated_at: at,
    };
    await page.route("**/v1/**", async (route) => {
      const path = new URL(route.request().url()).pathname;
      let data: unknown = [];
      if (path === "/v1/features") data = { teams: true };
      else if (path === "/v1/me") data = { id: "u1", display_name: "Test User", email: "test@example.com" };
      else if (path === "/v1/workspaces") data = [{ id: "w1", slug: "test-workspace", name: "Test workspace", kind: "personal", permissions: ["agents:code"] }];
      else if (path.endsWith("/members"))
        data = [{ user_id: "u1", display_name: "Test User", email: "test@example.com", role: "owner", sees_all_projects: true, project_ids: [] }];
      else if (path.endsWith("/projects"))
        data = [{ id: "p1", key: "TEST", name: "Test project", status: "active", access: "open", created_at: at, updated_at: at }];
      else if (path.endsWith("/issues") || path.endsWith("/issues/TEST-1")) {
        const issue = {
          id: "i1",
          key: "TEST-1",
          project_id: "p1",
          title: "Fix navigation",
          type: "task",
          status: "todo",
          priority: "none",
          labels: [],
          checklist: [],
          due: null,
          description: "",
          created_at: at,
          updated_at: at,
        };
        data = path.endsWith("/issues") ? [issue] : issue;
      } else if (path.endsWith("/model-access")) data = { ready: true };
      else if (path.endsWith("/notifications/counts")) data = { unread: 1, by_kind: { coding: 1 } };
      else if (path.endsWith("/notifications"))
        data = [
          {
            id: "completion",
            kind: scenario.approval ? "approval" : "coding",
            project_id: "p1",
            project_key: "TEST",
            actor_agent: "codex",
            actor_user_id: null,
            title: "Kai's original turn",
            excerpt: "Original outcome",
            count: 1,
            issue_key: "TEST-1",
            coding_run_id: run.id,
            coding_session_id: scenario.linked ? older.session_id : null,
            run_id: null,
            thread_id: null,
            read: false,
            resolved: false,
            created_at: at,
          },
        ];
      else if (path.endsWith("/coding/sessions")) data = scenario.listed ? [newer, older] : [newer];
      else if (path.endsWith("/coding/runs/original-run")) data = run;
      else if (path.endsWith("/coding/sessions/older-session")) data = [run];
      else if (path.endsWith("/coding/sessions/older-session/turns") && route.request().method() === "POST") data = run;
      else if (path.endsWith("/coding/sessions/older-session/inputs") && route.request().method() === "POST") {
        data = { id: "input", status: "pending", ...route.request().postDataJSON() };
      }
      await route.fulfill({ json: data });
    });

    if (continuation) {
      await page.goto("/w/test-workspace/codes?session=older-session");
      const composer = page.getByRole("textbox", { name: "Follow-up" });
      if (continuation === "answer" || continuation === "steer") {
        if (continuation === "answer") {
          await page.getByRole("button", { name: "Answer", exact: true }).click();
          await expect(composer).toBeFocused();
        } else {
          await expect(composer).toHaveAttribute("placeholder", /while it works/);
        }
        const endpoint = continuation === "steer" ? "inputs" : "turns";
        const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith(`/coding/sessions/older-session/${endpoint}`));
        await composer.fill("Use the existing branch");
        await composer.press("Enter");
        expect((await sent).postDataJSON()).toMatchObject({
          message: "Use the existing branch",
          ...(continuation === "steer" ? { kind: "steer" } : {}),
        });
      } else {
        await expect(page.getByText("Past coding session · read only")).toBeVisible();
        await expect(composer).toHaveCount(0);
        await expect(page.getByRole("button", { name: "Answer", exact: true })).toHaveCount(0);
      }
      return;
    }

    await page.goto("/w/test-workspace/inbox?n=completion");
    if (scenario.approval) {
      const turn = page.getByRole("group", { name: "Coding turn" });
      await expect(turn.getByRole("button", { name: "Accept and push" })).toBeVisible();
      await expect(turn.getByRole("button", { name: "Discard" })).toBeVisible();
    } else if (!scenario.listed || !scenario.linked) {
      await expect(page.getByRole("group", { name: "Coding turn" })).toContainText("The original coding turn");
    }
    if (!scenario.approval) await expect(page.locator(".change-f .badge")).toHaveText(status.replaceAll("_", " "));
    await page.getByRole("button", { name: "Open the session", exact: true }).click();
    await expect(page).toHaveURL(/\/codes\?session=older-session$/);
  });
}

test("mobile notification bell reviews and resolves the exact live coding approval", async ({ page, context, baseURL }) => {
  await page.setViewportSize({ width: 390, height: 740 });
  await context.addCookies([{ name: "dx_session", value: "1", url: baseURL! }]);
  let resolved = false;
  let decisions = 0;
  const run = () => ({
    id: "draft-run",
    session_id: "draft-session",
    project_id: "p1",
    status: resolved ? "queued" : "awaiting_approval",
    location: "cloud",
    agent: "fx",
    note: "Prepare the private draft",
    files_changed: [],
    events: [],
    created_at: at,
    updated_at: at,
    can_decide: !resolved,
  });
  await page.route("**/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    let data: unknown = [];
    if (path === "/v1/features") data = { teams: true };
    else if (path === "/v1/me") data = { id: "u1", display_name: "Test User", email: "test@example.com" };
    else if (path === "/v1/workspaces") data = [{ id: "w1", slug: "bell-workspace", name: "Bell workspace", kind: "personal", permissions: ["agents:code"] }];
    else if (path.endsWith("/projects"))
      data = [{ id: "p1", key: "BELL", name: "Bell project", status: "active", access: "open", created_at: at, updated_at: at }];
    else if (path.endsWith("/model-access")) data = { ready: true };
    else if (path.endsWith("/notifications/counts")) data = { unread: resolved ? 0 : 1, by_kind: { approval: resolved ? 0 : 1 } };
    else if (path.endsWith("/notifications"))
      data = [
        {
          id: "pending-notice",
          kind: "approval",
          project_id: "p1",
          project_key: "BELL",
          actor_agent: "fx",
          title: "Prepare the private draft",
          excerpt: "",
          count: 1,
          coding_run_id: "draft-run",
          coding_session_id: "draft-session",
          read: true,
          resolved,
          created_at: at,
        },
      ].flatMap((notice) => [notice, { ...notice, id: "older-notice", created_at: "2026-11-12T10:00:00Z" }]);
    else if (path.endsWith("/coding/runs/draft-run")) data = run();
    else if (path.endsWith("/coding/runs/draft-run/decision") && route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toMatchObject({ decision: "approve" });
      decisions++;
      resolved = true;
      data = run();
    }
    await route.fulfill({ json: data });
  });

  await page.goto("/w/bell-workspace/projects");
  const overlay = page.getByRole("region", { name: "Waiting for you" });
  await expect(overlay).toHaveCSS("position", "absolute");
  await expect(overlay).toContainText("Prepare the private draft");
  await overlay.getByRole("button", { name: /Close the notice/ }).click();
  await expect(overlay).toHaveCount(0);
  const bell = page.getByRole("button", { name: "Notifications", exact: true });
  const popover = page.getByRole("dialog", { name: "Notifications", exact: true });
  await bell.focus();
  await page.keyboard.press("Enter");
  await expect(popover.getByText("Prepare the private draft", { exact: true })).toHaveCount(1);
  await expect(popover).toContainText("Bell project");
  const box = await popover.boundingBox();
  expect(box && box.x >= 0 && box.x + box.width <= 391).toBe(true);
  await page.keyboard.press("Escape");
  await expect(popover).toHaveCount(0);
  await expect(bell).toBeFocused();
  await bell.click();
  await popover.getByRole("button", { name: "Review", exact: true }).click();
  await expect(page).toHaveURL(/\/inbox\?n=pending-notice$/);
  await page.goto("/w/bell-workspace/projects"); // The Inbox detail is a full-screen sheet on phones.
  await bell.click();
  await popover.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(popover).toContainText("Nothing needs your approval.");
  expect(decisions).toBe(1);
  await popover.getByRole("button", { name: "Open Inbox", exact: true }).click();
  await expect(page.locator("#inbox-list").getByRole("button", { name: /approval resolved/ })).toHaveCount(2);
});
