import { ActionButton } from "@dotrix/ui/components/action-button";
import { SelectField } from "@dotrix/ui/components/select";
import { Textarea as DesignTextarea } from "@dotrix/ui/components/textarea";
import { useState } from "react";

import { allowed } from "../../../core/can";
import { Ic } from "../../../core/icons";
import { confirmDlg } from "../../../core/more";
import { ago, fmtDate } from "../../../core/utils";
import {
  cloudEnvironment,
  codingSecrets,
  githubRepos,
  githubStatus,
  installGitHub,
  installationRemoved,
  repoConnected,
  sandboxNetwork,
  sandboxNetworkSaved,
  useApi,
} from "../../../data/account";
import { useAudit, useProjects } from "../../../data/lists";
import { isLive, live } from "../../../data/live";
import { proj, visibleProjects, who } from "../../../data/store";
import { CodingWorkersSettings } from "../../../components/CodingWorkersSettings";
import { EditEnvironment, networkSummary } from "../../../components/EditEnvironment";
import { SharedSecrets } from "../../../components/SharedSecrets";
import { Av, PIcon } from "../../../ui/helpers";
import { toast } from "../../../ui/toast";
import { SRow, Tog, errText } from "../primitives";

function LiveGitHub() {
  const st = useApi(githubStatus);
  const repos = useApi(githubRepos);
  const [busy, setBusy] = useState("");
  const admin = ["owner", "admin"].includes(live.ws?.role ?? "");
  if (st.error) return <div className="alert danger">{st.error}</div>;
  if (!st.data) return <div className="faint">Loading…</div>;
  const connect = (pid: string, key: string, id: string) => {
    const r = id ? ((repos.data ?? []).find((x) => `${x.installation_ref}:${x.github_repo_id}` === id) ?? null) : null;
    setBusy(key);
    repoConnected(pid, r)
      .then((made) => {
        const p = proj(pid);
        if (p) p.repo = made?.html_url ?? undefined;
        toast(r ? `${key} reads ${r.full_name}` : `${key} has no repository now`);
        repos.reload();
      })
      .catch((e: unknown) => toast(`The repository didn't change: ${errText(e)}`, { kind: "err", ms: 6000 }))
      .finally(() => setBusy(""));
  };
  return (
    <GitHubContent
      status={st.data}
      options={repos.data}
      admin={admin}
      busy={busy}
      onConnect={connect}
      onRemove={(id, login) => {
        void installationRemoved(id)
          .then(() => (st.reload(), repos.reload(), toast(`Removed ${login}`)))
          .catch((error: unknown) => toast(`It wasn't removed: ${errText(error)}`, { kind: "err" }));
      }}
      onInstall={() => installGitHub(st.data!)}
    />
  );
}

type GitHubViewStatus = {
  configured: boolean;
  install_url: string | null;
  installations: { id: string; account_login: string; account_type: string; suspended: boolean; created_at: string }[];
};
function GitHubContent({
  status: s,
  options,
  admin,
  busy,
  onConnect,
  onRemove,
  onInstall,
}: {
  status: GitHubViewStatus;
  options: Awaited<ReturnType<typeof githubRepos>> | undefined;
  admin: boolean;
  busy: string;
  onConnect: (projectId: string, key: string, repo: string) => void;
  onRemove: (id: string, login: string) => void;
  onInstall: () => void;
}) {
  const { items: projects } = useProjects();
  const byProject = new Map((options ?? []).filter((repo) => repo.project_key).map((repo) => [repo.project_key!, repo]));
  if (!s.configured)
    return (
      <div className="alert info">
        <Ic n="info" s={15} />
        <span>The GitHub App isn't set up on this server yet.</span>
      </div>
    );
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <h2>Installations</h2>
        {s.installations.map((i) => (
          <SRow
            key={i.id}
            t={
              <span className="row" style={{ gap: 8 }}>
                <Ic n="github" s={15} />
                {i.account_login}
                {i.suspended && <span className="badge amber">Suspended</span>}
              </span>
            }
            d={`${i.account_type === "Organization" ? "Organisation" : "Personal account"} · added ${fmtDate(i.created_at.slice(0, 10), true)}`}
          >
            {admin && (
              <ActionButton
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  confirmDlg({
                    title: `Remove ${i.account_login}?`,
                    body: "Projects with a repository from this account lose it. The app stays installed on GitHub until you uninstall it there.",
                    ok: "Remove",
                    danger: true,
                    icon: "github",
                    run: () => {
                      onRemove(i.id, i.account_login);
                    },
                  })
                }
              >
                Remove
              </ActionButton>
            )}
          </SRow>
        ))}
        {!s.installations.length && <p className="faint">No GitHub accounts connected.</p>}
        {admin && s.install_url && (
          <div style={{ marginTop: 12 }}>
            <ActionButton className="btn btn-secondary" onClick={onInstall}>
              <Ic n="plus" s={14} />
              Add a GitHub account
            </ActionButton>
          </div>
        )}
      </div>
      <div className="sblock">
        <h2>Connected repositories</h2>
        {projects.map((p) => {
          const cur = byProject.get(p.key);
          return (
            <SRow
              key={p.id}
              t={
                <span className="row" style={{ gap: 8 }}>
                  <PIcon p={p} s={13} />
                  {p.name}
                </span>
              }
              d={cur ? <span className="mono">{cur.full_name}</span> : p.repo ? <span className="mono">{p.repo}</span> : "No repository"}
            >
              <SelectField
                style={{ width: "auto", minWidth: 200, maxWidth: "100%" }}
                value={cur ? `${cur.installation_ref}:${cur.github_repo_id}` : ""}
                disabled={!admin || busy === p.key || !options}
                onValueChange={(value) => onConnect(p.id, p.key, value)}
                aria-label={`Repository for ${p.name}`}
                options={[
                  { value: "", label: "No repository" },
                  ...(options ?? [])
                    .filter((r) => !r.project_key || r.project_key === p.key)
                    .map((r) => ({
                      value: `${r.installation_ref}:${r.github_repo_id}`,
                      label: `${r.full_name}${r.private ? " (private)" : ""}`,
                    })),
                ]}
              />
            </SRow>
          );
        })}
      </div>
    </>
  );
}

