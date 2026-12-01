import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { ChatListHydration } from "@/app/chat/chat-list-hydration";
import { SettingsScreen } from "@/components/settings/settings-screen";

// The withdrawal dialog counts the member's saved conversations: the list starts on the server (streamed in)
export default function Page() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <ChatListHydration>
        <SettingsScreen />
      </ChatListHydration>
    </Suspense>
  );
}
