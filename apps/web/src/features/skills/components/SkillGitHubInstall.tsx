import { useState } from "react";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Textarea as DesignTextarea } from "@dotrix/ui/components/textarea";

import { Ic } from "../../../core/icons";
import { skillFetchedFromGitHub, type GitHubSkillPreview } from "../../../data/account";
import { isLive } from "../../../data/live";

const MAX_SKILL_ID_LEN = 40;

function normalizeId(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, MAX_SKILL_ID_LEN)
    .replace(/-+$/g, "");
}

export function SkillGitHubInstall({ onInstall, onClose }: { onInstall: (id: string, content: string) => Promise<boolean>; onClose: () => void }) {
  const [source, setSource] = useState("");
  const [loading, setLoading] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<GitHubSkillPreview | null>(null);
  const [skillId, setSkillId] = useState("");

  const fetchPreview = async () => {
    const trimmed = source.trim();
    if (!trimmed) return;
    if (!isLive()) {
      setError("Sign in to fetch skills from GitHub.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await skillFetchedFromGitHub(trimmed);
      setPreview(result);
      setSkillId(result.suggested_id);
    } catch (err: unknown) {
      setPreview(null);
      setError(err instanceof Error && err.message ? err.message : "Could not fetch skill from GitHub");
    } finally {
      setLoading(false);
    }
  };

  const confirmInstall = async () => {
    const id = normalizeId(skillId);
    if (!preview || !id) return;
    setInstalling(true);
    setError(null);
    try {
      const ok = await onInstall(id, preview.content);
      if (ok) onClose();
    } finally {
      setInstalling(false);
    }
  };

  const cleanId = normalizeId(skillId);

  return (
    <div className="panel" style={{ padding: 16, marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
        <div className="row" style={{ gap: 6, fontWeight: 600 }}>
          <Ic n="github" s={15} />
          <span>Install skill from GitHub</span>
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label="Close GitHub skill installer">
          Close
        </button>
      </div>
      <div className="row" style={{ gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
        <label className="field grow" style={{ minWidth: 260, margin: 0 }}>
          <span>GitHub repository or SKILL.md URL</span>
          <input
            className="input"
            placeholder="owner/repo or https://github.com/owner/repo/blob/main/SKILL.md"
            value={source}
            onChange={(e) => setSource(e.target.value)}
            aria-label="GitHub skill URL"
          />
        </label>
        <ActionButton className="btn btn-secondary" disabled={loading || !source.trim()} onClick={() => void fetchPreview()}>
          {loading ? "Fetching…" : "Preview"}
        </ActionButton>
      </div>
      {error && (
        <p className="err" role="alert" style={{ marginTop: 8, fontSize: 12.5 }}>
          {error}
        </p>
      )}
      {preview && (
        <div style={{ marginTop: 12 }}>
          <div className="row" style={{ gap: 10, alignItems: "flex-end", flexWrap: "wrap", marginBottom: 10 }}>
            <label className="field grow" style={{ minWidth: 220, margin: 0 }}>
              <span>Skill ID</span>
              <input className="input mono" value={skillId} onChange={(e) => setSkillId(e.target.value)} aria-label="Installed skill ID" />
            </label>
            <div className="row faint mono" style={{ gap: 10, fontSize: 11.5, paddingBottom: 8 }}>
              <span>sha256:{preview.sha256.slice(0, 12)}</span>
              <a href={preview.source_url} target="_blank" rel="noreferrer" style={{ color: "inherit", textDecoration: "underline" }}>
                Source
              </a>
            </div>
          </div>
          <DesignTextarea
            className="textarea mono"
            rows={10}
            value={preview.content}
            readOnly
            style={{ fontSize: 12.5 }}
            aria-label="Fetched skill markdown preview"
          />
          <div className="row" style={{ gap: 8, marginTop: 10 }}>
            <ActionButton className="btn btn-primary btn-sm" disabled={installing || !cleanId} onClick={() => void confirmInstall()}>
              {installing ? "Installing…" : "Install skill"}
            </ActionButton>
          </div>
        </div>
      )}
    </div>
  );
}
