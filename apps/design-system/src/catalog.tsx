import { useState, type ReactNode } from "react";
import { CheckIcon, ChevronRightIcon, FolderGit2Icon, InfoIcon, MessageSquareIcon, ShieldAlertIcon, TerminalIcon, XIcon } from "lucide-react";

import { ActionButton } from "@dotrix/ui/components/action-button";
import { Confirmation } from "@dotrix/ui/components/ai-elements/confirmation";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { AuthCard } from "@dotrix/ui/components/auth-card";
import { Badge } from "@dotrix/ui/components/badge";
import { AgentIcon } from "@dotrix/ui/components/brand";
import { Button } from "@dotrix/ui/components/button";
import { Bar, BarChart, CartesianGrid, ChartContainer, ChartTooltip, ChartTooltipContent, XAxis, type ChartConfig } from "@dotrix/ui/components/chart";
import { ChatScroller } from "@dotrix/ui/components/chat-scroller";
import { ChatBubble, ChatBubbleReactions } from "@dotrix/ui/components/chat/chat-bubble";
import { ChatCollapsibleMessage } from "@dotrix/ui/components/chat/chat-collapsible-message";
import { ChatDatePill } from "@dotrix/ui/components/chat/chat-date-pill";
import { ChatDeliveryIndicator } from "@dotrix/ui/components/chat/chat-delivery-indicator";
import { ChatJumpToLatestButton } from "@dotrix/ui/components/chat/chat-jump-to-latest-button";
import { ChatMessage } from "@dotrix/ui/components/chat/chat-message";
import { ChatReactionChip } from "@dotrix/ui/components/chat/chat-reaction-chip";
import { ChatReactionPicker } from "@dotrix/ui/components/chat/chat-reaction-picker";
import { ChatReplyReference } from "@dotrix/ui/components/chat/chat-reply-reference";
import { ChatEmptyState, ChatLoadingState, ChatStatusBar } from "@dotrix/ui/components/chat/chat-states";
import { ChatTypingIndicator } from "@dotrix/ui/components/chat/chat-typing-indicator";
import { ChatUnreadDivider } from "@dotrix/ui/components/chat/chat-unread-divider";
import { Checkbox } from "@dotrix/ui/components/checkbox";
import { CodeBlock } from "@dotrix/ui/components/code-block";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@dotrix/ui/components/collapsible";
import { ConfirmDialog } from "@dotrix/ui/components/confirm-dialog";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@dotrix/ui/components/dialog";
import { Divider } from "@dotrix/ui/components/divider";
import { FormAlert, FormField, SubmitButton } from "@dotrix/ui/components/form-field";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@dotrix/ui/components/hover-card";
import { Input } from "@dotrix/ui/components/input";
import { Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle } from "@dotrix/ui/components/item";
import { Label } from "@dotrix/ui/components/label";
import { Marker, MarkerContent, MarkerIcon } from "@dotrix/ui/components/marker";
import {
  Pagination,
  PaginationButton,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
  PaginationNext,
  PaginationPrevious,
} from "@dotrix/ui/components/pagination";
import { PasswordInput } from "@dotrix/ui/components/password-input";
import { PromptInput, type PromptStatus } from "@dotrix/ui/components/prompt-input";
import { SelectField } from "@dotrix/ui/components/select";
import { SelectionInput } from "@dotrix/ui/components/selection-input";
import { Skeleton } from "@dotrix/ui/components/skeleton";
import { toast } from "@dotrix/ui/components/sonner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@dotrix/ui/components/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@dotrix/ui/components/tabs";
import { Textarea } from "@dotrix/ui/components/textarea";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@dotrix/ui/components/tooltip";
import {
  Trace,
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceDescription,
  TraceIcon,
  TraceLine,
  TraceTitle,
} from "@dotrix/ui/components/trace";

import { Playground } from "./Playground";

export interface ComponentDoc {
  id: string;
  name: string;
  importPath: string;
  summary: string;
  column?: boolean;
  code: string;
  render: () => ReactNode;
  notes?: string[];
  extra?: () => ReactNode;
}

type ButtonVariant = "default" | "contrast" | "secondary" | "outline" | "ghost" | "destructive";
type ButtonSize = "sm" | "default" | "lg" | "xl";

function ActionButtonDemo() {
  const [count, setCount] = useState(0);
  return (
    <ActionButton className="btn btn-secondary" onClick={() => setCount((c) => c + 1)}>
      Triggered {count} {count === 1 ? "time" : "times"}
    </ActionButton>
  );
}

function ButtonPlayground() {
  const [variant, setVariant] = useState<ButtonVariant>("contrast");
  const [size, setSize] = useState<ButtonSize>("default");
  const [label, setLabel] = useState("Create project");
  const [disabled, setDisabled] = useState(false);

  const snippet = `import { Button } from "@dotrix/ui/components/button";\n\n<Button variant="${variant}" size="${size}"${disabled ? " disabled" : ""}>\n  ${label}\n</Button>`;

  return (
    <Playground
      code={snippet}
      onReset={() => {
        setVariant("contrast");
        setSize("default");
        setLabel("Create project");
        setDisabled(false);
      }}
      controls={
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
                  value={variant}
                  onValueChange={(v) => setVariant(v as ButtonVariant)}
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
                  value={size}
                  onValueChange={(v) => setSize(v as ButtonSize)}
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
                <Input value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Button label" />
              </td>
              <td>Short verb-first action label.</td>
            </tr>
            <tr>
              <td>
                <code>disabled</code>
              </td>
              <td>
                <Checkbox checked={disabled} onCheckedChange={(v) => setDisabled(Boolean(v))} aria-label="Disabled state" />
              </td>
              <td>Prevents interaction while invalid or busy.</td>
            </tr>
          </tbody>
        </table>
      }
    >
      <Button variant={variant} size={size} disabled={disabled}>
        {label}
      </Button>
    </Playground>
  );
}

