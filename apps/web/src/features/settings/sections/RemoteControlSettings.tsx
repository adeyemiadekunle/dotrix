import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
import { useEffect, useState } from "react";

import { copy } from "../../../core/actions";
import { Ic } from "../../../core/icons";
import { uid } from "../../../core/utils";
import { codingRunnerRevoked, codingRunners, myRemoteControl, myRemoteControlSaved, myRemotePairCreated, useApi } from "../../../data/account";
import { isLive, live } from "../../../data/live";
import { visibleProjects } from "../../../data/store";
import { QrCode } from "../../../ui/QrCode";
import { toast } from "../../../ui/toast";
import { SRow, Tog, errText, formatCountdown } from "../primitives";

export function RemoteControlSettings() {
  const loaded = useApi(myRemoteControl);
  const runnersLoaded = useApi(codingRunners);
  const projects = visibleProjects();
  const [sampleEnabled, setSampleEnabled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedProject, setSelectedProject] = useState("");
  const [pairState, setPairState] = useState<{ code: string; expiresAt: number } | null>(null);
  const [pairing, setPairing] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const data = isLive() ? loaded.data : { enabled: sampleEnabled };
  const enabled = Boolean(data?.enabled);

  const issuePairCode = (projectKey: string) => {
    if (!isLive()) {
      setPairState({ code: `sample-${uid()}`, expiresAt: Date.now() + 300_000 });
      setNowMs(Date.now());
      return;
    }
    setPairing(true);
    void myRemotePairCreated(projectKey || null)
      .then((res) => {
        setPairState({ code: res.code, expiresAt: Date.parse(res.expires_at) });
        setNowMs(Date.now());
      })
      .catch((error: unknown) => toast(errText(error), { kind: "err" }))
      .finally(() => setPairing(false));
  };

  useEffect(() => {
    if (!enabled) {
      setPairState(null);
      return;
    }
    issuePairCode(selectedProject);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, selectedProject, live.ws?.id]);

  useEffect(() => {
    if (!pairState) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [pairState]);

  if (loaded.error) return <div className="alert danger">{loaded.error}</div>;
  if (!data) return <div className="faint">Loading remote control…</div>;

  const origin = typeof window !== "undefined" ? window.location.origin : "https://app.dotrix.cc";
  const remainingSec = pairState ? Math.max(0, Math.ceil((pairState.expiresAt - nowMs) / 1000)) : 0;
  const expired = Boolean(pairState && remainingSec <= 0);
  const pairUrl = pairState && !expired ? `${origin}/remote-pair?code=${encodeURIComponent(pairState.code)}` : "";
  const cliCommand = selectedProject ? `dotrix remote -p ${selectedProject} --open` : "dotrix remote --open";
  const runners = isLive()
    ? (runnersLoaded.data ?? [])
    : [
        {
          id: "sample-runner-1",
          name: "MacBook Pro · dotrix",
          platform: "darwin",
          tools: [],
          isolation: "none",
          online: true,
          last_seen_at: new Date().toISOString(),
        },
      ];

  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Remote control</h2>
        <SRow t="Enable remote control" d="View and control Kai's local Code sessions on this computer from another browser or phone.">
          <Tog
            label="Enable remote control"
            on={enabled}
            disabled={saving}
            set={(next) => {
              if (!isLive()) {
                setSampleEnabled(next);
                toast(next ? "Remote control enabled" : "Remote control disabled");
                return;
              }
              setSaving(true);
              void myRemoteControlSaved(next)
                .then(() => {
                  toast(next ? "Remote control enabled" : "Remote control disabled");
                  loaded.reload();
                })
                .catch((error: unknown) => toast(errText(error), { kind: "err" }))
                .finally(() => setSaving(false));
            }}
          />
        </SRow>
      </div>

      {enabled && (
        <>
          <div className="sblock">
            <h2>Connect a device</h2>
            <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>
              Scan this QR code to open Kai&apos;s Code sessions on your phone. Each code works once and expires after 5 minutes.
            </p>
            {projects.length > 0 && (
              <SRow t="Project" d="Open all Code sessions in this workspace, or jump directly to one project.">
                <SelectField
                  style={{ width: "auto", minWidth: 200, maxWidth: "100%" }}
                  aria-label="Remote control project"
                  value={selectedProject}
                  onValueChange={setSelectedProject}
                  options={[{ value: "", label: "All projects" }, ...projects.map((p) => ({ value: p.key, label: `${p.key} · ${p.name}` }))]}
                />
              </SRow>
            )}
            <div className="row" style={{ gap: 20, alignItems: "center", flexWrap: "wrap", marginTop: 12 }}>
              <div style={{ position: "relative", width: 184, height: 184 }}>
                {pairState ? (
                  <div style={{ filter: expired ? "blur(6px)" : undefined, opacity: expired ? 0.35 : 1 }}>
                    <QrCode value={pairUrl || `${origin}/remote-pair`} size={184} label="Expiring QR code to connect a device to Kai" />
                  </div>
                ) : (
                  <div
                    className="faint"
                    style={{
                      width: 184,
                      height: 184,
                      display: "grid",
                      placeItems: "center",
                      border: "1px solid var(--border)",
                      borderRadius: 10,
                    }}
                  >
                    {pairing ? "Generating…" : "No active code"}
                  </div>
                )}
                {expired && (
                  <div
                    style={{
                      position: "absolute",
                      inset: 0,
                      display: "grid",
                      placeItems: "center",
                      textAlign: "center",
                      padding: 12,
                    }}
                  >
                    <ActionButton className="btn btn-primary btn-sm" disabled={pairing} onClick={() => issuePairCode(selectedProject)}>
                      Generate new QR
                    </ActionButton>
                  </div>
                )}
              </div>
              <div style={{ flex: 1, minWidth: 220 }}>
                <div className="row" style={{ gap: 8, alignItems: "center", marginBottom: 10, flexWrap: "wrap" }}>
                  <span className={`badge ${expired ? "amber" : "green"}`}>
                    {pairing ? "Generating…" : expired ? "Expired" : `Expires in ${formatCountdown(remainingSec)}`}
                  </span>
                  <ActionButton className="btn btn-secondary btn-sm" disabled={pairing} onClick={() => issuePairCode(selectedProject)}>
                    {expired ? "Reconnect · New QR" : "Regenerate QR"}
                  </ActionButton>
                </div>
                {pairUrl && (
                  <div className="row" style={{ gap: 8, alignItems: "center", marginBottom: 12, flexWrap: "wrap" }}>
                    <ActionButton className="btn btn-secondary btn-sm" onClick={() => copy(pairUrl, "One-time link")}>
                      Copy one-time link
                    </ActionButton>
                  </div>
                )}
                <div className="faint" style={{ fontSize: 12, marginBottom: 4 }}>
                  Or start from any linked checkout
                </div>
                <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <code style={{ fontSize: 12 }}>{cliCommand}</code>
                  <ActionButton className="btn btn-secondary btn-sm" onClick={() => copy(cliCommand, "CLI command")}>
                    Copy
                  </ActionButton>
                </div>
              </div>
            </div>
          </div>

          <div className="sblock">
            <h2>Connected computers</h2>
            {runnersLoaded.error && <div className="alert danger">{runnersLoaded.error}</div>}
            {!runners.length ? (
              <p className="muted" style={{ fontSize: 13 }}>
                No computers connected yet. Keep the Dotrix desktop app open or run <code>dotrix remote</code> in a linked repository.
              </p>
            ) : (
              runners.map((runner) => (
                <SRow
                  key={runner.id}
                  t={
                    <span className="row" style={{ gap: 8 }}>
                      <Ic n="monitor" s={15} />
                      {runner.name}
                      <span className={`badge ${runner.online ? "green" : ""}`}>{runner.online ? "Online" : "Offline"}</span>
                    </span>
                  }
                  d={`${runner.platform} · ${runner.isolation === "sbx" ? "Docker sandbox" : "local sandbox"}`}
                >
                  <ActionButton
                    className="btn btn-secondary btn-sm"
                    onClick={() => {
                      if (!isLive()) {
                        toast("Disconnected");
                        return;
                      }
                      void codingRunnerRevoked(runner.id)
                        .then(() => {
                          toast(`Disconnected ${runner.name}`);
                          runnersLoaded.reload();
                        })
                        .catch((error: unknown) => toast(errText(error), { kind: "err" }));
                    }}
                  >
                    Disconnect
                  </ActionButton>
                </SRow>
              ))
            )}
          </div>
        </>
      )}
    </>
  );
}
