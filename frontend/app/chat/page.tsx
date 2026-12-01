import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { ChatListHydration } from "./chat-list-hydration";
import { ConversationList } from "./conversation-list";

// `/chat`: a member's conversations from the account (GET /chat, prefetched on the server and streamed in), or a
// guest's saved in this tab.
export default function Page() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <ChatListHydration>
        <ConversationList />
      </ChatListHydration>
    </Suspense>
  );
}
