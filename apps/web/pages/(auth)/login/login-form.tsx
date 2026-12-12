import { PRODUCT_NAME } from "@dotrix/ui/lib/brand";
import { Button } from "@dotrix/ui/components/button";
import { Divider } from "@dotrix/ui/components/divider";
import { LockIcon, MailIcon } from "lucide-react";
import { Link } from "@/lib/navigation";
import { useState, type FormEvent } from "react";

import { AuthCard } from "@/components/auth-card";
import { Field, FormError, SubmitButton } from "@/components/form";
import { GitHubSignIn } from "@/components/github-sign-in";
import { api, authPost, errorMessage, safeNext, unwrap } from "@/lib/api";

/** Sign in with a password, with a one-time link sent by email (which also creates an
 * account for a new address), or with GitHub when it's set up. */
export function LoginForm({
  next,
  emailLink = false,
  github = false,
  initialError,
}: {
  next?: string;
  emailLink?: boolean;
  github?: boolean;
  initialError?: string;
}) {
  const [mode, setMode] = useState<"password" | "link">(emailLink ? "link" : "password");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(initialError ?? null);
  const [sentTo, setSentTo] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "");
    setPending(true);
    setError(null);
    try {
      if (mode === "link") {
        await unwrap(api.POST("/v1/auth/magic-link/request", { body: { email, next: next ? safeNext(next) : undefined } }));
        setSentTo(email);
        setPending(false);
        return;
      }
      await authPost("login", { email, password: form.get("password") });
      // A full load, so the server sees the new session cookie.
      window.location.assign(safeNext(next));
    } catch (e) {
      setError(errorMessage(e));
      setPending(false);
    }
  }

  const signupHref = next ? `/signup?next=${encodeURIComponent(next)}` : "/signup";
  const footer = (
    <span>
      Don’t have an account?{" "}
      <Link href={signupHref} className="auth-switch-link">
        Sign up
      </Link>
    </span>
  );

  if (sentTo) {
    return (
      <AuthCard
        title="Check your email"
        description={`We sent a link to ${sentTo}. It signs you in, or creates your account if you're new. It works once, for 15 minutes.`}
        footer={footer}
      >
        <Button
          variant="outline"
          size="xl"
          className="w-full"
          onClick={() => {
            setSentTo(null);
            setMode("password");
          }}
        >
          <LockIcon /> Sign in with Password
        </Button>
      </AuthCard>
    );
  }

  // A device (the CLI, the desktop app) waits on you: say so, since signing in is only step one.
  const forDevice = next?.split("?")[0] === "/device";
  return (
    <AuthCard
      title={forDevice ? "Sign in to approve a device" : mode === "link" ? "Sign in or sign up by email" : "Welcome back!"}
      description={
        forDevice
          ? `Sign in to your ${PRODUCT_NAME} account; you'll approve the device next.`
          : mode === "link"
            ? "We'll email you a one-time sign-in link."
            : "Enter your email below to login to your account"
      }
      footer={footer}
    >
      <form onSubmit={onSubmit} className="grid gap-4">
        <FormError message={error} />
        <Field label="Email" name="email" type="email" autoComplete="email" placeholder="you@example.com" required />
        {mode === "password" && (
          <Field
            label="Password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            action={
              <Link href="/forgot-password" className="auth-forgot">
                Forgot your password?
              </Link>
            }
          />
        )}
        <SubmitButton pending={pending} variant="contrast" size="xl" className="w-full">
          {mode === "password" ? "Login" : "Send Magic Link"}
        </SubmitButton>
        <Divider label="Or continue with" />
        <div className="social">
          {github && <GitHubSignIn next={next} />}
          <Button
            type="button"
            variant="outline"
            size="xl"
            className="w-full"
            onClick={() => {
              setMode(mode === "password" ? "link" : "password");
              setError(null);
            }}
          >
            {mode === "password" ? (
              <>
                <MailIcon /> Sign in with Magic Link
              </>
            ) : (
              <>
                <LockIcon /> Sign in with Password
              </>
            )}
          </Button>
        </div>
      </form>
    </AuthCard>
  );
}
