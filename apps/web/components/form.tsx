import { Button } from "@dotrix/ui/components/button";
import { Input } from "@dotrix/ui/components/input";
import { Label } from "@dotrix/ui/components/label";
import { CircleAlertIcon, EyeIcon, EyeOffIcon, LoaderCircleIcon } from "lucide-react";
import { useId, useState, type ComponentProps, type ReactNode } from "react";

export function Field({ label, hint, action, ...input }: ComponentProps<typeof Input> & { label: string; hint?: ReactNode; action?: ReactNode }) {
  const id = useId();
  const isPassword = input.type === "password";
  const [shown, setShown] = useState(false);
  const resolvedType = isPassword && shown ? "text" : input.type;
  const control = <Input id={id} {...input} type={resolvedType} className={`input-lg ${input.className ?? ""}`} />;

  return (
    <div className="field">
      <div className="row">
        <Label htmlFor={id} className="label">
          {label}
        </Label>
        <span className="sp" />
        {action}
      </div>
      {isPassword ? (
        <div className="field-pw">
          {control}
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
      ) : (
        control
      )}
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}

export function SubmitButton({ pending, children, ...props }: ComponentProps<typeof Button> & { pending: boolean }) {
  return (
    <Button type="submit" disabled={pending} {...props}>
      {pending && <LoaderCircleIcon className="animate-spin" />}
      {children}
    </Button>
  );
}

export function FormError({ message }: { message?: string | null }) {
  if (!message) return null;
  return (
    <div className="alert danger" role="alert">
      <CircleAlertIcon size={15} />
      <span>{message}</span>
    </div>
  );
}

/**
 * The save controls of a form with changes: a compact bar at the form's bottom right that stays
 * in view while you scroll (sticky), and isn't there at all while nothing has changed.
 */
