import { ActionButton } from "@dotrix/ui/components/action-button";
import { Input as DesignInput } from "@dotrix/ui/components/input";
import { useEffect, useState } from "react";

import {
  desktopBrowser,
  desktopDevServers,
  setBrowserSettings,
  useBrowserSettings,
  useDesktopRunners,
  type BrowserSettings,
  type DevCommand,
} from "../../../core/desktop";
import { CODING_AGENT } from "../../../core/team";
import { toast } from "../../../ui/toast";
import { SRow, Tog } from "../primitives";

const SAMPLE_BROWSER_RUNNERS = [
  { folder: "~/code/website-redesign", projectKey: "WEB" },
  { folder: "~/code/mobile-app", projectKey: "MOB" },
];

/** The desktop app's Browser pane: on or off, Kai's use of it, and what its pages keep. Saved by the app, for this computer. */

export function BrowserSettingsPage() {
  const bridge = desktopBrowser();
  const liveSettings = useBrowserSettings();
  const [sampleSettings, setSampleSettings] = useState<BrowserSettings>({
    enabled: true,
    keepCookies: false,
    kaiAllowed: true,
    partition: "persist:dotrix-browser",
  });
  const settings = bridge ? liveSettings : sampleSettings;
  const change = (send: () => Promise<BrowserSettings>, patch: Partial<BrowserSettings>) => () => {
    if (!bridge) {
      setSampleSettings((current) => ({ ...current, ...patch }));
      toast("Browser setting saved");
      return;
    }
    void send()
      .then(setBrowserSettings)
      .catch(() => toast("The setting couldn't be saved"));
  };
  const on = settings?.enabled ?? false;
  return (
    <>
      {!bridge && <p className="hint">Sample settings · Available in the desktop app.</p>}
      <SRow t="Browser pane">
        <Tog on={on} set={(v) => change(() => bridge!.setEnabled(v), { enabled: v })()} label="Browser pane" disabled={!settings} />
      </SRow>
      <SRow t={`Let ${CODING_AGENT.name} use the browser`}>
        <Tog
          on={on && (settings?.kaiAllowed ?? false)}
          set={(v) => change(() => bridge!.setKaiAllowed(v), { kaiAllowed: v })()}
          label={`Let ${CODING_AGENT.name} use the browser`}
          disabled={!on}
        />
      </SRow>
      <SRow t="Keep cookies after quitting">
        <Tog
          on={on && (settings?.keepCookies ?? false)}
          set={(v) => change(() => bridge!.setKeepCookies(v), { keepCookies: v })()}
          label="Keep cookies after quitting"
          disabled={!on}
        />
      </SRow>
      <SRow t="Browsing data">
        <ActionButton
          className="btn btn-sm"
          onClick={() => {
            if (!bridge) {
              toast("Browsing data cleared");
              return;
            }
            void bridge.clear().then(
              () => toast("Browsing data cleared"),
              () => toast("The browsing data couldn't be cleared"),
            );
          }}
        >
          Clear browsing data
        </ActionButton>
      </SRow>
      {on && settings?.kaiAllowed && <AppCommands />}
    </>
  );
}

/** The command that starts each folder's app, for Kai to start in its worktree and open in the pane. */

export function AppCommands() {
  const bridge = desktopDevServers();
  const liveRunners = useDesktopRunners();
  const [saved, setSaved] = useState<Record<string, DevCommand> | null>(() =>
    bridge ? null : { "~/code/website-redesign": { command: "pnpm dev", port: 3000 } },
  );
  useEffect(() => {
    if (!bridge) return;
    let live = true;
    void bridge.list().then((found) => live && setSaved(found));
    return () => {
      live = false;
    };
  }, [bridge]);
  const runners = bridge ? liveRunners : SAMPLE_BROWSER_RUNNERS;
  return (
    <div className="sblock">
      <h2>Start your app for {CODING_AGENT.name}</h2>
      <p className="faint" style={{ marginTop: 0 }}>
        Runs locally without a sandbox — only add commands for trusted repositories.
      </p>
      {!runners.length ? (
        <p className="muted">No local folders linked yet.</p>
      ) : (
        runners.map((runner) => (
          <AppCommand
            key={runner.folder}
            folder={runner.folder}
            label={runner.projectKey}
            saved={saved?.[runner.folder] ?? null}
            loading={saved === null}
            onSave={async (next) => {
              if (bridge) {
                setSaved(await bridge.save(runner.folder, next));
                return;
              }
              setSaved((current) => {
                const copy = { ...(current ?? {}) };
                if (next) copy[runner.folder] = next;
                else delete copy[runner.folder];
                return copy;
              });
            }}
          />
        ))
      )}
    </div>
  );
}

function AppCommand({
  folder,
  label,
  saved,
  loading,
  onSave,
}: {
  folder: string;
  label: string;
  saved: DevCommand | null;
  loading: boolean;
  onSave: (next: DevCommand | null) => Promise<void>;
}) {
  const [command, setCommand] = useState(saved?.command ?? "");
  const [port, setPort] = useState(saved?.port ? String(saved.port) : "");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setCommand(saved?.command ?? "");
    setPort(saved?.port ? String(saved.port) : "");
  }, [saved?.command, saved?.port]);
  const changed = command.trim() !== (saved?.command ?? "") || port.trim() !== (saved?.port ? String(saved.port) : "");
  const portNumber = port.trim() ? Number(port.trim()) : null;
  const badPort = portNumber !== null && !(Number.isInteger(portNumber) && portNumber >= 1024 && portNumber <= 65535);
  const send = async (next: DevCommand | null, done: string) => {
    setBusy(true);
    try {
      await onSave(next);
      toast(done);
    } catch (error) {
      toast(error instanceof Error ? error.message.replace(/^Error invoking remote method '[^']+': (Error: )?/, "") : "The command couldn't be saved");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="srow" style={{ alignItems: "flex-start" }}>
      <div style={{ minWidth: 0, flex: 1 }}>
        <div className="t">{label}</div>
        <div className="d mono trunc" title={folder}>
          {folder}
        </div>
        <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
          <DesignInput
            className="input mono"
            style={{ flex: "1 1 260px", minWidth: 0 }}
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder="pnpm install && pnpm dev"
            aria-label={`Command that starts ${label}'s app`}
            disabled={loading || busy}
            spellCheck={false}
          />
          <DesignInput
            className="input mono"
            style={{ width: 110 }}
            value={port}
            onChange={(e) => setPort(e.target.value)}
            placeholder="Any port"
            inputMode="numeric"
            aria-label={`Port ${label}'s app listens on`}
            aria-invalid={badPort}
            disabled={loading || busy}
          />
        </div>
        {badPort && (
          <div className="d" style={{ marginTop: 6, color: "var(--red)" }}>
            The port is a number from 1024 to 65535.
          </div>
        )}
      </div>
      <div className="row" style={{ gap: 6, marginTop: 22 }}>
        <ActionButton
          className="btn btn-sm"
          disabled={loading || busy || badPort || !command.trim() || !changed}
          onClick={() => void send({ command: command.trim(), port: portNumber }, `${label}'s command is saved`)}
        >
          Save
        </ActionButton>
        {saved && (
          <ActionButton className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void send(null, `${label}'s command is removed`)}>
            Remove
          </ActionButton>
        )}
      </div>
    </div>
  );
}
