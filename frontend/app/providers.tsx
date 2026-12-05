"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import type { ReactNode } from "react";

import { ServerOffAlert } from "@/components/demo/server-off-alert";
import { getQueryClient } from "@/lib/query/client";

export function Providers({ children }: { children: ReactNode }) {
  // reducedMotion "user": motion components skip transform animations when the OS asks for less motion (T3-64).
  // LazyMotion is not here but around each animated part (components/motion/features.tsx): its async features
  // change a context when they arrive, and above the page that would make the streamed page client-render
  // instead of hydrate.
  return (
    <QueryClientProvider client={getQueryClient()}>
      <MotionConfig reducedMotion="user">{children}</MotionConfig>
      <ServerOffAlert />
    </QueryClientProvider>
  );
}
