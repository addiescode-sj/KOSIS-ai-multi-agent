"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useTransition } from "react";
import { cn } from "cn";

import { DotLoader } from "@/components/ui/dot-loader";
import { count } from "@/lib/admin/format";
import { filterQuery, PERIOD_LABEL, USER_LABEL } from "@/lib/admin/filter";
import { logsQuery } from "@/lib/admin/queries";
import type { AdminFilter } from "@/lib/admin/schemas";
import type { LogAnalysis } from "@/lib/admin/screens";
import { DROPS, stepName } from "@/lib/admin/steps";

import { AdminShell } from "./admin-shell";
import { DataTable } from "./data-table";
import { MetricTile } from "./metric-tile";
import { NoData } from "./no-data";
import { useLabel } from "./operator-context";
import { Panel } from "./panel";
import { ReadFailure } from "./read-failure";
import { SelectField } from "./select-field";
import { ToggleField } from "./toggle-field";

export const ADMIN_LOGS = "/admin/analysis";

// `/admin/analysis` (T3-96): the analysis log of T3-98 over a period, for the team to look at: how questions were read,
// split and rewritten, and how each step went. The numbers are the operator app's (GET /admin/api/analysis/rewrites,
// kosis_store.log_metrics.ANALYSIS); this screen only lays them out. One question's steps are on its detail page.
export function LogsScreen({ filter }: { filter: AdminFilter }) {
  const { data, isPending } = useQuery(logsQuery(filter));
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const apply = (f: AdminFilter) => startTransition(() => router.replace(`${ADMIN_LOGS}?${filterQuery(f)}`, { scroll: false }));
  const range = data?.ok ? `${data.data.filter.start} ~ ${data.data.filter.end}` : null;
  return (
    <AdminShell title="로그 분석" sub={range ? `집계 기간: ${range} (KST, 어제까지) · 질문 하나의 단계는 질문 상세에서` : "질문을 어떻게 나누고 다시 써서 답했는지"}>
      <div className={cn("space-y-6 transition-opacity", (pending || isPending) && "opacity-60")} aria-busy={pending || isPending}>
        <div className="flex flex-wrap items-center gap-3">
          <SelectField className="block w-36" value={filter.period} options={PERIOD_LABEL} onChange={(period) => apply({ ...filter, period })} />
          <SelectField className="block w-36" value={filter.user} options={USER_LABEL} onChange={(user) => apply({ ...filter, user })} />
          <ToggleField label="내부 트래픽 포함" checked={filter.internal} onChange={(internal) => apply({ ...filter, internal })} />
        </div>
        {data?.ok && data.data.notice && <p role="status" className="rounded-xl bg-warning-wash px-4 py-3 text-sm text-warning">{data.data.notice}</p>}
        {isPending ? <DotLoader label="로그를 불러오는 중…" /> : data && (data.ok ? <Body a={data.data.analysis} /> : <ReadFailure {...data} />)}
      </div>
    </AdminShell>
  );
}

const pct = (v: number | null) => (v == null ? "–" : `${(v * 100).toFixed(1)}%`);
const ms = (v: number | null) => (v == null ? "–" : v >= 1000 ? `${(v / 1000).toFixed(1)}초` : `${Math.round(v)}ms`);