const CHART_DATA = [
  { day: "Mon", runs: 14 },
  { day: "Tue", runs: 28 },
  { day: "Wed", runs: 22 },
  { day: "Thu", runs: 36 },
  { day: "Fri", runs: 31 },
];

const CHART_CONFIG: ChartConfig = {
  runs: { label: "Agent runs", color: "var(--acc)" },
};

function ChatReactionChipDemo() {
  const [selected, setSelected] = useState(true);
  const [count, setCount] = useState(3);
  return (
    <ChatReactionChip
      emoji="👍"
      count={count}
      selected={selected}
      label="Thumbs up"
      onClick={() => {
        setSelected((s) => !s);
        setCount((c) => (selected ? c - 1 : c + 1));
      }}
    />
  );
}

function ChatReactionPickerDemo() {
  const [picked, setPicked] = useState<string[]>(["👍"]);
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
      <ChatReactionPicker
        options={[
          { emoji: "👍", label: "Thumbs up" },
          { emoji: "🎉", label: "Celebrate" },
          { emoji: "👀", label: "Looking" },
          { emoji: "🚀", label: "Ship it" },
        ]}
        selectedEmojis={picked}
        triggerLabel="Add reaction"
        triggerTooltip="Add reaction"
        popupLabel="Choose a reaction"
        onSelect={(emoji) => setPicked((cur) => (cur.includes(emoji) ? cur.filter((x) => x !== emoji) : [...cur, emoji]))}
      />
      <span className="faint" style={{ fontSize: 13 }}>
        Selected: {picked.length ? picked.join(" ") : "none"}
      </span>
    </div>
  );
}

function CheckboxDemo() {
  const [checked, setChecked] = useState(true);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <label className="row" style={{ gap: 10, cursor: "pointer", fontSize: 13.5 }}>
        <Checkbox checked={checked} onCheckedChange={(v) => setChecked(Boolean(v))} />
        <span>I accept the Terms of Service and Privacy Policy</span>
      </label>
      <label className="row" style={{ gap: 10, fontSize: 13.5, color: "var(--text-3)" }}>
        <Checkbox checked disabled />
        <span>Disabled checked state</span>
      </label>
    </div>
  );
}

function CollapsibleDemo() {
  const [open, setOpen] = useState(true);
  return (
    <Collapsible open={open} onOpenChange={setOpen} style={{ width: "100%", maxWidth: 420 }}>
      <CollapsibleTrigger asChild>
        <Button variant="outline" size="sm" style={{ gap: 6 }}>
          <ChevronRightIcon size={14} style={{ transform: open ? "rotate(90deg)" : "none", transition: "transform 0.15s ease" }} />
          {open ? "Hide" : "Show"} execution details
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div style={{ marginTop: 10, padding: 12, borderRadius: 6, border: "1px solid var(--border)", fontSize: 13, color: "var(--text-2)" }}>
          Typecheck, 42 unit test suites, and production build passed.
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

function ConfirmDialogDemo() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="contrast" onClick={() => setOpen(true)}>
        Open ConfirmDialog
      </Button>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        title="Accept Terms & Privacy"
        description="Confirm before creating your Dotrix account."
        confirmLabel="Accept and continue"
        onConfirm={() => setOpen(false)}
      />
    </>
  );
}

function ConfirmationDemo() {
  const [status, setStatus] = useState<"pending" | "approved" | "denied">("pending");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 440 }}>
      <Confirmation
        icon={<ShieldAlertIcon size={16} />}
        title="Run database migration on preview?"
        description="Applies 1 pending Alembic revision to the isolated preview database."
        approveLabel={status === "approved" ? "Approved" : "Approve"}
        denyLabel={status === "denied" ? "Denied" : "Deny"}
        disabled={status !== "pending"}
        onApprove={() => setStatus("approved")}
        onDeny={() => setStatus("denied")}
      />
      {status !== "pending" && (
        <Button size="sm" variant="ghost" onClick={() => setStatus("pending")} style={{ alignSelf: "flex-start" }}>
          Reset decision ({status})
        </Button>
      )}
    </div>
  );
}

function PaginationDemo() {
  const [page, setPage] = useState(2);
  return (
    <Pagination>
      <PaginationContent>
        <PaginationItem>
          <PaginationPrevious disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} />
        </PaginationItem>
        {[1, 2, 3].map((n) => (
          <PaginationItem key={n}>
            <PaginationButton isActive={page === n} onClick={() => setPage(n)}>
              {n}
            </PaginationButton>
          </PaginationItem>
        ))}
        <PaginationItem>
          <PaginationEllipsis />
        </PaginationItem>
        <PaginationItem>
          <PaginationNext disabled={page >= 3} onClick={() => setPage((p) => Math.min(3, p + 1))} />
        </PaginationItem>
      </PaginationContent>
    </Pagination>
  );
}

