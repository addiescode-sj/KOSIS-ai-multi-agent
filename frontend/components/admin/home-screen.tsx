"use client";

import { DotLoader } from "@/components/ui/dot-loader";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { cn } from "cn";

import { Card } from "@/components/ui/card";
import { kstTime, numberPart, secPart } from "@/lib/admin/format";
import { homeQuery } from "@/lib/admin/queries";
import type { Home } from "@/lib/admin/screens";

import { AdminShell } from "./admin-shell";
import { CountNumber } from "./count-number";
import { DataTable } from "./data-table";
import { useLabel } from "./operator-context";
import { Panel } from "./panel";
import { ReadFailure } from "./read-failure";

// `/admin`: today at a glance (KST 00:00 until now) and what needs a look: the last error and drop-off questions of
// the week, the newest thumbs-down not handled yet. Read again every minute (as the T3-57 home refreshed).
export function HomeScreen() {
  const { data, isPending } = useQuery(homeQuery());
  return (
    <AdminShell title="운영 홈" sub="오늘 0시(KST)부터 지금까지 · 1분마다 다시 읽음">
      {isPending ? <DotLoader label="불러오는 중…" /> : data && (data.ok ? <Body h={data.data} /> : <ReadFailure {...data} />)}
    </AdminShell>
  );
}

function Body({ h }: { h: Home }) {
  const label = useLabel();
  const health = [
    { name: "DB", state: h.db_ok ? "정상" : "연결 안 됨", tone: h.db_ok ? "up" : "down" },
    { name: "서비스", state: "확인 안 됨", tone: "unknown" },
    { name: "GPU", state: "확인 안 됨", tone: "unknown" },
    { name: "배포 판", state: "확인 안 됨", tone: "unknown" },
  ] as const;
  const today = [
    // the numbers count up when they come into view (T3-74); a missing p95 stays "–"
    { name: "질문", value: <CountNumber part={numberPart(h.questions, "")} unit="" /> },
    { name: "오류·실패", value: <CountNumber part={numberPart(h.errors, "")} unit="" />, bad: h.errors > 0 },
    { name: "답 전 이탈", value: <CountNumber part={numberPart(h.aborted, "")} unit="" /> },
    { name: "응답 시간 p95", value: h.p95 == null ? "–" : <CountNumber part={secPart(h.p95)} unit="초" /> },
    { name: "👎 새 글", value: <CountNumber part={numberPart(h.new_down, "")} unit="" />, href: "/admin/feedback", bad: h.new_down > 0 },
  ];
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 md:gap-4">
        {health.map((c) => (
          <Card key={c.name} className="flex items-center gap-3 p-4" title={c.tone === "unknown" ? "Prometheus 설치 뒤 표시합니다" : undefined}>
            <span className={cn("size-2.5 rounded-full", c.tone === "up" ? "bg-success" : c.tone === "down" ? "bg-danger" : "bg-line-strong")} />
            <span className="text-sm text-sub">{c.name}</span>
            <span className={cn("ml-auto text-sm font-semibold", c.tone === "unknown" ? "text-mute" : c.tone === "down" ? "text-danger" : "text-ink")}>{c.state}</span>
          </Card>
        ))}
      </div>

      <Card className="flex flex-wrap gap-px overflow-hidden bg-line">
        {today.map((t) => (
          <div key={t.name} className="min-w-32 flex-1 bg-card p-4 md:p-5">
            <p className="text-[13px] text-sub">{t.name}</p>
            <p className={cn("mt-1 text-[28px] font-semibold tracking-tight", t.bad && "text-danger")}>
              {t.href ? <Link href={t.href} className="hover:underline">{t.value}</Link> : t.value}
            </p>
          </div>
        ))}
      </Card>

      <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-2">
        <Panel title="최근 오류·이탈 질문" sub="최근 7일, 새것부터 5개" action={<Link href="/admin/questions" className="text-[13px] text-brand-fg hover:underline">질문 검수 →</Link>}>
          {h.problems.length === 0 ? (
            <p className="mt-5 text-sm text-mute">최근 7일에 오류·이탈 질문이 없습니다.</p>
          ) : (
            <div className="mt-4">
              <DataTable
                cols={["시각", "결과", ""]}
                right={[2]}
                rows={h.problems.map((t) => [
                  kstTime(t.created_at),
                  `${label("outcome", t.outcome)}${t.failed_stage ? ` · ${label("stage", t.failed_stage)}` : ""}`,
                  <Link key="go" href={`/admin/questions/${t.request_id}`} className="text-brand-fg hover:underline">상세</Link>,
                ])}
              />
            </div>
          )}
        </Panel>
        <Panel title="👎 새 글" sub="아직 처리하지 않은 것, 새것부터 5개" action={<Link href="/admin/feedback" className="text-[13px] text-brand-fg hover:underline">👎 처리함 →</Link>}>
          {h.inbox.length === 0 ? (
            <p className="mt-5 text-sm text-mute">새 👎가 없습니다.</p>
          ) : (
            <div className="mt-4">
              <DataTable
                cols={["받은 시각", "이유", ""]}
                right={[2]}
                rows={h.inbox.map((r) => [
                  kstTime(r.received_at),
                  label("down", r.choice, "선택 안 함"),
                  <Link key="go" href={`/admin/questions/${r.request_id}`} className="text-brand-fg hover:underline">처리</Link>,
                ])}
              />
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
