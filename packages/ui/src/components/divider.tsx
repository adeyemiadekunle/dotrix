import * as React from "react";

import { cn } from "@dotrix/ui/lib/utils";

/** Horizontal divider with an optional centered text label (e.g. "Or continue with"). */
function Divider({ label, className }: { label?: React.ReactNode; className?: string }) {
  if (!label) return <hr className={cn("border-border border-0 border-t", className)} />;
  return <div className={cn("or", className)}>{label}</div>;
}

export { Divider };
