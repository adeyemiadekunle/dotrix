"use client";

import { ArrowDownIcon } from "lucide-react";
import type { ReactElement, ReactNode } from "react";
import { cn } from "@kunl/ui/lib/utils";
import { Button, type ButtonProps } from "@kunl/ui/components/button";

export type ChatJumpToLatestButtonProps = Omit<ButtonProps, "children" | "size" | "variant"> & {
  children: ReactNode;
};

export function ChatJumpToLatestButton({ className, children, ...props }: ChatJumpToLatestButtonProps): ReactElement {
  return (
    <div data-slot="chat-jump-to-latest" className="rounded-full bg-[var(--surface)]/95 shadow-[var(--shadow-sm)] backdrop-blur-xs">
      <Button
        variant="outline"
        size="sm"
        className={cn("pointer-events-auto h-8 gap-1.5 rounded-full pl-2.5! pr-3! text-xs before:rounded-full", className)}
        {...props}
      >
        <ArrowDownIcon aria-hidden="true" className="size-3.5" />
        {children}
      </Button>
    </div>
  );
}
