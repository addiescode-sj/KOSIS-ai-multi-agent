"use client";

import { DotLoader } from "@/components/ui/dot-loader";
import { useQuery } from "@tanstack/react-query";
import { SlidersHorizontal } from "@/components/icons";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { cn } from "cn";

import { Button } from "@/components/ui/button";
import { filterQuery, metricsQuery, type Tab } from "@/lib/admin/filter";
import { dashboardQuery } from "@/lib/admin/queries";
import type { AdminFilter } from "@/lib/admin/schemas";

import { ADMIN_METRICS, AdminShell } from "./admin-shell";
import { DashboardBody } from "./dashboard-body";
import { FilterBar } from "./filter-bar";
import { ReadFailure } from "./read-failure";
import { ReadStatus } from "./read-status";

// `/admin/metrics`: the metrics dashboard over the operator app's real numbers (T3-66). Read in the browser only
// (the operator app sees the login cookie on the same origin; no server prefetch). A new filter changes the address.
// The tab (T3-77) changes at once in the screen and only rewrites the address (history.replaceState, which Next's
// router picks up): no server round trip, the numbers stay as read. A new filter keeps the tab.
export function DashboardScreen({ filter, tab: initialTab }: { filter: AdminFilter; tab: Tab }) {
  const { data, isPending } = useQuery(dashboardQuery(filter));
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [tab, setTab] = useState(initialTab);
  const apply = (f: AdminFilter) => startTransition(() => router.replace(`${ADMIN_METRICS}?${metricsQuery(f, tab)}`, { scroll: false }));
  const pick = (t: Tab) => {
    setTab(t);
    window.history.replaceState(null, "", `${ADMIN_METRICS}?${metricsQuery(filter, t)}`);
  };
  const range = data?.ok ? `${data.data.range.start} ~ ${data.data.range.end}` : null;
  return (
    <AdminShell
      title="메트릭 대시보드"
      sub={range ? `집계 기간: ${range} (KST, 어제까지)` : "운영자 앱의 지표(log_metrics)를 읽습니다"}
      status={data?.ok ? <ReadStatus readAt={data.data.readAt} /> : undefined}
      actions={
        <Button asChild variant="secondary" size="sm">
          <Link href={`/admin/filters?${filterQuery(filter)}`} aria-label="필터 설정"><SlidersHorizontal /><span className="hidden md:inline">필터 설정</span></Link>
        </Button>
      }
    >
      <div className={cn("space-y-6 transition-opacity", (pending || isPending) && "opacity-60")} aria-busy={pending || isPending}>
        <FilterBar filter={filter} onChange={apply} tab={tab} onTab={pick} />
        {data?.ok && data.data.notice && <p role="status" className="rounded-xl bg-warning-wash px-4 py-3 text-sm text-warning">{data.data.notice}</p>}
        {isPending ? <DotLoader label="지표를 불러오는 중…" /> : data && (data.ok ? <DashboardBody d={data.data} tab={tab} /> : <ReadFailure {...data} />)}
      </div>
    </AdminShell>
  );
}
