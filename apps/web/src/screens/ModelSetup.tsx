import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { api, unwrap } from "@/lib/api";
import { ActionButton } from "@dotrix/ui/components/action-button";
import { Ic } from "../core/icons";
import { go, useRoute } from "../core/nav";
import { isLive, live } from "../data/live";

const NUDGE_DISMISSED_KEY = "dotrix.modelNudge.dismissed";

/** Non-blocking notification bar reminding the user to add an API key when none is connected yet. */
export function ModelGate({ children }: { children: ReactNode }) {
  const { route } = useRoute();
  const workspace = isLive() ? live.ws?.id : undefined;
  const access = useQuery({
    queryKey: ["model-access", workspace],
    enabled: !!workspace,
    queryFn: () => unwrap(api.GET("/v1/workspaces/{workspace_id}/model-access", { params: { path: { workspace_id: workspace! } } })),
    refetchOnWindowFocus: true,
  });
  const [nudgeHidden, setNudgeHidden] = useState(() => {
    try {
      return sessionStorage.getItem(NUDGE_DISMISSED_KEY) === "1";
    } catch {
      return false;
    }
  });

  if (!workspace || access.data?.ready || route === "settings") return children;

  const dismissNudge = () => {
    setNudgeHidden(true);
    try {
      sessionStorage.setItem(NUDGE_DISMISSED_KEY, "1");
    } catch {
      /* ignore */
    }
  };

  return (
    <>
      {access.data?.ready === false && !nudgeHidden && (
        <div className="model-nudge" role="status">
          <span className="model-nudge-icon" aria-hidden="true">
            <Ic n="key-round" s={14} />
          </span>
          <span className="model-nudge-copy">
            <b>No model key connected.</b> Add an API key in Settings when you&apos;re ready to use Chat and Code.
          </span>
          <div className="model-nudge-acts">
            <ActionButton className="btn btn-secondary btn-sm" onClick={() => go("settings", { sec: "my-models" })}>
              Connect a model
            </ActionButton>
            <button type="button" className="ibtn ibtn-xs" onClick={dismissNudge} aria-label="Dismiss model setup notice">
              <Ic n="x" s={13} />
            </button>
          </div>
        </div>
      )}
      {children}
    </>
  );
}
