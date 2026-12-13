"use client";

import * as React from "react";
import { cn } from "@kunl/ui/lib/utils";
import { ChatJumpToLatestButton } from "./chat/chat-jump-to-latest-button";

const NEAR_BOTTOM_PX = 48;

/**
 * A scrolling area for a conversation or a live log. While you're at the bottom it follows
 * new content (including text that grows as it streams); scroll up to read and it stays put,
 * offering "Jump to latest" instead. Change `followKey` (e.g. the conversation's id) to jump
 * back to the bottom. `follow={false}` keeps it at the top (a welcome screen before any messages).
 */
function ChatScroller({
  children,
  className,
  contentClassName,
  followKey,
  follow = true,
  jumpLabel = "Jump to latest",
}: {
  children: React.ReactNode;
  className?: string;
  contentClassName?: string;
  followKey?: unknown;
  follow?: boolean;
  jumpLabel?: string;
}) {
  const viewport = React.useRef<HTMLDivElement>(null);
  const content = React.useRef<HTMLDivElement>(null);
  const pinned = React.useRef(follow);
  const following = React.useRef(follow);
  following.current = follow;
  const [showJump, setShowJump] = React.useState(false);

  const scrollToBottom = React.useCallback((behavior: ScrollBehavior = "auto") => {
    const el = viewport.current;
    if (!el) return;
    const resolvedBehavior =
      behavior === "smooth" && typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : behavior;
    el.scrollTo({ top: el.scrollHeight, behavior: resolvedBehavior });
  }, []);

  React.useEffect(() => {
    const el = viewport.current;
    const inner = content.current;
    if (!el || !inner) return;
    const onScroll = () => {
      if (!following.current) return;
      const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= NEAR_BOTTOM_PX;
      pinned.current = atBottom;
      setShowJump(!atBottom);
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    // Content grew (a message arrived, streamed text got longer, an image loaded).
    const observer = new ResizeObserver(() => {
      if (!following.current) return;
      if (pinned.current) scrollToBottom();
      else setShowJump(true);
    });
    observer.observe(inner);
    return () => {
      el.removeEventListener("scroll", onScroll);
      observer.disconnect();
    };
  }, [scrollToBottom]);

  React.useEffect(() => {
    pinned.current = follow;
    setShowJump(false);
    if (follow) scrollToBottom();
    else viewport.current?.scrollTo({ top: 0 });
  }, [followKey, follow, scrollToBottom]);

  return (
    <div data-slot="chat-scroller" className={cn("relative min-h-0 flex-1", className)}>
      <div ref={viewport} className="h-full overflow-y-auto overscroll-contain">
        <div ref={content} className={cn(contentClassName, showJump && "pb-12")}>
          {children}
        </div>
      </div>
      {showJump && (
        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-center bg-gradient-to-t from-background/90 via-background/60 to-transparent pt-6 pb-3">
          <ChatJumpToLatestButton
            onClick={() => {
              pinned.current = true;
              setShowJump(false);
              scrollToBottom("smooth");
            }}
          >
            {jumpLabel}
          </ChatJumpToLatestButton>
        </div>
      )}
    </div>
  );
}

export { ChatScroller };
