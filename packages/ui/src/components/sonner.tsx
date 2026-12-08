"use client";

import * as React from "react";
import { CircleCheckIcon, InfoIcon, LoaderCircleIcon, CircleXIcon, TriangleAlertIcon } from "lucide-react";
import { useTheme } from "next-themes";
import { Toaster as Sonner, toast, type ToasterProps } from "sonner";

function useResolvedTheme(explicit?: ToasterProps["theme"]): ToasterProps["theme"] {
  const { theme } = useTheme();
  const [domTheme, setDomTheme] = React.useState<"light" | "dark">(() =>
    typeof document !== "undefined" && document.documentElement.classList.contains("dark") ? "dark" : "light",
  );

  React.useEffect(() => {
    if (explicit || typeof document === "undefined") return;
    const root = document.documentElement;
    const sync = () => setDomTheme(root.classList.contains("dark") ? "dark" : "light");
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(root, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, [explicit]);

  if (explicit) return explicit;
  if (typeof document !== "undefined") return domTheme;
  return (theme as ToasterProps["theme"]) ?? "system";
}

const Toaster = ({ theme: themeProp, ...props }: ToasterProps) => {
  const resolvedTheme = useResolvedTheme(themeProp);

  return (
    <Sonner
      theme={resolvedTheme}
      className="toaster group"
      icons={{
        success: <CircleCheckIcon className="size-4" />,
        info: <InfoIcon className="size-4" />,
        warning: <TriangleAlertIcon className="size-4" />,
        error: <CircleXIcon className="size-4" />,
        loading: <LoaderCircleIcon className="size-4 animate-spin motion-reduce:animate-none" />,
      }}
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border-strong)",
          "--border-radius": "var(--radius)",
        } as React.CSSProperties
      }
      {...props}
    />
  );
};

export { Toaster, toast };
