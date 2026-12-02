"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { LazyScrollProgress } from "@/components/motion/lazy";
import { LazyDrawer } from "@/components/nav/lazy-drawer";
import { SkipLink } from "@/components/skip-link";
import { useLogout } from "@/lib/auth/use-account-actions";
import { queryKeys } from "@/lib/query/keys";

import { AdminSidebarContent } from "./admin-sidebar";

export { ADMIN_HOME, ADMIN_METRICS } from "./admin-sidebar";

// Dark sidebar + sticky header of every operator screen (design mockup AdminLayout, T3-65). Drawn only inside an
// operator page (AdminGate): the name and the links come from the operator app's /admin/api/me.
// One breakpoint, 768px (T3-74, as the customer screens in T3-64): from there up the sidebar is shown; below it the
// header's ☰ opens the same sidebar as a drawer. On a phone `status` (when the numbers were read) moves under the
// title so the title keeps its room.
export function AdminShell({ title, sub, actions, status, children }: {
  title: string;
  sub?: string;
  actions?: ReactNode;
  status?: ReactNode;
  children: ReactNode;
}) {
  const router = useRouter();
  const client = useQueryClient();
  const out = useLogout(() => {
    client.removeQueries({ queryKey: queryKeys.admin }); // nothing of the operator screens stays in this tab
    router.replace("/");
  });
  const leaving = out.isPending ? "로그아웃 중…" : out.data && !out.data.ok ? out.data.message : null;
  const sidebar = <AdminSidebarContent leaving={leaving} loggingOut={out.isPending} onLogout={() => out.mutate()} />;
  return (
    <div className="flex min-h-dvh">
      <SkipLink />
      <LazyScrollProgress />
      <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col bg-deep text-white md:flex">{sidebar}</aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex min-h-[72px] items-center gap-2 border-b border-line bg-surface/90 px-4 py-2 backdrop-blur md:gap-4 md:px-8">
          <LazyDrawer title="운영자 메뉴" contentClassName="bg-deep text-white" closeClassName="text-white/60 hover:bg-white/10 hover:text-white">
            {() => sidebar}
          </LazyDrawer>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-lg font-semibold tracking-tight md:text-xl">{title}</h1>
            {sub && <p className="truncate text-xs text-mute">{sub}</p>}
            {status && <div className="mt-0.5 md:hidden">{status}</div>}
          </div>
          {actions}
          {status && <div className="hidden md:block">{status}</div>}
        </header>
        <main id="main" tabIndex={-1} className="min-w-0 flex-1 p-4 outline-none md:p-8">{children}</main>
      </div>
    </div>
  );
}
