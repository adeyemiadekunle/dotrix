import { ActionButton } from "@dotrix/ui/components/action-button";
import { ChatLoadingState } from "@dotrix/ui/components/chat/chat-states";

import { go } from "../../core/nav";
import { SessionHeader } from "./SessionHeader";

export const Pending = ({
  text,
  loading = false,
  onRetry,
  inbox = false,
  back = ["Back to conversations", () => go("chat", {}, { search: "" })],
}: {
  text: string;
  loading?: boolean;
  onRetry?: () => void;
  inbox?: boolean;
  back?: [string, () => void];
}) => (
  <>
    <SessionHeader />
    {loading ? (
      <div className="chat-scroll">
        <div className="chat-col">
          <p className="muted" aria-hidden="true">
            {text}
          </p>
          <ChatLoadingState label={text} />
        </div>
      </div>
    ) : (
      <div className="chat-scroll" style={{ display: "flex" }}>
        <div className="chat-pending">
          <span>{text}</span>
          {onRetry && (
            <ActionButton className="btn btn-secondary btn-sm" onClick={onRetry}>
              Try again
            </ActionButton>
          )}
          {inbox && (
            <ActionButton className="btn btn-secondary btn-sm" onClick={() => go("inbox", {}, { search: "tab=needs" })}>
              Open Inbox
            </ActionButton>
          )}
          <ActionButton className="btn btn-ghost btn-sm" onClick={back[1]}>
            {back[0]}
          </ActionButton>
        </div>
      </div>
    )}
  </>
);
