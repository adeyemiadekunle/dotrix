import type { ReactNode } from "react";

import { Ic } from "../../../core/icons";
import { PROJECT_STARTS } from "../../../core/projectSetup";
import { AGENTS, CODING_AGENT } from "../../../core/team";
import { Face } from "../../../ui/face";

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

const TEAM = [...AGENTS.filter((agent) => agent.builtIn).slice(0, 6), { ...CODING_AGENT, role: "Coding" }];

function Preview({ step, projectKey }: { step: Step; projectKey: string }) {
  const k = projectKey || "APP";
  if (step === "start")
    return (
      <div className="onb2-pv">
        {PROJECT_STARTS.map((item) => (
          <div key={item.id} className="onb2-pv-row">
            <Ic n={item.icon} s={22} />
            <span>{item.label}</span>
          </div>
        ))}
      </div>
    );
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
          <span>Reviewed by Juno</span>
        </div>
      </div>
    );
  if (step === "model" || step === "ready")
    return (
      <div className="onb2-pv">
        {TEAM.map((agent) => (
          <div key={agent.name} className="onb2-pv-row">
            <Face c={agent.c} size={30} />
            <span>{agent.name}</span>
            <span className="onb2-pv-role">{agent.role}</span>
          </div>
        ))}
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
