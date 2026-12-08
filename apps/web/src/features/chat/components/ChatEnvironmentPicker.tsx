import type { ChatCodingLocation } from "@/lib/agent";
import { useCodingAvailability } from "@/lib/coding";
import type { Scope } from "@/lib/issues";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@dotrix/ui/components/select";

import { desktop, desktopApp } from "../../../core/desktop";
import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";

const labels = { cloud: "Cloud", local: "Computer" } as const;
const icons = { cloud: "cloud", local: "laptop" } as const;

type ConcreteLocation = keyof typeof labels;

const isDesktopRuntime = () => Boolean(desktop() || desktopApp() || (globalThis as { dotrixDesktop?: { platform?: string } }).dotrixDesktop?.platform);

export function ChatEnvironmentPicker({
  scope,
  value,
  onChange,
  disabled,
}: {
  scope: Scope;
  value: ChatCodingLocation;
  onChange: (value: ChatCodingLocation) => void;
  disabled?: boolean;
}) {
  const oneAgent = useOneAgentAcp();
  const isDesktop = isDesktopRuntime();
  const envLabel = oneAgent ? "Agent environment" : "Kai environment";
  const { data } = useCodingAvailability(scope);
  const active: ConcreteLocation = isDesktop && value === "local" ? "local" : "cloud";

  // Web always runs in Cloud; Computer is only offered in the desktop app.
  if (!isDesktop) {
    const cloudDetail = data?.available ? data.cloud_environment_name : data?.reason;
    return (
      <span
        className="cmp-status-badge cmp-environment-badge"
        aria-label={`${envLabel}: ${labels.cloud}`}
        title={cloudDetail ? `${labels.cloud} · ${cloudDetail}` : labels.cloud}
      >
        <Ic n={icons.cloud} s={12} />
        <span>{labels.cloud}</span>
      </span>
    );
  }

  const choice = (location: ConcreteLocation, detail?: string | null, reason?: string | null) => (
    <SelectItem value={location} label={labels[location]} title={reason ?? undefined}>
      <Ic n={icons[location]} s={14} />
      <span>{labels[location]}</span>
      {detail && <span className="cmp-environment-detail">{detail}</span>}
    </SelectItem>
  );
  return (
    <Select value={active} onValueChange={(next) => onChange(next as ChatCodingLocation)} disabled={disabled}>
      <SelectTrigger
        size="sm"
        variant="ghost"
        aria-label={`${envLabel}: ${labels[active]}`}
        title={`${envLabel}: ${labels[active]}`}
        className="cmp-approval-trigger cmp-environment-trigger"
      >
        <Ic n={icons[active]} s={12} />
        <SelectValue />
      </SelectTrigger>
      <SelectContent aria-label={envLabel}>
        {choice("cloud", data ? (data.available ? data.cloud_environment_name : "Unavailable") : null, data?.reason)}
        {choice("local", data ? (data.local_available ? data.local_runner : "Unavailable") : null, data?.local_reason)}
      </SelectContent>
    </Select>
  );
}
