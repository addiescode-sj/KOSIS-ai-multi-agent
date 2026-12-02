"use client";

import { Activity, ArrowLeft, ExternalLink, House, Inbox, LayoutDashboard, ListChecks, LogOut, ShieldCheck, SlidersHorizontal } from "@/components/icons";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "cn";

import { BrandLogo } from "@/components/brand-logo";
import { SERVICE_HOME, takeBack } from "@/lib/admin/back";

import { useOperator } from "./operator-context";

export const ADMIN_HOME = "/admin";
export const ADMIN_METRICS = "/admin/metrics";

const NAV = [
  { href: ADMIN_HOME, label: "홈", icon: House },
  { href: ADMIN_METRICS, label: "메트릭 대시보드", icon: LayoutDashboard },
  { href: "/admin/questions", label: "질문 검수", icon: ListChecks },
  { href: "/admin/analysis", label: "로그 분석", icon: Activity },
  { href: "/admin/feedback", label: "👎 처리함", icon: Inbox },
  { href: "/admin/filters", label: "필터 설정", icon: SlidersHorizontal },
] as const;

const current = (pathname: string, href: string) => (href === ADMIN_HOME ? pathname === href : pathname.startsWith(href));

// What the dark operator sidebar holds (design mockup AdminLayout, T3-65): logo, menu, shortcuts and the operator
// card with logout. One component for both places it shows (T3-74): the <aside> from 768px up and the drawer below.
// The logout state lives in AdminShell so both show the same "로그아웃 중…".
export function AdminSidebarContent({ leaving, loggingOut, onLogout }: { leaving: string | null; loggingOut: boolean; onLogout: () => void }) {
  const pathname = usePathname();
  const me = useOperator();
  const side = "flex h-10 items-center gap-3 rounded-lg px-3 text-[14px] text-white/60 hover:bg-white/5 hover:text-white";
  return (
    <>
      <div className="flex h-[72px] shrink-0 items-center gap-2.5 border-b border-white/10 px-6">
        {/* the navy logo drawn white straight on the dark sidebar, no light box (T3-77) */}
        <BrandLogo height={24} className="brightness-0 invert" />
        <p className="text-[11px] font-medium text-brand-300">Admin Console</p>
      </div>
      <nav aria-label="운영자 메뉴" className="flex-1 space-y-1 overflow-y-auto p-4">
        <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-white/40">운영</p>
        {NAV.map((n) => (
          <Link
            key={n.href}
            href={n.href}
            aria-current={current(pathname, n.href) ? "page" : undefined}
            className={cn(
              "flex h-10 w-full items-center gap-3 rounded-lg px-3 text-[14px] transition-colors",
              current(pathname, n.href) ? "bg-white/10 font-semibold text-white" : "text-white/60 hover:bg-white/5 hover:text-white",
            )}
          >
            <n.icon size={18} />
            <span className="flex-1 text-left">{n.label}</span>
          </Link>
        ))}
        <p className="px-3 pb-2 pt-6 text-[11px] font-semibold uppercase tracking-wider text-white/40">바로가기</p>
        {me.grafana && (
          <a href={me.grafana} target="_blank" rel="noreferrer" className={side}>
            <Activity size={18} />
            <span className="flex-1">Grafana 로그·추적</span>
            <ExternalLink size={13} className="opacity-50" />
          </a>
        )}
        <a
          href={SERVICE_HOME}
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey) return; // a new tab: the plain start page
            e.preventDefault();
            location.assign(takeBack(location.origin, Date.now())); // full load, as the service's own /main links
          }}
          className={side}
        >
          <ArrowLeft size={18} />
          서비스로 돌아가기
        </a>
        <a href="/admin/classic" className={side} title="T3-57 화면. QA가 끝나면 지웁니다">
          <ExternalLink size={18} />
          이전 운영 화면
        </a>
      </nav>
      <div className="border-t border-white/10 p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
        <div className="flex items-center gap-3 rounded-xl bg-white/5 p-3">
          <span className="flex size-9 items-center justify-center rounded-full bg-brand-600 text-sm font-semibold">
            <ShieldCheck size={16} />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{me.name ?? "운영자"}</p>
            <p className="truncate text-xs text-white/50">{leaving ?? "카카오 로그인 · 허용 목록"}</p>
          </div>
          <button type="button" onClick={onLogout} disabled={loggingOut} className="rounded-md p-1.5 text-white/50 hover:bg-white/10 hover:text-white" aria-label="로그아웃">
            <LogOut size={16} />
          </button>
        </div>
      </div>
    </>
  );
}
