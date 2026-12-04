import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { AdminGate } from "@/components/admin/admin-gate";
import { LogsScreen } from "@/components/admin/logs-screen";
import { filterFrom } from "@/lib/admin/filter";

// The log analysis screen (T3-96): the filter from the address, the numbers read in the browser
export default function Page({ searchParams }: PageProps<"/admin/analysis">) {
  return (
    <AdminGate>
      <Suspense fallback={<RouteLoading />}>
        {searchParams.then((p) => <LogsScreen filter={filterFrom(p)} />)}
      </Suspense>
    </AdminGate>
  );
}
