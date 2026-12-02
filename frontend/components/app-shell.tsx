"use client";

import { cn } from "cn";
import { MessageSquarePlus, PanelLeftClose, PanelLeftOpen } from "@/components/icons";
import type { ReactNode } from "react";
import { z } from "zod";

import { AccountMenu } from "@/components/account/account-menu";
import { BlueprintCursor } from "@/components/blueprint-cursor";
import { KakaoLoginButton } from "@/components/account/kakao-login-button";
import { MobileNav } from "@/components/nav/mobile-nav";
import { OfflineNotice } from "@/components/offline-notice";
import { SkipLink } from "@/components/skip-link";
import { HeaderSearch } from "@/components/nav/header-search";
import { SidebarContent } from "@/components/nav/sidebar-content";
import { useAuth } from "@/lib/auth/use-me";
import { usePersisted } from "@/lib/storage/use-persisted";
import { PAGE_COLUMN, PageWidth } from "@/lib/ui/page-layout";
import { COPY } from "@/lib/copy";

// Sidebar + sticky header of every customer screen (prototype Layout): a member sees the account card and menu,
// a guest the Kakao login buttons (T3-11 Change 4). Notifications and help have no screen and are left out.
// One breakpoint, 768px (Tailwind md, T3-64): from there up the sidebar is shown; below it the header's ☰ opens
// the same sidebar as a drawer (MobileNav).
export function AppShell({ title, sub, actions, query, width = PageWidth.TEXT, children }: {
  title?: string; // none: the header shows no page title (home)
  sub?: string;
  actions?: ReactNode;
  query?: string; // the search box value on the search page
  width?: PageWidth; // the page column's max width; its left/top edge is fixed (lib/ui/page-layout)
  children: ReactNode;
}) {
  const auth = useAuth();
  const member = auth.status === "member";
  // from 768px up the header button folds the sidebar away; kept in this browser across visits
  const [collapsed, setCollapsed] = usePersisted("kosis.sidebar-collapsed.v1", z.boolean(), { area: "local", fallback: false });
  return (
    <div data-blueprint className="flex min-h-dvh">
      <SkipLink />
      <aside
        id="sidebar"
        inert={collapsed}
        className={cn(
          "ruler-y sticky top-0 hidden h-dvh shrink-0 overflow-hidden glass-pane border-line transition-[width] duration-200 motion-reduce:transition-none md:block",
          // folded: a 12px strip stays so the ruler (and the scroll progress on it) is still there
          collapsed ? "w-3 border-r" : "w-64 border-r",
        )}
      >
        <div className={cn("flex h-full w-64 flex-col", collapsed && "invisible")}><SidebarContent /></div>
        {/* scroll progress: the ruler ticks fill in from the top (.ruler-progress, globals.css) */}
        <span aria-hidden className="ruler-progress" />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <OfflineNotice />
        <header className="ruler-x sticky top-0 z-20 flex h-[72px] items-center gap-2 border-b border-line glass-pane glass-pane-scroll px-4 md:gap-4 md:px-8">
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
          {/* A plain link, like the sidebar's: /main swaps its URL to /chat/<id> in place, so a client-side
              navigation to /main could land on the same, already-filled page */}
          <a href="/main" aria-label={COPY.nav.newChat} title={COPY.nav.newChat}
            className="-mr-1.5 flex size-10 shrink-0 items-center justify-center rounded-lg text-accent-fg hover:bg-brand-50 hover:text-brand-700 focus-visible:ring-4 focus-visible:ring-brand-fg/70 focus-visible:outline-none">
            <MessageSquarePlus size={20} />
          </a>
          <HeaderSearch query={query} />
          {member ? <AccountMenu /> : auth.status === "guest" && <KakaoLoginButton size="sm">{COPY.nav.login}</KakaoLoginButton>}
        </header>
        {/* overflow-x-clip: the conversation's glow (.lit-surface) reaches past the padding below 768px (WCAG 1.4.10 reflow,
            T3-78); clip, unlike hidden, keeps the sticky question box working */}
        <main id="main" tabIndex={-1} className="blueprint-ground flex-1 overflow-x-clip p-4 outline-none md:overflow-x-visible md:p-8">
          <BlueprintCursor />
          <div className={cn(PAGE_COLUMN, width)}>{children}</div>
        </main>
      </div>
    </div>
  );
}
