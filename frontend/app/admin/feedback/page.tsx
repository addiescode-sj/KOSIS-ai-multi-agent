import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { AdminGate } from "@/components/admin/admin-gate";
import { FeedbackScreen } from "@/components/admin/feedback-screen";
import { addressQuery, INBOX_KEYS } from "@/lib/admin/address";

// The thumbs-down inbox: filter in the address, a review form per row
export default function Page({ searchParams }: PageProps<"/admin/feedback">) {
  return (
    <AdminGate>
      <Suspense fallback={<RouteLoading />}>
        {searchParams.then((p) => {
          const query = addressQuery(p, INBOX_KEYS);
          return <FeedbackScreen key={query} query={query} />;
        })}
      </Suspense>
    </AdminGate>
  );
}
