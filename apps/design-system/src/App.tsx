import { useEffect, useMemo, useRef, useState } from "react";
import { CheckIcon, MoonIcon, SearchIcon, SunIcon, XIcon } from "lucide-react";

import { AgentIcon, DotrixMark, DotsLoader, type AgentMood } from "@dotrix/ui/components/brand";
import { Button } from "@dotrix/ui/components/button";
import { Toaster } from "@dotrix/ui/components/sonner";

import { Playground } from "./Playground";
import { COMPONENT_CATALOG } from "./catalog";

type GroupId = "start" | "foundations" | "components" | "ai" | "workspace";
type BasePageId = "overview" | "all-components" | "brand" | "tokens";
type PageId = BasePageId | (typeof COMPONENT_CATALOG)[number]["id"];

interface NavPage {
  id: PageId;
  group: GroupId;
  groupLabel: string;
  label: string;
  toc: { id: string; label: string }[];
}

const STATIC_PAGES: NavPage[] = [
  {
    id: "overview",
    group: "start",
    groupLabel: "Get started",
    label: "Overview & principles",
    toc: [
      { id: "metrics", label: "System at a glance" },
      { id: "principles", label: "Core principles" },
      { id: "workflow", label: "Single source of truth" },
    ],
  },
  {
    id: "all-components",
    group: "start",
    groupLabel: "Components",
    label: "All components",
    toc: [
      { id: "core-components", label: "Components" },
      { id: "ai-components", label: "AI Components" },
      { id: "workspace-components", label: "Workspace" },
    ],
  },
  {
    id: "brand",
    group: "foundations",
    groupLabel: "Foundations",
    label: "Brand & Agent mark",
    toc: [
      { id: "marks", label: "Dotrix mark & loader" },
      { id: "agent-icon", label: "AgentIcon moods" },
    ],
  },
  {
    id: "tokens",
    group: "foundations",
    groupLabel: "Foundations",
    label: "Color & tokens",
    toc: [
      { id: "layers", label: "3-layer token model" },
      { id: "roles", label: "Semantic roles" },
    ],
  },
];

const CORE_COMPONENTS = COMPONENT_CATALOG.filter((c) => c.section === "components");
const AI_COMPONENTS = COMPONENT_CATALOG.filter((c) => c.section === "ai");
const WORKSPACE_COMPONENTS = COMPONENT_CATALOG.filter((c) => c.section === "workspace");

const SECTION_LABELS: Record<ComponentDocGroup, string> = {
  components: "Components",
  ai: "AI Components",
  workspace: "Workspace",
};
type ComponentDocGroup = (typeof COMPONENT_CATALOG)[number]["section"];

const toNavPage = (comp: (typeof COMPONENT_CATALOG)[number]): NavPage => ({
  id: comp.id,
  group: comp.section,
  groupLabel: SECTION_LABELS[comp.section],
  label: comp.name,
  toc: [
    { id: "playground", label: "Live example" },
    ...(comp.notes?.length ? [{ id: "notes", label: "Notes" }] : []),
    ...(comp.id === "button"
      ? [
          { id: "guidance", label: "When to use" },
          { id: "variants", label: "Variants" },
        ]
      : []),
  ],
});

const COMPONENT_PAGES: NavPage[] = [...CORE_COMPONENTS.map(toNavPage), ...AI_COMPONENTS.map(toNavPage), ...WORKSPACE_COMPONENTS.map(toNavPage)];

const ALL_PAGES: NavPage[] = [...STATIC_PAGES, ...COMPONENT_PAGES];

const TOP_GROUPS: { id: GroupId; label: string; firstPage: PageId }[] = [
  { id: "start", label: "Get started", firstPage: "overview" },
  { id: "foundations", label: "Foundations", firstPage: "tokens" },
  { id: "components", label: "Components", firstPage: "all-components" },
  { id: "ai", label: "AI Components", firstPage: "chat-thread" },
  { id: "workspace", label: "Workspace", firstPage: "changes-diff" },
];

