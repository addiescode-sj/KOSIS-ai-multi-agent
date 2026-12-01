"use client";

import { useMemo } from "react";

import { AppShell } from "@/components/app-shell";
import { conversationFrom } from "@/lib/chat/restore";
import { useMemberChat } from "@/lib/chat/use-chat-list";

import { Chat } from "../chat";
import { MissingChat } from "./missing-chat";
import { COPY } from "@/lib/copy";

// A member's saved conversation, from the server (GET /chat/{id})
export function MemberSavedChat({ id }: { id: string }) {
  const read = useMemberChat(id);
  const conversation = useMemo(() => (read.status === "ready" ? conversationFrom(read.chat) : null), [read]);
  if (read.status === "missing") {
    return (
      <AppShell title={COPY.saved.notFound}>
        <MissingChat title={COPY.saved.memberMissing.title} text={COPY.saved.memberMissing.text} />
      </AppShell>
    );
  }
  if (read.status === "error" || !conversation) {
    const message = read.status === "error" ? read.message : COPY.saved.readFailed;
    return (
      <AppShell title={COPY.saved.readFailed}>
        <MissingChat title={COPY.saved.readFailed} text={COPY.saved.retryLater(message)} />
      </AppShell>
    );
  }
  return <Chat key={conversation.id} id={id} initial={conversation} />;
}
