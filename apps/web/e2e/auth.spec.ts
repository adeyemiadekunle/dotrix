import { expect, test } from "@playwright/test";

import { newUser, signUp } from "./helpers";

test("signed-out root routes to sign in, while /demo opens the isolated demo workspace", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/demo");
  await expect(page).toHaveURL(/\/w\/dotrix$/);
  await expect(page.getByRole("navigation", { name: "Main" })).toContainText("Demo");
});

test("sign up, then sign in: a wrong password is refused, the right one opens the workspace", async ({ page }) => {
  const user = await signUp(page, newUser("Grace Hopper"));
  await page.goto("about:blank");
  await page.context().clearCookies();

  await page.goto("/login");
  await page.getByLabel("Email", { exact: true }).fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill("not-the-password");
  await page.getByRole("button", { name: "Login", exact: true }).click();
  await expect(page.getByText("Invalid email or password")).toBeVisible();

  await page.getByLabel("Password", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Login", exact: true }).click();
  // A new account that has not saved or skipped onboarding yet resumes onboarding on sign-in.
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole("heading", { name: "Set up your profile", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Skip", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.goto("/");
  await expect(page).toHaveURL(/\/w\/[^/]+$/);
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
});

test("the theme follows the choice in settings and survives a reload", async ({ page }) => {
  await page.goto("/w/dotrix/settings/appearance");
  await page.getByRole("radio", { name: /Dark/ }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("radio", { name: /Light/ }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
});

test("ask for a sign-in link, and a used or made-up link is refused", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Sign in with Magic Link", exact: true }).click();
  await expect(page.getByLabel("Password")).toHaveCount(0);
  await page.getByLabel("Email", { exact: true }).fill("someone@example.com");
  await page.getByRole("button", { name: "Send Magic Link", exact: true }).click();
  await expect(page.getByText("Check your email")).toBeVisible();
  await expect(page.getByText("We sent a link to someone@example.com. It signs you in, or creates your account")).toBeVisible();

  // The sign-up page offers the same thing.
  await page.goto("/signup");
  await page.getByRole("link", { name: "Sign up with Magic Link", exact: true }).click();
  await expect(page.getByText("Sign in or sign up by email")).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveCount(0);

  // A sign-up link that isn't real (or was used, or expired) is explained.
  await page.goto("/signup/finish?token=not-a-real-token");
  await expect(page.getByText("This link is invalid or has expired")).toBeVisible();

  // The link's page asks for a click (mail scanners open links); a bad token is explained.
  await page.goto("/magic-link?token=not-a-real-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("This link is invalid or has expired. Ask for a new link")).toBeVisible();
});

for (const mode of ["signup", "signin"] as const) {
  test(`email-link ${mode} keeps the invitation return destination`, async ({ page }) => {
    const destination = "/invites/accept?token=return-check";
    await page.route("**/v1/invites/preview", (route) =>
      route.fulfill({
        json: {
          workspace_name: "Return team",
          workspace_kind: "team",
          role: "member",
          invited_by: "Owner",
          email: null,
          expires_at: "2099-01-01T00:00:00Z",
        },
      }),
    );
    await page.route("**/v1/auth/magic-link/signup/lookup", (route) => route.fulfill({ json: { email: "return@example.com" } }));
    await page.route(`**/api/auth/${mode === "signup" ? "signup-link" : "magic-link"}`, (route) => route.fulfill({ status: 200, json: {} }));
    await page.goto(`/${mode === "signup" ? "signup/finish" : "magic-link"}?${new URLSearchParams({ token: "test-token", next: destination })}`);
    if (mode === "signup") {
      await expect(page.getByLabel("Name", { exact: true })).toHaveCount(0);
      const terms = page.getByRole("checkbox", { name: /I accept the Terms of Service/ });
      await expect(terms).not.toBeChecked();
      await page.getByRole("button", { name: "Create Account", exact: true }).click();
      await expect(terms).toBeFocused();
      await terms.check();
    }
    await page.getByRole("button", { name: mode === "signup" ? "Create Account" : "Sign in", exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/invites/accept\\?token=return-check$`));
    await expect(page.getByRole("heading", { name: "Join Return team", exact: true })).toBeVisible();
  });
}
test("signup omits Name and validates password confirmation", async ({ page }) => {
  await page.goto("/signup");
  await expect(page.getByLabel("Name", { exact: true })).toHaveCount(0);
  await page.getByLabel("Email", { exact: true }).fill("mismatch@example.com");
  await page.getByLabel("Password", { exact: true }).fill("e2e-only-password-1234");
  await page.getByLabel("Confirm Password", { exact: true }).fill("different-password-1234");
  await page.getByRole("button", { name: "Create Account", exact: true }).click();
  await expect(page.getByText("Passwords do not match")).toBeVisible();
});

test("GitHub sign-in links to the existing-account flow", async ({ page }) => {
  await page.route("**/v1/auth/providers", (route) => route.fulfill({ json: { github: true } }));
  await page.goto("/login?next=%2Fonboarding");
  await expect(page.getByRole("link", { name: "Sign in with GitHub", exact: true })).toHaveAttribute("href", "/api/auth/github?next=%2Fonboarding");
  await expect(page.getByRole("link", { name: "Sign up", exact: true })).toHaveAttribute("href", "/signup?next=%2Fonboarding");
});

test("GitHub signup prompts terms acceptance dialog and sends the current terms version", async ({ page }) => {
  await page.route("**/v1/auth/providers", (route) => route.fulfill({ json: { github: true } }));
  await page.route("**/api/auth/github/signup", (route) => route.fulfill({ json: { authorize_url: "/login" } }));
  await page.goto("/signup?next=%2Finvites%2Faccept%3Ftoken%3Dexample");
  await page.getByRole("button", { name: "Sign up with GitHub", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Accept Terms & Privacy" });
  const terms = dialog.getByRole("checkbox", { name: /I accept the Terms of Service/ });
  const accept = dialog.getByRole("button", { name: "Accept and continue", exact: true });
  await expect(terms).not.toBeChecked();
  await expect(accept).toBeDisabled();
  await terms.check();
  const [request] = await Promise.all([page.waitForRequest("**/api/auth/github/signup"), accept.click()]);
  expect(request.postDataJSON()).toEqual({ terms_version: "2026-11-26", next: "/invites/accept?token=example" });
});