const TOKENS: { cssVar: string; role: string; pair: string }[] = [
  { cssVar: "--bg", role: "App canvas", pair: "--text" },
  { cssVar: "--surface", role: "Primary card / modal", pair: "--text" },
  { cssVar: "--surface-2", role: "Subtle surface / table header", pair: "--text-2" },
  { cssVar: "--surface-3", role: "Icon / avatar disc", pair: "--text" },
  { cssVar: "--border", role: "1px hairline divider", pair: "—" },
  { cssVar: "--text", role: "Primary text", pair: "--bg" },
  { cssVar: "--text-2", role: "Secondary body copy", pair: "--bg" },
  { cssVar: "--text-3", role: "Muted metadata & hints", pair: "--bg" },
  { cssVar: "--acc", role: "Primary interactive accent", pair: "--on-accent" },
  { cssVar: "--on-accent", role: "Foreground on --acc", pair: "--acc" },
  { cssVar: "--green", role: "Dotrix mark & success", pair: "--surface" },
  { cssVar: "--red", role: "Destructive & errors", pair: "--surface" },
  { cssVar: "--amber", role: "Warnings & pending", pair: "--surface" },
];

const MOODS: AgentMood[] = ["idle", "working", "thinking", "needs", "blocked", "offline"];

export function App() {
  const [pageId, setPageId] = useState<PageId>("overview");
  const [dark, setDark] = useState(false);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", dark);
    root.dataset.theme = dark ? "dark" : "light";
  }, [dark]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [pageId]);

  const current = ALL_PAGES.find((p) => p.id === pageId) ?? STATIC_PAGES[0]!;
  const currentIdx = ALL_PAGES.indexOf(current);
  const prevPage = currentIdx > 0 ? ALL_PAGES[currentIdx - 1] : null;
  const nextPage = currentIdx < ALL_PAGES.length - 1 ? ALL_PAGES[currentIdx + 1] : null;

  const filteredPages = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ALL_PAGES;
    return ALL_PAGES.filter((p) => p.label.toLowerCase().includes(q) || p.groupLabel.toLowerCase().includes(q));
  }, [query]);

  const activeComponent = COMPONENT_CATALOG.find((c) => c.id === pageId);

  return (
    <div className="ds-shell">
      <Toaster />
      <header className="ds-masthead">
        <div className="ds-top-tier">
          <button type="button" className="ds-lockup" onClick={() => setPageId("overview")}>
            <DotrixMark size={26} />
            <span className="ds-lockup-text">
              <span className="ds-lockup-eyebrow">Dotrix</span>
              <span className="ds-lockup-title">Design System</span>
            </span>
          </button>

          <div className="ds-top-actions">
            <div className="ds-search">
              <SearchIcon size={14} className="ds-search-ic" />
              <input
                ref={searchRef}
                type="search"
                aria-label="Search components and tokens"
                placeholder="Filter components…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <span className="ds-search-kbd">⌘K</span>
            </div>
            <Button variant="outline" size="sm" onClick={() => setDark((d) => !d)} aria-label="Toggle theme">
              {dark ? <SunIcon size={14} /> : <MoonIcon size={14} />}
              {dark ? "Light" : "Dark"}
            </Button>
          </div>
        </div>

        <div className="ds-nav-tier">
          <nav className="ds-top-tabs" aria-label="Primary sections">
            {TOP_GROUPS.map((g) => (
              <button
                key={g.id}
                type="button"
                className="ds-top-tab"
                aria-current={current.id === "all-components" ? g.id === "components" : current.group === g.id ? "true" : undefined}
                onClick={() => setPageId(g.firstPage)}
              >
                {g.label}
              </button>
            ))}
          </nav>
          <span className="ds-live-pill">
            {COMPONENT_CATALOG.length} components · Live from <code>@dotrix/ui</code>
          </span>
        </div>
      </header>

      <div className="ds-docs">
        <aside className="ds-sidebar" aria-label="System navigation">
          {TOP_GROUPS.map((g) => {
            const items = filteredPages.filter((p) => p.group === g.id);
            if (!items.length) return null;
            return (
              <div key={g.id} className="ds-side-group">
                <div className="ds-side-label">{g.label}</div>
                {items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="ds-side-btn"
                    aria-current={pageId === item.id ? "page" : undefined}
                    onClick={() => setPageId(item.id)}
                  >
                    <span>{item.label}</span>
                    {item.id === "all-components" && <span className="ds-side-count">{COMPONENT_CATALOG.length}</span>}
                  </button>
                ))}
              </div>
            );
          })}
        </aside>

        <main className="ds-main">
          <div className="ds-crumb">
            <span>{current.groupLabel}</span>
            <span>›</span>
            <span>{current.label}</span>
          </div>

          {pageId === "overview" && (
            <>
              <header className="ds-head">
                <h1>The building blocks for Dotrix</h1>
                <p>
                  A single source of truth for tokens and UI components. Every component shown here is imported live from <code>@dotrix/ui</code> (
                  <code>packages/ui/src/</code>)—editing it updates every Dotrix app simultaneously.
                </p>
                <div className="ds-meta">Single-source workspace package · Light &amp; Dark verified</div>
              </header>

              <section id="metrics" className="ds-sec">
                <h2>System at a glance</h2>
                <div className="ds-metrics">
                  <div className="ds-metric">
                    <strong>{COMPONENT_CATALOG.length}</strong>
                    <span>Components showcased</span>
                  </div>
                  <div className="ds-metric">
                    <strong>1</strong>
                    <span>Source (@dotrix/ui)</span>
                  </div>
                  <div className="ds-metric">
                    <strong>49 KB</strong>
                    <span>Web entry JS (19 KB gzip)</span>
                  </div>
                  <div className="ds-metric">
                    <strong>0 ms</strong>
                    <span>Package rebuild step</span>
                  </div>
                </div>
              </section>

              <section id="principles" className="ds-sec">
                <h2>Core principles</h2>
                <div className="ds-grid-2">
                  <div className="ds-box ds-do">
                    <h3>
                      <CheckIcon size={15} /> Do
                    </h3>
                    <ul>
                      <li>Extract any control, dialog, or visual state used in 2+ views into @dotrix/ui.</li>
                      <li>Pair semantic tokens (--acc with --on-accent, --surface with --text).</li>
                      <li>Keep UI copy concise—labels, placeholders, errors, and confirmations only.</li>
                    </ul>
                  </div>
                  <div className="ds-box ds-dont">
                    <h3>
                      <XIcon size={15} /> Don&apos;t
                    </h3>
                    <ul>
                      <li>Add per-page CSS overrides for shared buttons, inputs, or modals.</li>
                      <li>Hardcode hex colors that break in dark or light mode.</li>
                      <li>Embed instructional guides or verbose helper paragraphs inside forms.</li>
                    </ul>
                  </div>
                </div>
              </section>

              <section id="workflow" className="ds-sec">
                <h2>Single source of truth</h2>
                <p>Run this showcase alongside any app to iterate on shared components with instant HMR:</p>
                <pre className="ds-code-block">{`$ pnpm --filter @dotrix/design-system dev\n# Edit packages/ui/src/components/*.tsx -> updates design-system, web, admin, and site live.`}</pre>
              </section>
            </>
          )}

          {pageId === "all-components" && (
            <>
              <header className="ds-head">
                <h1>All components</h1>
                <p>
                  {CORE_COMPONENTS.length} core UI primitives, {AI_COMPONENTS.length} AI &amp; Chat components, and {WORKSPACE_COMPONENTS.length} Agent
                  Workspace components in <code>@dotrix/ui</code>.
                </p>
              </header>

              <section id="core-components" className="ds-sec">
                <h2>Components ({CORE_COMPONENTS.length})</h2>
                <div className="ds-dir-grid">
                  {CORE_COMPONENTS.map((comp) => (
                    <button key={comp.id} type="button" className="ds-dir-card" onClick={() => setPageId(comp.id)}>
                      <b>{comp.name}</b>
                      <span>{comp.summary}</span>
                    </button>
                  ))}
                </div>
              </section>

              <section id="ai-components" className="ds-sec">
                <h2>AI Components ({AI_COMPONENTS.length})</h2>
                <div className="ds-dir-grid">
                  {AI_COMPONENTS.map((comp) => (
                    <button key={comp.id} type="button" className="ds-dir-card" onClick={() => setPageId(comp.id)}>
                      <b>{comp.name}</b>
                      <span>{comp.summary}</span>
                    </button>
                  ))}
                </div>
              </section>

              <section id="workspace-components" className="ds-sec">
                <h2>Workspace ({WORKSPACE_COMPONENTS.length})</h2>
                <div className="ds-dir-grid">
                  {WORKSPACE_COMPONENTS.map((comp) => (
                    <button key={comp.id} type="button" className="ds-dir-card" onClick={() => setPageId(comp.id)}>
                      <b>{comp.name}</b>
                      <span>{comp.summary}</span>
                    </button>
                  ))}
                </div>
              </section>
            </>
          )}

          {pageId === "brand" && (
            <>
              <header className="ds-head">
                <h1>Brand &amp; Agent mark</h1>
                <p>Geometric dot-matrix marks and the shared AgentIcon exported from @dotrix/ui/components/brand.</p>
              </header>

              <section id="marks" className="ds-sec">
                <h2>Dotrix mark &amp; loader</h2>
                <div className="ds-play">
                  <div className="ds-stage" style={{ gap: 32 }}>
                    <DotrixMark size={36} />
                    <DotsLoader px={40} />
                  </div>
                </div>
              </section>

              <section id="agent-icon" className="ds-sec">
                <h2>AgentIcon moods</h2>
                <div className="ds-play">
                  <div className="ds-stage">
                    <div className="ds-mood-grid">
                      {MOODS.map((mood) => (
                        <div key={mood} className="ds-mood-cell">
                          <AgentIcon size={36} mood={mood} />
                          <span>{mood}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                  <pre className="ds-code-block">{`import { AgentIcon } from "@dotrix/ui/components/brand";\n\n<AgentIcon size={32} mood="working" />`}</pre>
                </div>
              </section>
            </>
          )}

          {pageId === "tokens" && (
            <>
              <header className="ds-head">
                <h1>Color &amp; tokens</h1>
                <p>Semantic token architecture imported directly from @dotrix/ui/globals.css across Light and Dark themes.</p>
              </header>

              <section id="layers" className="ds-sec">
                <h2>3-layer token model</h2>
                <div className="ds-grid-3">
                  <div className="ds-box">
                    <h3>1 · Primitives</h3>
                    <p style={{ margin: 0, fontSize: 13, color: "var(--text-2)" }}>Raw neutral &amp; brand values defined once in design.css.</p>
                  </div>
                  <div className="ds-box">
                    <h3>2 · Brand</h3>
                    <p style={{ margin: 0, fontSize: 13, color: "var(--text-2)" }}>Dotrix mark and user-selected workspace accents.</p>
                  </div>
                  <div className="ds-box">
                    <h3>3 · Semantic roles</h3>
                    <p style={{ margin: 0, fontSize: 13, color: "var(--text-2)" }}>Role variables (--bg, --surface, --acc, --on-accent) that flip by theme.</p>
                  </div>
                </div>
              </section>

              <section id="roles" className="ds-sec">
                <h2>Semantic roles</h2>
                <table className="ds-table">
                  <thead>
                    <tr>
                      <th>Swatch</th>
                      <th>Token</th>
                      <th>Role</th>
                      <th>Paired with</th>
                    </tr>
                  </thead>
                  <tbody>
                    {TOKENS.map((t) => (
                      <tr key={t.cssVar}>
                        <td>
                          <span className="ds-swatch-dot" style={{ background: `var(${t.cssVar})` }} />
                        </td>
                        <td>
                          <code>{t.cssVar}</code>
                        </td>
                        <td>{t.role}</td>
                        <td>
                          <code>{t.pair}</code>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </>
          )}

          {activeComponent && (
            <>
              <header className="ds-head">
                <h1>{activeComponent.name}</h1>
                <p>{activeComponent.summary}</p>
                <div className="ds-meta">
                  Import: <code>{activeComponent.importPath}</code>
                </div>
              </header>

              <section id="playground" className="ds-sec">
                <h2>Live example</h2>
                {activeComponent.id === "button" ? (
                  activeComponent.render()
                ) : (
                  <Playground code={activeComponent.code} column={activeComponent.column}>
                    {activeComponent.render()}
                  </Playground>
                )}
              </section>

              {activeComponent.notes?.length ? (
                <section id="notes" className="ds-sec">
                  <h2>Notes</h2>
                  <div className="ds-box">
                    <ul>
                      {activeComponent.notes.map((n) => (
                        <li key={n}>{n}</li>
                      ))}
                    </ul>
                  </div>
                </section>
              ) : null}

              {activeComponent.extra?.()}
            </>
          )}

          <nav className="ds-pager" aria-label="Pagination">
            <div>
              {prevPage && (
                <button type="button" className="ds-pager-btn" onClick={() => setPageId(prevPage.id)}>
                  <span>← Previous</span>
                  <b>{prevPage.label}</b>
                </button>
              )}
            </div>
            <div>
              {nextPage && (
                <button type="button" className="ds-pager-btn next" onClick={() => setPageId(nextPage.id)}>
                  <span>Next →</span>
                  <b>{nextPage.label}</b>
                </button>
              )}
            </div>
          </nav>
        </main>

        <aside className="ds-toc" aria-label="On this page">
          <div className="ds-toc-title">On this page</div>
          <ul>
            {current.toc.map((item) => (
              <li key={item.id}>
                <a href={`#${item.id}`}>{item.label}</a>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </div>
  );
}
