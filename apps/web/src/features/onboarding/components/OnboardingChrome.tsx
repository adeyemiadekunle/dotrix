import { AgentIcon } from "@dotrix/ui/components/brand";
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
  if (step === "project") {
    const items = [
      { id: `${k}-1`, title: "Define the first milestone", status: "active" },
      { id: `${k}-2`, title: "Draft the requirements", status: "queued" },
      { id: `${k}-3`, title: "Set up the repository", status: "queued" },
    ] as const;
    return (
      <div className="onb2-pv-window">
        <div className="onb2-pv-bar">
          <span className="onb2-pv-lights">
            <i />
            <i />
            <i />
          </span>
          <span className="onb2-pv-pill mono">{k}</span>
          <AgentIcon size={20} mood="thinking" />
        </div>
        <div className="onb2-pv-list">
          {items.map((item) => (
            <div key={item.id} className={`onb2-pv-card onb2-pv-row${item.status === "active" ? " is-active" : ""}`}>
              <span className={`onb2-pv-dot ${item.status}`} />
              <span className="mono onb2-pv-key">{item.id}</span>
              <span className="onb2-pv-label">{item.title}</span>
            </div>
          ))}
        </div>
      </div>
    );
  }
  if (step === "github") {
    return (
      <div className="onb2-pv-window">
        <div className="onb2-pv-bar">
          <span className="onb2-pv-lights">
            <i />
            <i />
            <i />
          </span>
          <span className="onb2-pv-pill mono">PR #1</span>
          <AgentIcon size={20} mood="working" />
        </div>
        <div className="onb2-pv-list">
          <div className="onb2-pv-card onb2-pv-row is-active">
            <Ic n="github" s={16} />
            <span className="mono onb2-pv-label">dotrix/{k.toLowerCase()}-1</span>
          </div>
          <div className="onb2-pv-card onb2-pv-row">
            <Ic n="code" s={16} />
            <span className="mono onb2-pv-label">
              <em className="onb2-pv-add">+42</em> <em className="onb2-pv-del">−7</em>
            </span>
            <span className="onb2-pv-badge">Checks passed</span>
          </div>
          <div className="onb2-pv-card onb2-pv-row">
            <Ic n="check" s={16} />
            <span className="onb2-pv-label">{oneAgent ? "Reviewed by Agent" : "Reviewed by Juno"}</span>
          </div>
        </div>
      </div>
    );
  }
  const nav = [
    ["home", "Home", false],
    ["inbox", "Inbox", false],
    ["chat", "Chat", true],
    ["code", "Code", false],
    ["folder", "Projects", false],
  ] as const;
  return (
    <div className="onb2-pv-window onb2-pv-shell">
      <div className="onb2-pv-bar">
        <span className="onb2-pv-lights">
          <i />
          <i />
          <i />
        </span>
        <span className="onb2-pv-pill">Workspace</span>
        <AgentIcon size={20} mood="idle" />
      </div>
      <div className="onb2-pv-body">
        <div className="onb2-pv-nav">
          {nav.map(([icon, label, active]) => (
            <div key={label} className={`onb2-pv-nav-item onb2-pv-row${active ? " is-active" : ""}`}>
              <Ic n={icon} s={15} />
              <span>{label}</span>
            </div>
          ))}
        </div>
        <div className="onb2-pv-stage">
          <div className="onb2-pv-hero onb2-pv-row">
            <AgentIcon size={34} mood="working" />
            <div className="onb2-pv-hero-text">
              <strong>Agent</strong>
              <span>Ready to plan &amp; ship</span>
            </div>
          </div>
          <div className="onb2-pv-composer onb2-pv-row">
            <span className="onb2-pv-plus">+</span>
            <span className="onb2-pv-placeholder">Ask Agent to build…</span>
            <span className="onb2-pv-send">
              <Ic n="arrow-up" s={13} />
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
