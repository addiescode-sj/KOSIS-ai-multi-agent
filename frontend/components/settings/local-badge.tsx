import { MonitorSmartphone } from "@/components/icons";
import { COPY } from "@/lib/copy";

// Marks a setting the server does not keep yet (no API in the contract): it lives in this browser only
export function LocalBadge() {
  return (
    <span className="ml-2 inline-flex items-center gap-1 rounded-md bg-surface-2 px-1.5 py-0.5 align-middle text-[11px] font-medium text-sub">
      <MonitorSmartphone size={11} />{COPY.settings.localOnly}
    </span>
  );
}
