import { ActionButton } from "@dotrix/ui/components/action-button";

import { modelName, providerName } from "@/lib/agent";
import type { CodingSession } from "@/lib/coding";
import { openPop } from "../../../core/actions";
import type { DesktopRunner } from "../../../core/desktop";
import { Ic } from "../../../core/icons";
import { go } from "../../../core/nav";
import { ago } from "../../../core/utils";
import { DesignButton, InlineCode, Pick } from "../../../shared/conversation";
import type { ModelEffort } from "./CodingCommands";

const ms = (at: string | null | undefined) => (at ? new Date(at).getTime() : Date.now());

/** Somewhere in Codes: a session (`session=ID`), a new one (`new=1&issue=KEY`), or the list. */
export function openCoding(search: string) {
  go("codes", {}, { search });
}

export const STATUS: Record<CodingSession["status"], [string, string]> = {
  awaiting_approval: ["Waiting for approval", "amber"],
  queued: ["Queued", ""],
  running: ["Working", "accent"],
  changes_ready: ["Changes ready", "amber"],
  pr_opened: ["PR opened", "green"],
  draft_ready: ["Draft ready", "green"],
  no_changes: ["No changes", ""],
  failed: ["Failed", "red"],
  recovery_required: ["Needs recovery", "amber"],
  stopped: ["Stopped", ""],
  rejected: ["Rejected", "red"],
};

export const BUSY: CodingSession["status"][] = ["awaiting_approval", "queued", "running", "recovery_required", "changes_ready"];

