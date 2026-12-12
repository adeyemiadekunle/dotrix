import { Skeleton } from "@dotrix/ui/components/skeleton";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@/lib/navigation";
import { useState, type FormEvent } from "react";

import { AuthCard } from "@/components/auth-card";
import { FormError, SubmitButton } from "@/components/form";
import { TERMS_VERSION, TermsAcceptance } from "@/components/terms-acceptance";
import { api, authPost, errorMessage, safeNext, unwrap } from "@/lib/api";

/**
 * Finish creating an account from an emailed link: the address is already proved, so all that's
 * left is accepting the terms. Nothing happens until the form is sent (mail scanners open links).
 */
export function FinishSignup({ token, next }: { token: string; next?: string | null }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const address = useQuery({
    queryKey: ["email-signup", token],
    queryFn: () => unwrap(api.POST("/v1/auth/magic-link/signup/lookup", { body: { token } })),
    enabled: Boolean(token),
    retry: false,
  });

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!form.has("accept_terms")) return;
    setPending(true);
    setError(null);
    try {
      await authPost("signup-link", { token, terms_version: TERMS_VERSION });
      // A full load, so the server sees the new session cookie.
      window.location.assign(next ? safeNext(next) : "/onboarding");
    } catch (e) {
      setError(errorMessage(e));
      setPending(false);
    }
  }

  if (!token || address.isError) {
    return (
      <AuthCard
        title={token ? "This link is invalid or has expired" : "This link is incomplete"}
        description="Sign-up links work once, for 15 minutes. Ask for a new one from the sign-in page."
        footer={
          <Link href={next ? `/login?next=${encodeURIComponent(safeNext(next))}` : "/login"} className="auth-switch-link">
            Back to sign in
          </Link>
        }
      >
        <span />
      </AuthCard>
    );
  }
  return (
    <AuthCard
      title="Create an account"
      description={address.data ? `For ${address.data.email}. No password needed: you sign in with a link.` : "Checking your link…"}
      footer={
        <span>
          Already have an account?{" "}
          <Link href={next ? `/login?next=${encodeURIComponent(safeNext(next))}` : "/login"} className="auth-switch-link">
            Log in
          </Link>
        </span>
      }
    >
      {address.isLoading ? (
        <Skeleton className="h-24" />
      ) : (
        <form onSubmit={onSubmit} className="grid gap-4">
          <FormError message={error} />
          <TermsAcceptance />
          <SubmitButton pending={pending} variant="contrast" size="xl" className="w-full">
            Create Account
          </SubmitButton>
        </form>
      )}
    </AuthCard>
  );
}
