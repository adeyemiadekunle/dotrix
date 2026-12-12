import { useId } from "react";
import { PRODUCT_NAME } from "../lib/brand";

/** Shared Dotrix brand mark, wordmark, loading indicator, and 3D animated agent icon. */
export type AgentMood = "idle" | "working" | "thinking" | "needs" | "blocked" | "offline";

const MARK_GREEN = "#3D8B5C";
const GRID = [3.5, 12, 20.5];

export function DotrixDots({ color = MARK_GREEN }: { color?: string }) {
  return (
    <>
      {GRID.flatMap((y) =>
        GRID.map((x) => {
          const mid = x === 12 && y === 12;
          return <circle key={`${x}-${y}`} cx={x} cy={y} r={mid ? 3.6 : 1.9} fill={color} fillOpacity={mid ? 1 : 0.62} />;
        }),
      )}
    </>
  );
}

export function DotrixMark({ size = 22, color = MARK_GREEN }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <DotrixDots color={color} />
    </svg>
  );
}

export function DotsLoader({ px = 44, color = MARK_GREEN }: { px?: number; color?: string }) {
  return (
    <svg className="dots-loader" width={px} height={px} viewBox="0 0 24 24" role="img" aria-label="Loading">
      {GRID.flatMap((y) =>
        GRID.map((x) => {
          const mid = x === 12 && y === 12;
          return (
            <circle
              key={`${x}-${y}`}
              className="dots-loader-dot"
              style={{ animationDelay: `${Math.hypot(x - 12, y - 12) * 110}ms` }}
              cx={x}
              cy={y}
              r={mid ? 3.6 : 1.9}
              fill={color}
              fillOpacity={mid ? 1 : 0.62}
            />
          );
        }),
      )}
    </svg>
  );
}

export function DotrixLogo({ h = 22, color = MARK_GREEN }: { h?: number; color?: string }) {
  return (
    <svg className="logo" height={h} width={Math.round((h * 92) / 24)} viewBox="0 0 92 24" role="img" aria-label={PRODUCT_NAME}>
      <DotrixDots color={color} />
      <text
        x="31"
        y="18.2"
        fill="currentColor"
        fontSize="19"
        fontWeight="650"
        letterSpacing="-0.6"
        style={{ fontFamily: "var(--font-sans, 'Geist Variable', sans-serif)" }}
      >
        {PRODUCT_NAME}
      </text>
    </svg>
  );
}

const AGENT_OUTER_DOTS: readonly [number, number, number][] = [
  [10.2, 10.2, 0],
  [16, 9.2, 1],
  [21.8, 10.2, 2],
  [22.8, 16, 3],
  [21.8, 21.8, 4],
  [16, 22.8, 5],
  [10.2, 21.8, 6],
  [9.2, 16, 7],
];

/** Dimensional 3D Dotrix agent orb with layered lighting, glass sheen, and living mood animations. */
export function AgentIcon({ c = MARK_GREEN, size = 20, mood = "idle", label }: { c?: string; size?: number; mood?: AgentMood; label?: string }) {
  const uid = useId().replace(/:/g, "");
  const off = mood === "offline";
  const base = off ? "#78756e" : mood === "blocked" ? "var(--red)" : mood === "needs" ? "var(--amber)" : c;

  const bodyId = `${uid}-body`;
  const sheenId = `${uid}-sheen`;
  const rimId = `${uid}-rim`;
  const coreId = `${uid}-core`;

  return (
    <svg
      className={`face face-${mood} shrink-0`}
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <defs>
        <radialGradient id={bodyId} cx="32%" cy="24%" r="78%">
          <stop offset="0%" stopColor={`color-mix(in srgb, ${base} 52%, #ffffff)`} />
          <stop offset="48%" stopColor={base} />
          <stop offset="100%" stopColor={`color-mix(in srgb, ${base} 54%, #090b0a)`} />
        </radialGradient>
        <linearGradient id={sheenId} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#ffffff" stopOpacity={off ? 0.22 : 0.56} />
          <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
        </linearGradient>
        <linearGradient id={rimId} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#ffffff" stopOpacity={off ? 0.25 : 0.55} />
          <stop offset="55%" stopColor="#ffffff" stopOpacity="0.06" />
          <stop offset="100%" stopColor="#000000" stopOpacity="0.32" />
        </linearGradient>
        <radialGradient id={coreId} cx="35%" cy="30%" r="70%">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="100%" stopColor={`color-mix(in srgb, ${base} 22%, #ffffff)`} />
        </radialGradient>
      </defs>

      <g className="face-orb">
        {/* 3D sculpted squircle body */}
        <rect x="1.5" y="1.5" width="29" height="29" rx="9.5" fill={`url(#${bodyId})`} />

        {/* Subtle bottom-inner ambient bounce light */}
        <ellipse cx="16" cy="26.2" rx="8.5" ry="2.2" fill="#ffffff" fillOpacity={off ? 0.06 : 0.16} />

        {/* Upper-left glass specular crescent */}
        <ellipse className="face-sheen" cx="14.2" cy="7.4" rx="8.8" ry="4.1" fill={`url(#${sheenId})`} />

        {/* Crisp 3D rim light */}
        <rect x="2" y="2" width="28" height="28" rx="9" fill="none" stroke={`url(#${rimId})`} strokeWidth="1" />

        {/* Soft recessed shadow beneath the floating dot matrix */}
        <circle cx="16" cy="17.2" r="7.2" fill="#000000" fillOpacity={off ? 0.08 : 0.18} />

        {/* Orbiting 8 satellite dots */}
        <g className="face-orbit">
          {AGENT_OUTER_DOTS.map(([cx, cy, idx]) => (
            <circle
              key={idx}
              className="face-dot"
              style={{ animationDelay: `${idx * 110}ms` }}
              cx={cx}
              cy={cy}
              r="1.45"
              fill="#ffffff"
              fillOpacity={off ? 0.45 : 0.78}
            />
          ))}
        </g>

        {/* Sculpted glowing center core */}
        <circle className="face-core" cx="16" cy="16" r="3.45" fill={`url(#${coreId})`} fillOpacity={off ? 0.65 : 1} />
      </g>
    </svg>
  );
}

/** Backwards-compatible alias for AgentIcon. */
export const AgentFace = AgentIcon;
