"use client";

import * as React from "react";
import { CircleAlertIcon, LoaderCircleIcon } from "lucide-react";

import { Button } from "@dotrix/ui/components/button";
import { Input } from "@dotrix/ui/components/input";
import { Label } from "@dotrix/ui/components/label";
import { PasswordInput } from "@dotrix/ui/components/password-input";
import { cn } from "@dotrix/ui/lib/utils";

type FormFieldProps = React.ComponentProps<typeof Input> & {
  label: string;
  hint?: React.ReactNode;
  action?: React.ReactNode;
};

/** Labeled input field with optional right-aligned action link, password visibility toggle, and hint. */
function FormField({ label, hint, action, className, type, id: providedId, ...input }: FormFieldProps) {
  const generatedId = React.useId();
  const id = providedId ?? generatedId;
  const resolvedClass = cn("input-lg", className);

  return (
    <div className="field">
      <div className="row">
        <Label htmlFor={id} className="label">
          {label}
        </Label>
        <span className="sp" />
        {action}
      </div>
      {type === "password" ? (
        <PasswordInput id={id} {...input} className={resolvedClass} />
      ) : (
        <Input id={id} type={type} {...input} className={resolvedClass} />
      )}
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

/** Submit button that shows a spinner and disables itself while pending. */
function SubmitButton({ pending, children, disabled, ...props }: React.ComponentProps<typeof Button> & { pending: boolean }) {
  return (
    <Button type="submit" disabled={pending || disabled} aria-busy={pending || undefined} {...props}>
      {pending && <LoaderCircleIcon className="animate-spin motion-reduce:animate-none" />}
      {children}
    </Button>
  );
}

/** Inline form error alert rendered only when a message is present. */
function FormAlert({ message, className }: { message?: string | null; className?: string }) {
  if (!message) return null;
  return (
    <div className={cn("alert danger", className)} role="alert">
      <CircleAlertIcon size={15} className="shrink-0" />
      <span>{message}</span>
    </div>
  );
}

export { FormAlert, FormField, SubmitButton };
