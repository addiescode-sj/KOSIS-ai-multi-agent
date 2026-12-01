import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { SavedChatHydration } from "@/components/chat/saved/saved-chat-hydration";

export default function Page({ params }: PageProps<"/chat/[id]">) {
  return (
    <Suspense fallback={<RouteLoading />}>
      <SavedChatHydration params={params} />
    </Suspense>
  );
}
