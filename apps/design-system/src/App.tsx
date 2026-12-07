import { useEffect, useState } from "react";
import { MoonIcon, SunIcon } from "lucide-react";

import { AuthCard } from "@dotrix/ui/components/auth-card";
import { Badge } from "@dotrix/ui/components/badge";
import { AgentIcon, DotrixLogo, DotrixMark, DotsLoader, type AgentMood } from "@dotrix/ui/components/brand";
import { Button } from "@dotrix/ui/components/button";
import { Checkbox } from "@dotrix/ui/components/checkbox";
import { ConfirmDialog } from "@dotrix/ui/components/confirm-dialog";
import { Divider } from "@dotrix/ui/components/divider";
import { FormAlert, FormField, SubmitButton } from "@dotrix/ui/components/form-field";
import { Input } from "@dotrix/ui/components/input";
import { PasswordInput } from "@dotrix/ui/components/password-input";
import { SelectField } from "@dotrix/ui/components/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@dotrix/ui/components/tabs";

type SectionId = "overview" | "brand" | "tokens" | "buttons" | "inputs" | "selection" | "dialogs" | "auth-pattern";

const NAV: { group: string; items: { id: SectionId; label: string }[] }[] = [
  { group: "Get started", items: [{ id: "overview", label: "Overview & principles" }] },
  {
    group: "Foundations",
    items: [
      { id: "brand", label: "Brand & Agent mark" },
      { id: "tokens", label: "Colors & tokens" },
    ],
  },
  {
    group: "Components",
    items: [
      { id: "buttons", label: "Button" },
      { id: "inputs", label: "Input & FormField" },
      { id: "selection", label: "Select, Checkbox & Tabs" },
      { id: "dialogs", label: "ConfirmDialog & Badge" },
    ],
  },
  { group: "Patterns", items: [{ id: "auth-pattern", label: "AuthCard flow" }] },
];

const TOKENS: { cssVar: string; role: string }[] = [
  { cssVar: "--bg", role: "App canvas" },
  { cssVar: "--surface", role: "Primary card / modal" },
  { cssVar: "--surface-2", role: "Subtle surface / hover" },
  { cssVar: "--surface-3", role: "Icon / avatar disc" },
  { cssVar: "--border", role: "Default hairline border" },
  { cssVar: "--text", role: "Primary text" },
  { cssVar: "--text-2", role: "Secondary copy" },
  { cssVar: "--text-3", role: "Muted hints / metadata" },
  { cssVar: "--acc", role: "Primary accent" },
  { cssVar: "--on-accent", role: "Foreground on accent" },
  { cssVar: "--green", role: "Success / Dotrix mark" },
  { cssVar: "--red", role: "Destructive / error" },
  { cssVar: "--amber", role: "Warning / pending" },
];

const MOODS: AgentMood[] = ["idle", "working", "thinking", "needs", "blocked", "offline"];

