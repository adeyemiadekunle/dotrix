import { useLayoutEffect, useRef, type ComponentProps } from "react";

/** Shared session chrome keeps sample and live panes on the same responsive layout. */
export function SessionHeader({ className = "", children, ref, ...props }: ComponentProps<"div">) {
  const ownRef = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const head = ownRef.current;
    const conv = head?.closest<HTMLElement>(".conv");
    if (!head || !conv) return;
    const update = () => conv.style.setProperty("--cs-head-h", `${head.offsetHeight}px`);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(head);
    return () => ro.disconnect();
  }, []);
  return (
    <div
      {...props}
      ref={(node) => {
        ownRef.current = node;
        if (typeof ref === "function") ref(node);
        else if (ref) ref.current = node;
      }}
      className={`row cs-head ${className}`}
    >
      {children}
    </div>
  );
}
