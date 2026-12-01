/** Read-receipt status shown under a user's prompt in Chat and Code. */

export interface PromptReceipt {
  label: string;
  read: boolean;
}

const CODE_UNREAD_LABELS: Record<string, string> = {
  awaiting_approval: "Waiting for approval",
  queued: "Queued for Kai",
};

/** Compute the agent read-receipt badge for a Chat run's user prompt. */
export function chatPromptReceipt(status: string | undefined, agentName: string): PromptReceipt | null {
  if (!status) return null;
  if (status === "queued") return { label: `Queued for ${agentName}`, read: false };
  return { label: `Read by ${agentName}`, read: true };
}

/** Compute the agent read-receipt badge for a Code turn's user prompt. */
export function codePromptReceipt(status: string | undefined, kaiName = "Kai"): PromptReceipt | null {
  if (!status || status === "rejected") return null;
  if (status in CODE_UNREAD_LABELS) {
    return {
      label: status === "queued" ? `Queued for ${kaiName}` : CODE_UNREAD_LABELS[status]!,
      read: false,
    };
  }
  return { label: `Read by ${kaiName}`, read: true };
}
