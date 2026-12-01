"use client";

import { cn } from "cn";
import { PanelLeftClose, PanelLeftOpen } from "@/components/icons";
import type { ReactNode } from "react";
import { z } from "zod";

import { AccountMenu } from "@/components/account/account-menu";
import { BlueprintCursor } from "@/components/blueprint-cursor";
import { KakaoLoginButton } from "@/components/account/kakao-login-button";
import { LazyScrollProgress } from "@/components/motion/lazy";
import { MobileNav } from "@/components/nav/mobile-nav";
import { OfflineNotice } from "@/components/offline-notice";
import { SearchForm } from "@/components/nav/search-form";
import { SidebarContent } from "@/components/nav/sidebar-content";
import { useAuth } from "@/lib/auth/use-me";
import { usePersisted } from "@/lib/storage/use-persisted";
import { COPY } from "@/lib/copy";

// Sidebar + sticky header of every customer screen (prototype Layout): a member sees the account card and menu,
// a guest the Kakao login buttons (T3-11 Change 4). Notifications and help have no screen and are left out.
// One breakpoint, 768px (Tailwind md, T3-64): from there up the sidebar is shown; below it the header's ☰ opens
// the same sidebar as a drawer (MobileNav).
export function AppShell({ title, sub, actions, query, children }: {
  title?: string; // none: the header shows no page title (home)
  sub?: string;
  actions?: ReactNode;
  query?: string; // the search box value on the search page
  children: ReactNode;
}) {
  const auth = useAuth();
  const member = auth.status === "member";
  // from 768px up the header button folds the sidebar away; kept in this browser across visits
  const [collapsed, setCollapsed] = usePersisted("kosis.sidebar-collapsed.v1", z.boolean(), { area: "local", fallback: false });
  return (
    <div data-blueprint className="flex min-h-dvh">
      <LazyScrollProgress />
      <aside
        id="sidebar"
        inert={collapsed}
        className={cn(
          "ruler-y sticky top-0 hidden h-dvh shrink-0 overflow-hidden glass-pane border-line transition-[width] duration-200 motion-reduce:transition-none md:block",
          collapsed ? "w-0" : "w-64 border-r",
        )}
      >
        <div className="flex h-full w-64 flex-col"><SidebarContent /></div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <OfflineNotice />
        <header className="ruler-x sticky top-0 z-20 flex h-[72px] items-center gap-2 border-b border-line bg-surface/90 px-4 backdrop-blur md:gap-4 md:px-8">
          <MobileNav query={query} />
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-controls="sidebar"
            aria-expanded={!collapsed}
            aria-label={collapsed ? COPY.nav.sidebarOpen : COPY.nav.sidebarClose}
            title={collapsed ? COPY.nav.sidebarOpen : COPY.nav.sidebarClose}
            className="-ml-1.5 hidden size-10 shrink-0 items-center justify-center rounded-lg text-accent-fg hover:bg-brand-50 hover:text-brand-700 focus-visible:ring-4 focus-visible:ring-brand-fg/70 focus-visible:outline-none md:flex"
          >
            {collapsed ? <PanelLeftOpen size={20} /> : <PanelLeftClose size={20} />}
          </button>
          <div className="min-w-0 flex-1">
            {title && <h1 className="truncate text-lg font-semibold tracking-tight md:text-xl">{title}</h1>}
            {sub && <p className="truncate text-xs text-mute">{sub}</p>}
          </div>
          {actions}
          <SearchForm query={query} className="hidden w-72 lg:flex" />
          {member ? <AccountMenu /> : auth.status === "guest" && <KakaoLoginButton size="sm">{COPY.nav.login}</KakaoLoginButton>}
        </header>
        <main className="blueprint-ground flex-1 p-4 md:p-8">
          <BlueprintCursor />
          {children}
        </main>
      </div>
    </div>
  );
}