function PromptInputDemo() {
  const [value, setValue] = useState("");
  const [status, setStatus] = useState<PromptStatus>("ready");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, width: "100%", maxWidth: 520 }}>
      <PromptInput
        value={value}
        onValueChange={setValue}
        status={status}
        placeholder="Ask Agent to inspect, plan, or ship a change…"
        onSubmit={(text) => {
          toast.success(`Submitted: ${text}`);
          setValue("");
        }}
        onStop={() => setStatus("ready")}
        hint="Enter sends · Shift+Enter adds a newline"
      />
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <span className="faint" style={{ fontSize: 12 }}>
          Status:
        </span>
        {(["ready", "sending", "working", "waiting"] as const).map((s) => (
          <Button key={s} size="sm" variant={status === s ? "contrast" : "outline"} onClick={() => setStatus(s)}>
            {s}
          </Button>
        ))}
      </div>
    </div>
  );
}

function SelectDemo() {
  const [provider, setProvider] = useState("anthropic");
  return (
    <div style={{ width: "100%", maxWidth: 320 }}>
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
    </div>
  );
}

function SubmitButtonDemo() {
  const [pending, setPending] = useState(false);
  return (
    <div className="row" style={{ gap: 12 }}>
      <SubmitButton
        pending={pending}
        variant="contrast"
        size="lg"
        onClick={(e) => {
          e.preventDefault();
          setPending(true);
          window.setTimeout(() => setPending(false), 1200);
        }}
      >
        {pending ? "Saving…" : "Save changes"}
      </SubmitButton>
    </div>
  );
}

function SuggestionsDemo() {
  const [last, setLast] = useState<string | null>(null);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
      <Suggestions items={["Audit accessibility", "Add Vitest coverage", "Explain bundle size"]} onSelect={(v) => setLast(v)} />
      {last && (
        <span className="faint" style={{ fontSize: 12.5 }}>
          Picked prompt: <code>{last}</code>
        </span>
      )}
    </div>
  );
}

