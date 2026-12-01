"use client";

import { Menu } from "@/components/icons";
import { lazy, Suspense } from "react";
import { cn } from "cn";

import { COPY } from "@/lib/copy";
import { useHydrated } from "@/lib/use-hydrated";

import type { DrawerProps } from "./drawer";
import { TRIGGER, TRIGGER_COLORS } from "./drawer-style";

const Real = lazy(() => import("./drawer").then((m) => ({ default: m.Drawer })));

// The menu drawer with its code (Radix Dialog) loaded once the page is live, not in the first screen's JS (T3-74):
// the operator screens use no other dialog. Until then the same ☰ button stands in (it opens nothing yet; the code
// arrives right after hydration).
export function LazyDrawer(props: DrawerProps) {
  const hydrated = useHydrated();
  const stand = (
    <button type="button" aria-label={COPY.nav.open} aria-expanded={false} className={cn(TRIGGER, props.triggerClassName ?? TRIGGER_COLORS)}>
      <Menu size={22} />
    </button>
  );
  if (!hydrated) return stand;
  return (
    <Suspense fallback={stand}>
      <Real {...props} />
    </Suspense>
  );
}
