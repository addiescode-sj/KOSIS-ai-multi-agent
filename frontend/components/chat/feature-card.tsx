"use client";

import type { ReactNode } from "react";

import { useLit } from "@/lib/ui/use-lit";

// A home value card (정확한 수치 · 명확한 출처 · 자연어 검색) that lights from where the pointer is (T3-71).
export function FeatureCard({ children }: { children: ReactNode }) {
  const lit = useLit();
  return (
    <div onPointerMove={lit.onPointerMove} className="lit lit-solid group h-full rounded-2xl p-5">
      {children}
    </div>
  );
}
