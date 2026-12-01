"use client";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { conversations } from "@/lib/chat/conversations";
import { useDeleteChat } from "@/lib/chat/use-chat-list";
import type { ConversationItem } from "@/types/account";
import { COPY } from "@/lib/copy";

// Confirm, then delete (member: DELETE /chat/{id}; guest: this browser + its server thread). Deleting the open
// conversation leaves it for a new one.
export function DeleteChatDialog({ item, member, activeId, onClose, onDeleted }: {
  item: ConversationItem | null;
  member: boolean;
  activeId?: string;
  onClose: () => void;
  onDeleted?: () => void;
}) {
  const router = useRouter();
  const del = useDeleteChat();
  return (
    <Dialog.Root open={item !== null} onOpenChange={(open) => { if (!open) { del.reset(); onClose(); } }}>
      <Dialog.Content variant="destructive">
        <Dialog.Title>{COPY.deleteChat.title}</Dialog.Title>
        <Dialog.Description>
          {COPY.deleteChat.text(item?.title ?? "", member)}
        </Dialog.Description>
        {del.error && <p role="alert" className="mt-4 rounded-lg bg-danger-wash px-3 py-2 text-[13px] text-danger">{del.error.message}</p>}
        <Dialog.Footer>
          <Dialog.Close asChild><Button variant="secondary">{COPY.deleteChat.cancel}</Button></Dialog.Close>
          <Button
            variant="destructive"
            disabled={del.isPending}
            onClick={() => {
              if (!item) return;
              const threadId = member ? item.id : (conversations.get(item.id)?.threadId ?? null);
              del.mutate({ id: item.id, threadId }, {
                onSuccess: () => {
                  onClose();
                  onDeleted?.();
                  if (item.id === activeId) router.push("/main");
                },
              });
            }}
          >
            {COPY.deleteChat.confirm}
          </Button>
        </Dialog.Footer>
      </Dialog.Content>
    </Dialog.Root>
  );
}
