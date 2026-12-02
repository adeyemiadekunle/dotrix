import { describe, expect, it } from "vitest";

import { safeNext } from "../../lib/api";
import { matchingCommands, typedTrigger, withoutTrigger } from "../components/CodingCommands";
import { formatDotenv, parseDotenv } from "./dotenv";
import { routeOf } from "./nav";

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

describe("frontend invariants & property tests", () => {
  it("parseDotenv(formatDotenv(vars)) preserves keys, whitespace, quotes, and Object.prototype names", () => {
    const rand = mulberry32(20261129);
    const protoKeys = ["toString", "constructor", "valueOf", "hasOwnProperty", "__proto__"];
    const sampleValues = ["", "plain", " leading", "trailing ", " both ", '"quoted"', "'single'", "a=b=c", "https://example.com:8443/v1?x=1&y=2"];

    for (let trial = 0; trial < 200; trial++) {
      const vars: Record<string, string> = {};
      const count = 1 + Math.floor(rand() * 5);
      for (let i = 0; i < count; i++) {
        const key = i === 0 && trial % 4 === 0 ? protoKeys[trial % protoKeys.length]! : `VAR_${trial}_${i}`;
        const value = sampleValues[Math.floor(rand() * sampleValues.length)]!;
        Object.defineProperty(vars, key, { value, enumerable: true, writable: true, configurable: true });
      }
      const formatted = formatDotenv(vars);
      const parsed = parseDotenv(formatted);
      expect(parsed.error).toBeUndefined();
      expect(Object.keys(parsed.variables)).toEqual(Object.keys(vars));
      for (const key of Object.keys(vars)) {
        expect(parsed.variables[key]).toBe(vars[key]);
      }
    }
  });

  it("safeNext never redirects off-origin and is idempotent across adversarial inputs", () => {
    const origin = "https://app.dotrix.cc";
    const adversarial = [
      null,
      undefined,
      "",
      "/",
      "//evil.com",
      "///evil.com",
      "/\\evil.com",
      "\\/evil.com",
      "https://evil.com",
      "http://evil.com/w/dotrix",
      "javascript:alert(1)",
      "data:text/html,<script>alert(1)</script>",
      "/\t/evil.com",
      "/\n/evil.com",
      "/\r/evil.com",
      "/\x7f/evil.com",
      "/w/dotrix/inbox?tab=needs",
      "/w/dotrix/p/WEB/board#top",
      "/@evil.com",
      "/%2f%2fevil.com",
      "  /w/dotrix",
    ];
    for (const raw of adversarial) {
      const out = safeNext(raw);
      expect(out.startsWith("/")).toBe(true);
      expect(out.startsWith("//")).toBe(false);
      expect(new URL(out, origin).origin).toBe(origin);
      // Idempotence
      expect(safeNext(out)).toBe(out);
    }
  });

  it("Code slash/at trigger parsing never fires on paths, withoutTrigger is idempotent, and Plan excludes shell workers", () => {
    const rand = mulberry32(42);
    const paths = ["src/app.tsx", "a/b/c", "https://example.com/foo", "packages/ui/src/index.ts", "user@example.com"];
    for (const p of paths) {
      expect(typedTrigger(p)).toBeNull();
      expect(typedTrigger(`check ${p}`)).toBeNull();
    }

    const queries = ["", "e", "ex", "t", "tri", "rev", "iss", "xyz"];
    for (const q of queries) {
      // Plan mode (noCommands: true) must never surface shell-running workers
      const planItems = matchingCommands(q, { noCommands: true });
      expect(planItems.every((c) => !c.commands)).toBe(true);
      // Idempotence of withoutTrigger
      const prefix = rand() < 0.5 ? "fix tests " : "";
      const stripped = withoutTrigger(`${prefix}/${q}`);
      expect(withoutTrigger(stripped)).toBe(stripped);
    }
  });

  it("routeOf rejects non-workspace paths and parses canonical workspace routes deterministically", () => {
    expect(routeOf("/").route).toBe("notfound");
    expect(routeOf("/login").route).toBe("notfound");
    expect(routeOf("/w/dotrix").route).toBe("home");
    expect(routeOf("/w/dotrix/p/WEB/board")).toEqual({ route: "project", params: { id: "WEB", tab: "board" } });
    expect(routeOf("/w/dotrix/p/WEB")).toEqual({ route: "project", params: { id: "WEB", tab: "board" } });
    expect(routeOf("/w/dotrix/settings/sandbox")).toEqual({ route: "settings", params: { sec: "sandbox" } });
    expect(routeOf("/w/dotrix/codes")).toEqual({ route: "codes", params: {} });
  });
});
