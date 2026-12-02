import { SelectField } from "@dotrix/ui/components/select";
import { type CSSProperties, type ReactNode } from "react";

import { setPref } from "../../core/actions";
import { Ic } from "../../core/icons";
import { D, S, mutate, render, save } from "../../data/store";

export const css = (o: Record<string, string | number>) => o as CSSProperties;
export const errText = (e: unknown) => (e instanceof Error && e.message ? e.message : "try again");

export function formatCountdown(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

export type Loose = Record<string, unknown>;
export const P = () => S.prefs as unknown as Loose;
export const setP = (k: string, v: unknown) => {
  P()[k] = v;
  save();
  render();
};
export const NP = () => D().notifPrefs;
export const setNP = (k: string, v: boolean) => mutate(() => (D().notifPrefs[k] = v));

export function SRow({ t, d, children }: { t: ReactNode; d?: ReactNode; children?: ReactNode }) {
  return (
    <div className="srow">
      <div>
        <div className="t">{t}</div>
        {d && <div className="d">{d}</div>}
      </div>
      <div className="row">{children}</div>
    </div>
  );
}
export function Tog({ on, set, label, disabled }: { on: boolean; set: (v: boolean) => void; label: string; disabled?: boolean }) {
  return <input type="checkbox" role="switch" className="toggle" checked={on} onChange={(e) => set(e.target.checked)} aria-label={label} disabled={disabled} />;
}
export const PTog = ({ k, def = true }: { k: string; def?: boolean }) => (
  <Tog on={P()[k] === undefined ? def : Boolean(P()[k])} set={(v) => setP(k, v)} label={k} />
);
export const NTog = ({ k, def = false }: { k: string; def?: boolean }) => (
  <Tog on={NP()[k] === undefined ? def : Boolean(NP()[k])} set={(v) => setNP(k, v)} label={k} />
);
export function Sel({ k, opts, v }: { k: string; opts: (string | [string, string])[]; v: unknown }) {
  return (
    <SelectField
      aria-label={k}
      value={String(v)}
      onValueChange={(next) => setP(k, k === "weekStart" ? +next : next)}
      style={{ width: "auto", minWidth: 180, maxWidth: "100%" }}
      options={opts.map((o) => {
        const [val, n] = Array.isArray(o) ? o : [o, o];
        return { value: val, label: n };
      })}
    />
  );
}
export function Seg({ k, opts }: { k: "side" | "density"; opts: string[] }) {
  return (
    <div className="seg">
      {opts.map((o) => (
        <button key={o} className={S.prefs[k] === o ? "on" : ""} onClick={() => setPref(k, o)}>
          {o[0]!.toUpperCase() + o.slice(1)}
        </button>
      ))}
    </div>
  );
}

export const ACCENTS: [string, string][] = [
  ["indigo", "#4B5BD6"],
  ["blue", "#2F6CD4"],
  ["violet", "#7348CC"],
  ["teal", "#1A7F7A"],
  ["rose", "#B93D68"],
  ["graphite", "#34332F"],
];

export function ThemeCards() {
  const L = { bg: "#F8F4ED", s: "#FFFFFF", t: "#15110C", b: "#DFE2E5", a: "#15110C" };
  const Dk = { bg: "#111112", s: "#202124", t: "#DFE2E5", b: "#383B3E", a: "#DFE2E5" };
  const pv = (c: typeof L) => (
    <>
      <div className="s" style={{ background: c.s }}>
        <i style={{ background: c.b, width: "70%" }} />
        <i style={{ background: c.a, width: "55%" }} />
        <i style={{ background: c.b, width: "80%" }} />
        <i style={{ background: c.b, width: "60%" }} />
      </div>
      <div className="m" style={{ background: c.bg }}>
        <i style={{ background: c.t, width: "45%", height: 7 }} />
        <i style={{ background: c.b }} />
        <i style={{ background: c.b, width: "80%" }} />
        <i style={{ background: c.a, width: "30%", height: 10, marginTop: 4 }} />
      </div>
    </>
  );
  return (
    <div className="themecards" style={{ marginTop: 12 }} role="radiogroup" aria-label="Theme">
      {(
        [
          ["light", "Light"],
          ["dark", "Dark"],
          ["system", "System"],
        ] as const
      ).map(([k, n]) => (
        <button
          key={k}
          className={`tcard ${S.prefs.theme === k ? "on" : ""}`}
          role="radio"
          aria-checked={S.prefs.theme === k}
          onClick={() => setPref("theme", k)}
        >
          <div className="tprev" style={k === "system" ? { gridTemplateColumns: "1fr 1fr", display: "grid" } : undefined}>
            {k === "system" ? (
              <>
                <div style={{ display: "grid", gridTemplateColumns: "30% 1fr" }}>{pv(L)}</div>
                <div style={{ display: "grid", gridTemplateColumns: "30% 1fr" }}>{pv(Dk)}</div>
              </>
            ) : (
              pv(k === "light" ? L : Dk)
            )}
          </div>
          <span className="row" style={{ fontWeight: 500, fontSize: 13, gap: 6 }}>
            <Ic n={k === "light" ? "sun" : k === "dark" ? "moon" : "monitor"} s={14} />
            {n}
            {S.prefs.theme === k && (
              <>
                <span className="sp" />
                <span style={{ color: "var(--acc)" }}>
                  <Ic n="circle-check" s={15} />
                </span>
              </>
            )}
          </span>
        </button>
      ))}
    </div>
  );
}

export function strength(pw: string) {
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[0-9]/.test(pw) && /[a-zA-Z]/.test(pw)) s++;
  if (/[^a-zA-Z0-9]/.test(pw)) s++;
  return s;
}
export function StrengthMeter({ pw }: { pw: string }) {
  if (!pw) return null;
  const s = strength(pw);
  const c = ["var(--red)", "var(--red)", "var(--amber)", "var(--green)", "var(--green)"][s]!;
  const n = ["Too short", "Weak", "Fair", "Good", "Strong"][s];
  return (
    <div className="row" style={{ gap: 8 }}>
      <div className="strength grow" aria-hidden>
        {[0, 1, 2, 3].map((i) => (
          <i key={i} className={i < s ? "on" : ""} style={css({ "--c": c })} />
        ))}
      </div>
      <span style={{ fontSize: 11.5, color: c, width: 60, textAlign: "right" }}>{n}</span>
    </div>
  );
}
