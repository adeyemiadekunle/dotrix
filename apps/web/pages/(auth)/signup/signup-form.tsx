import { Button } from "@dotrix/ui/components/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@dotrix/ui/components/dialog";
import { MailIcon } from "lucide-react";
import { Link } from "@/lib/navigation";
import { useState, type FormEvent } from "react";

import { AuthCard } from "@/components/auth-card";
import { Field, FormError, SubmitButton } from "@/components/form";
import { GitHubSignIn } from "@/components/github-sign-in";
import { TERMS_VERSION, TermsAcceptance } from "@/components/terms-acceptance";
import { authPost, errorMessage, safeNext } from "@/lib/api";

type PendingSignup = { kind: "password"; email: string; password: string } | { kind: "github" };

export function SignupForm({ next, github = false, signupError }: { next?: string; github?: boolean; signupError?: string }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(signupError ?? null);
  const [confirming, setConfirming] = useState<PendingSignup | null>(null);
  const [accepted, setAccepted] = useState(false);
  const destination = next ? safeNext(next) : "/onboarding";

  function openTerms(action: PendingSignup) {
    setError(null);
    setAccepted(false);
    setConfirming(action);
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "");
    const password = String(form.get("password") ?? "");
    const confirmPassword = String(form.get("confirm_password") ?? "");
    if (password !== confirmPassword) {
      setError("Passwords do not match");
      return;
    }
    openTerms({ kind: "password", email, password });
  }

  async function confirmSignup() {
    if (!confirming || !accepted || pending) return;
    setPending(true);
    setError(null);
    try {
      if (confirming.kind === "github") {
        const response = await authPost("github/signup", { terms_version: TERMS_VERSION, next: destination });
        const { authorize_url } = (await response.json()) as { authorize_url: string };
        window.location.assign(authorize_url);
        return;
      }
      await authPost("signup", {
        email: confirming.email,
        password: confirming.password,
        terms_version: TERMS_VERSION,
      });
      window.location.assign(destination);
    } catch (e) {
      setConfirming(null);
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
        <Field
          label="Confirm Password"
          name="confirm_password"
          type="password"
          autoComplete="new-password"
          placeholder="Re-enter your password"
          required
          minLength={10}
          maxLength={128}
        />
        <SubmitButton pending={pending} className="w-full auth-submit">
          Create Account
        </SubmitButton>
        <div className="or">Or continue with</div>
        <div className="social">
          {github && <GitHubSignIn onClick={() => openTerms({ kind: "github" })} disabled={pending} />}
          <Button type="button" variant="outline" className="w-full auth-social-btn" asChild>
            <Link href={`/login?link=1&next=${encodeURIComponent(destination)}`}>
              <MailIcon /> Sign up with Magic Link
            </Link>
          </Button>
        </div>
      </form>
      <Dialog
        open={confirming !== null}
        onOpenChange={(open) => {
          if (!open && !pending) setConfirming(null);
        }}
      >
        <DialogContent className="auth-terms-dialog sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Accept Terms &amp; Privacy</DialogTitle>
            <DialogDescription>Confirm before creating your account.</DialogDescription>
          </DialogHeader>
          <TermsAcceptance onChange={setAccepted} />
          <DialogFooter>
            <Button type="button" variant="outline" disabled={pending} onClick={() => setConfirming(null)}>
              Cancel
            </Button>
            <Button type="button" className="auth-terms-accept" disabled={!accepted || pending} onClick={() => void confirmSignup()}>
              Accept and continue
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </AuthCard>
  );
}
