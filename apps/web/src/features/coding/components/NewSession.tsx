import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { APPROVAL_MODES, modelName, useModels, type ApprovalMode } from "@/lib/agent";
import { useCodingAvailability, useStartCoding } from "@/lib/coding";
import { allowed, approvalModes, canManageIssues, defaultApproval } from "../../../core/can";
import { desktop, useDesktopRunners } from "../../../core/desktop";
import { Ic } from "../../../core/icons";
import { newProject } from "../../../core/more";
import { CODING_AGENT } from "../../../core/team";
import { skillRegistry, useApi } from "../../../data/account";
import { useProjects } from "../../../data/lists";
import { isLive, live } from "../../../data/live";
import { D, canSee, proj } from "../../../data/store";
import { useAllTasks } from "../../../data/tasks";
import { ChoiceCard, type Choice } from "../../../features/chat";
import { ApprovalPick, ChatComposer, CodingOptions, DesignButton } from "../../../shared/conversation";
import { Face } from "../../../ui/face";
import { toast } from "../../../ui/toast";
import {
  CommandMenu,
  EffortPick,
  SLASH_COMMANDS,
  WorkerChip,
  codingSlashSkills,
  matchingCommands,
  typedTrigger,
  withoutTrigger,
  type WorkerName,
} from "./CodingCommands";
import { modeName } from "./SessionDetails";
import { ComposerModel, SAMPLE_COMPOSER_MODELS, SAMPLE_EFFORTS, WhereItCodes, openCoding } from "./SessionShared";

