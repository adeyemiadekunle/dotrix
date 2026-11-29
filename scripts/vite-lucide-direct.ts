// Rewrites barrel `import { X, Y as Z } from "lucide-react"` statements into direct per-icon
// subpath imports (`lucide-react/icons/<name>`), avoiding parsing ~2,100 unused Lucide icon
// modules on every Vite build and dev start across web, admin, and site.
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const EXPORT_LINE = /^export\s*\{([^}]+)\}\s*from\s*['"]\.\/icons\/([^'"]+)\.mjs['"];?$/gm;
const NAMED_IMPORT = /import\s*\{([^}]+)\}\s*from\s*["']lucide-react["']\s*;?/g;

const cachedMaps = new Map<string, Map<string, string>>();

function loadIconMap(resolveFrom: string): Map<string, string> {
  const existing = cachedMaps.get(resolveFrom);
  if (existing) return existing;
  const map = new Map<string, string>();
  const req = createRequire(resolveFrom);
  let entry: string;
  try {
    entry = req.resolve("lucide-react/dist/esm/lucide-react.mjs");
  } catch {
    const pkgDir = path.dirname(req.resolve("lucide-react/package.json"));
    entry = path.join(pkgDir, "dist/esm/lucide-react.mjs");
  }
  const source = fs.readFileSync(entry, "utf8");
  for (const match of source.matchAll(EXPORT_LINE)) {
    const iconPath = `lucide-react/icons/${match[2]}`;
    for (const part of match[1].split(",")) {
      const asMatch = part.trim().match(/^default\s+as\s+([A-Za-z0-9_$]+)$/);
      if (asMatch) map.set(asMatch[1], iconPath);
    }
  }
  cachedMaps.set(resolveFrom, map);
  return map;
}

export function lucideDirectImports(resolveFrom: string = import.meta.url) {
  let iconMap: Map<string, string> | null = null;
  return {
    name: "dotrix-lucide-direct",
    buildStart() {
      iconMap = loadIconMap(resolveFrom);
    },
    transform: {
      // Rolldown Rust-side filter: skips JS crossings for every file that doesn't import lucide-react.
      filter: {
        id: { exclude: /node_modules/ },
        code: /lucide-react/,
      },
      handler(code: string, id: string) {
        if (id.includes("node_modules") || !code.includes("lucide-react")) return null;
        const map = iconMap ?? (iconMap = loadIconMap(resolveFrom));
        if (map.size === 0) return null;

        let changed = false;
        const out = code.replace(NAMED_IMPORT, (full: string, body: string) => {
          const direct: string[] = [];
          const fallback: string[] = [];
          for (const rawSpec of body.split(",")) {
            const spec = rawSpec.trim();
            if (!spec) continue;
            if (spec.startsWith("type ")) {
              fallback.push(spec);
              continue;
            }
            const parts = spec.split(/\s+as\s+/);
            const imported = parts[0].trim();
            const local = (parts[1] ?? parts[0]).trim();
            const target = map.get(imported);
            if (target) {
              direct.push(`import ${local} from "${target}";`);
            } else {
              fallback.push(spec);
            }
          }
          if (direct.length === 0) return full;
          changed = true;
          if (fallback.length > 0) {
            direct.push(`import { ${fallback.join(", ")} } from "lucide-react";`);
          }
          return direct.join("\n");
        });
        return changed ? { code: out, map: null } : null;
      },
    },
  };
}
