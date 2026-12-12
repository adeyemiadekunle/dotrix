import { useState } from "react";
import {
  CheckIcon,
  ChevronRightIcon,
  FolderGit2Icon,
  FolderIcon,
  FolderTreeIcon,
  GitBranchIcon,
  GitCompareIcon,
  GlobeIcon,
  InfoIcon,
  MessageSquareIcon,
  PlusIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
  SparklesIcon,
  SquareTerminalIcon,
  TerminalIcon,
  XIcon,
} from "lucide-react";

import { ActionButton } from "@dotrix/ui/components/action-button";
import { Confirmation } from "@dotrix/ui/components/ai-elements/confirmation";
import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";
import { AuthCard } from "@dotrix/ui/components/auth-card";
import { Badge } from "@dotrix/ui/components/badge";
import { AgentIcon } from "@dotrix/ui/components/brand";
import { BrowserPreview, type BrowserTabItem } from "@dotrix/ui/components/browser-preview";
import { Button } from "@dotrix/ui/components/button";
import { ChangesDiff, type DiffFile } from "@dotrix/ui/components/changes-diff";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  XAxis,
  YAxis,
  type ChartConfig,
} from "@dotrix/ui/components/chart";
import { ChatScroller } from "@dotrix/ui/components/chat-scroller";
import { ChatBubble, ChatBubbleReactions } from "@dotrix/ui/components/chat/chat-bubble";
import { ChatCollapsibleMessage } from "@dotrix/ui/components/chat/chat-collapsible-message";
import { ChatConversation } from "@dotrix/ui/components/chat/chat-conversation";
import { ChatDatePill } from "@dotrix/ui/components/chat/chat-date-pill";
import { ChatDeliveryIndicator } from "@dotrix/ui/components/chat/chat-delivery-indicator";
import { ChatJumpToLatestButton } from "@dotrix/ui/components/chat/chat-jump-to-latest-button";
import { ChatMessage } from "@dotrix/ui/components/chat/chat-message";
import { ChatMessageText } from "@dotrix/ui/components/chat/chat-message-text";
import { ChatReactionChip } from "@dotrix/ui/components/chat/chat-reaction-chip";
import { ChatReactionPicker } from "@dotrix/ui/components/chat/chat-reaction-picker";
import { ChatReplyReference } from "@dotrix/ui/components/chat/chat-reply-reference";
import { ChatEmptyState, ChatLoadingState, ChatStatusBar } from "@dotrix/ui/components/chat/chat-states";
import { ChatTranscriptReply } from "@dotrix/ui/components/chat/chat-transcript-reply";
import { ChatTypingIndicator } from "@dotrix/ui/components/chat/chat-typing-indicator";
import { ChatUnreadDivider } from "@dotrix/ui/components/chat/chat-unread-divider";
import { useChatScroll } from "@dotrix/ui/components/chat/hooks/use-chat-scroll";
import { Checkbox } from "@dotrix/ui/components/checkbox";
import { CodeBlock } from "@dotrix/ui/components/code-block";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@dotrix/ui/components/collapsible";
import { ConfirmDialog } from "@dotrix/ui/components/confirm-dialog";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@dotrix/ui/components/dialog";
import { Divider } from "@dotrix/ui/components/divider";
import { FileExplorer, type FileEntry } from "@dotrix/ui/components/file-explorer";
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
import { ReviewPanel, type ReviewFinding } from "@dotrix/ui/components/review-panel";
import { SelectField } from "@dotrix/ui/components/select";
import { SelectionInput } from "@dotrix/ui/components/selection-input";
import { Skeleton } from "@dotrix/ui/components/skeleton";
import { toast } from "@dotrix/ui/components/sonner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@dotrix/ui/components/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@dotrix/ui/components/tabs";
import { TerminalView, type TerminalCommandEntry } from "@dotrix/ui/components/terminal-view";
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
import { TurnPlan, type TurnPlanStep } from "@dotrix/ui/components/turn-plan";
import { WorkspacePaneTabs, type WorkspacePaneItem } from "@dotrix/ui/components/workspace-pane-tabs";

import { Playground } from "./Playground";
import { AI_EXTRA_DOCS } from "./catalog-ai-extras";
import { APP_EXTRA_DOCS } from "./catalog-app-extras";
import type { ComponentDoc } from "./catalog-types";
import { WORKSPACE_EXTRA_DOCS } from "./catalog-workspace-extras";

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