function Body({ a }: { a: LogAnalysis["analysis"] }) {
  const label = useLabel();
  const q = a.query_rewrites[0];
  const steps = a.step_health.filter((s) => s.kind !== "node" || s.errors > 0);
  return (
    <>
      <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-2">
        <Panel title="질문 해석 종류별 결과" sub="새 질문 · 나눠 묻기 · 이어 묻기 · 그 표에서 · 차트만">
          {a.read_kinds.length ? (
            <div className="mt-4">
              <DataTable right={[1, 2, 3, 4, 5]} cols={["해석", "질문", "답함", "거절", "되묻기", "실패"]}
                rows={a.read_kinds.map((r) => [r.rewrite_kind === "unknown" ? "기록 없음" : label("rewrite", r.rewrite_kind), count(r.n), count(r.answered), count(r.refused), count(r.clarify), count(r.failed)])} />
            </div>
          ) : <NoData why="이 기간에 질문이 없습니다." />}
        </Panel>
        <Panel title="나눠 물은 질문" sub="하위 질문이 2개 이상인 질문 (같은 표로 모여 한 번에 답한 것 포함)">
          {a.sub_question_counts.length ? (
            <div className="mt-4 space-y-5">
              <DataTable right={[1, 2, 3, 4]} cols={["하위 질문 수", "질문", "따로 답함", "같은 표로 한 번에", "답함"]}
                rows={a.sub_question_counts.map((r) => [`${r.n_sub_questions}개`, count(r.n), count(r.run_per_sub_question), count(r.merged_same_table), count(r.answered)])} />
              {a.split_by.length > 0 && (
                <DataTable right={[1, 2, 3]} cols={["나눈 주체", "질문", "답함", "답 못함"]}
                  rows={a.split_by.map((r) => [r.split_by === "llm" ? "LLM" : r.split_by === "rule" ? "규칙" : r.split_by, count(r.n), count(r.answered), count(r.not_answered)])} />
              )}
            </div>
          ) : <NoData why="이 기간에 나눠 물은 질문이 없습니다." />}
        </Panel>
      </div>

      <div className="grid items-start gap-4 md:gap-6 lg:grid-cols-2">
        <Panel title="검색용·계산용으로 다시 쓴 문장" sub="질문을 검색·계산에 맞게 다시 쓴 단계 (설정이 꺼져 있으면 0)">
          {q && q.turns > 0 ? (
            <div className="mt-4 space-y-5">
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
                <MetricTile tight label="다시 쓰기 단계가 돈 질문" value={count(q.turns)} />
                <MetricTile tight label="검색용 문장 씀" value={count(q.search_written)} />
                <MetricTile tight label="계산용 문장 씀" value={count(q.calc_written)} />
                <MetricTile tight label="검색용 버림" value={count(q.search_dropped)} />
                <MetricTile tight label="계산용 버림" value={count(q.calc_dropped)} />
                <MetricTile tight label="LLM 없이 넘어감" value={count(q.no_llm)} />
              </div>
              {a.query_drop_reasons.length > 0 && (
                <DataTable right={[2]} cols={["문장", "버린 이유", "건수"]}
                  rows={a.query_drop_reasons.map((r) => [r.stage === "search" ? "검색용" : r.stage === "calc" ? "계산용" : "지표별", `${DROPS[r.reason] ?? r.reason} 검사`, count(r.n)])} />
              )}
            </div>
          ) : <NoData why="이 기간에 다시 쓰기 단계가 돈 질문이 없습니다." />}
        </Panel>
        <Panel title="다른 문장으로 돈 질문의 결과" sub="검색·계산이 원래 질문이 아닌 하위 질문·다시 쓴 문장으로 돈 질문">
          {a.rewritten_input_outcomes.length ? (
            <div className="mt-4">
              <DataTable right={[1, 2, 3]} cols={["검색·계산 입력", "질문", "답함", "답한 비율"]}
                rows={a.rewritten_input_outcomes.map((r) => [r.input_differs ? "다른 문장" : "원래 질문", count(r.n), count(r.answered), pct(r.answered_share)])} />
              <p className="mt-3 text-xs text-mute">12/2(T3-98) 전에 쌓인 질문은 입력 기록이 없어 &quot;원래 질문&quot;으로 셉니다.</p>
            </div>
          ) : <NoData why="이 기간에 검색·계산 단계 기록이 없습니다." />}
        </Panel>
      </div>

      <Panel title="단계별 상태" sub="단계마다 실행 횟수 · 실패율 · 걸린 시간 p50 / p95 (내부 노드는 실패가 있을 때만)">
        {steps.length ? (
          <div className="mt-4">
            <DataTable right={[1, 2, 3, 4, 5]} cols={["단계", "실행", "실패", "실패율", "p50", "p95"]}
              rows={steps.map((s) => [
                <span key={s.name} className={s.errors > 0 ? "text-danger" : undefined}>{stepName({ name: s.name, kind: s.kind, model: s.kind === "llm" ? s.name : null })}</span>,
                count(s.n), count(s.errors), pct(s.error_rate), ms(s.p50_ms), ms(s.p95_ms),
              ])} />
          </div>
        ) : <NoData why="이 기간에 단계 기록이 없습니다." />}
      </Panel>
    </>
  );
}
