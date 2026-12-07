import type { ChatCodingLocation } from "@/lib/agent";
import { useCodingAvailability } from "@/lib/coding";
import type { Scope } from "@/lib/issues";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@dotrix/ui/components/select";

import { useOneAgentAcp } from "../../../core/features";
import { Ic } from "../../../core/icons";

const labels = { auto: "Auto", local: "This computer", cloud: "Cloud" } as const;
const icons = { auto: "settings-2", local: "laptop", cloud: "cloud" } as const;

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
  const envLabel = oneAgent ? "Agent environment" : "Kai environment";
  const { data } = useCodingAvailability(scope);
  const choice = (location: ChatCodingLocation, detail?: string | null, reason?: string | null) => (
    <SelectItem value={location} label={labels[location]} title={reason ?? undefined}>
      <Ic n={icons[location]} s={14} />
      <span>{labels[location]}</span>
      {detail && <span className="cmp-environment-detail">{detail}</span>}
    </SelectItem>
  );
  return (
    <Select value={value} onValueChange={(next) => onChange(next as ChatCodingLocation)} disabled={disabled}>
      <SelectTrigger
        size="sm"
        variant="ghost"
        aria-label={`${envLabel}: ${labels[value]}`}
        title={`${envLabel}: ${labels[value]}`}
        className="cmp-approval-trigger cmp-environment-trigger"
      >
        <Ic n={icons[value]} s={12} />
        <SelectValue />
      </SelectTrigger>
      <SelectContent aria-label={envLabel}>
        {choice("auto")}
        {choice("local", data ? (data.local_available ? data.local_runner : "Unavailable") : null, data?.local_reason)}
        {choice("cloud", data ? (data.available ? data.cloud_environment_name : "Unavailable") : null, data?.reason)}
      </SelectContent>
    </Select>
  );
}
