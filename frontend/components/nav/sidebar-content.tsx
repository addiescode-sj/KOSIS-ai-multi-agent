"use client";

import { History, MessageSquarePlus, Settings } from "@/components/icons";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { cn } from "cn";

import { AccountCard } from "@/components/account/account-card";
import { BrandLogo } from "@/components/brand-logo";
import { AuthNotice } from "@/components/account/auth-notice";
import { LOGIN_PROMPT, LoginPrompt, LoginPromptLayout } from "@/components/account/login-prompt";
import { useAuth } from "@/lib/auth/use-me";
import { COPY } from "@/lib/copy";

import { LazyOperatorLink } from "./lazy-operator-link";

const NAV = [
  { href: "/main", label: COPY.nav.newChat, icon: MessageSquarePlus, active: (p: string) => p === "/main" || p.startsWith("/chat/") },
  { href: "/chat", label: COPY.nav.chats, icon: History, active: (p: string) => p === "/chat" },
];

const ITEM = "flex h-10 items-center gap-3 rounded-lg px-3 text-[14px] transition-colors";
// current page: a wash plus a 2px light bar at the sidebar edge (T3-71)
const ON = "relative bg-brand-50 font-semibold text-ink before:absolute before:inset-y-2.5 before:-left-4 before:w-0.5 before:rounded-full before:bg-brand-fg before:shadow-[0_0_12px_var(--color-brand-500)]";
const OFF = "text-sub hover:bg-surface-2 hover:text-ink";

// What the sidebar holds (prototype Layout): logo, menu, 설정, and the account card for a member or the Kakao login
// prompt for a guest. One component for both places it shows (T3-64): the desktop <aside> (768px and up) and the
// mobile drawer (below 768px), so the two never drift apart. `search` sits under the logo (the drawer passes one).
export function SidebarContent({ search }: { search?: ReactNode }) {
  const pathname = usePathname();
  const auth = useAuth();
  const member = auth.status === "member";
  return (
    <>
      {/* full load on purpose, see NAV below */}
      <a href="/main" className="flex h-[72px] shrink-0 items-center border-b border-line px-6">
        <BrandLogo />
      </a>
      {search && <div className="px-4 pt-4">{search}</div>}
      <nav aria-label={COPY.nav.main} className="flex-1 space-y-1 overflow-y-auto p-4">
        {NAV.map((n) => {
          // A plain link for "새 대화": the `/main` page swaps its URL to /chat/<id> in place, so a client-side
          // navigation to `/main` could land on the same, already-filled page.
          const Item = n.href === "/main" ? "a" : Link;
          return (
            <Item key={n.href} href={n.href} aria-current={n.active(pathname) ? "page" : undefined} className={cn(ITEM, n.active(pathname) ? ON : OFF)}>
              <n.icon size={18} className="text-accent-fg" />
              {n.label}
            </Item>
          );
        })}
        <p className="px-3 pt-6 pb-2 text-[11px] font-semibold tracking-wider text-mute uppercase">{COPY.nav.more}</p>
        <Link href={member ? "/settings" : "/login?next=%2Fsettings"} aria-current={pathname === "/settings" ? "page" : undefined} className={cn(ITEM, pathname === "/settings" ? ON : OFF)}>
          <Settings size={18} className="text-accent-fg" />{COPY.nav.settings}
        </Link>
        {member && <LazyOperatorLink className={cn(ITEM, OFF)} />}
      </nav>
      <div className="border-t border-line p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
        {auth.status === "member" ? <AccountCard /> : auth.status === "error" ? <AuthNotice message={auth.message} /> : <LoginPrompt layout={LoginPromptLayout.SIDEBAR} message={LOGIN_PROMPT.GUEST_TAB} />}
      </div>
    </>
  );
}