export const COMPONENT_CATALOG: ComponentDoc[] = [
  {
    id: "action-button",
    name: "ActionButton",
    importPath: "@dotrix/ui/components/action-button",
    summary: "Async-aware button primitive built on @ui-sdk/react for inline actions.",
    code: `import { ActionButton } from "@dotrix/ui/components/action-button";\n\n<ActionButton className="btn btn-secondary" onClick={handleRun}>\n  Run check\n</ActionButton>`,
    render: () => <ActionButtonDemo />,
  },
  {
    id: "auth-card",
    name: "AuthCard",
    importPath: "@dotrix/ui/components/auth-card",
    summary: "Centered authentication card with brand mark, heading, subtitle, and switcher footer.",
    code: `import { AuthCard } from "@dotrix/ui/components/auth-card";\n\n<AuthCard title="Sign in" description="Welcome back to Dotrix">\n  <form>...</form>\n</AuthCard>`,
    render: () => (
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
    ),
    notes: ["GitHub buttons always state intent explicitly: Sign in with GitHub vs Sign up with GitHub."],
  },
  {
    id: "badge",
    name: "Badge",
    importPath: "@dotrix/ui/components/badge",
    summary: "Compact status indicator and metadata pill.",
    code: `import { Badge } from "@dotrix/ui/components/badge";\n\n<Badge variant="outline">BYOK</Badge>`,
    render: () => (
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <Badge>Default</Badge>
        <Badge variant="secondary">Secondary</Badge>
        <Badge variant="outline">Outline</Badge>
        <Badge variant="destructive">Destructive</Badge>
      </div>
    ),
  },
  {
    id: "button",
    name: "Button",
    importPath: "@dotrix/ui/components/button",
    summary: "Triggers primary actions, form submissions, and dialog confirmations across all Dotrix surfaces.",
    code: `import { Button } from "@dotrix/ui/components/button";\n\n<Button variant="contrast" size="default">Create project</Button>`,
    render: () => <ButtonPlayground />,
    extra: () => (
      <>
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
      </>
    ),
  },
  {
    id: "chart",
    name: "Chart",
    importPath: "@dotrix/ui/components/chart",
    summary: "Themed Recharts container with token-aware tooltip and legend support.",
    column: true,
    code: `import { Bar, BarChart, ChartContainer, XAxis } from "@dotrix/ui/components/chart";\n\n<ChartContainer config={config} className="h-52 w-full">\n  <BarChart data={data}>...</BarChart>\n</ChartContainer>`,
    render: () => (
      <ChartContainer config={CHART_CONFIG} style={{ width: "100%", maxWidth: 480, height: 220 }}>
        <BarChart data={CHART_DATA}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="day" tickLine={false} axisLine={false} />
          <ChartTooltip content={<ChartTooltipContent />} />
          <Bar dataKey="runs" fill="var(--color-runs)" radius={4} />
        </BarChart>
      </ChartContainer>
    ),
  },
  {
    id: "chat-bubble",
    name: "ChatBubble",
    importPath: "@dotrix/ui/components/chat/chat-bubble",
    summary: "Aligned conversation bubble primitive supporting grouped messages and reactions.",
    column: true,
    code: `import { ChatBubble, ChatBubbleReactions } from "@dotrix/ui/components/chat/chat-bubble";\n\n<ChatBubble align="start">Hello from Agent</ChatBubble>`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 460, margin: "0 auto" }}>
        <ChatBubble align="start">Reviewed PR #460 and verified bundle savings.</ChatBubble>
        <ChatBubble align="end" variant="muted">
          Nice — merge into staging when green.
        </ChatBubble>
        <ChatBubbleReactions>
          <ChatReactionChip emoji="👍" count={2} selected label="Thumbs up" onClick={() => undefined} />
        </ChatBubbleReactions>
      </div>
    ),
  },
  {
    id: "chat-collapsible-message",
    name: "ChatCollapsibleMessage",
    importPath: "@dotrix/ui/components/chat/chat-collapsible-message",
    summary: "Truncates long chat messages with an accessible Show more / Show less toggle.",
    column: true,
    code: `import { ChatCollapsibleMessage } from "@dotrix/ui/components/chat/chat-collapsible-message";\n\n<ChatCollapsibleMessage text={longText} side="incoming" showMoreLabel="Show more" showLessLabel="Show less" />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 460, margin: "0 auto" }}>
        <ChatCollapsibleMessage
          side="incoming"
          maxPreviewLength={95}
          showMoreLabel="Show more"
          showLessLabel="Show less"
          text="Lazy-loaded the authenticated Studio shell at the route boundary and trimmed unused Shiki grammars from 33 down to 14 core languages, reducing initial entry JS from 651 KB to 49 KB."
        />
      </div>
    ),
  },
  {
    id: "chat-date-pill",
    name: "ChatDatePill",
    importPath: "@dotrix/ui/components/chat/chat-date-pill",
    summary: "Centered date separator pill inside a conversation timeline.",
    code: `import { ChatDatePill } from "@dotrix/ui/components/chat/chat-date-pill";\n\n<ChatDatePill>Today</ChatDatePill>`,
    render: () => (
      <div style={{ display: "flex", gap: 10 }}>
        <ChatDatePill>Yesterday</ChatDatePill>
        <ChatDatePill>Today</ChatDatePill>
      </div>
    ),
  },
  {
    id: "chat-delivery-indicator",
    name: "ChatDeliveryIndicator",
    importPath: "@dotrix/ui/components/chat/chat-delivery-indicator",
    summary: "Compact delivery state icon for outgoing messages (sending, sent, delivered, read, failed).",
    code: `import { ChatDeliveryIndicator } from "@dotrix/ui/components/chat/chat-delivery-indicator";\n\n<ChatDeliveryIndicator status="read" label="Read" />`,
    render: () => (
      <div className="row" style={{ gap: 16 }}>
        {(["sending", "sent", "delivered", "read", "failed"] as const).map((status) => (
          <div key={status} className="row" style={{ gap: 6, fontSize: 12.5, color: "var(--text-2)" }}>
            <ChatDeliveryIndicator status={status} label={status} />
            <span>{status}</span>
          </div>
        ))}
      </div>
    ),
  },
  {
    id: "chat-empty-state",
    name: "ChatEmptyState",
    importPath: "@dotrix/ui/components/chat/chat-states",
    summary: "Centered empty-state layout before the first message in a thread.",
    column: true,
    code: `import { ChatEmptyState } from "@dotrix/ui/components/chat/chat-states";\n\n<ChatEmptyState title="Start a conversation" description="Ask Agent anything about this project." icon={<MessageSquareIcon />} />`,
    render: () => (
      <ChatEmptyState
        title="Start a conversation"
        description="Ask Agent to explore an idea, plan a milestone, or review code."
        icon={<MessageSquareIcon size={18} />}
      />
    ),
  },
  {
    id: "chat-jump-to-latest-button",
    name: "ChatJumpToLatestButton",
    importPath: "@dotrix/ui/components/chat/chat-jump-to-latest-button",
    summary: "Floating pill button shown when scrolled away from the newest messages.",
    code: `import { ChatJumpToLatestButton } from "@dotrix/ui/components/chat/chat-jump-to-latest-button";\n\n<ChatJumpToLatestButton onClick={scrollToBottom}>Jump to latest</ChatJumpToLatestButton>`,
    render: () => <ChatJumpToLatestButton onClick={() => undefined}>Jump to latest</ChatJumpToLatestButton>,
  },
  {
    id: "chat-loading-state",
    name: "ChatLoadingState",
    importPath: "@dotrix/ui/components/chat/chat-states",
    summary: "Accessible conversation skeleton placeholder while thread history loads.",
    column: true,
    code: `import { ChatLoadingState } from "@dotrix/ui/components/chat/chat-states";\n\n<ChatLoadingState label="Loading messages" />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 460, margin: "0 auto" }}>
        <ChatLoadingState label="Loading conversation" />
      </div>
    ),
  },
  {
    id: "chat-message",
    name: "ChatMessage",
    importPath: "@dotrix/ui/components/chat/chat-message",
    summary: "Complete incoming or outgoing chat message with avatar, author header, bubble, and footer.",
    column: true,
    code: `import { ChatMessage } from "@dotrix/ui/components/chat/chat-message";\n\n<ChatMessage side="incoming" author="Agent" avatar={<AgentIcon size={24} />}>\n  Ready to review PR #460.\n</ChatMessage>`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 12, width: "100%", maxWidth: 460, margin: "0 auto" }}>
        <ChatMessage side="incoming" author="Agent" avatar={<AgentIcon size={24} mood="idle" />}>
          I trimmed the bundle size and opened the Design System showcase.
        </ChatMessage>
        <ChatMessage side="outgoing" footer={<ChatDeliveryIndicator status="read" label="Read" />}>
          Looks great — let&apos;s verify dark mode next.
        </ChatMessage>
      </div>
    ),
  },
  {
    id: "chat-reaction-chip",
    name: "ChatReactionChip",
    importPath: "@dotrix/ui/components/chat/chat-reaction-chip",
    summary: "Interactive emoji reaction counter chip attached below a message bubble.",
    code: `import { ChatReactionChip } from "@dotrix/ui/components/chat/chat-reaction-chip";\n\n<ChatReactionChip emoji="👍" count={3} selected={true} label="Thumbs up" onClick={toggle} />`,
    render: () => <ChatReactionChipDemo />,
  },
  {
    id: "chat-reaction-picker",
    name: "ChatReactionPicker",
    importPath: "@dotrix/ui/components/chat/chat-reaction-picker",
    summary: "Popover emoji selector triggered from a message toolbar.",
    code: `import { ChatReactionPicker } from "@dotrix/ui/components/chat/chat-reaction-picker";`,
    render: () => <ChatReactionPickerDemo />,
  },
  {
    id: "chat-reply-reference",
    name: "ChatReplyReference",
    importPath: "@dotrix/ui/components/chat/chat-reply-reference",
    summary: "Compact quoted-message header showing the author and snippet being replied to.",
    code: `import { ChatReplyReference } from "@dotrix/ui/components/chat/chat-reply-reference";\n\n<ChatReplyReference author="Agent" preview="PasswordInput moved into @dotrix/ui" />`,
    render: () => <ChatReplyReference author="Agent" preview="PasswordInput moved into @dotrix/ui" onClick={() => undefined} />,
  },
  {
    id: "chat-scroller",
    name: "ChatScroller",
    importPath: "@dotrix/ui/components/chat-scroller",
    summary: "Auto-following scroll container for streaming messages and build logs.",
    column: true,
    code: `import { ChatScroller } from "@dotrix/ui/components/chat-scroller";\n\n<ChatScroller className="h-44">{messages}</ChatScroller>`,
    render: () => (
      <ChatScroller className="h-40 w-full max-w-md rounded-md border p-3" contentClassName="flex flex-col gap-2 text-sm text-muted-foreground">
        <div>01 · Initialized workspace package @dotrix/ui</div>
        <div>02 · Built design tokens and FormField primitives</div>
        <div>03 · Trimmed Shiki highlighter from 33 to 14 grammars</div>
        <div>04 · Lazy-loaded Studio workspace shell</div>
        <div>05 · Verified 42 Vitest suites passed</div>
      </ChatScroller>
    ),
  },
  {
    id: "chat-status-bar",
    name: "ChatStatusBar",
    importPath: "@dotrix/ui/components/chat/chat-states",
    summary: "Banner bar anchored above the composer for run notices or reconnect actions.",
    column: true,
    code: `import { ChatStatusBar } from "@dotrix/ui/components/chat/chat-states";\n\n<ChatStatusBar title="Disconnected" description="Reconnecting to workspace stream..." />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 480, margin: "0 auto" }}>
        <ChatStatusBar
          title="Background run paused"
          description="Waiting for your approval before pushing changes."
          action={
            <Button size="sm" variant="contrast">
              Review
            </Button>
          }
        />
      </div>
    ),
  },
  {
    id: "chat-typing-indicator",
    name: "ChatTypingIndicator",
    importPath: "@dotrix/ui/components/chat/chat-typing-indicator",
    summary: "Animated thinking/typing status bubble honoring prefers-reduced-motion.",
    code: `import { ChatTypingIndicator } from "@dotrix/ui/components/chat/chat-typing-indicator";\n\n<ChatTypingIndicator label="Agent is thinking..." visible />`,
    render: () => <ChatTypingIndicator label="Agent is thinking..." visible />,
  },
  {
    id: "chat-unread-divider",
    name: "ChatUnreadDivider",
    importPath: "@dotrix/ui/components/chat/chat-unread-divider",
    summary: "Horizontal divider highlighting the first unread message in a conversation.",
    column: true,
    code: `import { ChatUnreadDivider } from "@dotrix/ui/components/chat/chat-unread-divider";\n\n<ChatUnreadDivider>New messages</ChatUnreadDivider>`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 460, margin: "0 auto" }}>
        <ChatUnreadDivider>New messages</ChatUnreadDivider>
      </div>
    ),
  },
  {
    id: "checkbox",
    name: "Checkbox",
    importPath: "@dotrix/ui/components/checkbox",
    summary: "Accessible checkbox primitive powered by @ui-sdk/react.",
    code: `import { Checkbox } from "@dotrix/ui/components/checkbox";\n\n<Checkbox checked={accepted} onCheckedChange={setAccepted} />`,
    render: () => <CheckboxDemo />,
  },
  {
    id: "code-block",
    name: "CodeBlock",
    importPath: "@dotrix/ui/components/code-block",
    summary: "Syntax-highlighted code viewer using lazy-loaded Shiki grammars with a one-click copy button.",
    column: true,
    code: `import { CodeBlock } from "@dotrix/ui/components/code-block";\n\n<CodeBlock language="tsx" code={snippet} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 520, margin: "0 auto" }}>
        <CodeBlock
          language="tsx"
          code={`import { Button } from "@dotrix/ui/components/button";\n\nexport function SaveBar() {\n  return <Button variant="contrast">Save</Button>;\n}`}
        />
      </div>
    ),
  },
  {
    id: "collapsible",
    name: "Collapsible",
    importPath: "@dotrix/ui/components/collapsible",
    summary: "Expandable/collapsible disclosure section built on @ui-sdk/react.",
    code: `import { Collapsible, CollapsibleTrigger, CollapsibleContent } from "@dotrix/ui/components/collapsible";`,
    render: () => <CollapsibleDemo />,
  },
  {
    id: "confirm-dialog",
    name: "ConfirmDialog",
    importPath: "@dotrix/ui/components/confirm-dialog",
    summary: "Opaque modal dialog for explicit user confirmations before destructive or gated actions.",
    code: `import { ConfirmDialog } from "@dotrix/ui/components/confirm-dialog";\n\n<ConfirmDialog open={open} onOpenChange={setOpen} title="Accept Terms & Privacy" onConfirm={submit} />`,
    render: () => <ConfirmDialogDemo />,
  },
  {
    id: "confirmation",
    name: "Confirmation",
    importPath: "@dotrix/ui/components/ai-elements/confirmation",
    summary: "Inline approval card (Approve / Deny) for tool calls and repository changes.",
    code: `import { Confirmation } from "@dotrix/ui/components/ai-elements/confirmation";\n\n<Confirmation title="Run migration?" onApprove={approve} onDeny={deny} />`,
    render: () => <ConfirmationDemo />,
  },
  {
    id: "dialog",
    name: "Dialog",
    importPath: "@dotrix/ui/components/dialog",
    summary: "Accessible modal dialog primitive with opaque surface and elevated z-index.",
    code: `import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle } from "@dotrix/ui/components/dialog";`,
    render: () => (
      <Dialog>
        <DialogTrigger asChild>
          <Button variant="outline">Open Dialog</Button>
        </DialogTrigger>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Project settings</DialogTitle>
            <DialogDescription>Dialog surfaces remain opaque over dense workspace content.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="contrast">Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    ),
  },
  {
    id: "divider",
    name: "Divider",
    importPath: "@dotrix/ui/components/divider",
    summary: "Horizontal separator with an optional centered text label.",
    column: true,
    code: `import { Divider } from "@dotrix/ui/components/divider";\n\n<Divider label="or" />`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 18, width: "100%", maxWidth: 360, margin: "0 auto" }}>
        <Divider />
        <Divider label="or" />
      </div>
    ),
  },
  {
    id: "form-alert",
    name: "FormAlert",
    importPath: "@dotrix/ui/components/form-field",
    summary: "Inline error alert rendered only when an error message is present.",
    column: true,
    code: `import { FormAlert } from "@dotrix/ui/components/form-field";\n\n<FormAlert message="Password must be at least 10 characters." />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 420, margin: "0 auto" }}>
        <FormAlert message="Password must be at least 10 characters." />
      </div>
    ),
  },
  {
    id: "form-field",
    name: "FormField",
    importPath: "@dotrix/ui/components/form-field",
    summary: "Complete labeled field wrapper supporting text, email, password toggles, action links, and hints.",
    column: true,
    code: `import { FormField } from "@dotrix/ui/components/form-field";\n\n<FormField label="Email" type="email" placeholder="you@company.com" hint="Work email preferred." />`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 16, width: "100%", maxWidth: 400, margin: "0 auto" }}>
        <FormField label="Email" type="email" placeholder="you@company.com" hint="Used for sign-in and alerts." />
        <FormField label="Password" type="password" defaultValue="super-secret-123" />
      </div>
    ),
  },
  {
    id: "hover-card",
    name: "HoverCard",
    importPath: "@dotrix/ui/components/hover-card",
    summary: "Lightweight preview popover triggered on hover or focus.",
    code: `import { HoverCard, HoverCardTrigger, HoverCardContent } from "@dotrix/ui/components/hover-card";`,
    render: () => (
      <HoverCard>
        <HoverCardTrigger asChild>
          <Button variant="ghost">@dotrix/ui</Button>
        </HoverCardTrigger>
        <HoverCardContent>
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <b>@dotrix/ui</b>
            <span style={{ fontSize: 12.5, color: "var(--text-2)" }}>Single-source design system package shared across web, admin, and site.</span>
          </div>
        </HoverCardContent>
      </HoverCard>
    ),
  },
  {
    id: "input",
    name: "Input",
    importPath: "@dotrix/ui/components/input",
    summary: "Single-line text input with consistent border, focus ring, error, and disabled states.",
    column: true,
    code: `import { Input } from "@dotrix/ui/components/input";\n\n<Input placeholder="e.g. Payments API" />`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 12, width: "100%", maxWidth: 360, margin: "0 auto" }}>
        <Input placeholder="Default input" />
        <Input defaultValue="Invalid key" aria-invalid="true" />
        <Input defaultValue="Disabled value" disabled />
      </div>
    ),
  },
  {
    id: "item",
    name: "Item",
    importPath: "@dotrix/ui/components/item",
    summary: "Flexible row primitive with media icon, title, description, and trailing action slots.",
    column: true,
    code: `import { Item, ItemMedia, ItemContent, ItemTitle, ItemDescription, ItemActions } from "@dotrix/ui/components/item";`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 8, width: "100%", maxWidth: 460, margin: "0 auto" }}>
        <Item variant="outline">
          <ItemMedia variant="icon">
            <FolderGit2Icon size={16} />
          </ItemMedia>
          <ItemContent>
            <ItemTitle>adeyemiadekunle/dotrix</ItemTitle>
            <ItemDescription>Connected via GitHub App · default branch staging</ItemDescription>
          </ItemContent>
          <ItemActions>
            <Button size="sm" variant="secondary">
              Manage
            </Button>
          </ItemActions>
        </Item>
        <Item variant="muted">
          <ItemMedia variant="icon">
            <InfoIcon size={16} />
          </ItemMedia>
          <ItemContent>
            <ItemTitle>Muted item variant</ItemTitle>
            <ItemDescription>Subtle fill for secondary list rows.</ItemDescription>
          </ItemContent>
        </Item>
      </div>
    ),
  },
  {
    id: "label",
    name: "Label",
    importPath: "@dotrix/ui/components/label",
    summary: "Accessible form label bound explicitly via htmlFor.",
    code: `import { Label } from "@dotrix/ui/components/label";\n\n<Label htmlFor="project-key">Project key</Label>`,
    render: () => (
      <div className="field" style={{ width: "100%", maxWidth: 320 }}>
        <Label htmlFor="ds-label-sample">Project key</Label>
        <Input id="ds-label-sample" placeholder="APP" />
      </div>
    ),
  },
  {
    id: "marker",
    name: "Marker",
    importPath: "@dotrix/ui/components/marker",
    summary: "Inline timeline marker with separator and bordered variants.",
    column: true,
    code: `import { Marker, MarkerIcon, MarkerContent } from "@dotrix/ui/components/marker";\n\n<Marker variant="separator"><MarkerContent>Checkpoint saved</MarkerContent></Marker>`,
    render: () => (
      <div style={{ display: "flex", flexDirection: "column", gap: 14, width: "100%", maxWidth: 420, margin: "0 auto" }}>
        <Marker variant="separator">
          <MarkerContent>Checkpoint saved</MarkerContent>
        </Marker>
        <Marker variant="border">
          <MarkerIcon>
            <TerminalIcon size={14} />
          </MarkerIcon>
          <MarkerContent>Verification passed</MarkerContent>
        </Marker>
      </div>
    ),
  },
  {
    id: "pagination",
    name: "Pagination",
    importPath: "@dotrix/ui/components/pagination",
    summary: "Client-side page navigation controls with tabular page numbers.",
    code: `import { Pagination, PaginationContent, PaginationItem, PaginationButton } from "@dotrix/ui/components/pagination";`,
    render: () => <PaginationDemo />,
  },
  {
    id: "password-input",
    name: "PasswordInput",
    importPath: "@dotrix/ui/components/password-input",
    summary: "Password input with built-in accessible visibility toggle (Show / Hide password).",
    column: true,
    code: `import { PasswordInput } from "@dotrix/ui/components/password-input";\n\n<PasswordInput aria-label="Password" placeholder="Enter password" />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 360, margin: "0 auto" }}>
        <PasswordInput aria-label="Password" defaultValue="correct-horse-battery" />
      </div>
    ),
    notes: ['Always query Password inputs in Playwright with getByLabel("Password", { exact: true }) so the visibility toggle does not collide.'],
  },
  {
    id: "prompt-input",
    name: "PromptInput",
    importPath: "@dotrix/ui/components/prompt-input",
    summary: "Auto-resizing agent message composer with Send/Stop state transitions.",
    column: true,
    code: `import { PromptInput } from "@dotrix/ui/components/prompt-input";\n\n<PromptInput value={text} onValueChange={setText} onSubmit={send} status="ready" />`,
    render: () => <PromptInputDemo />,
  },
  {
    id: "select-field",
    name: "SelectField",
    importPath: "@dotrix/ui/components/select",
    summary: "Keyboard-accessible dropdown select powered by @ui-sdk/react.",
    code: `import { SelectField } from "@dotrix/ui/components/select";\n\n<SelectField value={val} onValueChange={setVal} options={options} />`,
    render: () => <SelectDemo />,
  },
  {
    id: "selection-input",
    name: "SelectionInput",
    importPath: "@dotrix/ui/components/selection-input",
    summary: "Styled native checkbox selection input for dense tables and multi-select rows.",
    code: `import { SelectionInput } from "@dotrix/ui/components/selection-input";\n\n<SelectionInput aria-label="Select row" defaultChecked />`,
    render: () => (
      <label className="row" style={{ gap: 10, cursor: "pointer", fontSize: 13.5 }}>
        <SelectionInput aria-label="Select row" defaultChecked />
        <span>Select all workspace tasks</span>
      </label>
    ),
  },
  {
    id: "skeleton",
    name: "Skeleton",
    importPath: "@dotrix/ui/components/skeleton",
    summary: "Pulse loading placeholder for cards, avatars, and list rows.",
    column: true,
    code: `import { Skeleton } from "@dotrix/ui/components/skeleton";\n\n<Skeleton className="h-4 w-48" />`,
    render: () => (
      <div className="row" style={{ gap: 12, width: "100%", maxWidth: 360, margin: "0 auto" }}>
        <Skeleton className="size-10 shrink-0 rounded-full" />
        <div style={{ display: "flex", flexDirection: "column", gap: 8, flex: 1 }}>
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-3 w-1/2" />
        </div>
      </div>
    ),
  },
  {
    id: "submit-button",
    name: "SubmitButton",
    importPath: "@dotrix/ui/components/form-field",
    summary: "Submit button that disables automatically and renders a spinner while pending.",
    code: `import { SubmitButton } from "@dotrix/ui/components/form-field";\n\n<SubmitButton pending={saving} variant="contrast">Save</SubmitButton>`,
    render: () => <SubmitButtonDemo />,
  },
  {
    id: "suggestions",
    name: "Suggestions",
    importPath: "@dotrix/ui/components/ai-elements/suggestion",
    summary: "Quick-start prompt chips displayed above an empty or idle composer.",
    column: true,
    code: `import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";\n\n<Suggestions items={["Audit accessibility", "Add tests"]} onSelect={send} />`,
    render: () => <SuggestionsDemo />,
  },
  {
    id: "table",
    name: "Table",
    importPath: "@dotrix/ui/components/table",
    summary: "Responsive structured data table with subtle hover states and clean dividers.",
    column: true,
    code: `import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from "@dotrix/ui/components/table";`,
    render: () => (
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Route</TableHead>
            <TableHead>Entry JS (gzip)</TableHead>
            <TableHead>Status</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell>/login</TableCell>
            <TableCell>19.1 KB</TableCell>
            <TableCell>Fast</TableCell>
          </TableRow>
          <TableRow>
            <TableCell>/onboarding</TableCell>
            <TableCell>8.9 KB</TableCell>
            <TableCell>Fast</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    ),
  },
  {
    id: "tabs",
    name: "Tabs",
    importPath: "@dotrix/ui/components/tabs",
    summary: "Accessible horizontal or vertical tabbed view switcher powered by @ui-sdk/react.",
    column: true,
    code: `import { Tabs, TabsList, TabsTrigger, TabsContent } from "@dotrix/ui/components/tabs";`,
    render: () => (
      <Tabs defaultValue="preview" style={{ width: "100%" }}>
        <TabsList>
          <TabsTrigger value="preview">Preview</TabsTrigger>
          <TabsTrigger value="tokens">Tokens</TabsTrigger>
          <TabsTrigger value="usage">Usage</TabsTrigger>
        </TabsList>
        <TabsContent value="preview" style={{ paddingTop: 12, fontSize: 13.5, color: "var(--text-2)" }}>
          Live component preview panel.
        </TabsContent>
        <TabsContent value="tokens" style={{ paddingTop: 12, fontSize: 13.5, color: "var(--text-2)" }}>
          Inherits semantic variables from globals.css.
        </TabsContent>
        <TabsContent value="usage" style={{ paddingTop: 12, fontSize: 13.5, color: "var(--text-2)" }}>
          Import directly from @dotrix/ui/components/tabs.
        </TabsContent>
      </Tabs>
    ),
  },
  {
    id: "textarea",
    name: "Textarea",
    importPath: "@dotrix/ui/components/textarea",
    summary: "Multi-line auto-sizing text input matching Input border and focus ring tokens.",
    column: true,
    code: `import { Textarea } from "@dotrix/ui/components/textarea";\n\n<Textarea placeholder="Describe the project goal..." rows={3} />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 420, margin: "0 auto" }}>
        <Textarea placeholder="Describe what you're building…" rows={3} />
      </div>
    ),
  },
  {
    id: "toaster",
    name: "Toaster (Sonner)",
    importPath: "@dotrix/ui/components/sonner",
    summary: "Theme-aware toast notifications for async feedback and confirmations.",
    code: `import { Toaster, toast } from "@dotrix/ui/components/sonner";\n\ntoast.success("Changes saved");`,
    render: () => (
      <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
        <Button variant="contrast" size="sm" onClick={() => toast.success("Project saved cleanly")}>
          Success toast
        </Button>
        <Button variant="outline" size="sm" onClick={() => toast.info("Checking repository status…")}>
          Info toast
        </Button>
        <Button variant="destructive" size="sm" onClick={() => toast.error("Failed to save changes")}>
          Error toast
        </Button>
      </div>
    ),
  },
  {
    id: "tooltip",
    name: "Tooltip",
    importPath: "@dotrix/ui/components/tooltip",
    summary: "Compact hover/focus hint anchored to icon buttons and metadata.",
    code: `import { Tooltip, TooltipProvider, TooltipTrigger, TooltipContent } from "@dotrix/ui/components/tooltip";`,
    render: () => (
      <TooltipProvider>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="outline">Hover or focus me</Button>
          </TooltipTrigger>
          <TooltipContent>Tooltip rendered via @dotrix/ui</TooltipContent>
        </Tooltip>
      </TooltipProvider>
    ),
  },
  {
    id: "trace",
    name: "Trace",
    importPath: "@dotrix/ui/components/trace",
    summary: "Structured agent execution steps with running, pending, error, and collapsible detail states.",
    column: true,
    code: `import { Trace, TraceLine, TraceIcon, TraceTitle, TraceDescription } from "@dotrix/ui/components/trace";`,
    render: () => (
      <Trace style={{ maxWidth: 460, margin: "0 auto" }}>
        <TraceCollapsible defaultOpen>
          <TraceCollapsibleTrigger>
            <TraceLine>
              <TraceIcon>
                <CheckIcon />
              </TraceIcon>
              <TraceTitle>Audited @dotrix/ui exports</TraceTitle>
              <TraceDescription>42 modules</TraceDescription>
            </TraceLine>
          </TraceCollapsibleTrigger>
          <TraceCollapsibleContent>Found all forms, chat primitives, dialogs, and AI elements.</TraceCollapsibleContent>
        </TraceCollapsible>
        <TraceLine status="running">
          <TraceIcon>
            <TerminalIcon />
          </TraceIcon>
          <TraceTitle>Building design system showcase</TraceTitle>
          <TraceDescription>running</TraceDescription>
        </TraceLine>
        <TraceLine status="pending">
          <TraceIcon>
            <InfoIcon />
          </TraceIcon>
          <TraceTitle>Verify dark &amp; light mode contrast</TraceTitle>
        </TraceLine>
      </Trace>
    ),
  },
];
