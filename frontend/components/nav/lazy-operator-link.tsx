"use client";

import { lazy, Suspense } from "react";

import { useHydrated } from "@/lib/use-hydrated";

const Real = lazy(() => import("./operator-link").then((m) => ({ default: m.OperatorLink })));

// The operator link as its own chunk, after hydration (as LazyDrawer; not next/dynamic, see components/motion/lazy):
// the server HTML and the first screen's JS hold nothing of it.
export function LazyOperatorLink({ className }: { className: string }) {
  const hydrated = useHydrated();
  if (!hydrated) return null;
  return (
    <Suspense fallback={null}>
      <Real className={className} />
    </Suspense>
  );
}
