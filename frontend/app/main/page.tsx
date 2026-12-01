import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { NewChat } from "@/components/chat/entries";

export default function Page() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <NewChat />
    </Suspense>
  );
}
