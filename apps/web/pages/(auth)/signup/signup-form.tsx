import { Button } from "@dotrix/ui/components/button";
import { MailIcon } from "lucide-react";
import { Link } from "@/lib/navigation";
import { useState, type FormEvent } from "react";

import { AuthCard } from "@/components/auth-card";
import { Field, FormError, SubmitButton } from "@/components/form";
import { GitHubSignIn } from "@/components/github-sign-in";
import { TERMS_VERSION } from "@/components/terms-acceptance";
import { authPost, errorMessage, safeNext } from "@/lib/api";

export function SignupForm({ next, github = false, signupError }: { next?: string; github?: boolean; signupError?: string }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(signupError ?? null);
  const destination = next ? safeNext(next) : "/onboarding";

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = form.get("email");
    const password = String(form.get("password") ?? "");
    const confirmPassword = String(form.get("confirm_password") ?? "");
    if (password !== confirmPassword) {
      setError("Passwords do not match");
      return;
    }
    setPending(true);
    setError(null);
    try {
      await authPost("signup", {
        email,
        password,
        terms_version: TERMS_VERSION,
      });
      window.location.assign(destination);
    } catch (e) {
      setError(errorMessage(e));
      setPending(false);
    }
  }

  async function withGitHub() {
    if (pending) return;
    setPending(true);
    setError(null);
    try {
      const response = await authPost("github/signup", { terms_version: TERMS_VERSION, next: destination });
      const { authorize_url } = (await response.json()) as { authorize_url: string };
      window.location.assign(authorize_url);
    } catch (e) {
      setError(errorMessage(e));
      setPending(false);
    }
  }

  const loginHref = next ? `/login?next=${encodeURIComponent(next)}` : "/login";
  return (
    <AuthCard
      title="Create an account"
      description="Enter your details below to get started"
      footer={
        <span>
          Already have an account?{" "}
          <Link href={loginHref} className="auth-switch-link">
            Log in
          </Link>
        </span>
      }
    >
      <form onSubmit={onSubmit} className="grid gap-4">
        <FormError message={error} />
        <Field label="Email" name="email" type="email" autoComplete="email" placeholder="you@example.com" required />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          placeholder="At least 10 characters"
          required
          minLength={10}
          maxLength={128}
        />
        <Field label="Confirm Password" name="confirm_password" type="password" autoComplete="new-password" required minLength={10} maxLength={128} />
        <SubmitButton pending={pending} className="w-full auth-submit">
          Create Account
        </SubmitButton>
        <div className="or">Or continue with</div>
        <div className="social">
          {github && <GitHubSignIn onClick={() => void withGitHub()} disabled={pending} />}
          <Button type="button" variant="ghost" className="w-full auth-alt-link" asChild>
            <Link href={`/login?link=1&next=${encodeURIComponent(destination)}`}>
              <MailIcon /> Sign up with an email link instead
            </Link>
          </Button>
        </div>
      </form>
    </AuthCard>
  );
}
