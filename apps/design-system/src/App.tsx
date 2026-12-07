import { useEffect, useMemo, useRef, useState } from "react";
import { CheckIcon, CopyIcon, MoonIcon, RotateCcwIcon, SearchIcon, SunIcon, XIcon } from "lucide-react";

import { AuthCard } from "@dotrix/ui/components/auth-card";
import { Badge } from "@dotrix/ui/components/badge";
import { AgentIcon, DotrixMark, DotsLoader, type AgentMood } from "@dotrix/ui/components/brand";
import { Button } from "@dotrix/ui/components/button";
import { Checkbox } from "@dotrix/ui/components/checkbox";
import { ConfirmDialog } from "@dotrix/ui/components/confirm-dialog";
import { Divider } from "@dotrix/ui/components/divider";
import { FormAlert, FormField, SubmitButton } from "@dotrix/ui/components/form-field";
import { Input } from "@dotrix/ui/components/input";
import { PasswordInput } from "@dotrix/ui/components/password-input";
import { SelectField } from "@dotrix/ui/components/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@dotrix/ui/components/tabs";

type GroupId = "start" | "foundations" | "components" | "patterns";
type PageId = "overview" | "brand" | "tokens" | "buttons" | "inputs" | "selection" | "dialogs" | "auth-pattern";

interface PageDef {
  id: PageId;
  group: GroupId;
  groupLabel: string;
  label: string;
  toc: { id: string; label: string }[];
}

const PAGES: PageDef[] = [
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
  {
    id: "buttons",
    group: "components",
    groupLabel: "Components",
    label: "Button",
    toc: [
      { id: "playground", label: "Live playground" },
      { id: "guidance", label: "When to use" },
      { id: "variants", label: "Variants" },
      { id: "specs", label: "Specifications" },
    ],
  },
  {
    id: "inputs",
    group: "components",
    groupLabel: "Components",
    label: "Input & FormField",
    toc: [
      { id: "playground", label: "Live controls" },
      { id: "guidance", label: "Accessibility & copy" },
    ],
  },
  {
    id: "selection",
    group: "components",
    groupLabel: "Components",
    label: "Select, Checkbox & Tabs",
    toc: [
      { id: "select", label: "SelectField & Checkbox" },
      { id: "tabs", label: "Tabs" },
    ],
  },
  {
    id: "dialogs",
    group: "components",
    groupLabel: "Components",
    label: "ConfirmDialog & Badge",
    toc: [
      { id: "confirm", label: "ConfirmDialog" },
      { id: "badges", label: "Badge & Divider" },
    ],
  },
  {
    id: "auth-pattern",
    group: "patterns",
    groupLabel: "Patterns",
    label: "AuthCard flow",
    toc: [
      { id: "preview", label: "Standard auth card" },
      { id: "invariants", label: "UX invariants" },
    ],
  },
];