function ChatBubbleDemo() {
  const [liked, setLiked] = useState(true);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 460, margin: "0 auto" }}>
      <ChatBubble align="start">Reviewed PR #460 and verified bundle savings.</ChatBubble>
      <ChatBubbleReactions>
        <ChatReactionChip emoji="👍" count={liked ? 2 : 1} selected={liked} label="Thumbs up" onClick={() => setLiked((v) => !v)} />
      </ChatBubbleReactions>
      <ChatBubble align="end" variant="muted">
        Nice — merge into staging when green.
      </ChatBubble>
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
  const [accepted, setAccepted] = useState(false);
  return (
    <>
      <Button
        variant="contrast"
        onClick={() => {
          setAccepted(false);
          setOpen(true);
        }}
      >
        Open ConfirmDialog
      </Button>
      <ConfirmDialog
        open={open}
        onOpenChange={(next) => {
          if (!next) setAccepted(false);
          setOpen(next);
        }}
        title="Accept Terms & Privacy"
        description="Confirm before creating your Dotrix account."
        confirmLabel="Accept and continue"
        confirmDisabled={!accepted}
        onConfirm={() => {
          setAccepted(false);
          setOpen(false);
          toast.success("Confirmed");
        }}
      >
        <label className="row" style={{ gap: 8, fontSize: 13, color: "var(--text-2)", cursor: "pointer" }}>
          <Checkbox checked={accepted} onCheckedChange={(v) => setAccepted(Boolean(v))} />
          <span>I accept the Terms of Service and Privacy Policy</span>
        </label>
      </ConfirmDialog>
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

function ChatComposerDemo() {
  const [value, setValue] = useState("");
  const [mode, setMode] = useState<"discuss" | "plan" | "build">("plan");
  const [model, setModel] = useState("claude-sonnet");
  const [status, setStatus] = useState<PromptStatus>("ready");
  const contextPct = 42;
  const ringCircumference = 2 * Math.PI * 5;
  const ringOffset = ringCircumference * (1 - contextPct / 100);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 560, margin: "0 auto" }}>
      <PromptInput
        value={value}
        onValueChange={setValue}
        status={status}
        placeholder="Ask Agent anything…"
        above={<Suggestions items={["Audit onboarding", "Plan database index", "Run checks"]} onSelect={(prompt) => setValue(prompt)} />}
        start={
          <Button
            type="button"
            size="icon"
            variant="secondary"
            className="size-9 rounded-full"
            aria-label="Add context"
            onClick={() => toast.info("Attach file or context")}
          >
            <PlusIcon size={16} />
          </Button>
        }
        end={
          <SelectField
            aria-label="Model"
            variant="ghost"
            size="sm"
            value={model}
            onValueChange={setModel}
            options={[
              { value: "claude-sonnet", label: "Claude Sonnet" },
              { value: "gpt-5", label: "GPT-5" },
            ]}
          />
        }
        onSubmit={(text) => {
          toast.success(`[${mode} · ${model}] ${text}`);
          setStatus("working");
          setValue("");
          window.setTimeout(() => setStatus("ready"), 1000);
        }}
        onStop={() => setStatus("ready")}
        footer={
          <>
            <div className="flex min-w-0 items-center gap-3">
              <span className="inline-flex items-center gap-1.5 text-[var(--text-2)]">
                <GitBranchIcon size={13} className="shrink-0 text-[var(--text-3)]" />
                <span>staging</span>
              </span>
              <span className="inline-flex items-center gap-1.5 text-[var(--text-2)]">
                <FolderIcon size={13} className="shrink-0 text-[var(--text-3)]" />
                <span>dotrix</span>
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-2.5">
              <div className="inline-flex items-center gap-1 text-[var(--text-2)]">
                <SparklesIcon size={13} className="shrink-0 text-[var(--text-3)]" />
                <SelectField
                  aria-label="Mode"
                  variant="ghost"
                  size="sm"
                  value={mode}
                  onValueChange={(next) => setMode(next as "discuss" | "plan" | "build")}
                  options={[
                    { value: "discuss", label: "Discuss" },
                    { value: "plan", label: "Plan" },
                    { value: "build", label: "Build" },
                  ]}
                />
              </div>
              <span
                className="inline-flex items-center gap-1.5 rounded-full bg-[var(--surface-2)] px-2 py-0.5 text-[11px] font-medium tabular-nums text-[var(--text-2)]"
                title="Context window used"
              >
                <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true" className="-rotate-90">
                  <circle cx="7" cy="7" r="5" fill="none" stroke="var(--border-strong)" strokeWidth="2" />
                  <circle
                    cx="7"
                    cy="7"
                    r="5"
                    fill="none"
                    stroke="var(--text-2)"
                    strokeWidth="2"
                    strokeDasharray={ringCircumference}
                    strokeDashoffset={ringOffset}
                    strokeLinecap="round"
                  />
                </svg>
                {contextPct}%
              </span>
            </div>
          </>
        }
      />
    </div>
  );
}

function ChatConversationDemo() {
  const items = [
    "01 · Workspace initialized",
    "02 · Connected GitHub repository",
    "03 · Loaded 14 Shiki grammars lazily",
    "04 · Verified bundle entry dropped to 49 KB",
    "05 · Ran 42 Vitest suites",
    "06 · Ready for human approval",
  ];
  const scroll = useChatScroll({ itemCount: items.length });
  return (
    <div
      style={{
        width: "100%",
        maxWidth: 500,
        height: 210,
        margin: "0 auto",
        border: "1px solid var(--border)",
        borderRadius: 8,
        display: "flex",
        flexDirection: "column",
      }}
    >
      <ChatConversation scroll={scroll} label="Sample conversation" jumpLabel="Jump to latest">
        <div style={{ display: "flex", flexDirection: "column", gap: 10, paddingTop: 12 }}>
          {items.map((text, idx) => (
            <ChatMessage key={text} side={idx % 2 === 0 ? "incoming" : "outgoing"} author={idx % 2 === 0 ? "Agent" : undefined}>
              {text}
            </ChatMessage>
          ))}
        </div>
      </ChatConversation>
    </div>
  );
}

