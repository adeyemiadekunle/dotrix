/** Shared Dotrix brand mark, wordmark, loading indicator, and agent faces. */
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
    <svg className="logo" height={h} width={Math.round((h * 92) / 24)} viewBox="0 0 92 24" role="img" aria-label="dotrix">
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
        dotrix
      </text>
    </svg>
  );
}

const CORNER_DOTS: readonly [number, number][] = [
  [10.2, 10.2],
  [21.8, 10.2],
  [10.2, 21.8],
  [21.8, 21.8],
];

/** Geometric Dotrix agent mark shared across surfaces (replaces legacy cartoon faces). */
export function AgentIcon({ c = MARK_GREEN, size = 20, mood = "idle", label }: { c?: string; size?: number; mood?: AgentMood; label?: string }) {
  const off = mood === "offline";
  const base = off ? "#8A867E" : c;
  const disc = "var(--surface-3)";
  const ring = `color-mix(in srgb, ${base} 48%, var(--border))`;
  const ink = `color-mix(in srgb, ${base} 72%, var(--text))`;
  return (
    <svg
      className={`face face-${mood}`}
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <circle cx="16" cy="16" r="15" fill={disc} />
      <circle cx="16" cy="16" r="14.5" fill="none" stroke={ring} strokeWidth="1" strokeDasharray={mood === "thinking" ? "3 2.5" : undefined} />
      {CORNER_DOTS.map(([cx, cy]) => (
        <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="1.15" fill={ink} fillOpacity={off ? 0.25 : 0.45} />
      ))}
      <path d="M16 7.8L18.15 13.85L24.2 16L18.15 18.15L16 24.2L13.85 18.15L7.8 16L13.85 13.85Z" fill={ink} fillOpacity={off ? 0.45 : 0.92} />
    </svg>
  );
}

/** Backwards-compatible alias for AgentIcon. */
export const AgentFace = AgentIcon;
