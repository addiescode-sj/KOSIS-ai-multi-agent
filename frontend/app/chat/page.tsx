import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { Card } from "@/components/ui/card";

import { ChatListHydration } from "./chat-list-hydration";
import { ConversationList } from "./conversation-list";
import { COPY } from "@/lib/copy";
import { PageWidth } from "@/lib/ui/page-layout";

// `/chat`: a member's conversations from the account (GET /chat, prefetched on the server and streamed in), or a
// guest's saved in this tab.
export default function Page() {
  return (
    <Suspense
      fallback={
        <AppShell title={COPY.list.title} width={PageWidth.LIST}>
          <Card className="px-5 py-12 text-center text-sm text-sub">{COPY.list.loading}</Card>
        </AppShell>
      }
    >
      <ChatListHydration>
        <ConversationList />
      </ChatListHydration>
    </Suspense>
  );
}