function ChatThreadDemo() {
  const [messages, setMessages] = useState<{ id: number; side: "incoming" | "outgoing"; text: string }[]>([
    { id: 1, side: "outgoing", text: "Trim unused bundles and verify dark-mode contrast." },
  ]);
  const [draft, setDraft] = useState("");
  const [approval, setApproval] = useState<"pending" | "approved" | "denied">("pending");
  const scroll = useChatScroll({ itemCount: messages.length });

  const send = (text: string) => {
    setMessages((cur) => [...cur, { id: Date.now(), side: "outgoing", text }]);
    setDraft("");
    window.setTimeout(() => {
      setMessages((cur) => [...cur, { id: Date.now() + 1, side: "incoming", text: `Verified "${text}" against @dotrix/ui tokens.` }]);
    }, 350);
  };

  return (
    <div
      style={{
        width: "100%",
        maxWidth: 580,
        margin: "0 auto",
        border: "1px solid var(--border)",
        borderRadius: 8,
        background: "var(--surface)",
        display: "flex",
        flexDirection: "column",
        height: 440,
        overflow: "hidden",
      }}
    >
      <ChatConversation scroll={scroll} label="Interactive chat thread" jumpLabel="Jump to latest">
        <div style={{ display: "flex", flexDirection: "column", gap: 14, paddingTop: 14 }}>
          <ChatDatePill>Today</ChatDatePill>
          <ChatMessage side="outgoing" footer={<ChatDeliveryIndicator status="read" label="Read" />}>
            {messages[0]!.text}
          </ChatMessage>
          <ChatTranscriptReply
            author="Agent"
            avatar={<AgentIcon size={24} mood="idle" />}
            beforeBody={
              <Trace>
                <TraceCollapsible defaultOpen={false}>
                  <TraceCollapsibleTrigger>
                    <TraceLine>
                      <TraceIcon>
                        <CheckIcon />
                      </TraceIcon>
                      <TraceTitle>Audited bundle &amp; tokens</TraceTitle>
                      <TraceDescription>356ms</TraceDescription>
                    </TraceLine>
                  </TraceCollapsibleTrigger>
                  <TraceCollapsibleContent>Initial JS reduced from 651 KB to 49 KB; contrast checked.</TraceCollapsibleContent>
                </TraceCollapsible>
              </Trace>
            }
            body="Ready to open PR #460 with the streamlined bundle and Design System showcase."
          >
            <Confirmation
              icon={<ShieldAlertIcon size={16} />}
              title="Open pull request against staging?"
              description="Branches cleanly from staging with 0 knip or type errors."
              approveLabel={approval === "approved" ? "Approved" : "Approve"}
              denyLabel={approval === "denied" ? "Denied" : "Deny"}
              disabled={approval !== "pending"}
              onApprove={() => setApproval("approved")}
              onDeny={() => setApproval("denied")}
            />
          </ChatTranscriptReply>
          {messages.slice(1).map((m) => (
            <ChatMessage
              key={m.id}
              side={m.side}
              author={m.side === "incoming" ? "Agent" : undefined}
              avatar={m.side === "incoming" ? <AgentIcon size={24} mood="idle" /> : undefined}
            >
              {m.text}
            </ChatMessage>
          ))}
        </div>
      </ChatConversation>
      <div style={{ padding: 12, borderTop: "1px solid var(--border)", background: "var(--bg)" }}>
        <PromptInput value={draft} onValueChange={setDraft} onSubmit={send} placeholder="Reply in thread…" />
      </div>
    </div>
  );
}

const SAMPLE_DIFF_FILES: DiffFile[] = [
  {
    path: "packages/ui/src/components/button.tsx",
    status: "modified",
    added: 3,
    removed: 1,
    hunks: [
      {
        header: "@@ -18,7 +18,9 @@ const buttonVariants = cva(",
        lines: [
          { kind: "ctx", old: 18, new: 18, text: '        default: "bg-primary text-primary-foreground hover:bg-primary/90",' },
          { kind: "del", old: 19, new: null, text: '        contrast: "bg-foreground text-background hover:opacity-90",' },
          { kind: "add", old: null, new: 19, text: '        contrast: "bg-[var(--text)] text-[var(--bg)] hover:opacity-90",' },
          { kind: "add", old: null, new: 20, text: '        outline: "border border-[var(--border)] bg-transparent hover:bg-[var(--surface-2)]",' },
          { kind: "add", old: null, new: 21, text: '        ghost: "hover:bg-[var(--surface-2)] text-[var(--text)]",' },
          { kind: "ctx", old: 20, new: 22, text: "      }," },
        ],
      },
    ],
  },
  {
    path: "packages/ui/src/components/turn-plan.tsx",
    status: "added",
    added: 4,
    removed: 0,
    hunks: [
      {
        header: "@@ -0,0 +1,4 @@",
        lines: [
          { kind: "add", old: null, new: 1, text: 'import { CheckCircle2Icon } from "lucide-react";' },
          { kind: "add", old: null, new: 2, text: "" },
          { kind: "add", old: null, new: 3, text: "export function TurnPlan({ steps, running = false }: TurnPlanProps) {" },
          { kind: "add", old: null, new: 4, text: '  return <section aria-label="Agent task plan">...</section>;' },
        ],
      },
    ],
  },
];

function ChangesDiffDemo() {
  return (
    <div style={{ width: "100%", maxWidth: 680, margin: "0 auto" }}>
      <ChangesDiff
        files={SAMPLE_DIFF_FILES}
        findings={{
          "packages/ui/src/components/button.tsx": [{ line: 19, severity: "low", title: "Contrast ratio verified against --bg token in Dark mode." }],
        }}
        onFindingClick={(path, finding) => toast.info(`${path}:${finding.line} — ${finding.title}`)}
      />
    </div>
  );
}

const SAMPLE_REPO_FILES: FileEntry[] = [
  {
    path: "packages/ui/src/components/button.tsx",
    status: "modified",
    highlightLine: 4,
    content: `import { cva } from "class-variance-authority";\n\nexport const buttonVariants = cva(\n  "inline-flex items-center justify-center rounded-md text-sm font-medium",\n  { variants: { variant: { default: "bg-[var(--acc)] text-[var(--on-accent)]" } } },\n);\n`,
  },
  {
    path: "packages/ui/src/components/changes-diff.tsx",
    status: "added",
    content: `import { useHighlight } from "@dotrix/ui/hooks/use-highlight";\n\nexport function ChangesDiff({ files }: ChangesDiffProps) {\n  return <div data-slot="changes-diff">{files.length} files</div>;\n}\n`,
  },
  {
    path: "packages/ui/src/components/terminal-view.tsx",
    status: "added",
    content: `export function TerminalView({ entries }: TerminalViewProps) {\n  return <div data-slot="terminal-view">{entries.length} commands</div>;\n}\n`,
  },
  {
    path: "packages/ui/src/styles/globals.css",
    status: "unchanged",
    content: `@import "./design.css";\n\n:root {\n  --background: var(--bg);\n  --foreground: var(--text);\n}\n`,
  },
];

function FileExplorerDemo() {
  return (
    <div style={{ width: "100%", maxWidth: 720, margin: "0 auto" }}>
      <FileExplorer
        files={SAMPLE_REPO_FILES}
        defaultSelectedPath="packages/ui/src/components/button.tsx"
        refLabel="f5968da"
        onCopyPath={(p) => toast.success(`Copied ${p}`)}
      />
    </div>
  );
}

