"use client";

import { Chip } from "@/components/ui/chip";
import { PERIOD_LABEL, TAB_LABEL, TABS, type Tab, USER_LABEL } from "@/lib/admin/filter";
import type { AdminFilter } from "@/lib/admin/schemas";

import { SelectField } from "./select-field";
import { ToggleField } from "./toggle-field";

// Dashboard tabs and the quick filter row. A tab picks which cards DashboardBody draws (onTab, T3-77); the filter
// goes to the address through onChange, so the numbers are read again for it.
export function FilterBar({ filter, onChange, tab, onTab }: {
  filter: AdminFilter;
  onChange: (f: AdminFilter) => void;
  tab: Tab;
  onTab: (t: Tab) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="지표 묶음">
        {TABS.map((t) => (
          <Chip key={t} id={`admin-tab-${t}`} role="tab" aria-selected={tab === t} aria-controls="admin-tabpanel" active={tab === t} onClick={() => onTab(t)}>
            {TAB_LABEL[t]}
          </Chip>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <SelectField className="block w-36" value={filter.period} options={PERIOD_LABEL} onChange={(period) => onChange({ ...filter, period })} />
        <SelectField className="block w-36" value={filter.user} options={USER_LABEL} onChange={(user) => onChange({ ...filter, user })} />
        <ToggleField label="내부 트래픽 포함" checked={filter.internal} onChange={(internal) => onChange({ ...filter, internal })} />
      </div>
    </div>
  );
}
