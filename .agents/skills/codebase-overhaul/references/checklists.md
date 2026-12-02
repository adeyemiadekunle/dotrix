# Codebase Overhaul Reference Checklists

## 1. High-Leverage Build & Runtime Bottlenecks

| Symptom | Root Cause | Fix |
| --- | --- | --- |
| Build transforms 2,000+ unexpected modules | Icon/component barrel imports (`import { X } from "lucide-react"`) | Transform plugin with Rust/native `filter` rewriting named imports to direct icon subpaths (`lucide-react/icons/<name>`) parsed once from the package's ESM index |
| Custom Vite/Rolldown plugin dominates `PLUGIN_TIMINGS` with thousands of calls | Missing `resolveId`/`load`/`transform` `filter` causing native↔JS crossings on every module, or synchronous `fs.existsSync()` per token | Add regex `filter` on hooks, pre-index directories once via `new Set(fs.readdirSync(...))`, cache reads in a `Map`, and read concurrently with `Promise.all` |
| Hundreds of tiny language chunks + large `.wasm` asset | Full highlighter import (`import("shiki")`) | Shared singleton using `shiki/core` + `shiki/engine/javascript` with dynamic lazy-loaded core grammars + alias map |
| CSS build plugin takes >30% of build time | Tailwind v4 `@import "tailwindcss";` crawling entire monorepo alongside `@source`, or Tailwind plugin mounted on a pure-CSS app | Switch to `@import "tailwindcss" source(none);` when `@source` roots are declared; remove unused Tailwind plugin + dep from non-Tailwind apps |
| Monolithic initial `index.js` (>500 kB) | Static top-level imports of all routes/screens and heavy vendors | Lazy-load secondary screens (`React.lazy` + `<Suspense>`) and define bundler `codeSplitting.groups` for core vendors |

## 2. Implicit Invariants & Counterexample Hunt Catalog

### Finite-State Exhaustive Proofs
- **Permission / Approval Lattices**: enumerate every `(workspace_kind, paused, cap, role, requested_mode)` tuple; prove meet-semilattice laws (idempotence, commutativity, associativity), monotonicity (`rank(eff) <= min(rank(req), rank(cap))`), pause-dominance, and permission-dominance.
- **Bounded Resource Allocators**: enumerate grid of `(active, queued)` states; prove boundedness (`min <= share <= max`), conservation (`active + share + queued <= capacity`), and monotonicity (more load never increases share).

### Infinite-Domain Property Tests (Seeded Deterministic RNG)
- **Network / Egress Policies**:
  - `covers` is a preorder (reflexive + transitive).
  - `narrow(base, sub)` is monotone and idempotent; narrowed entries are always covered by `base`.
  - `digest()` is invariant under case, trailing dots, default port `:443`, duplicate entries, and entry order.
  - Wildcards (`*.example.com`) never match the bare domain (`example.com`).
  - **Counterexamples to probe**: octal/hex/shorthand IPv4 (`0177.0.0.1`, `127.1`, `0x7f.0.0.1`, octal IMDS `0251.0376.0251.0376`), IPv6 literals, RFC 3696 §2 numeric-only TLDs.
- **File / Path Security Guards**:
  - **Counterexamples to probe**: Windows backslashes (`\`), leading `/`, `./` prefixes, `a/../.github/...` traversal, mixed casing (`.GitHub`, `PACKAGE.JSON`), and multi-encoding secret leaks (plain, base64, hex, URL-encoded).
- **Subprocess / Env Wrappers**:
  - Reject reserved execution/loader variables (`LD_*`, `DYLD_*`, `PYTHONPATH`, `PYTHONUSERBASE`, `NODE_PATH`, `NODE_OPTIONS`, `PROMPT_COMMAND`, `GCONV_PATH`, `BASH_FUNC_*`), secret-like variable names, and multiline/NUL values.
  - Always terminate flags with `--` before user/command `argv` (counterexample: `argv[0] = "-v"`).
- **Task / Plan DAGs**:
  - Random DAGs: `task_order` returns a valid topological bijection (`sorted(order) == 1..n` and every dependency precedes its dependent).
  - Random cyclic graphs (length `1..n`): `task_order` terminates strictly `< n` and validator rejects with a cycle error.
- **Parsers, Serializers & Redirect Guards**:
  - `parse(format(obj)) == obj` round-trip identity across random whitespace, quotes, comments, and special characters.
  - `Object.prototype` keys (`toString`, `constructor`, `valueOf`, `__proto__`) never collide with lookup checks (use `Object.hasOwn` + `Object.defineProperty` / `Object.create(null)`).
  - Redirect sanitizers (`safeNext`): idempotent, always same-origin relative path, reject `//evil.com`, `/\evil.com`, `javascript:`, scheme-relative URLs, and control characters.