function TerminalViewDemo() {
  const [entries, setEntries] = useState<TerminalCommandEntry[]>([
    {
      id: "1",
      command: "git status -sb",
      output: "## staging...origin/staging\nM  packages/ui/src/components/terminal-view.tsx",
      exitCode: 0,
    },
  ]);

  return (
    <div style={{ width: "100%", maxWidth: 680, margin: "0 auto" }}>
      <TerminalView
        cwd="~/dotrix"
        branch="staging"
        entries={entries}
        onClear={() => setEntries([])}
        onRunCommand={(cmd) => {
          setEntries((prev) => [
            ...prev,
            {
              id: String(Date.now()),
              command: cmd,
              output:
                cmd === "git status"
                  ? "On branch staging\nChanges not staged for commit:\nmodified: packages/ui/src/components/terminal-view.tsx"
                  : cmd === "git diff --stat"
                    ? "packages/ui/src/components/terminal-view.tsx | 42 ++++++++++---\n1 file changed, 31 insertions(+), 11 deletions(-)"
                    : cmd === "ls"
                      ? "apps/  packages/  docs/  scripts/  package.json"
                      : cmd === "pwd"
                        ? "/workspace/dotrix"
                        : `Executed "${cmd}" in ~/dotrix.`,
              exitCode: 0,
            },
          ]);
        }}
      />
    </div>
  );
}

const SAMPLE_REVIEW_FINDINGS: ReviewFinding[] = [
  {
    id: "rf-1",
    severity: "medium",
    title: "Avoid un-tokenized hex values in workspace diffs",
    detail: "Ensure added and deleted diff gutters consume --green-soft and --red-soft rather than custom RGBA colors.",
    suggestedFix: "Replace inline rgba values with bg-[var(--green-soft)] and bg-[var(--red-soft)].",
    refs: ["packages/ui/src/components/changes-diff.tsx:92"],
  },
  {
    id: "rf-2",
    severity: "low",
    title: "Keyboard focus order on close-tab icon button",
    detail: "Verified ArrowLeft/ArrowRight navigation preserves roving focus across WorkspacePaneTabs.",
    state: "resolved",
    refs: ["packages/ui/src/components/workspace-pane-tabs.tsx:74"],
  },
];

function ReviewPanelDemo() {
  return (
    <div style={{ width: "100%", maxWidth: 640, margin: "0 auto" }}>
      <ReviewPanel
        status="completed"
        summary="All 7 workspace primitives reuse @dotrix/ui tokens across light and dark modes with zero new runtime dependencies."
        findings={SAMPLE_REVIEW_FINDINGS}
        evidence={{
          revision: "f5968da1",
          turnId: "turn_046_workspace",
          verification: "typecheck, design-system build, knip, and boundary checks passed",
        }}
        onSelectReference={(ref) => toast.info(`Open ${ref}`)}
        onCreateIssue={(f) => toast.success(`Created issue for "${f.title}"`)}
        onAskFix={(f) => toast.info(`Sent "${f.title}" to Agent`)}
      />
    </div>
  );
}

function BrowserPreviewDemo() {
  const [tabs, setTabs] = useState<BrowserTabItem[]>([
    { id: "t1", title: "Design System · dotrix", url: "http://localhost:3005/", agentControlled: true },
    { id: "t2", title: "Dashboard · app", url: "http://localhost:3000/w/default" },
  ]);
  const [activeId, setActiveId] = useState("t1");
  const activeTab = tabs.find((t) => t.id === activeId) ?? tabs[0];

  return (
    <div style={{ width: "100%", maxWidth: 680, margin: "0 auto" }}>
      <BrowserPreview
        tabs={tabs}
        activeTabId={activeId}
        onSelectTab={setActiveId}
        onCloseTab={(id) => {
          const rest = tabs.filter((t) => t.id !== id);
          if (!rest.length) {
            const blank: BrowserTabItem = { id: `t-${Date.now()}`, title: "New tab", url: null };
            setTabs([blank]);
            setActiveId(blank.id);
          } else {
            setTabs(rest);
            if (activeId === id) setActiveId(rest[0]!.id);
          }
        }}
        onNewTab={() => {
          const next: BrowserTabItem = { id: `t-${Date.now()}`, title: "Local preview", url: "http://localhost:3005/" };
          setTabs((prev) => [...prev, next]);
          setActiveId(next.id);
        }}
        onNavigate={(url) => {
          setTabs((prev) => prev.map((t) => (t.id === activeId ? { ...t, url: url || null, title: url || "New tab" } : t)));
        }}
        onReload={() => toast.info(`Reloaded ${activeTab?.url ?? "tab"}`)}
      >
        <div style={{ padding: 20, display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <strong style={{ fontSize: 14, color: "var(--text)" }}>{activeTab?.title}</strong>
            <Badge variant="outline">200 OK</Badge>
          </div>
          <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-2)" }}>
            Live preview viewport using semantic @dotrix/ui tokens. Toggle Desktop / Mobile width in the toolbar above.
          </p>
        </div>
      </BrowserPreview>
    </div>
  );
}

const PLAN_SAMPLES: Record<"running" | "done" | "failed", { running: boolean; steps: TurnPlanStep[] }> = {
  running: {
    running: true,
    steps: [
      { title: "Audit token usage across packages/ui", status: "completed" },
      { title: "Build ChangesDiff, FileExplorer, and TerminalView", status: "in_progress" },
      { title: "Run typecheck and boundary verification", status: "pending" },
    ],
  },
  done: {
    running: false,
    steps: [
      { title: "Audit token usage across packages/ui", status: "completed" },
      { title: "Build ChangesDiff, FileExplorer, and TerminalView", status: "completed" },
      { title: "Run typecheck and boundary verification", status: "completed" },
    ],
  },
  failed: {
    running: false,
    steps: [
      { title: "Audit token usage across packages/ui", status: "completed" },
      { title: "Build ChangesDiff, FileExplorer, and TerminalView", status: "failed" },
      { title: "Run typecheck and boundary verification", status: "pending" },
    ],
  },
};

function TurnPlanDemo() {
  const [mode, setMode] = useState<"running" | "done" | "failed">("running");
  const current = PLAN_SAMPLES[mode];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, width: "100%", maxWidth: 480, margin: "0 auto" }}>
      <div className="row" style={{ gap: 6 }}>
        {(["running", "done", "failed"] as const).map((m) => (
          <Button key={m} size="sm" variant={mode === m ? "contrast" : "outline"} onClick={() => setMode(m)}>
            {m === "running" ? "Running" : m === "done" ? "Completed" : "With failure"}
          </Button>
        ))}
      </div>
      <TurnPlan steps={current.steps} running={current.running} />
    </div>
  );
}