const TOP_GROUPS: { id: GroupId; label: string; firstPage: PageId }[] = [
  { id: "start", label: "Get started", firstPage: "overview" },
  { id: "foundations", label: "Foundations", firstPage: "tokens" },
  { id: "components", label: "Components", firstPage: "buttons" },
  { id: "patterns", label: "Patterns", firstPage: "auth-pattern" },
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

type ButtonVariant = "default" | "contrast" | "secondary" | "outline" | "ghost" | "destructive";
type ButtonSize = "sm" | "default" | "lg" | "xl";

export function App() {
  const [pageId, setPageId] = useState<PageId>("overview");
  const [dark, setDark] = useState(false);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  // Interactive Button playground state
  const [btnTab, setBtnTab] = useState<"preview" | "code">("preview");
  const [btnVariant, setBtnVariant] = useState<ButtonVariant>("contrast");
  const [btnSize, setBtnSize] = useState<ButtonSize>("default");
  const [btnLabel, setBtnLabel] = useState("Create project");
  const [btnDisabled, setBtnDisabled] = useState(false);
  const [copied, setCopied] = useState(false);

  // Other interactive demos
  const [dialogOpen, setDialogOpen] = useState(false);
  const [provider, setProvider] = useState("anthropic");
  const [accepted, setAccepted] = useState(true);
  const [samplePw, setSamplePw] = useState("correct-horse-battery");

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

  const current = PAGES.find((p) => p.id === pageId) ?? PAGES[0]!;
  const currentIdx = PAGES.indexOf(current);
  const prevPage = currentIdx > 0 ? PAGES[currentIdx - 1] : null;
  const nextPage = currentIdx < PAGES.length - 1 ? PAGES[currentIdx + 1] : null;

  const filteredPages = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return PAGES;
    return PAGES.filter((p) => p.label.toLowerCase().includes(q) || p.groupLabel.toLowerCase().includes(q));
  }, [query]);

  const btnSnippet = `import { Button } from "@dotrix/ui/components/button";\n\n<Button variant="${btnVariant}" size="${btnSize}"${btnDisabled ? " disabled" : ""}>\n  ${btnLabel}\n</Button>`;

  const copySnippet = () => {
    void navigator.clipboard?.writeText(btnSnippet);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="ds-shell">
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
                aria-label="Search the design system"
                placeholder="Search the system"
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
                aria-current={current.group === g.id ? "true" : undefined}
                onClick={() => setPageId(g.firstPage)}
              >
                {g.label}
              </button>
            ))}
          </nav>
          <span className="ds-live-pill">
            Live from <code>@dotrix/ui</code>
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
                    {item.label}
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
                  A single source of truth for tokens, primitives, and patterns. Every component shown here is imported live from <code>@dotrix/ui</code> (
                  <code>packages/ui/src/</code>)—editing it updates every Dotrix app simultaneously.
                </p>
                <div className="ds-meta">Single-source workspace package · Light &amp; Dark verified</div>
              </header>

              <section id="metrics" className="ds-sec">
                <h2>System at a glance</h2>
                <div className="ds-metrics">
                  <div className="ds-metric">
                    <strong>1</strong>
                    <span>Source of truth (@dotrix/ui)</span>
                  </div>
                  <div className="ds-metric">
                    <strong>49 KB</strong>
                    <span>Web entry JS (19 KB gzip)</span>
                  </div>
                  <div className="ds-metric">
                    <strong>AA</strong>
                    <span>WCAG contrast parity</span>
                  </div>
                  <div className="ds-metric">
                    <strong>0 ms</strong>
                    <span>Workspace rebuild step</span>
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
                <p>Three-layer semantic token architecture adapting automatically across Light and Dark themes.</p>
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
                    <p style={{ margin: 0, fontSize: 13, color: "var(--text-2)" }}>Dotrix green (#3D8B5C) and user-selected workspace accents.</p>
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

          {pageId === "buttons" && (
            <>
              <header className="ds-head">
                <h1>Button</h1>
                <p>Triggers primary actions, form submissions, and dialog confirmations across all Dotrix surfaces.</p>
              </header>

              <section id="playground" className="ds-sec">
                <h2>Live playground</h2>
                <div className="ds-play">
                  <div className="ds-play-bar">
                    <div className="ds-play-tabs" role="tablist">
                      <button type="button" role="tab" className="ds-play-tab" aria-selected={btnTab === "preview"} onClick={() => setBtnTab("preview")}>
                        Preview
                      </button>
                      <button type="button" role="tab" className="ds-play-tab" aria-selected={btnTab === "code"} onClick={() => setBtnTab("code")}>
                        Code
                      </button>
                    </div>
                    <div style={{ display: "flex", gap: 6 }}>
                      {btnTab === "preview" ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setBtnVariant("contrast");
                            setBtnSize("default");
                            setBtnLabel("Create project");
                            setBtnDisabled(false);
                          }}
                        >
                          <RotateCcwIcon size={13} /> Reset
                        </Button>
                      ) : (
                        <Button variant="ghost" size="sm" onClick={copySnippet}>
                          {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
                          {copied ? "Copied" : "Copy JSX"}
                        </Button>
                      )}
                    </div>
                  </div>

                  {btnTab === "preview" ? (
                    <>
                      <div className="ds-stage">
                        <Button variant={btnVariant} size={btnSize} disabled={btnDisabled}>
                          {btnLabel}
                        </Button>
                      </div>
                      <table className="ds-table">
                        <thead>
                          <tr>
                            <th>Property</th>
                            <th>Control</th>
                            <th>What it does</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr>
                            <td>
                              <code>variant</code>
                            </td>
                            <td>
                              <SelectField
                                aria-label="Button variant"
                                value={btnVariant}
                                onValueChange={(v) => setBtnVariant(v as ButtonVariant)}
                                options={[
                                  { value: "contrast", label: "contrast" },
                                  { value: "default", label: "default" },
                                  { value: "secondary", label: "secondary" },
                                  { value: "outline", label: "outline" },
                                  { value: "ghost", label: "ghost" },
                                  { value: "destructive", label: "destructive" },
                                ]}
                              />
                            </td>
                            <td>Visual emphasis level.</td>
                          </tr>
                          <tr>
                            <td>
                              <code>size</code>
                            </td>
                            <td>
                              <SelectField
                                aria-label="Button size"
                                value={btnSize}
                                onValueChange={(v) => setBtnSize(v as ButtonSize)}
                                options={[
                                  { value: "sm", label: "sm" },
                                  { value: "default", label: "default" },
                                  { value: "lg", label: "lg" },
                                  { value: "xl", label: "xl" },
                                ]}
                              />
                            </td>
                            <td>Height and horizontal padding.</td>
                          </tr>
                          <tr>
                            <td>
                              <code>children</code>
                            </td>
                            <td>
                              <Input value={btnLabel} onChange={(e) => setBtnLabel(e.target.value)} aria-label="Button label" />
                            </td>
                            <td>Short verb-first action label.</td>
                          </tr>
                          <tr>
                            <td>
                              <code>disabled</code>
                            </td>
                            <td>
                              <Checkbox checked={btnDisabled} onCheckedChange={(v) => setBtnDisabled(Boolean(v))} aria-label="Disabled state" />
                            </td>
                            <td>Prevents interaction while invalid or busy.</td>
                          </tr>
                        </tbody>
                      </table>
                    </>
                  ) : (
                    <pre className="ds-code-block">{btnSnippet}</pre>
                  )}
                </div>
              </section>

              <section id="guidance" className="ds-sec">
                <h2>When to use</h2>
                <div className="ds-grid-2">
                  <div className="ds-box ds-do">
                    <h3>
                      <CheckIcon size={15} /> Use a button to
                    </h3>
                    <ul>
                      <li>Submit a form or save changes.</li>
                      <li>Open a confirmation dialog or trigger an action.</li>
                      <li>Highlight one clear primary action per screen.</li>
                    </ul>
                  </div>
                  <div className="ds-box ds-dont">
                    <h3>
                      <XIcon size={15} /> Don&apos;t use a button to
                    </h3>
                    <ul>
                      <li>Navigate between standard pages (use a link).</li>
                      <li>Place multiple competing primary buttons side by side.</li>
                    </ul>
                  </div>
                </div>
              </section>

              <section id="variants" className="ds-sec">
                <h2>Variants</h2>
                <div className="ds-grid-2">
                  {(["contrast", "default", "secondary", "outline", "ghost", "destructive"] as const).map((v) => (
                    <div key={v} className="ds-box" style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                      <code>{v}</code>
                      <Button variant={v}>{v}</Button>
                    </div>
                  ))}
                </div>
              </section>

              <section id="specs" className="ds-sec">
                <h2>Specifications</h2>
                <table className="ds-table">
                  <thead>
                    <tr>
                      <th>Property</th>
                      <th>Type</th>
                      <th>Values</th>
                      <th>Description</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>
                        <code>variant</code>
                      </td>
                      <td>string</td>
                      <td>
                        <code>default</code> <code>contrast</code> <code>secondary</code> <code>outline</code> <code>ghost</code> <code>destructive</code>
                      </td>
                      <td>Visual hierarchy role.</td>
                    </tr>
                    <tr>
                      <td>
                        <code>size</code>
                      </td>
                      <td>string</td>
                      <td>
                        <code>sm</code> <code>default</code> <code>lg</code> <code>xl</code>
                      </td>
                      <td>
                        Use <code>xl</code> for full-width auth CTAs.
                      </td>
                    </tr>
                  </tbody>
                </table>
              </section>
            </>
          )}

          {pageId === "inputs" && (
            <>
              <header className="ds-head">
                <h1>Input &amp; FormField</h1>
                <p>Labeled inputs, password visibility toggles, and inline validation alerts with a single clean focus ring.</p>
              </header>

              <section id="playground" className="ds-sec">
                <h2>Live controls</h2>
                <div className="ds-play">
                  <div className="ds-stage ds-stage-col" style={{ maxWidth: 440, margin: "0 auto" }}>
                    <FormField label="Email" type="email" placeholder="you@company.com" />
                    <FormField label="Password" type="password" value={samplePw} onChange={(e) => setSamplePw(e.target.value)} hint="At least 10 characters." />
                    <div className="field">
                      <span className="label">Standalone Input &amp; PasswordInput</span>
                      <Input placeholder="Project key (e.g. APP)" />
                      <PasswordInput placeholder="sk-ant-..." />
                    </div>
                    <FormAlert message="Inline validation or API error message." />
                    <SubmitButton pending={false} variant="contrast" size="lg">
                      Save changes
                    </SubmitButton>
                  </div>
                </div>
              </section>

              <section id="guidance" className="ds-sec">
                <h2>Accessibility &amp; copy</h2>
                <div className="ds-box">
                  <ul>
                    <li>
                      Every input binds a visible <code>&lt;label&gt;</code> via <code>htmlFor</code>.
                    </li>
                    <li>
                      In Playwright E2E specs, always use <code>getByLabel(&quot;Password&quot;, &#123; exact: true &#125;)</code> because PasswordInput
                      includes an <code>aria-label=&quot;Show password&quot;</code> toggle.
                    </li>
                  </ul>
                </div>
              </section>
            </>
          )}

          {pageId === "selection" && (
            <>
              <header className="ds-head">
                <h1>Select, Checkbox &amp; Tabs</h1>
                <p>Accessible selection primitives powered by @ui-sdk/react.</p>
              </header>

              <section id="select" className="ds-sec">
                <h2>SelectField &amp; Checkbox</h2>
                <div className="ds-play">
                  <div className="ds-stage ds-stage-col" style={{ maxWidth: 420, margin: "0 auto" }}>
                    <SelectField
                      aria-label="Model provider"
                      value={provider}
                      onValueChange={setProvider}
                      options={[
                        { value: "anthropic", label: "Anthropic" },
                        { value: "openai", label: "OpenAI" },
                        { value: "google_genai", label: "Google" },
                      ]}
                    />
                    <label className="row" style={{ gap: 10, cursor: "pointer", fontSize: 13.5 }}>
                      <Checkbox checked={accepted} onCheckedChange={(v) => setAccepted(Boolean(v))} />
                      <span>I accept the Terms of Service and Privacy Policy</span>
                    </label>
                  </div>
                </div>
              </section>

              <section id="tabs" className="ds-sec">
                <h2>Tabs</h2>
                <div className="ds-play">
                  <div className="ds-stage ds-stage-col">
                    <Tabs defaultValue="preview">
                      <TabsList>
                        <TabsTrigger value="preview">Preview</TabsTrigger>
                        <TabsTrigger value="tokens">Tokens</TabsTrigger>
                        <TabsTrigger value="usage">Usage</TabsTrigger>
                      </TabsList>
                      <TabsContent value="preview" style={{ paddingTop: 12, fontSize: 13.5, color: "var(--text-2)" }}>
                        Live component preview panel.
                      </TabsContent>
                      <TabsContent value="tokens" style={{ paddingTop: 12, fontSize: 13.5, color: "var(--text-2)" }}>
                        Uses semantic tokens from globals.css.
                      </TabsContent>
                      <TabsContent value="usage" style={{ paddingTop: 12, fontSize: 13.5, color: "var(--text-2)" }}>
                        Import from @dotrix/ui/components/tabs.
                      </TabsContent>
                    </Tabs>
                  </div>
                </div>
              </section>
            </>
          )}

          {pageId === "dialogs" && (
            <>
              <header className="ds-head">
                <h1>ConfirmDialog &amp; Badge</h1>
                <p>Opaque elevated confirmation dialogs, compact status badges, and labeled dividers.</p>
              </header>

              <section id="confirm" className="ds-sec">
                <h2>ConfirmDialog</h2>
                <div className="ds-play">
                  <div className="ds-stage">
                    <Button variant="contrast" onClick={() => setDialogOpen(true)}>
                      Open ConfirmDialog
                    </Button>
                    <ConfirmDialog
                      open={dialogOpen}
                      onOpenChange={setDialogOpen}
                      title="Accept Terms & Privacy"
                      description="Confirm before creating your Dotrix account."
                      confirmLabel="Accept and continue"
                      onConfirm={() => setDialogOpen(false)}
                    />
                  </div>
                </div>
              </section>

              <section id="badges" className="ds-sec">
                <h2>Badge &amp; Divider</h2>
                <div className="ds-play">
                  <div className="ds-stage ds-stage-col">
                    <div className="row" style={{ gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
                      <Badge>Default</Badge>
                      <Badge variant="secondary">Secondary</Badge>
                      <Badge variant="outline">Outline</Badge>
                      <Badge variant="destructive">Destructive</Badge>
                    </div>
                    <Divider label="or" />
                  </div>
                </div>
              </section>
            </>
          )}

          {pageId === "auth-pattern" && (
            <>
              <header className="ds-head">
                <h1>AuthCard flow</h1>
                <p>Centered authentication pattern composed entirely from shared @dotrix/ui primitives.</p>
              </header>

              <section id="preview" className="ds-sec">
                <h2>Standard auth card</h2>
                <div className="ds-play">
                  <div className="ds-stage" style={{ padding: 36 }}>
                    <AuthCard title="Sign in" description="Welcome back to Dotrix" footer="New here? Create an account">
                      <form className="auth-form" onSubmit={(e) => e.preventDefault()}>
                        <FormField label="Email" type="email" placeholder="you@company.com" />
                        <FormField label="Password" type="password" placeholder="••••••••••" />
                        <Button type="submit" variant="contrast" size="xl" style={{ width: "100%" }}>
                          Login
                        </Button>
                        <Divider label="or" />
                        <Button type="button" variant="outline" size="xl" style={{ width: "100%" }}>
                          Sign in with GitHub
                        </Button>
                      </form>
                    </AuthCard>
                  </div>
                </div>
              </section>

              <section id="invariants" className="ds-sec">
                <h2>UX invariants</h2>
                <div className="ds-box">
                  <ul>
                    <li>
                      GitHub buttons always state intent explicitly: <code>Sign in with GitHub</code> vs <code>Sign up with GitHub</code>.
                    </li>
                    <li>Signup collects Email, Password (min 10 chars), and Confirm Password only—Terms open in a compact ConfirmDialog.</li>
                  </ul>
                </div>
              </section>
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
