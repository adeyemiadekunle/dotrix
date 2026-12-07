"use client";

import * as React from "react";
import { EyeIcon, EyeOffIcon } from "lucide-react";

import { Input } from "@dotrix/ui/components/input";
import { cn } from "@dotrix/ui/lib/utils";

type PasswordInputProps = Omit<React.ComponentProps<typeof Input>, "type">;

/** Password input with an accessible show/hide visibility toggle. */
function PasswordInput({ className, ...props }: PasswordInputProps) {
  const [shown, setShown] = React.useState(false);

  return (
    <div className="field-pw">
      <Input {...props} type={shown ? "text" : "password"} className={cn("pr-10", className)} />
      <button
        type="button"
        className="field-pw-toggle"
        aria-label={shown ? "Hide password" : "Show password"}
        aria-pressed={shown}
        onClick={() => setShown((prev) => !prev)}
      >
        {shown ? <EyeOffIcon size={16} aria-hidden="true" /> : <EyeIcon size={16} aria-hidden="true" />}
      </button>
    </div>
  );
}

export { PasswordInput };