export function App() {
  const [section, setSection] = useState<SectionId>("overview");
  const [dark, setDark] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [provider, setProvider] = useState("anthropic");
  const [accepted, setAccepted] = useState(true);
  const [samplePw, setSamplePw] = useState("correct-horse-battery");

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", dark);
    root.dataset.theme = dark ? "dark" : "light";
  }, [dark]);

  return (
    <div className="ds-shell">
      <header className="ds-bar">
        <div className="ds-bar-left">
          <DotrixLogo h={22} />
          <span className="ds-tag">Design System</span>
        </div>
        <div className="ds-bar-right">
          <span className="faint" style={{ fontSize: 12.5 }}>
            Live from <code>@dotrix/ui</code>
          </span>
          <Button variant="outline" size="sm" onClick={() => setDark((d) => !d)} aria-label="Toggle theme">
            {dark ? <SunIcon size={14} /> : <MoonIcon size={14} />}
            {dark ? "Light" : "Dark"}
          </Button>
        </div>
      </header>

      <div className="ds-body">
        <nav className="ds-nav" aria-label="Design system sections">
          {NAV.map((group) => (
            <div key={group.group} className="ds-nav-group">
              <div className="ds-nav-label">{group.group}</div>
              {group.items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="ds-nav-btn"
                  aria-current={section === item.id ? "page" : undefined}
                  onClick={() => setSection(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          ))}
        </nav>

        <main className="ds-main">
          {section === "overview" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Dotrix Design System</p>
                <h1>One source of truth for every Dotrix surface.</h1>
                <p>
                  Every component rendered here is imported directly from <code>@dotrix/ui</code> (<code>packages/ui/src/</code>). Editing a primitive updates
                  this showcase, the web app, admin, and marketing site simultaneously.
                </p>
              </div>
              <section className="ds-section">
                <h2>Design principles</h2>
                <div className="ds-principles">
                  <div className="ds-card">
                    <b>Promote at two call sites</b>
                    <span>Extract repeated inputs, dialogs, dividers, and button variants into @dotrix/ui instead of per-page CSS overrides.</span>
                  </div>
                  <div className="ds-card">
                    <b>Concise UI copy</b>
                    <span>Keep labels, placeholders, errors, and confirmations short. Usage guides belong in documentation, not inside forms.</span>
                  </div>
                  <div className="ds-card">
                    <b>Dual-theme contrast parity</b>
                    <span>Always pair surface tokens (--acc with --on-accent, --surface with --text) so dark and light themes stay crisp.</span>
                  </div>
                  <div className="ds-card">
                    <b>Accessible by default</b>
                    <span>Built on @ui-sdk/react with exact labels, keyboard navigation, and clean single focus rings.</span>
                  </div>
                </div>
              </section>
            </>
          )}

          {section === "brand" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Foundations</p>
                <h1>Brand &amp; Agent mark</h1>
                <p>
                  Shared SVG marks exported from <code>@dotrix/ui/components/brand</code>.
                </p>
              </div>
              <section className="ds-section">
                <h2>Logo, mark &amp; loader</h2>
                <div className="ds-canvas" style={{ gap: 28 }}>
                  <DotrixLogo h={26} />
                  <DotrixMark size={32} />
                  <DotsLoader px={36} />
                </div>
              </section>
              <section className="ds-section">
                <h2>AgentIcon states</h2>
                <div className="ds-canvas">
                  <div className="ds-mood-grid">
                    {MOODS.map((mood) => (
                      <div key={mood} className="ds-mood-cell">
                        <AgentIcon size={36} mood={mood} />
                        <span>{mood}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <pre className="ds-code">{`import { AgentIcon, DotrixLogo } from "@dotrix/ui/components/brand";\n\n<AgentIcon size={32} mood="working" />`}</pre>
              </section>
            </>
          )}

          {section === "tokens" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Foundations</p>
                <h1>Colors &amp; semantic tokens</h1>
                <p>Toggle Dark / Light in the top bar to verify live contrast across all semantic tokens.</p>
              </div>
              <section className="ds-section">
                <h2>Semantic palette</h2>
                <div className="ds-swatches">
                  {TOKENS.map((t) => (
                    <div key={t.cssVar} className="ds-swatch">
                      <div className="ds-swatch-chip" style={{ background: `var(${t.cssVar})` }} />
                      <div className="ds-swatch-meta">
                        <code>{t.cssVar}</code>
                        <span>{t.role}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}

          {section === "buttons" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Components</p>
                <h1>Button</h1>
                <p>
                  Shared button variants and sizes from <code>@dotrix/ui/components/button</code>.
                </p>
              </div>
              <section className="ds-section">
                <h2>Variants</h2>
                <div className="ds-canvas">
                  <Button variant="default">Primary</Button>
                  <Button variant="contrast">Contrast</Button>
                  <Button variant="secondary">Secondary</Button>
                  <Button variant="outline">Outline</Button>
                  <Button variant="ghost">Ghost</Button>
                  <Button variant="destructive">Destructive</Button>
                  <Button disabled>Disabled</Button>
                </div>
              </section>
              <section className="ds-section">
                <h2>Sizes</h2>
                <div className="ds-canvas">
                  <Button size="sm" variant="contrast">
                    Small
                  </Button>
                  <Button size="default" variant="contrast">
                    Default
                  </Button>
                  <Button size="lg" variant="contrast">
                    Large
                  </Button>
                  <Button size="xl" variant="contrast">
                    Extra large (Auth CTA)
                  </Button>
                </div>
                <pre className="ds-code">{`import { Button } from "@dotrix/ui/components/button";\n\n<Button variant="contrast" size="xl">Create Account</Button>`}</pre>
              </section>
            </>
          )}

          {section === "inputs" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Components</p>
                <h1>Input, PasswordInput &amp; FormField</h1>
                <p>Accessible form primitives with single focus rings and built-in password visibility toggles.</p>
              </div>
              <section className="ds-section">
                <h2>Live controls</h2>
                <div className="ds-canvas ds-canvas-col" style={{ maxWidth: 440 }}>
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
              </section>
            </>
          )}

          {section === "selection" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Components</p>
                <h1>Select, Checkbox &amp; Tabs</h1>
                <p>
                  Interactive selection controls built on <code>@ui-sdk/react</code>.
                </p>
              </div>
              <section className="ds-section">
                <h2>SelectField &amp; Checkbox</h2>
                <div className="ds-canvas ds-canvas-col" style={{ maxWidth: 420 }}>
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
              </section>
              <section className="ds-section">
                <h2>Tabs</h2>
                <div className="ds-canvas ds-canvas-col">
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
              </section>
            </>
          )}

          {section === "dialogs" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Components</p>
                <h1>ConfirmDialog, Badge &amp; Divider</h1>
                <p>Opaque elevated modals, status badges, and labeled dividers.</p>
              </div>
              <section className="ds-section">
                <h2>ConfirmDialog</h2>
                <div className="ds-canvas">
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
              </section>
              <section className="ds-section">
                <h2>Badge &amp; Divider</h2>
                <div className="ds-canvas ds-canvas-col">
                  <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                    <Badge>Default</Badge>
                    <Badge variant="secondary">Secondary</Badge>
                    <Badge variant="outline">Outline</Badge>
                    <Badge variant="destructive">Destructive</Badge>
                  </div>
                  <Divider label="or" />
                </div>
              </section>
            </>
          )}

          {section === "auth-pattern" && (
            <>
              <div className="ds-hero">
                <p className="ds-eyebrow">Patterns</p>
                <h1>AuthCard flow</h1>
                <p>Standard centered authentication card composed entirely from @dotrix/ui primitives.</p>
              </div>
              <section className="ds-section">
                <div className="ds-canvas" style={{ justifyContent: "center", padding: 36 }}>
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
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
