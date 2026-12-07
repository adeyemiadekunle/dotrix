import * as React from "react";

import { DotrixMark } from "@dotrix/ui/components/brand";
import { cn } from "@dotrix/ui/lib/utils";

/** Centered auth card: brand mark, heading, optional subtitle, body, and switcher footer. */
function AuthCard({
  title,
  description,
  children,
  footer,
  className,
}: {
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("auth-card", className)}>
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

export { AuthCard };
