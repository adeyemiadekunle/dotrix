/** Read-receipt status shown under a user's prompt in Chat and Code. */

export interface PromptReceipt {
  label: string;
  read: boolean;
}

const CODE_UNREAD_LABELS: Record<string, string> = {
  awaiting_approval: "Waiting for approval",
  queued: "Queued for Kai",
};

const CHAT_TERMINAL_NEEDS_EVIDENCE = new Set(["failed", "cancelled", "blocked"]);
const CODE_TERMINAL_NEEDS_EVIDENCE = new Set(["stopped", "failed", "recovery_required"]);

/** Compute the agent read-receipt badge for a Chat run's user prompt. */
export function chatPromptReceipt(status: string | undefined, agentName: string, { started = true }: { started?: boolean } = {}): PromptReceipt | null {
  if (!status) return null;
  if (status === "queued") return { label: `Queued for ${agentName}`, read: false };
  if (CHAT_TERMINAL_NEEDS_EVIDENCE.has(status) && !started) return null;
  return { label: `Read by ${agentName}`, read: true };
}

/** Compute the agent read-receipt badge for a Code turn's user prompt. */
export function codePromptReceipt(status: string | undefined, kaiName = "Kai", { started = true }: { started?: boolean } = {}): PromptReceipt | null {
  if (!status || status === "rejected") return null;
  if (status in CODE_UNREAD_LABELS) {
    return {
      label: status === "queued" ? `Queued for ${kaiName}` : CODE_UNREAD_LABELS[status]!,
      read: false,
    };
  }
  if (CODE_TERMINAL_NEEDS_EVIDENCE.has(status) && !started) return null;
  return { label: `Read by ${kaiName}`, read: true };
}