const PANE_CATALOG: WorkspacePaneItem[] = [
  { id: "changes", label: "Changes", description: "Diffs and modified files", icon: <GitCompareIcon size={14} /> },
  { id: "files", label: "Files", description: "Browse repository files", icon: <FolderTreeIcon size={14} /> },
  { id: "terminal", label: "Terminal", description: "Command output and logs", icon: <SquareTerminalIcon size={14} /> },
  { id: "review", label: "Review", description: "Code review and checks", icon: <ShieldCheckIcon size={14} /> },
  { id: "browser", label: "Browser", description: "Preview running app", icon: <GlobeIcon size={14} /> },
];

function WorkspacePaneTabsDemo() {
  const [openIds, setOpenIds] = useState<string[]>(["changes", "files", "terminal"]);
  const [activeId, setActiveId] = useState<string | null>("changes");
  const [expanded, setExpanded] = useState(false);

  return (
    <div style={{ width: "100%", maxWidth: 680, margin: "0 auto" }}>
      <WorkspacePaneTabs
        items={PANE_CATALOG}
        openIds={openIds}
        activeId={activeId}
        expanded={expanded}
        onToggleExpand={() => setExpanded((v) => !v)}
        onSelect={setActiveId}
        onClose={(id) => {
          const rest = openIds.filter((item) => item !== id);
          setOpenIds(rest);
          if (activeId === id) setActiveId(rest.at(-1) ?? null);
        }}
        onAdd={(id) => {
          setOpenIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
          setActiveId(id);
        }}
        onCloseAll={() => {
          setOpenIds([]);
          setActiveId(null);
        }}
      >
        {activeId === "changes" && <ChangesDiff files={SAMPLE_DIFF_FILES.slice(0, 1)} />}
        {activeId === "files" && <FileExplorer files={SAMPLE_REPO_FILES} defaultSelectedPath="packages/ui/src/components/button.tsx" />}
        {activeId === "terminal" && (
          <TerminalView
            entries={[{ id: "demo-1", command: "pnpm --filter @dotrix/design-system build", output: "Built 58 component pages cleanly.", exitCode: 0 }]}
          />
        )}
        {activeId === "review" && <ReviewPanel summary="Ready to merge once checks complete." findings={SAMPLE_REVIEW_FINDINGS.slice(0, 1)} />}
        {activeId === "browser" && <p className="m-0 text-xs text-[var(--text-2)]">Browser viewport connected to localhost:3005.</p>}
      </WorkspacePaneTabs>
    </div>
  );
}

