import type { HighlighterCore, LanguageRegistration } from "shiki/core";

type LangLoader = () => Promise<{ default: LanguageRegistration[] }>;

const LANG_LOADERS: Record<string, LangLoader> = {
  bash: () => import("shiki/langs/bash.mjs"),
  css: () => import("shiki/langs/css.mjs"),
  diff: () => import("shiki/langs/diff.mjs"),
  dockerfile: () => import("shiki/langs/dockerfile.mjs"),
  html: () => import("shiki/langs/html.mjs"),
  javascript: () => import("shiki/langs/javascript.mjs"),
  json: () => import("shiki/langs/json.mjs"),
  jsx: () => import("shiki/langs/jsx.mjs"),
  markdown: () => import("shiki/langs/markdown.mjs"),
  python: () => import("shiki/langs/python.mjs"),
  sql: () => import("shiki/langs/sql.mjs"),
  tsx: () => import("shiki/langs/tsx.mjs"),
  typescript: () => import("shiki/langs/typescript.mjs"),
  yaml: () => import("shiki/langs/yaml.mjs"),
};

const LANG_ALIASES: Record<string, string> = {
  sh: "bash",
  shell: "bash",
  shellscript: "bash",
  zsh: "bash",
  docker: "dockerfile",
  js: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  jsonc: "json",
  md: "markdown",
  mdx: "markdown",
  py: "python",
  scss: "css",
  svg: "html",
  ts: "typescript",
  mts: "typescript",
  cts: "typescript",
  xml: "html",
  yml: "yaml",
};

export function resolveHighlightLang(raw: string | undefined): string | null {
  if (!raw) return null;
  const key = raw.trim().toLowerCase();
  const canonical = LANG_ALIASES[key] ?? key;
  return canonical in LANG_LOADERS ? canonical : null;
}

let highlighterPromise: Promise<HighlighterCore> | null = null;
const loadingLangs = new Map<string, Promise<void>>();

/** Shared fine-grained Shiki highlighter using the pure-JS engine (no 622 kB Oniguruma WASM, no 200+ unused grammars). */
export async function getHighlighter(lang: string): Promise<HighlighterCore | null> {
  const canonical = resolveHighlightLang(lang);
  if (!canonical) return null;

  highlighterPromise ??= Promise.all([
    import("shiki/core"),
    import("shiki/engine/javascript"),
    import("shiki/themes/github-light.mjs"),
    import("shiki/themes/github-dark.mjs"),
  ]).then(([{ createHighlighterCore }, { createJavaScriptRegexEngine }, light, dark]) =>
    createHighlighterCore({
      themes: [light.default, dark.default],
      langs: [],
      engine: createJavaScriptRegexEngine(),
    }),
  );

  const highlighter = await highlighterPromise;
  if (!highlighter.getLoadedLanguages().includes(canonical)) {
    let pending = loadingLangs.get(canonical);
    if (!pending) {
      pending = LANG_LOADERS[canonical]!()
        .then((mod) => highlighter.loadLanguage(mod.default))
        .finally(() => loadingLangs.delete(canonical));
      loadingLangs.set(canonical, pending);
    }
    await pending;
  }
  return highlighter;
}