// The seeded workspace's presets (a real one reads them from the API, with what it allows).
const DEMO_PRESETS: Record<string, { label: string; hosts: string[] }> = {
  npm: { label: "npm (and pnpm, Yarn)", hosts: ["registry.npmjs.org", "registry.yarnpkg.com"] },
  pypi: { label: "PyPI (pip, uv)", hosts: ["pypi.org", "files.pythonhosted.org"] },
  go: { label: "Go modules", hosts: ["proxy.golang.org", "sum.golang.org"] },
};

export function SandboxNetworkSettings() {
  const { items: projects } = useProjects();
  const [scope, setScope] = useState("");
  const loaded = useApi(() => sandboxNetwork(scope || undefined), [scope]);
  const environment = useApi(() => (scope ? cloudEnvironment(scope) : Promise.resolve(null)), [scope]);
  const secretList = useApi(() => (scope && isLive() ? codingSecrets(scope) : Promise.resolve([])), [scope]);
  const [editing, setEditing] = useState(false);
  const [presets, setPresets] = useState<string[] | null>(null);
  const [hosts, setHosts] = useState<string | null>(null);
  const [limited, setLimited] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const data = isLive()
    ? loaded.data
    : { presets: [], hosts: [], effective: [], limited: false, limit: null, outside_limit: [], available_presets: DEMO_PRESETS };
  if (isLive() && loaded.error) return <div className="alert danger">{loaded.error}</div>;
  if (!data) return <div className="faint">Loading…</div>;
  const available = data.available_presets as Record<string, { label: string; hosts: string[] }>;
  const workspace = !scope;
  const isLimited = limited ?? data.limited ?? false;
  const chosen = presets ?? data.presets;
  const typed = hosts ?? data.hosts.join("\n");
  const changed = presets !== null || hosts !== null || limited !== null;
  const reset = () => (setPresets(null), setHosts(null), setLimited(null));
  const pick = (scopeId: string) => {
    setScope(scopeId);
    setEditing(false);
    reset();
  };
  const saveLimit = () => {
    const body = isLimited ? { limited: true, presets: chosen, hosts: typed.split(/[\s,]+/).filter(Boolean) } : { limited: false, presets: [], hosts: [] };
    if (!isLive()) {
      toast("Network access saved");
      return;
    }
    setBusy(true);
    sandboxNetworkSaved(body)
      .then(() => {
        reset();
        loaded.reload();
        toast("Network access saved");
      })
      .catch((e: unknown) => toast(`It didn't save: ${errText(e)}`, { kind: "err", ms: 6000 }))
      .finally(() => setBusy(false));
  };
  const env = environment.data;
  const variableCount = Object.keys(env?.variables ?? {}).length;
  const secretCount = secretList.data?.length ?? 0;
  const setupLines = (env?.setup_script ?? "").split("\n").filter((l) => l.trim() && !l.startsWith("#!")).length;
  return (
    <>
      <div className="sblock" style={{ marginTop: 0 }}>
        <SRow t="Settings for">
          <SelectField
            style={{ width: "auto", minWidth: 200, maxWidth: "100%" }}
            value={scope}
            onValueChange={pick}
            aria-label="Settings for"
            options={[{ value: "", label: "Workspace (all projects)" }, ...projects.map((p) => ({ value: p.id, label: p.name }))]}
          />
        </SRow>
      </div>
      {workspace ? (
        <>
          <div className="sblock" style={{ marginTop: 0 }}>
            <SRow t="Limit network access for all projects">
              <Tog on={isLimited} set={(on) => setLimited(on)} label="Limit network access for all projects" />
            </SRow>
          </div>
          {isLimited && (
            <>
              <div className="sblock">
                <h2>Package registries</h2>
                {Object.entries(available).map(([key, preset]) => (
                  <SRow key={key} t={preset.label} d={<span className="mono">{preset.hosts.join(", ")}</span>}>
                    <Tog on={chosen.includes(key)} set={(on) => setPresets(on ? [...chosen, key] : chosen.filter((k) => k !== key))} label={preset.label} />
                  </SRow>
                ))}
              </div>
              <div className="sblock">
                <h2>Other hosts</h2>
                <p className="faint" style={{ marginTop: 0 }}>
                  One per line (HTTPS only).
                </p>
                <DesignTextarea
                  className="textarea mono"
                  rows={5}
                  value={typed}
                  onChange={(e) => setHosts(e.target.value)}
                  placeholder="*.example.com"
                  aria-label="Other hosts"
                  style={{ maxWidth: 520 }}
                />
              </div>
            </>
          )}
          <div className="row" style={{ gap: 8, marginTop: 12 }}>
            <ActionButton className="btn btn-primary btn-sm" disabled={!changed || busy} onClick={saveLimit}>
              Save
            </ActionButton>
            {changed && (
              <ActionButton className="btn btn-secondary btn-sm" disabled={busy} onClick={reset}>
                Discard
              </ActionButton>
            )}
          </div>
          <SharedSecrets />
          <CodingWorkersSettings canEdit={allowed("workspace:manage")} />
        </>
      ) : (
        <>
          <div className="sblock">
            <h2>Environment</h2>
            {isLive() && environment.error && <div className="alert danger">{environment.error}</div>}
            <SRow t="Name" d={env?.name ?? "Project environment"} />
            <SRow t="Network access" d={networkSummary(data.presets, data.hosts, available)} />
            <SRow t="Setup script" d={setupLines ? `${setupLines} ${setupLines === 1 ? "line" : "lines"}` : "None"} />
            <SRow t="Environment variables" d={variableCount ? `${variableCount} set` : "None"} />
            <SRow t="Secrets" d={secretCount ? `${secretCount} set` : "None"} />
            {(data.outside_limit ?? []).length > 0 && (
              <div className="alert warn" style={{ margin: "8px 0" }}>
                <span>
                  Outside the workspace's limit, so not reached: <span className="mono">{(data.outside_limit ?? []).join(", ")}</span>
                </span>
              </div>
            )}
            <div className="env-edit-wrap">
              <ActionButton className="btn btn-primary env-edit-btn" onClick={() => setEditing(true)} disabled={isLive() && !environment.data}>
                Edit environment
              </ActionButton>
            </div>
            {editing && (
              <EditEnvironment
                projectId={scope}
                network={data}
                onClose={() => (setEditing(false), secretList.reload())}
                onSaved={() => (loaded.reload(), environment.reload())}
              />
            )}
          </div>
          <CodingWorkersSettings key={scope} projectId={scope} canEdit={allowed("workspace:manage")} />
        </>
      )}
    </>
  );
}

