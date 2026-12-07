import { useState, type ReactNode } from "react";
import { CheckIcon, CopyIcon, RotateCcwIcon } from "lucide-react";

import { Button } from "@dotrix/ui/components/button";

export function Playground({
  children,
  code,
  column = false,
  controls,
  onReset,
}: {
  children: ReactNode;
  code: string;
  column?: boolean;
  controls?: ReactNode;
  onReset?: () => void;
}) {
  const [tab, setTab] = useState<"preview" | "code">("preview");
  const [copied, setCopied] = useState(false);

  const copy = () => {
    void navigator.clipboard?.writeText(code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="ds-play">
      <div className="ds-play-bar">
        <div className="ds-play-tabs" role="tablist">
          <button type="button" role="tab" className="ds-play-tab" aria-selected={tab === "preview"} onClick={() => setTab("preview")}>
            Preview
          </button>
          <button type="button" role="tab" className="ds-play-tab" aria-selected={tab === "code"} onClick={() => setTab("code")}>
            Code
          </button>
        </div>
        <div style={{ display: "flex", gap: 6 }}>
          {tab === "preview" && onReset && (
            <Button variant="ghost" size="sm" onClick={onReset}>
              <RotateCcwIcon size={13} /> Reset
            </Button>
          )}
          {tab === "code" && (
            <Button variant="ghost" size="sm" onClick={copy}>
              {copied ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
              {copied ? "Copied" : "Copy JSX"}
            </Button>
          )}
        </div>
      </div>

      {tab === "preview" ? (
        <>
          <div className={`ds-stage ${column ? "ds-stage-col" : ""}`}>{children}</div>
          {controls}
        </>
      ) : (
        <pre className="ds-code-block">{code}</pre>
      )}
    </div>
  );
}