export function NewSession({ issue0 }: { issue0: string | null }) {
  // Members can start Codes from tasks assigned to them. Owners and Admins can use the project board.
  const projects = useProjects().items.filter((p) => canSee(p) && p.status !== "complete");
  const ps = new Set(projects.map((p) => p.id));
  const [projectId, setProjectId] = useState("");
  const [branch, setBranch] = useState("");
  const { tasks } = useAllTasks();
  const mine = tasks.filter((t) => ps.has(t.project) && t.status !== "done" && t.type !== "epic" && (canManageIssues() || t.assignee === D().me));
  // A real workspace's tasks are known by key; the sample's by id.
  const [tid, setTid] = useState(issue0 ? (isLive() ? issue0 : (tasks.find((t) => t.key === issue0)?.id ?? "")) : "");
  const [note, setNote] = useState("");
  const [codingMode, setCodingMode] = useState<"plan" | "build">("build");
  const [menu, setMenu] = useState<string | null>(null);
  const [menuBtn, setMenuBtn] = useState(false);
  const [hl, setHl] = useState(0);
  // "/" in the message box: one of Kai's workers to start the turn with, or "/issue" to link an issue.
  const [cmd, setCmd] = useState<string | null>(null);
  const [helper, setHelper] = useState<WorkerName | null>(null);
  const [chosenEffort, setEffort] = useState<string | null>(null);
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!note) {
      el.style.height = "";
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [note]);
  const t = mine.find((issue) => issue.id === tid);
  const ws = live.ws?.id;
  const liveSession = isLive();
  const project = projects.find((item) => item.id === projectId);
  const pid = t?.project ?? (liveSession && project?.repo ? project.id : "");
  const scope = useMemo(() => (ws && pid ? { workspaceId: ws, projectId: pid } : undefined), [ws, pid]);
  const avail = useCodingAvailability(scope).data;
  const workspaceModels = useModels(liveSession ? ws : undefined).data;
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  // On the platform, or on your own computer when one of yours runs `dotrix runner` for this project.
  const [where, setWhere] = useState<"cloud" | "local" | null>(null);
  const location = where ?? (avail && !avail.available && avail.local_available ? "local" : "cloud");
  // Kai codes on the model you pick here, your default model to start with. The engine that runs it follows from
  // the model (your preferred engine in Account → Your models, else the model's provider's own); on your own
  // computer, the tool signed in there decides.
  // The sample models demonstrate the control. A live project still supplies its coding allowlist.
  const draftModels = liveSession ? (workspaceModels ?? []).filter((item) => item.source === "personal").map((item) => item.id) : SAMPLE_COMPOSER_MODELS;
  const models = location === "cloud" ? (avail?.models ?? draftModels) : [];
  const model = location === "cloud" ? ((chosenModel && models.includes(chosenModel) ? chosenModel : avail?.default_model) ?? models[0] ?? null) : null;
  const ready = liveSession && (location === "local" ? avail?.local_available && (avail.local_tools ?? []).length > 0 : avail?.available && !!model);
  // How hard the model thinks: its own levels (from its provider), Default to start; none for a model without levels.
  const effortLevels = model ? (liveSession ? avail?.efforts?.[model] : SAMPLE_EFFORTS[model]) : undefined;
  const effort = chosenEffort && effortLevels?.levels.some((l) => l.name === chosenEffort) ? chosenEffort : null;
  const registry = useApi(skillRegistry, [live.ws?.id]).data;
  const enabledSkills = useMemo(() => codingSlashSkills(registry?.items), [registry]);
  const commands = cmd === null ? [] : matchingCommands(cmd, { noCommands: codingMode === "plan", skills: enabledSkills });
  useEffect(() => {
    if (codingMode === "plan" && helper && SLASH_COMMANDS.find((c) => c.worker === helper)?.commands) setHelper(null);
  }, [codingMode, helper]);
  // In the desktop app, a folder of this computer's picked here starts its runner (core/desktop.ts).
  const here = desktop();
  const runners = useDesktopRunners();
  const slug = live.slug;
  const pkey = pid ? proj(pid)?.key : undefined;
  const hereRunner = runners.find((r) => r.workspace === slug && r.projectKey === pkey);
  const [adding, setAdding] = useState(false);
  const qc = useQueryClient();
  const hereState = runners.map((r) => `${r.projectKey}:${r.state}`).join();
  useEffect(() => {
    if (pid) void qc.invalidateQueries({ queryKey: ["coding", pid] }); // a runner registered or stopped
  }, [hereState, pid, qc]);
  const codeHere = () => {
    if (!here || !slug || !pkey) return;
    setAdding(true);
    here.runners
      .add(slug, pkey)
      .catch((e: unknown) => toast(e instanceof Error ? e.message : "This computer's runner didn't start", { kind: "err" }))
      .finally(() => setAdding(false));
  };
  // How much goes through without waiting, as in Chat: your default to start, among the modes you may use.
  const approvals = APPROVAL_MODES.filter(([v]) => approvalModes().includes(v));
  const [approval, setApproval] = useState<ApprovalMode>(defaultApproval());
  const start = useStartCoding(scope, t?.key ?? "", approval, location, null, model, codingMode, location === "cloud" ? effort : null);
  // The issue list opens two ways: typing "@" or "/" (menu is the query) or the Issue button (menuBtn); the button never touches the note.
  const menuOpen = menu !== null || menuBtn;
  const found = !menuOpen ? [] : mine.filter((x) => `${x.key} ${x.title}`.toLowerCase().includes((menu ?? "").toLowerCase())).slice(0, 8);
  const go_ = () => {
    if (!pid || (!t && !note.trim()) || !ready || start.isPending) return;
    start.mutateAsync({ note: note.trim() || null, baseBranch: branch.trim(), helper }).then(
      (run) => openCoding(`session=${run.session_id}`),
      () => {},
    );
  };
  const onText = (el: HTMLTextAreaElement) => {
    setNote(el.value);
    const typed = typedTrigger(el.value.slice(0, el.selectionStart));
    setMenu(typed?.kind === "issue" ? typed.query : null);
    setCmd(typed?.kind === "command" ? typed.query : null);
    setMenuBtn(false);
    setHl(0);
  };
  const pick = (id: string) => {
    setTid(id);
    if (menu !== null) setNote(withoutTrigger(note));
    setMenu(null);
    setMenuBtn(false);
    ref.current?.focus();
  };
  const runCommand = (name: string) => {
    const cleaned = withoutTrigger(note);
    setCmd(null);
    setHl(0);
    const chosen = SLASH_COMMANDS.find((c) => c.cmd === name);
    if (chosen?.worker) {
      setNote(cleaned);
      setHelper(chosen.worker);
    } else if (chosen?.cmd === "issue") {
      setNote(cleaned);
      setMenuBtn(true); // /issue: the issue list, as the Issue button opens it
    } else {
      setNote(`${cleaned ? `${cleaned}\n` : ""}Use skill \`${name}\`: `);
    }
    ref.current?.focus();
  };
  const ask = () => {
    if (menuOpen) {
      setMenu(null);
      setMenuBtn(false);
      return;
    }
    setMenuBtn(true);
    setHl(0);
    ref.current?.focus();
  };
  return (
    <div className="ns code-start">
      <div className="ns-mid">
        <Face c={CODING_AGENT.c} size={44} mood="idle" label={CODING_AGENT.name} />
        <h2 className="ns-title">Start a session</h2>
        {!t && (
          <div className="ns-source">
            <div className="ns-field">
              <span className="ns-field-label">Repository</span>
              <SelectField
                aria-label="Repository"
                placeholder="Choose a repository"
                value={projectId}
                onValueChange={(value) => {
                  setProjectId(value);
                  setBranch("");
                }}
                className="w-full"
                options={[
                  { value: "", label: "Choose a repository" },
                  ...projects.map((p) => ({
                    value: p.id,
                    label: p.repo ? `${p.repo} · ${p.name}` : `${p.name} · No repository`,
                  })),
                ]}
              />
            </div>
            {project?.repo && (
              <label>
                Starting branch
                <input className="input" value={branch} onChange={(e) => setBranch(e.target.value)} placeholder="Repository default" maxLength={200} />
              </label>
            )}
            {liveSession && project && !project.repo && !allowed("projects:manage") && <p className="faint">Ask a project admin to connect a repository.</p>}
            {liveSession && project && !project.repo && ws && allowed("projects:manage") && (
              <a
                className="btn btn-secondary"
                href={`/onboarding?${new URLSearchParams({ workspace: ws, project: project.id, mode: "project", step: "github" })}`}
              >
                <Ic n="github" s={16} /> Connect repository
              </a>
            )}
            {liveSession && !projects.length && allowed("projects:manage") && (
              <button type="button" className="btn btn-secondary" onClick={newProject}>
                New project
              </button>
            )}
          </div>
        )}
        <ChoiceCard
          label="Choose environment"
          choices={[
            ...(here || avail?.local_available || avail?.local_runner
              ? [
                  {
                    id: "local",
                    label: (hereRunner ? hereRunner.folder.split(/[\\/]/).filter(Boolean).pop() : null) ?? avail?.local_runner ?? "Your computer",
                    icon: <Ic n="laptop" s={16} />,
                    group: "This computer",
                    on: location === "local",
                    disabled: !here && !avail?.local_available,
                    note: avail?.local_available ? undefined : hereRunner?.state === "failed" ? "Stopped" : hereRunner ? "Starting…" : undefined,
                    tip:
                      hereRunner?.isolation === "sbx"
                        ? `In a Docker sandbox on this computer, on ${hereRunner.folder}: Kai may run commands there`
                        : (hereRunner?.folder ?? "In a worktree of your checkout, with the coding tool signed in there"),
                    onPick: () => setWhere("local"),
                  } satisfies Choice,
                ]
              : []),
            {
              id: "cloud",
              label: "Cloud sandbox",
              icon: <Ic n="cloud" s={16} />,
              group: "Cloud",
              on: location === "cloud",
              note: avail?.available === false ? "Off" : undefined,
              tip: avail?.reason ?? "In a sandbox on the platform",
              onPick: () => setWhere("cloud"),
            },
          ]}
          extra={
            here && slug && pkey
              ? (close) => (
                  <button
                    type="button"
                    className="cc-item"
                    disabled={adding || hereRunner?.state === "starting"}
                    onClick={() => {
                      codeHere();
                      setWhere("local");
                      close();
                    }}
                  >
                    <Ic n="folder-plus" s={16} />
                    <span className="trunc grow">{hereRunner ? "Choose another folder" : "Add a folder"}</span>
                  </button>
                )
              : undefined
          }
        />
        {liveSession && location === "local" && here && slug && pkey && !avail?.local_available && (
          <button type="button" className="btn btn-secondary" disabled={adding || hereRunner?.state === "starting"} onClick={codeHere}>
            <Ic n="folder-plus" s={16} /> {hereRunner ? "Choose another folder" : "Add a folder"}
          </button>
        )}
      </div>
      <div className="ns-bottom">
        <div className="dotrix-composer-wrap">
          <ChatComposer
            value={note}
            onSubmit={go_}
            header={
              t || helper ? (
                <>
                  {t && (
                    <span className="cmp-chip" title={`${t.key} ${t.title}`}>
                      <Ic n="square-check" s={12} />
                      <span className="trunc">
                        {t.key} {t.title}
                      </span>
                      <ActionButton className="ibtn ibtn-xs" onClick={() => setTid("")} aria-label={`Remove ${t.key}`}>
                        <Ic n="x" s={11} />
                      </ActionButton>
                    </span>
                  )}
                  {helper && <WorkerChip worker={helper} onRemove={() => setHelper(null)} />}
                </>
              ) : undefined
            }
            input={
              <textarea
                data-dotrix-control
                className="composer-textarea"
                ref={ref}
                rows={1}
                value={note}
                placeholder={t ? `What should Kai do on ${t.key}?` : "What should Kai do? / for commands"}
                onChange={(e) => onText(e.target)}
                onKeyDown={(e) => {
                  if (cmd !== null && commands.length) {
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      setHl((hl + (e.key === "ArrowDown" ? 1 : commands.length - 1)) % commands.length);
                      return;
                    }
                    if ((e.key === "Enter" && !e.metaKey && !e.ctrlKey) || e.key === "Tab") {
                      e.preventDefault();
                      runCommand(commands[hl % commands.length]!.cmd);
                      return;
                    }
                  }
                  if (e.key === "Escape" && cmd !== null) {
                    e.stopPropagation();
                    setCmd(null);
                    return;
                  }
                  if (menuOpen && found.length) {
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      setHl((hl + (e.key === "ArrowDown" ? 1 : found.length - 1)) % found.length);
                      return;
                    }
                    if ((e.key === "Enter" && !e.metaKey && !e.ctrlKey) || e.key === "Tab") {
                      e.preventDefault();
                      pick(found[hl]!.id);
                      return;
                    }
                  }
                  if (e.key === "Escape" && menuOpen) {
                    e.stopPropagation();
                    setMenu(null);
                    setMenuBtn(false);
                  }
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    go_();
                  }
                }}
                aria-label="What should it do"
                aria-expanded={menuOpen}
                aria-controls="cs-issues"
              />
            }
            footerActions={
              <div className="cmp-footer-left">
                <CodingOptions mode={codingMode} setMode={setCodingMode} local={location === "local"} placement="above" focusInput={() => ref.current?.focus()}>
                  {(close) => (
                    <>
                      <div className="composer-menu-sep" />
                      <DesignButton
                        label="Pick an issue"
                        variant="ghost"
                        className="composer-menu-option"
                        icon={<Ic n="square-check" s={15} />}
                        onClick={() => {
                          close();
                          ask();
                        }}
                      />
                      {avail && (avail.local_available || location === "local" || here) && (
                        <>
                          <div className="composer-menu-sep" />
                          <WhereItCodes
                            location={location}
                            setWhere={setWhere}
                            cloudReady={avail.available}
                            cloudWhy={avail.reason}
                            localReady={avail.local_available}
                            localName={avail.local_runner}
                            localWhy={avail.local_reason}
                            folder={hereRunner}
                            canAdd={Boolean(here && slug && pkey)}
                            adding={adding}
                            onAdd={codeHere}
                            onClose={() => {
                              close();
                              ref.current?.focus();
                            }}
                          />
                        </>
                      )}
                    </>
                  )}
                </CodingOptions>
                <span className="cmp-status-badge accent" aria-label={`Coding mode: ${codingMode === "plan" ? "Plan" : "Build"}`} data-tip="Mode">
                  <Ic n={codingMode === "plan" ? "list-checks" : "hammer"} s={12} />
                  <span>{codingMode === "plan" ? "Plan" : "Build"}</span>
                </span>
                {approvals.length > 1 ? (
                  <ApprovalPick value={approval} onChange={setApproval} options={approvals} />
                ) : (
                  <span
                    className={`cmp-status-badge ${approval === "auto" ? "amber" : ""}`}
                    aria-label={`Approval mode: ${modeName(approval)}`}
                    data-tip="Approvals"
                  >
                    <Ic n="shield-check" s={12} />
                    <span>{modeName(approval)}</span>
                  </span>
                )}
                {!t && (
                  <button type="button" className="cmp-status-pill" onClick={ask} aria-label="Link an issue" data-tip="Pick an issue">
                    <Ic n="square-check" s={12} />
                    <span className="cmp-pill-label-compact">Issue</span>
                  </button>
                )}
              </div>
            }
            sendActions={
              <>
                <ComposerModel
                  model={model}
                  models={models.map((m): [string, string] => [m, modelName(m)])}
                  onChange={setChosenModel}
                  empty={location === "local" ? "Model managed locally" : "No models connected"}
                />
                {location === "cloud" && <EffortPick value={effort} effort={effortLevels} onChange={setEffort} />}
              </>
            }
            sendButton={
              <>
                <span
                  data-tip={
                    !liveSession
                      ? "Sign in to start coding"
                      : !pid
                        ? "Choose a repository or issue"
                        : !ready
                          ? ((location === "local" ? avail?.local_reason : avail?.reason) ?? "Kai can't code here yet")
                          : "Start coding"
                  }
                >
                  <button className="kt-send" onClick={go_} disabled={!pid || (!t && !note.trim()) || !ready || start.isPending} aria-label="Start coding">
                    <Ic n="arrow-up" s={15} />
                  </button>
                </span>
              </>
            }
          />
          {cmd !== null && (
            <>
              <span className="pick-veil" aria-hidden onClick={() => setCmd(null)} />
              <CommandMenu items={commands} highlighted={hl % Math.max(commands.length, 1)} onHighlight={setHl} onPick={runCommand} />
            </>
          )}
          {menuOpen && (
            <>
              <span
                className="pick-veil"
                aria-hidden
                onClick={() => {
                  setMenu(null);
                  setMenuBtn(false);
                }}
              />
              <div
                className="pop cs-issue-pop"
                id="cs-issues"
                role="listbox"
                aria-label="Issues"
                style={{
                  position: "absolute",
                  bottom: "calc(100% + 8px)",
                  left: 0,
                  right: 0,
                  overflowY: "auto",
                  maxHeight: "min(320px, 40dvh)",
                  maxWidth: 520,
                  zIndex: 80,
                }}
              >
                <div className="composer-menu-heading">Link an issue</div>
                {found.length ? (
                  found.map((x, i) => (
                    <button
                      key={x.id}
                      role="option"
                      aria-selected={i === hl}
                      className={`mi ${i === hl ? "hl" : ""}`}
                      onMouseEnter={() => setHl(i)}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => pick(x.id)}
                    >
                      <span className="faint" style={{ fontSize: 12, width: 64, flexShrink: 0 }}>
                        {x.key}
                      </span>
                      <span className="trunc" style={{ flex: 1 }}>
                        {x.title}
                      </span>
                      <span className="r">{proj(x.project)?.name}</span>
                    </button>
                  ))
                ) : (
                  <div className="faint" style={{ padding: "8px 10px", fontSize: 12.5 }}>
                    {mine.length ? "No issue matches." : canManageIssues() ? "No open issues." : "No open issues are assigned to you."}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
        {!liveSession && (
          <p className="ns-sample-note faint">
            Sample preview · <a href="/login">Sign in</a> to start coding sessions.
          </p>
        )}
      </div>
    </div>
  );
}