export function GitHub() {
  if (isLive()) return <LiveGitHub />;
  const options = visibleProjects().flatMap((project, index) =>
    project.repo
      ? [
          {
            installation_ref: "sample-github",
            github_repo_id: index + 1,
            full_name: project.repo.replace(/^https:\/\/github.com\//, ""),
            private: false,
            default_branch: "main",
            html_url: project.repo.startsWith("https://") ? project.repo : `https://github.com/${project.repo}`,
            project_key: project.key,
          },
        ]
      : [],
  );
  const sampleAction = () => toast("Sign in to connect your GitHub account. Sample connections are read-only.", { kind: "info" });
  return (
    <>
      <p className="muted">Sample GitHub connections (read-only).</p>
      <GitHubContent
        status={{
          configured: true,
          install_url: "sample",
          installations: [{ id: "sample-github", account_login: "dotrix", account_type: "Organization", suspended: false, created_at: "2026-01-01T00:00:00Z" }],
        }}
        options={options}
        admin
        busy=""
        onConnect={sampleAction}
        onRemove={sampleAction}
        onInstall={sampleAction}
      />
    </>
  );
}

export function Audit() {
  const { items: audit } = useAudit();
  return (
    <div className="panel" style={{ overflowX: "auto" }}>
      <table className="perm-t" style={{ minWidth: 560 }}>
        <thead>
          <tr>
            <th style={{ paddingLeft: 14, textAlign: "left" }}>When</th>
            <th style={{ textAlign: "left" }}>Who</th>
            <th style={{ textAlign: "left" }}>Action</th>
            <th style={{ textAlign: "left" }}>On</th>
          </tr>
        </thead>
        <tbody>
          {audit.map((a) => (
            <tr key={a.id}>
              <td style={{ paddingLeft: 14, textAlign: "left" }} className="muted">
                {ago(a.at)}
              </td>
              <td style={{ textAlign: "left" }}>
                <span className="row">
                  <Av id={a.by} cls="sm" tip={false} />
                  {who(a.by)?.name}
                </span>
              </td>
              <td style={{ textAlign: "left" }} className="mono">
                {a.action}
              </td>
              <td style={{ textAlign: "left" }}>
                {a.target}
                {a.project && <span className="faint"> · {proj(a.project)?.name}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
