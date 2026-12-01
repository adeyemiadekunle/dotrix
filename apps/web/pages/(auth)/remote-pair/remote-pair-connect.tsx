import { Button } from "@dotrix/ui/components/button";
import { LoaderCircleIcon } from "lucide-react";
import { Link } from "@/lib/navigation";
import { useState } from "react";

import { AuthCard } from "@/components/auth-card";
import { FormError } from "@/components/form";
import { authPost, errorMessage, safeNext } from "@/lib/api";

/**
 * Connect this device from a short-lived QR code generated in Settings → Remote control.
 * Requires a tap so mobile camera link previews do not consume the single-use pairing code.
 */
export function RemotePairConnect({ code }: { code: string }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function connect() {
    setPending(true);
    setError(null);
    try {
      const response = await authPost("remote-pair", { token: code });
      const result = (await response.json().catch(() => undefined)) as { next?: string } | undefined;
      window.location.assign(result?.next ? safeNext(result.next) : "/");
    } catch (e) {
      setError(errorMessage(e));
      setPending(false);
    }
  }

  if (!code) {
    return (
      <AuthCard
        title="QR code is incomplete"
        footer={
          <Link href="/login" className="text-foreground underline underline-offset-4">
            Back to sign in
          </Link>
        }
      >
        <p className="text-muted-foreground text-sm">Scan the QR code again from Settings → Remote control.</p>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Connect to Kai"
      footer={
        <Link href="/login" className="text-foreground underline underline-offset-4">
          Sign in another way
        </Link>
      }
    >
      <div className="grid gap-4">
        <p className="text-muted-foreground text-sm">Open your workspace&apos;s Code sessions on this device to view and control Kai.</p>
        <FormError message={error ? `${error.replace(/\.$/, "")}. Generate a new QR code in Settings → Remote control.` : null} />
        <Button className="w-full" disabled={pending} onClick={() => void connect()}>
          {pending && <LoaderCircleIcon className="animate-spin" />}
          Connect
        </Button>
      </div>
    </AuthCard>
  );
}
