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

const EYES: Record<AgentMood, string> = {
  idle: "M10.6 15.4q1.4-1.6 2.8 0M18.6 15.4q1.4-1.6 2.8 0",
  working: "M10.4 15.2h3.2M18.4 15.2h3.2",
  thinking: "M10.8 13.8a1.2 1.2 0 1 0 2.4 0a1.2 1.2 0 1 0-2.4 0M18.8 13.8a1.2 1.2 0 1 0 2.4 0a1.2 1.2 0 1 0-2.4 0",
  needs: "M10.6 15a1.4 1.4 0 1 0 2.8 0a1.4 1.4 0 1 0-2.8 0M18.6 15a1.4 1.4 0 1 0 2.8 0a1.4 1.4 0 1 0-2.8 0",
  blocked: "M10.4 14.4l3 1.2M21.6 14.4l-3 1.2",
  offline: "M10.6 15.6h2.8M18.6 15.6h2.8",
};

const MOUTH: Record<AgentMood, string> = {
  idle: "M13.6 19.6q2.4 1.8 4.8 0",
  working: "M14.4 19.8h3.2",
  thinking: "M14.6 20.2q1.4-.8 2.8 0",
  needs: "M13.6 19.2h4.8q-.5 2.8-2.4 2.8t-2.4-2.8z",
  blocked: "M13.6 21q2.4-1.8 4.8 0",
  offline: "M14.4 20h3.2",
};

/** Pure SVG agent face shared across Dotrix surfaces. */
export function AgentFace({ c, size = 20, mood = "idle", label }: { c: string; size?: number; mood?: AgentMood; label?: string }) {
  const off = mood === "offline";
  const base = off ? "#8A867E" : c;
  const disc = "var(--surface-3)";
  const ring = `color-mix(in srgb, ${base} 55%, var(--surface))`;
  const ink = `color-mix(in srgb, ${base} 65%, var(--text))`;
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
      <circle cx="16" cy="16" r="14.5" fill="none" stroke={ring} strokeWidth="1" />
      <path
        className="face-eyes"
        d={EYES[mood]}
        fill={mood === "needs" || mood === "thinking" ? ink : "none"}
        stroke={ink}
        strokeWidth="1.5"
        strokeLinecap="round"
        opacity=".85"
      />
      <path className="face-mouth" d={MOUTH[mood]} fill={mood === "needs" ? ink : "none"} stroke={ink} strokeWidth="1.4" strokeLinecap="round" opacity=".8" />
    </svg>
  );
}
