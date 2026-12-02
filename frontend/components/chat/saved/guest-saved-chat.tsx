"use client";

import { AppShell } from "@/components/app-shell";
import { DotLoader } from "@/components/ui/dot-loader";
import { useConversation } from "@/lib/chat/use-conversations";

import { Chat } from "../chat";
import { MissingChat } from "./missing-chat";
import { COPY } from "@/lib/copy";

// A guest's saved conversation, from this tab (sessionStorage: not known in the server render)
export function GuestSavedChat({ id }: { id: string }) {
  const local = useConversation(id);
  if (local === undefined) return <AppShell title={COPY.saved.loading.title} sub={COPY.saved.loading.sub}><DotLoader label={COPY.saved.loading.sub} /></AppShell>;
  if (local === null) {
    return (
      <AppShell title={COPY.saved.notFound}>
        <MissingChat
          title={COPY.saved.guestMissing.title}
          text={COPY.saved.guestMissing.text}
        />
      </AppShell>
    );
  }
  return <Chat key={local.id} id={id} initial={local} />;
}
