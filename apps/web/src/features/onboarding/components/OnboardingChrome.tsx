import type { ReactNode } from "react";

import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";
import type { Step } from "../types";

export function Head({ title, sub }: { title: string; sub?: string }) {
  return (
    <header className="onb2-head">
      <h1>{title}</h1>
      {sub && <p>{sub}</p>}
    </header>
  );
}

/** The two columns: the step, its progress dots under it, and a quiet preview of what it sets up. */
export function Frame({
  children,
  dots,
  art,
  projectKey = "",
  center = false,
}: {
  children: ReactNode;
  dots?: ReactNode;
  art: Step;
  projectKey?: string;
  center?: boolean;
}) {
  return (
    <div className="onb2">
      <div className="onb2-main">
        <div className={`onb2-col ${center ? "center" : ""}`}>{children}</div>
        {dots}
      </div>
      <div className="onb2-art" aria-hidden>
        <Preview key={art} step={art} projectKey={projectKey} />
      </div>
    </div>
  );
}

function Preview({ step, projectKey }: { step: Step; projectKey: string }) {
  const oneAgent = useOneAgentAcp();
  const k = projectKey || "APP";
  if (step === "project")
    return (
      <div className="onb2-pv">
        {["Define the first milestone", "Draft the requirements", "Set up the repository"].map((title, index) => (
          <div key={title} className="onb2-pv-row">
            <span className="mono onb2-pv-key">
              {k}-{index + 1}
            </span>
            <span>{title}</span>
          </div>
        ))}
      </div>
    );
  if (step === "github")
    return (
      <div className="onb2-pv mono">
        <div className="onb2-pv-row">
          <Ic n="github" s={22} />
          <span>dotrix/{k.toLowerCase()}-1</span>
        </div>
        <div className="onb2-pv-row">
          <Ic n="code" s={22} />
          <span>+42 −7 · checks passed</span>
        </div>
        <div className="onb2-pv-row">
          <Ic n="check" s={22} />
          <span>{oneAgent ? "Reviewed by Agent" : "Reviewed by Juno"}</span>
        </div>
      </div>
    );
  return (
    <div className="onb2-pv">
      {(
        [
          ["home", "Home"],
          ["inbox", "Inbox"],
          ["chat", "Chat"],
          ["code", "Code"],
          ["folder", "Projects"],
        ] as const
      ).map(([icon, label]) => (
        <div key={label} className="onb2-pv-row">
          <Ic n={icon} s={22} />
          <span>{label}</span>
        </div>
      ))}
    </div>
  );
}
