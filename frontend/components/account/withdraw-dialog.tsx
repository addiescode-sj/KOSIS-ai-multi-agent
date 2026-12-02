"use client";

import { Check } from "@/components/icons";
import { useRouter } from "next/navigation";
import { Checkbox } from "radix-ui";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useWithdraw } from "@/lib/auth/use-account-actions";
import { useChatList } from "@/lib/chat/use-chat-list";
import { COPY } from "@/lib/copy";

// Withdrawal calls DELETE /auth/me (lib/auth/use-account-actions). The screen moves on to "탈퇴 완료" only when the server says it is done;
// otherwise it says it could not. The count shown is the
// server's conversation list; the feedback count has no source and is not shown.
export function WithdrawDialog({ open, onOpenChange, provider }: { open: boolean; onOpenChange: (open: boolean) => void; provider: string }) {
  const router = useRouter();
  const list = useChatList();
  const [agree, setAgree] = useState(false);
  const action = useWithdraw(() => {
    onOpenChange(false);
    router.push("/withdrawn");
  });
  const error = action.data?.ok === false ? action.data.message : null;

  function change(o: boolean) {
    onOpenChange(o);
    if (!o) { setAgree(false); action.reset(); }
  }

  const count = list.loading ? COPY.withdraw.count.loading : list.error ? COPY.withdraw.count.failed : COPY.withdraw.count.n(list.items.length, list.more);
  return (
    <Dialog.Root open={open} onOpenChange={change}>
      <Dialog.Content variant="destructive">
        <Dialog.Title>{COPY.withdraw.title}</Dialog.Title>
        <Dialog.Description>{COPY.withdraw.text}</Dialog.Description>
        <ul className="mt-4 space-y-2 rounded-xl bg-canvas p-4 text-sm text-sub">
          <li className="flex justify-between"><span>{COPY.withdraw.chats}</span><span className="font-medium text-ink">{count}</span></li>
          <li className="flex justify-between"><span>{COPY.withdraw.feedback}</span><span className="font-medium text-ink">{COPY.withdraw.allDeleted}</span></li>
          <li className="flex justify-between"><span>{COPY.withdraw.loginInfo}</span><span className="font-medium text-ink">{provider}</span></li>
        </ul>
        <p className="mt-3 text-xs leading-relaxed text-sub">{COPY.withdraw.kakaoNote}</p>
        <label className="mt-4 flex cursor-pointer items-start gap-2.5 text-sm">
          <Checkbox.Root
            checked={agree}
            onCheckedChange={(v) => setAgree(v === true)}
            className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded border border-line bg-surface data-[state=checked]:border-danger data-[state=checked]:bg-danger-fill"
          >
            <Checkbox.Indicator className="text-white"><Check size={12} strokeWidth={3} /></Checkbox.Indicator>
          </Checkbox.Root>
          <span>{COPY.withdraw.agree}</span>
        </label>
        {error && <p role="alert" className="mt-4 rounded-lg bg-danger-wash px-3 py-2 text-[13px] text-danger">{error}</p>}
        <Dialog.Footer>
          <Dialog.Close asChild><Button variant="secondary">{COPY.withdraw.cancel}</Button></Dialog.Close>
          <Button variant="destructive" disabled={!agree || action.isPending} onClick={() => action.mutate()}>{COPY.withdraw.action}</Button>
        </Dialog.Footer>
      </Dialog.Content>
    </Dialog.Root>
  );
}