const BASE_CATALOG: ComponentDoc[] = [
  {
    id: "action-button",
    section: "components",
    name: "ActionButton",
    importPath: "@dotrix/ui/components/action-button",
    summary: "Async-aware button primitive built on @ui-sdk/react for inline actions.",
    code: `import { ActionButton } from "@dotrix/ui/components/action-button";\n\n<ActionButton className="btn btn-secondary" onClick={handleRun}>\n  Run check\n</ActionButton>`,
    render: () => <ActionButtonDemo />,
  },
  {
    id: "auth-card",
    section: "components",
    name: "AuthCard",
    importPath: "@dotrix/ui/components/auth-card",
    summary: "Centered authentication card with brand mark, heading, subtitle, and switcher footer.",
    code: `import { AuthCard } from "@dotrix/ui/components/auth-card";\n\n<AuthCard title="Sign in" description="Welcome back to Dotrix">\n  <form>...</form>\n</AuthCard>`,
    render: () => (
      <AuthCard
        title="Sign in"
        description="Welcome back to Dotrix"
        footer={
          <>
            New here?{" "}
            <a href="#signup" onClick={(e) => e.preventDefault()}>
              Create an account
            </a>
          </>
        }
      >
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
    section: "components",
    name: "Badge",
    importPath: "@dotrix/ui/components/badge",
    summary: "Compact status indicator and metadata pill.",
    code: `import { Badge } from "@dotrix/ui/components/badge";\n\n<Badge variant="outline">BYOK</Badge>`,
    render: () => (
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <Badge>Default</Badge>
        <Badge variant="secondary">Secondary</Badge>
        <Badge variant="outline">Outline</Badge>
        <Badge variant="success">Success</Badge>
        <Badge variant="warning">Warning</Badge>
        <Badge variant="destructive">Destructive</Badge>
        <Badge variant="ghost">Ghost</Badge>
        <Badge variant="link">Link</Badge>
      </div>
    ),
  },
  {
    id: "browser-preview",
    section: "workspace",
    name: "BrowserPreview",
    importPath: "@dotrix/ui/components/browser-preview",
    summary: "Workspace browser frame with multi-tab strip, URL navigation, Agent badge, and Desktop/Mobile toggle.",
    column: true,
    code: `import { BrowserPreview } from "@dotrix/ui/components/browser-preview";\n\n<BrowserPreview tabs={tabs} activeTabId={activeId} onSelectTab={setActiveId}>...</BrowserPreview>`,
    render: () => <BrowserPreviewDemo />,
  },
  {
    id: "button",
    section: "components",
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
    id: "changes-diff",
    section: "workspace",
    name: "ChangesDiff",
    importPath: "@dotrix/ui/components/changes-diff",
    summary: "Unified multi-file diff viewer with line numbers, Shiki highlighting, wrap toggle, viewed markers, and inline findings.",
    column: true,
    code: `import { ChangesDiff } from "@dotrix/ui/components/changes-diff";\n\n<ChangesDiff files={diffFiles} findings={findings} />`,
    render: () => <ChangesDiffDemo />,
  },
  {
    id: "chart",
    section: "components",
    name: "Chart",
    importPath: "@dotrix/ui/components/chart",
    summary: "Themed Recharts container with token-aware tooltip and legend support.",
    column: true,
    code: `import { Bar, BarChart, ChartContainer, ChartLegend, ChartLegendContent, XAxis, YAxis } from "@dotrix/ui/components/chart";\n\n<ChartContainer config={config} className="h-60 w-full">\n  <BarChart data={data}>...</BarChart>\n</ChartContainer>`,
    render: () => (
      <ChartContainer config={CHART_CONFIG} style={{ width: "100%", maxWidth: 560, height: 240, margin: "0 auto" }}>
        <BarChart data={CHART_DATA}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="day" tickLine={false} axisLine={false} />
          <YAxis tickLine={false} axisLine={false} width={30} />
          <ChartTooltip content={<ChartTooltipContent />} />
          <ChartLegend content={<ChartLegendContent />} />
          <Bar dataKey="runs" fill="var(--color-runs)" radius={4} />
        </BarChart>
      </ChartContainer>
    ),
  },
  {
    id: "chat-bubble",
    section: "ai",
    name: "ChatBubble",
    importPath: "@dotrix/ui/components/chat/chat-bubble",
    summary: "Aligned conversation bubble primitive supporting grouped messages and reactions.",
    column: true,
    code: `import { ChatBubble, ChatBubbleReactions } from "@dotrix/ui/components/chat/chat-bubble";\n\n<ChatBubble align="start">Hello from Agent</ChatBubble>`,
    render: () => <ChatBubbleDemo />,
  },
  {
    id: "chat-collapsible-message",
    section: "ai",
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
    id: "chat-composer",
    section: "ai",
    name: "ChatComposer",
    importPath: "@dotrix/ui/components/prompt-input",
    summary: "Floating capsule composer with inline + action, model picker, circular send/stop control, and quiet status bar.",
    column: true,
    code: `import { PromptInput } from "@dotrix/ui/components/prompt-input";\nimport { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";\n\n<PromptInput value={value} onValueChange={setValue} above={<Suggestions ... />} start={<AddButton />} end={<ModelPicker />} footer={<StatusBar />} onSubmit={send} />`,
    render: () => <ChatComposerDemo />,
  },
  {
    id: "chat-conversation",
    section: "ai",
    name: "ChatConversation",
    importPath: "@dotrix/ui/components/chat/chat-conversation",
    summary: "Managed scrollable conversation viewport paired with useChatScroll and auto jump-to-latest button.",
    column: true,
    code: `import { ChatConversation } from "@dotrix/ui/components/chat/chat-conversation";\nimport { useChatScroll } from "@dotrix/ui/components/chat/hooks/use-chat-scroll";\n\n<ChatConversation scroll={scroll} label="Conversation" jumpLabel="Jump to latest">{messages}</ChatConversation>`,
    render: () => <ChatConversationDemo />,
  },
  {
    id: "chat-date-pill",
    section: "ai",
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
    section: "ai",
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
    section: "ai",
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
    section: "ai",
    name: "ChatJumpToLatestButton",
    importPath: "@dotrix/ui/components/chat/chat-jump-to-latest-button",
    summary: "Floating pill button shown when scrolled away from the newest messages.",
    code: `import { ChatJumpToLatestButton } from "@dotrix/ui/components/chat/chat-jump-to-latest-button";\n\n<ChatJumpToLatestButton onClick={scrollToBottom}>Jump to latest</ChatJumpToLatestButton>`,
    render: () => <ChatJumpToLatestButton onClick={() => undefined}>Jump to latest</ChatJumpToLatestButton>,
  },
  {
    id: "chat-loading-state",
    section: "ai",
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
    section: "ai",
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
    id: "chat-message-text",
    section: "ai",
    name: "ChatMessageText",
    importPath: "@dotrix/ui/components/chat/chat-message-text",
    summary: "Formatted chat text paragraph with inline @mention emphasis.",
    code: `import { ChatMessageText } from "@dotrix/ui/components/chat/chat-message-text";\n\n<ChatMessageText text="Hey @Agent, check PR #460 with @adeyemi" mentions={["Agent", "adeyemi"]} />`,
    render: () => <ChatMessageText text="Hey @Agent, verify the bundle numbers and ping @adeyemi before merging." mentions={["Agent", "adeyemi"]} />,
  },
  {
    id: "chat-reaction-chip",
    section: "ai",
    name: "ChatReactionChip",
    importPath: "@dotrix/ui/components/chat/chat-reaction-chip",
    summary: "Interactive emoji reaction counter chip attached below a message bubble.",
    code: `import { ChatReactionChip } from "@dotrix/ui/components/chat/chat-reaction-chip";\n\n<ChatReactionChip emoji="👍" count={3} selected={true} label="Thumbs up" onClick={toggle} />`,
    render: () => <ChatReactionChipDemo />,
  },
  {
    id: "chat-reaction-picker",
    section: "ai",
    name: "ChatReactionPicker",
    importPath: "@dotrix/ui/components/chat/chat-reaction-picker",
    summary: "Popover emoji selector triggered from a message toolbar.",
    code: `import { ChatReactionPicker } from "@dotrix/ui/components/chat/chat-reaction-picker";`,
    render: () => <ChatReactionPickerDemo />,
  },
  {
    id: "chat-reply-reference",
    section: "ai",
    name: "ChatReplyReference",
    importPath: "@dotrix/ui/components/chat/chat-reply-reference",
    summary: "Compact quoted-message header showing the author and snippet being replied to.",
    code: `import { ChatReplyReference } from "@dotrix/ui/components/chat/chat-reply-reference";\n\n<ChatReplyReference author="Agent" preview="PasswordInput moved into @dotrix/ui" />`,
    render: () => <ChatReplyReference author="Agent" preview="PasswordInput moved into @dotrix/ui" onClick={() => undefined} />,
  },
  {
    id: "chat-scroller",
    section: "ai",
    name: "ChatScroller",
    importPath: "@dotrix/ui/components/chat-scroller",
    summary: "Auto-following scroll container for streaming messages and build logs.",
    column: true,
    code: `import { ChatScroller } from "@dotrix/ui/components/chat-scroller";\n\n<ChatScroller className="h-44">{messages}</ChatScroller>`,
    render: () => (
      <ChatScroller
        className="mx-auto h-40 w-full max-w-md flex-none rounded-md border p-3"
        contentClassName="flex flex-col gap-2 text-sm text-muted-foreground"
      >
        <div>01 · Initialized workspace package @dotrix/ui</div>
        <div>02 · Built design tokens and FormField primitives</div>
        <div>03 · Trimmed Shiki highlighter from 33 to 14 grammars</div>
        <div>04 · Lazy-loaded Studio workspace shell</div>
        <div>05 · Verified 42 Vitest suites passed</div>
        <div>06 · Extracted workspace Diff, Files, and Terminal panes</div>
        <div>07 · Synced Toaster theme with document dark mode</div>
        <div>08 · Upgraded PromptInput capsule and quiet status bar</div>
        <div>09 · Checked knip and workspace boundaries cleanly</div>
        <div>10 · Ready for human review and merge</div>
      </ChatScroller>
    ),
  },
  {
    id: "chat-status-bar",
    section: "ai",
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
    id: "chat-thread",
    section: "ai",
    name: "ChatThread",
    importPath: "@dotrix/ui/components/chat/chat-conversation",
    summary: "End-to-end interactive conversation thread combining ChatConversation, Trace, Confirmation, and PromptInput.",
    column: true,
    code: `import { ChatConversation } from "@dotrix/ui/components/chat/chat-conversation";\nimport { ChatTranscriptReply } from "@dotrix/ui/components/chat/chat-transcript-reply";\nimport { PromptInput } from "@dotrix/ui/components/prompt-input";\n\n<ChatConversation scroll={scroll} label="Thread" jumpLabel="Jump to latest">...</ChatConversation>`,
    render: () => <ChatThreadDemo />,
  },
  {
    id: "chat-transcript-reply",
    section: "ai",
    name: "ChatTranscriptReply",
    importPath: "@dotrix/ui/components/chat/chat-transcript-reply",
    summary: "Full-width agent reply layout with trace steps above the bubble and action cards below.",
    column: true,
    code: `import { ChatTranscriptReply } from "@dotrix/ui/components/chat/chat-transcript-reply";\n\n<ChatTranscriptReply author="Agent" avatar={<AgentIcon size={24} />} beforeBody={<Trace>...</Trace>} body="Ready for review." />`,
    render: () => (
      <div style={{ width: "100%", maxWidth: 480, margin: "0 auto" }}>
        <ChatTranscriptReply
          author="Agent"
          avatar={<AgentIcon size={24} mood="idle" />}
          beforeBody={
            <Trace>
              <TraceLine>
                <TraceIcon>
                  <CheckIcon />
                </TraceIcon>
                <TraceTitle>Ran typecheck &amp; 42 test suites</TraceTitle>
                <TraceDescription>2.9s</TraceDescription>
              </TraceLine>
            </Trace>
          }
          body="All checks passed and PR #460 is ready to review."
        >
          <Badge variant="outline">252 tests passed</Badge>
        </ChatTranscriptReply>
      </div>
    ),
  },
  {
    id: "chat-typing-indicator",
    section: "ai",
    name: "ChatTypingIndicator",
    importPath: "@dotrix/ui/components/chat/chat-typing-indicator",
    summary: "Animated thinking/typing status bubble honoring prefers-reduced-motion.",
    code: `import { ChatTypingIndicator } from "@dotrix/ui/components/chat/chat-typing-indicator";\n\n<ChatTypingIndicator label="Agent is thinking..." visible />`,
    render: () => <ChatTypingIndicator label="Agent is thinking..." visible />,
  },
  {
    id: "chat-unread-divider",
    section: "ai",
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
    section: "components",
    name: "Checkbox",
    importPath: "@dotrix/ui/components/checkbox",
    summary: "Accessible checkbox primitive powered by @ui-sdk/react.",
    code: `import { Checkbox } from "@dotrix/ui/components/checkbox";\n\n<Checkbox checked={accepted} onCheckedChange={setAccepted} />`,
    render: () => <CheckboxDemo />,
  },
  {
    id: "code-block",
    section: "components",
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
    section: "components",
    name: "Collapsible",
    importPath: "@dotrix/ui/components/collapsible",
    summary: "Expandable/collapsible disclosure section built on @ui-sdk/react.",
    code: `import { Collapsible, CollapsibleTrigger, CollapsibleContent } from "@dotrix/ui/components/collapsible";`,
    render: () => <CollapsibleDemo />,
  },
  {
    id: "confirm-dialog",
    section: "components",
    name: "ConfirmDialog",
    importPath: "@dotrix/ui/components/confirm-dialog",
    summary: "Opaque modal dialog for explicit user confirmations before destructive or gated actions.",
    code: `import { ConfirmDialog } from "@dotrix/ui/components/confirm-dialog";\n\n<ConfirmDialog open={open} onOpenChange={setOpen} title="Accept Terms & Privacy" onConfirm={submit} />`,
    render: () => <ConfirmDialogDemo />,
  },
  {
    id: "confirmation",
    section: "ai",
    name: "Confirmation",
    importPath: "@dotrix/ui/components/ai-elements/confirmation",
    summary: "Inline approval card (Approve / Deny) for tool calls and repository changes.",
    code: `import { Confirmation } from "@dotrix/ui/components/ai-elements/confirmation";\n\n<Confirmation title="Run migration?" onApprove={approve} onDeny={deny} />`,
    render: () => <ConfirmationDemo />,
  },
  {
    id: "dialog",
    section: "components",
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
            <DialogClose asChild>
              <Button variant="contrast">Done</Button>
            </DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    ),
  },
  {
    id: "divider",
    section: "components",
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
    id: "file-explorer",
    section: "workspace",
    name: "FileExplorer",
    importPath: "@dotrix/ui/components/file-explorer",
    summary: "Two-pane repository explorer with collapsible directory tree, changed-file filter, breadcrumbs, and syntax-highlighted viewer.",
    column: true,
    code: `import { FileExplorer } from "@dotrix/ui/components/file-explorer";\n\n<FileExplorer files={files} refLabel="main" />`,
    render: () => <FileExplorerDemo />,
  },
  {
    id: "form-alert",
    section: "components",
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
    section: "components",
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
    section: "components",
    name: "HoverCard",
    importPath: "@dotrix/ui/components/hover-card",
    summary: "Lightweight preview popover triggered on hover or focus.",
    code: `import { HoverCard, HoverCardTrigger, HoverCardContent } from "@dotrix/ui/components/hover-card";`,
    render: () => (
      <HoverCard>
        <HoverCardTrigger asChild>
          <Button variant="link">@dotrix/ui</Button>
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
    section: "components",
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
    section: "components",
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
    section: "components",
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
    section: "components",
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
    section: "components",
    name: "Pagination",
    importPath: "@dotrix/ui/components/pagination",
    summary: "Client-side page navigation controls with tabular page numbers.",
    code: `import { Pagination, PaginationContent, PaginationItem, PaginationButton } from "@dotrix/ui/components/pagination";`,
    render: () => <PaginationDemo />,
  },
  {
    id: "password-input",
    section: "components",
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
    section: "ai",
    name: "PromptInput",
    importPath: "@dotrix/ui/components/prompt-input",
    summary: "Auto-resizing agent message composer with Send/Stop state transitions.",
    column: true,
    code: `import { PromptInput } from "@dotrix/ui/components/prompt-input";\n\n<PromptInput value={text} onValueChange={setText} onSubmit={send} status="ready" />`,
    render: () => <PromptInputDemo />,
  },
  {
    id: "review-panel",
    section: "workspace",
    name: "ReviewPanel",
    importPath: "@dotrix/ui/components/review-panel",
    summary: "Structured code-review panel with Summary, Findings, severity pills, clickable file refs, and Evidence tabs.",
    column: true,
    code: `import { ReviewPanel } from "@dotrix/ui/components/review-panel";\n\n<ReviewPanel summary={summary} findings={findings} evidence={evidence} />`,
    render: () => <ReviewPanelDemo />,
  },
  {
    id: "select-field",
    section: "components",
    name: "SelectField",
    importPath: "@dotrix/ui/components/select",
    summary: "Keyboard-accessible dropdown select powered by @ui-sdk/react.",
    code: `import { SelectField } from "@dotrix/ui/components/select";\n\n<SelectField value={val} onValueChange={setVal} options={options} />`,
    render: () => <SelectDemo />,
  },
  {
    id: "selection-input",
    section: "components",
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
    section: "components",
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
    section: "components",
    name: "SubmitButton",
    importPath: "@dotrix/ui/components/form-field",
    summary: "Submit button that disables automatically and renders a spinner while pending.",
    code: `import { SubmitButton } from "@dotrix/ui/components/form-field";\n\n<SubmitButton pending={saving} variant="contrast">Save</SubmitButton>`,
    render: () => <SubmitButtonDemo />,
  },
  {
    id: "suggestions",
    section: "ai",
    name: "Suggestions",
    importPath: "@dotrix/ui/components/ai-elements/suggestion",
    summary: "Quick-start prompt chips displayed above an empty or idle composer.",
    column: true,
    code: `import { Suggestions } from "@dotrix/ui/components/ai-elements/suggestion";\n\n<Suggestions items={["Audit accessibility", "Add tests"]} onSelect={send} />`,
    render: () => <SuggestionsDemo />,
  },
  {
    id: "table",
    section: "components",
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
    section: "components",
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
    id: "terminal-view",
    section: "workspace",
    name: "TerminalView",
    importPath: "@dotrix/ui/components/terminal-view",
    summary: "Interactive workspace directory shell for running code and git commands directly with inline prompt and history.",
    column: true,
    code: `import { TerminalView } from "@dotrix/ui/components/terminal-view";\n\n<TerminalView cwd="~/dotrix" branch="staging" entries={commands} onRunCommand={runCmd} onClear={clear} />`,
    render: () => <TerminalViewDemo />,
  },
  {
    id: "textarea",
    section: "components",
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
    section: "components",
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
    section: "components",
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
    section: "ai",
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
  {
    id: "turn-plan",
    section: "workspace",
    name: "TurnPlan",
    importPath: "@dotrix/ui/components/turn-plan",
    summary: "Collapsible Agent execution checklist with live progress across pending, active, completed, and failed steps.",
    column: true,
    code: `import { TurnPlan } from "@dotrix/ui/components/turn-plan";\n\n<TurnPlan steps={steps} running />`,
    render: () => <TurnPlanDemo />,
  },
  {
    id: "workspace-pane-tabs",
    section: "workspace",
    name: "WorkspacePaneTabs",
    importPath: "@dotrix/ui/components/workspace-pane-tabs",
    summary: "Multi-pane tab bar and + Open a pane chooser uniting Changes, Files, Terminal, Review, and Browser panes.",
    column: true,
    code: `import { WorkspacePaneTabs } from "@dotrix/ui/components/workspace-pane-tabs";\n\n<WorkspacePaneTabs items={panes} openIds={open} activeId={active} onSelect={setActive} onClose={close} onAdd={add}>...</WorkspacePaneTabs>`,
    render: () => <WorkspacePaneTabsDemo />,
  },
];

export const COMPONENT_CATALOG: ComponentDoc[] = [...BASE_CATALOG, ...AI_EXTRA_DOCS, ...WORKSPACE_EXTRA_DOCS, ...APP_EXTRA_DOCS].sort((a, b) =>
  a.name.localeCompare(b.name),
);
