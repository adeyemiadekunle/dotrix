import { DotrixMark } from "@dotrix/ui/components/brand";
import type { ReactNode } from "react";

/** Auth card: centered brand mark, heading, subtitle, form content, and account switcher. */
export function AuthCard({ title, description, children, footer }: { title: string; description?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="auth-card">
      <div className="auth-mark">
        <DotrixMark size={36} />
      </div>
      <h1>{title}</h1>
      {description && <p className="sub">{description}</p>}
      {children}
      {footer && <p className="auth-switch">{footer}</p>}
    </div>
  );
}
