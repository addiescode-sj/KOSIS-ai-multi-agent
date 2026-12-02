"use client";

import { useQuery } from "@tanstack/react-query";

import { ShieldCheck } from "@/components/icons";
import { rememberBack } from "@/lib/admin/back";
import { canEnterQuery } from "@/lib/admin/can-enter";

// The way to the operator screens, for operators only (T3-89). A plain link: next/link would prefetch /admin, and
// every prefetch asks the operator app (frontend/proxy.ts).
export function OperatorLink({ className }: { className: string }) {
  const { data: operator } = useQuery(canEnterQuery());
  if (operator !== true) return null;
  return (
    <a
      href="/admin"
      onClick={() => rememberBack(location.pathname + location.search + location.hash, Date.now())}
      className={className}
    >
      <ShieldCheck size={18} className="text-accent-fg" />운영자 페이지
    </a>
  );
}
