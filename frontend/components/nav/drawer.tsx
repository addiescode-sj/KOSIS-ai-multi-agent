"use client";

import { Menu, X } from "@/components/icons";
import { Dialog } from "radix-ui";
import { useEffect, useState, type ReactNode } from "react";
import { cn } from "cn";

import { COPY } from "@/lib/copy";

import { TRIGGER, TRIGGER_COLORS } from "./drawer-style";

// The ☰ button and the menu drawer that slides in from the left below 768px (T3-64, shared with the operator screens
// in T3-74). Radix Dialog gives the focus trap, Esc / outside click, scroll lock and aria-expanded. It closes on any
// link inside (a same-page link or a full-load link does not change the path) and when the window grows to 768px
// (the drawer is hidden there, but its scroll lock would stay). children gets `close` (e.g. for a search). A dialog
// opened from inside stacks on top, so the drawer stays open under it.
export type DrawerProps = Parameters<typeof Drawer>[0];

export function Drawer({ title, contentClassName, closeClassName, triggerClassName, children }: {
  title: string; // read out, not shown
  contentClassName?: string; // the drawer's own colors
  closeClassName?: string; // the ✕ button's colors
  triggerClassName?: string; // the ☰ button's colors
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false); // closed on the server and the first render: no hydration difference

  useEffect(() => {
    const wide = window.matchMedia("(min-width: 768px)");
    const close = (e: MediaQueryListEvent) => { if (e.matches) setOpen(false); };
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger
        aria-label={COPY.nav.open}
        className={cn(TRIGGER, triggerClassName ?? TRIGGER_COLORS)}
      >
        <Menu size={22} />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-gray-900/40 backdrop-blur-[2px] data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-reduce:animate-none md:hidden" />
        <Dialog.Content
          aria-describedby={undefined}
          onClick={(e) => { if ((e.target as HTMLElement).closest("a")) setOpen(false); }}
          className={cn(
            "fixed inset-y-0 left-0 z-50 flex h-dvh w-72 max-w-[85vw] flex-col shadow-2xl duration-200 data-[state=closed]:animate-out data-[state=closed]:slide-out-to-left data-[state=open]:animate-in data-[state=open]:slide-in-from-left motion-reduce:animate-none md:hidden",
            contentClassName ?? "glass-strong",
          )}
        >
          <Dialog.Title className="sr-only">{title}</Dialog.Title>
          {children(() => setOpen(false))}
          <Dialog.Close
            aria-label={COPY.nav.close}
            className={cn(
              "absolute top-4 right-3 flex size-10 cursor-pointer items-center justify-center rounded-lg focus-visible:ring-4 focus-visible:ring-brand-fg/70 focus-visible:outline-none",
              closeClassName ?? "text-mute hover:bg-surface-2",
            )}
          >
            <X size={20} />
          </Dialog.Close>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