export function SessionRow({ cs, on, onPick }: { cs: CodingSession; on: boolean; onPick: () => void }) {
  const [label0, c] = STATUS[cs.status];
  const label = cs.location === "local" && cs.status === "queued" ? "Waiting for your computer" : label0;
  const title = cs.title ?? cs.issue_title;
  return (
    <div className={`cs-row ${on ? "on" : ""}`}>
      <button
        className={`sitem ${on ? "on" : ""}`}
        aria-label={`${cs.issue_key} ${title} · ${label}`}
        title={title}
        onClick={() => {
          onPick();
          openCoding(`session=${cs.session_id}`);
        }}
      >
        <span className="cs-row-copy">
          <span className="cs-row-title">
            {cs.pinned && <Ic n="pin" s={12} cls="cs-pin" />}
            {cs.thread_id && (
              <span className="faint" aria-label="Started from a conversation">
                <Ic n="message-square" s={12} />
              </span>
            )}
            {title}
          </span>
          <span className="cs-row-foot">
            <span className="cs-row-meta">
              {cs.issue_key && <span className="mono">{cs.issue_key} ·</span>}
              <span>{ago(ms(cs.updated_at))}</span>
              {cs.pr_number && <span>· PR #{cs.pr_number}</span>}
            </span>
            <span className={`badge ${c}`}>{label}</span>
          </span>
        </span>
      </button>
      <ActionButton
        className="ibtn ibtn-xs cs-more"
        onClick={(e) => openPop(e.currentTarget, "session", { id: cs.session_id, session: cs })}
        aria-label={`More for ${cs.issue_key || title}`}
        aria-haspopup="menu"
      >
        <Ic n="ellipsis" s={14} />
      </ActionButton>
    </div>
  );
}

/** Where a new session codes, as Claude Code's environment menu: this computer (its folder for the
 *  project, or a computer running `dotrix runner`), the cloud sandbox, and, in the desktop app, a folder to
 *  add. */
export function WhereItCodes({
  location,
  setWhere,
  cloudReady,
  cloudWhy,
  localReady,
  localName,
  localWhy,
  folder,
  canAdd,
  adding,
  onAdd,
  onClose,
}: {
  location: "cloud" | "local";
  setWhere: (where: "cloud" | "local") => void;
  cloudReady: boolean;
  cloudWhy?: string | null;
  localReady: boolean;
  localName?: string | null;
  localWhy?: string | null;
  folder?: DesktopRunner;
  canAdd: boolean;
  adding: boolean;
  onAdd: () => void;
  onClose: () => void;
}) {
  const folderName = folder ? folder.folder.split(/[\\/]/).filter(Boolean).pop() : null;
  const localLabel = folderName ?? localName ?? "Your computer";
  const starting = adding || folder?.state === "starting";
  const choose = (where: "cloud" | "local") => {
    setWhere(where);
    onClose();
  };
  return (
    <div className="composer-environment-options" role="group" aria-label="Where it codes">
      <span className="composer-menu-heading">Environment</span>
      {localReady || folder ? (
        <DesignButton
          label={
            <>
              <span>{localReady ? localLabel : `${localLabel} (${starting ? "Starting…" : folder?.state === "failed" ? "Stopped" : "Not ready"})`}</span>
              {location === "local" && <Ic n="check" s={14} cls="composer-menu-check" />}
            </>
          }
          variant="ghost"
          className="composer-menu-option"
          icon={<Ic n="laptop" s={15} />}
          aria-pressed={location === "local"}
          isDisabled={!localReady}
          data-tip={folder?.folder ?? localWhy ?? undefined}
          onClick={() => choose("local")}
        />
      ) : (
        !canAdd && (
          <span className="composer-menu-note" title={localWhy ?? undefined}>
            Run <InlineCode>dotrix runner</InlineCode> in your checkout, or use the desktop app
          </span>
        )
      )}
      {canAdd && (
        <DesignButton
          label={folder ? (folder.state === "failed" ? "Choose the folder again" : "Choose another folder") : "Add a folder"}
          variant="ghost"
          className="composer-menu-option"
          icon={<Ic n="folder-plus" s={15} />}
          isDisabled={starting}
          onClick={() => {
            onAdd();
            choose("local");
          }}
        />
      )}
      <DesignButton
        label={
          <>
            <span>Cloud sandbox</span>
            {location === "cloud" && <Ic n="check" s={14} cls="composer-menu-check" />}
          </>
        }
        variant="ghost"
        className="composer-menu-option"
        icon={<Ic n="cloud" s={15} />}
        aria-pressed={location === "cloud"}
        data-tip={cloudReady ? "In a sandbox on the platform" : (cloudWhy ?? undefined)}
        onClick={() => choose("cloud")}
      />
    </div>
  );
}

export const SAMPLE_COMPOSER_MODELS = ["openai:gpt-5.4", "anthropic:claude-sonnet-5-5"];
const LEVEL = (name: string, label: string) => ({ name, label });
/** The sample models' effort levels, as their providers document them (a real workspace reads them from the provider). */
export const SAMPLE_EFFORTS: Record<string, ModelEffort> = {
  "openai:gpt-5.4": { levels: [LEVEL("low", "Low"), LEVEL("medium", "Medium"), LEVEL("high", "High"), LEVEL("xhigh", "Extra high")], default: "medium" },
  "anthropic:claude-sonnet-5-5": {
    levels: [LEVEL("low", "Low"), LEVEL("medium", "Medium"), LEVEL("high", "High"), LEVEL("xhigh", "Extra high"), LEVEL("max", "Max")],
    default: "high",
  },
};

/** New sessions choose a model; existing sessions keep the model admitted for their run. */
export function ComposerModel({
  model,
  models,
  onChange,
  empty = "No models connected",
}: {
  model?: string | null;
  models?: [string, string][];
  onChange?: (model: string) => void;
  empty?: string;
}) {
  return (
    <span className="cmp-model composer-model">
      {onChange && models?.length ? (
        <Pick plain variant="ghost" value={model ?? ""} onChange={onChange} options={models} label="Model" groupOf={providerName} />
      ) : (
        <DesignButton label={model ? modelName(model) : empty} aria-label="Model" variant="ghost" size="sm" className="cmp-model-static" isDisabled />
      )}
    </span>
  );
}
