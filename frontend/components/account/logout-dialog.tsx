"use client";

import { LogOut } from "@/components/icons";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useLogout } from "@/lib/auth/use-account-actions";
import { COPY } from "@/lib/copy";

// POST /auth/logout ends this device's session only (contract 6장; 204 even when it was already gone)
export function LogoutDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const router = useRouter();
  const action = useLogout(() => {
    onOpenChange(false);
    router.push("/logged-out");
  });
  const error = action.data?.ok === false ? action.data.message : null;

  return (
    <Dialog.Root open={open} onOpenChange={(o) => { onOpenChange(o); if (!o) action.reset(); }}>
      <Dialog.Content>
        <Dialog.Title>{COPY.logout.confirm}</Dialog.Title>
        <Dialog.Description>{COPY.logout.text}</Dialog.Description>
        {error && <p role="alert" className="mt-4 rounded-lg bg-danger-wash px-3 py-2 text-[13px] text-danger">{error}</p>}
        <Dialog.Footer>
          <Dialog.Close asChild><Button variant="secondary">{COPY.logout.cancel}</Button></Dialog.Close>
          <Button onClick={() => action.mutate()} disabled={action.isPending}><LogOut />{COPY.logout.action}</Button>
        </Dialog.Footer>
      </Dialog.Content>
    </Dialog.Root>
  );
}
