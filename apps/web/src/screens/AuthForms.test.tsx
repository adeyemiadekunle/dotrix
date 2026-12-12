// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  authPost: vi.fn(),
  post: vi.fn(),
}));

vi.mock("@/lib/navigation", () => ({
  Link: ({ href, children, ...props }: { href: string; children: ReactNode; [key: string]: unknown }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/api", () => ({
  api: { POST: apiMocks.post },
  authPost: apiMocks.authPost,
  errorMessage: (error: unknown) => (error instanceof Error ? error.message : String(error)),
  safeNext: (next?: string | null) => (next && next.startsWith("/") ? next : "/"),
  unwrap: async <T,>(promise: Promise<{ data?: T }>) => (await promise).data,
}));

import { LoginForm } from "@/pages/(auth)/login/login-form";
import { SignupForm } from "@/pages/(auth)/signup/signup-form";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
});

beforeEach(() => {
  apiMocks.authPost.mockReset();
  apiMocks.post.mockReset();
});

afterEach(() => {
  vi.unstubAllGlobals();
  if (root) {
    act(() => root?.unmount());
    root = null;
  }
  container?.remove();
  container = null;
});

function render(node: ReactNode) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root?.render(node));
  return container;
}

describe("LoginForm", () => {
  it("renders the redesigned layout, toggles password visibility, and links GitHub login", () => {
    const el = render(<LoginForm github next="/onboarding" />);

    expect(el.querySelector("h1")?.textContent).toBe("Welcome back!");
    expect(el.querySelector(".sub")?.textContent).toBe("Enter your email below to login to your account");
    expect(el.querySelector('a[href="/forgot-password"]')?.textContent).toBe("Forgot your password?");
    expect(el.querySelector('button[type="submit"]')?.textContent).toBe("Login");
    expect(el.textContent).toContain("Or continue with");
    expect(el.querySelector('a[href="/api/auth/github?next=%2Fonboarding"]')?.textContent?.trim()).toBe("Sign in with GitHub");
    expect(Array.from(el.querySelectorAll("button")).some((btn) => btn.textContent?.includes("Sign in with Magic Link"))).toBe(true);
    expect(el.querySelector('a[href="/signup?next=%2Fonboarding"]')?.textContent).toBe("Sign up");

    const pw = el.querySelector<HTMLInputElement>('input[name="password"]')!;
    const toggle = el.querySelector<HTMLButtonElement>('button[aria-label="Show password"]')!;
    expect(pw.type).toBe("password");
    act(() => toggle.click());
    expect(pw.type).toBe("text");
    expect(toggle.getAttribute("aria-label")).toBe("Hide password");
  });
});

describe("SignupForm", () => {
  it("omits Name, validates password confirmation, and prompts Terms dialog before email signup", async () => {
    apiMocks.authPost.mockResolvedValue({ json: async () => ({}) });
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });

    const el = render(<SignupForm github next="/invites/accept?token=t1" />);

    expect(el.querySelector("h1")?.textContent).toBe("Create an account");
    expect(el.querySelector(".sub")?.textContent).toBe("Enter your details below to get started");
    expect(el.querySelector('input[name="display_name"]')).toBeNull();
    expect(el.querySelector('button[type="submit"]')?.textContent).toBe("Create Account");
    expect(el.querySelector('a[href="/login?next=%2Finvites%2Faccept%3Ftoken%3Dt1"]')?.textContent).toBe("Log in");

    const email = el.querySelector<HTMLInputElement>('input[name="email"]')!;
    const password = el.querySelector<HTMLInputElement>('input[name="password"]')!;
    const confirm = el.querySelector<HTMLInputElement>('input[name="confirm_password"]')!;
    const form = el.querySelector("form")!;

    email.value = "bola@example.com";
    password.value = "correct horse battery";
    confirm.value = "mismatch password 1";
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(el.querySelector('[role="alert"]')?.textContent).toContain("Passwords do not match");
    expect(apiMocks.authPost).not.toHaveBeenCalled();

    confirm.value = "correct horse battery";
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(apiMocks.authPost).not.toHaveBeenCalled();

    const dialog = document.body.querySelector('[role="dialog"]')!;
    expect(dialog).not.toBeNull();
    const acceptBtn = Array.from(dialog.querySelectorAll("button")).find((btn) => btn.textContent?.includes("Accept and continue"))!;
    expect(acceptBtn.disabled).toBe(true);
    const termsBox = dialog.querySelector<HTMLInputElement>('input[name="accept_terms"]')!;
    await act(async () => {
      termsBox.click();
    });
    expect(acceptBtn.disabled).toBe(false);
    await act(async () => {
      acceptBtn.click();
    });

    expect(apiMocks.authPost).toHaveBeenCalledWith("signup", {
      email: "bola@example.com",
      password: "correct horse battery",
      terms_version: "2026-11-26",
    });
    expect(assign).toHaveBeenCalledWith("/invites/accept?token=t1");
  });

  it("prompts Terms dialog before starting GitHub signup with current terms version", async () => {
    apiMocks.authPost.mockResolvedValue({
      json: async () => ({ authorize_url: "https://github.com/login/oauth/authorize" }),
    });
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });

    const el = render(<SignupForm github next="/invites/accept?token=t1" />);
    const githubBtn = Array.from(el.querySelectorAll("button")).find((btn) => btn.textContent?.includes("Sign up with GitHub"))!;
    await act(async () => {
      githubBtn.click();
    });
    expect(apiMocks.authPost).not.toHaveBeenCalled();

    const dialog = document.body.querySelector('[role="dialog"]')!;
    expect(dialog).not.toBeNull();
    const acceptBtn = Array.from(dialog.querySelectorAll("button")).find((btn) => btn.textContent?.includes("Accept and continue"))!;
    expect(acceptBtn.disabled).toBe(true);
    const termsBox = dialog.querySelector<HTMLInputElement>('input[name="accept_terms"]')!;
    await act(async () => {
      termsBox.click();
    });
    await act(async () => {
      acceptBtn.click();
    });

    expect(apiMocks.authPost).toHaveBeenCalledWith("github/signup", {
      terms_version: "2026-11-26",
      next: "/invites/accept?token=t1",
    });
    expect(assign).toHaveBeenCalledWith("https://github.com/login/oauth/authorize");
  });
});
