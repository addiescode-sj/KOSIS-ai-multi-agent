"use client";

import { lazy, Suspense, useRef } from "react";

import { preloadMotionFeatures } from "@/components/motion/features";
import { useHydrated } from "@/lib/use-hydrated";

import type { StoryText } from "./story-layout";
import { StoryStatic } from "./story-static";

// The landing story's scroll code (motion's scroll hooks + its features) loads as its own chunk once the page is
// live, like the app's scroll effects (components/motion/lazy.tsx, T3-64): the first screen's JS stays small and the
// server HTML matches the first client render. Until then, and if it fails, the first plate shows fully drawn.
const Motion = lazy(() =>
  Promise.all([import("./story-motion"), preloadMotionFeatures()]).then(([m]) => ({ default: m.StoryMotion })),
);

export function LazyStory({ t, label }: { t: StoryText; label: string }) {
  const box = useRef<HTMLElement>(null);
  const hydrated = useHydrated();
  return (
    <section ref={box} id="examples" aria-label={label} className="relative z-10 h-[320vh] border-t border-line bg-surface md:h-[340vh]">
      {hydrated ? (
        <Suspense fallback={<StoryStatic t={t} />}>
          <Motion t={t} target={box} />
        </Suspense>
      ) : (
        <StoryStatic t={t} />
      )}
    </section>
  );
}
