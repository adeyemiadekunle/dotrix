// Icons: <Ic n={name} s={size} />, Lucide's default weight (https://lucide.dev): any Lucide name,
// or one of dotrix's own names (icons-plugin.ts ALIASES), bundled only if src/ names it.
import { DotrixLogo as Logo, DotrixMark, DotsLoader } from "@dotrix/ui/components/brand";
import type { CSSProperties } from "react";
import { ICONS } from "virtual:icons";

import type { Workspace } from "../data/types";

export { DotsLoader, Logo };

// An unknown name: Lucide's square, so a missing icon still takes its place (in the 24-unit box).
const FALLBACK = '<rect width="18" height="18" x="3" y="3" rx="2"/>';

export function Ic({ n, s = 16, cls = "", style }: { n: string; s?: number; cls?: string; style?: CSSProperties }) {
  return (
    <svg
      className={`i ${cls}`}
      width={s}
      height={s}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={style}
      dangerouslySetInnerHTML={{ __html: ICONS[n] ?? FALLBACK }}
    />
  );
}

export function WsLogo({ w, px = 22 }: { w: Pick<Workspace, "name" | "c" | "brand">; px?: number }) {
  return w.brand ? (
    <span className="ws-logo brand" style={{ width: px, height: px }}>
      <DotrixMark size={px} />
    </span>
  ) : (
    <span className="ws-logo" style={{ "--c": w.c, width: px, height: px, fontSize: Math.max(9, Math.round(px * 0.46)) } as CSSProperties}>
      {w.name[0]}
    </span>
  );
}
