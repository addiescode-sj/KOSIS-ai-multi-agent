import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { AdminGate } from "@/components/admin/admin-gate";
import { DashboardScreen } from "@/components/admin/dashboard-screen";
import { filterFrom, tabFrom } from "@/lib/admin/filter";

// The metrics dashboard (T3-65, real numbers since T3-66): the filter and the tab (T3-77) from the address, the numbers read in the browser
export default function Page({ searchParams }: PageProps<"/admin/metrics">) {
  return (
    <AdminGate>
      <Suspense fallback={<RouteLoading />}>
        {searchParams.then((p) => <DashboardScreen filter={filterFrom(p)} tab={tabFrom(p)} />)}
      </Suspense>
    </AdminGate>
  );
}
