"use client";

import { useQuery } from "@tanstack/react-query";

import { DotLoader } from "@/components/ui/dot-loader";
import { count } from "@/lib/admin/format";
import { stepsQuery } from "@/lib/admin/queries";
import type { Step, TurnSteps } from "@/lib/admin/screens";
import { depthOf, DROPS, stepName } from "@/lib/admin/steps";

import { useLabel } from "./operator-context";
import { Panel } from "./panel";

// T3-98: how the agent read and answered one question, step by step, from the stored step log (request_spans). The
// texts are the stored masked ones; answer sentences and statistics are never stored (11/26), so they are not here.
function ms(v: number | null): string {
  return v == null ? "–" : v >= 1000 ? `${(v / 1000).toFixed(1)}초` : `${v}ms`;
}

export function StepsPanel({ id }: { id: string }) {
  const { data, isPending } = useQuery(stepsQuery(id));
  return (
    <Panel title="단계" sub="에이전트가 이 질문을 어떻게 나누고 다시 써서 답했는지 · 단계를 펼치면 판단 이유와 출력 원문" className="lg:col-span-3">
      {isPending ? (
        <div className="mt-4"><DotLoader label="단계 기록을 불러오는 중…" /></div>
      ) : !data ? null : data.ok ? (
        <Body d={data.data} />
      ) : (
        <p className="mt-4 text-sm text-mute">단계 기록을 보여 줄 수 없습니다: {data.message || "운영자 앱이 이 기능을 아직 지원하지 않습니다."}</p>
      )}
    </Panel>
  );
}

function Body({ d }: { d: TurnSteps }) {
  const label = useLabel();
  const s = d.summary;
  const depth = depthOf(d.steps);
  const drops = Object.entries(s.query_dropped);
  return (
    <div className="mt-4 space-y-5">
      <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="text-mute">해석</dt>
        <dd className="text-ink">
          {label("rewrite", s.rewrite_kind)}
          {s.split_by && ` · 나눈 주체 ${s.split_by === "llm" ? "LLM" : s.split_by === "rule" ? "규칙" : s.split_by}`}
          {s.n_sub_questions != null && s.n_sub_questions > 1 && ` · 하위 질문 ${s.n_sub_questions}개`}
          {s.rewrite_kind !== "multi" && (s.n_sub_questions ?? 0) > 1 && " (같은 표라 한 번에 답함)"}
        </dd>
        {s.sub_questions.length > 0 && (<>
          <dt className="text-mute">하위 질문</dt>
          <dd><ol className="list-decimal space-y-0.5 pl-4 text-ink">{s.sub_questions.map((q, i) => <li key={i}>{q}</li>)}</ol></dd>
        </>)}
        {s.searches.length > 0 && (<>
          <dt className="text-mute">검색 → 고른 표</dt>
          <dd><ul className="space-y-0.5 text-ink">{s.searches.map((x, i) => (
            <li key={i}>{x.input_question ?? "(질문 그대로)"} → {x.picked ? <code className="text-xs">{x.picked}</code> : <span className="text-mute">{x.route === "refuse" ? "거절" : "없음"}</span>}</li>
          ))}</ul></dd>
        </>)}
        {(s.search_query || s.calc_query || drops.length > 0) && (<>
          <dt className="text-mute">다시 쓴 문장</dt>
          <dd className="space-y-0.5 text-ink">
            {s.search_query && <p>검색용: {s.search_query}</p>}
            {s.calc_query && <p>계산용: {s.calc_query}</p>}
            {drops.map(([k, v]) => <p key={k} className="text-mute">{k === "search" ? "검색용" : k === "calc" ? "계산용" : "지표별"} 문장 버림: {DROPS[v] ?? v} 검사</p>)}
            <p className="text-xs text-mute">{s.query_rewrite_used ? "다음 단계가 다시 쓴 문장으로 돌았습니다(추정)" : "다음 단계는 원래 질문으로 돌았습니다"}</p>
          </dd>
        </>)}
        {s.failed_steps.length > 0 && (<>
          <dt className="text-mute">실패한 단계</dt>
          <dd className="text-danger">{s.failed_steps.map((n) => stepName({ name: n, kind: "tool", model: null })).join(", ")}</dd>
        </>)}
      </dl>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-sm">
          <thead>
            <tr className="border-b border-line text-left text-xs text-mute">
              <th className="py-2 pr-3 font-medium">단계</th>
              <th className="py-2 pr-3 text-right font-medium">시작</th>
              <th className="py-2 pr-3 text-right font-medium">걸린 시간</th>
              <th className="py-2 pr-3 font-medium">상태</th>
              <th className="py-2 text-right font-medium">토큰</th>
            </tr>
          </thead>
          <tbody>
            {d.steps.map((st) => (
              <StepRow key={st.seq} st={st} depth={depth.get(st.seq) ?? 0} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function StepRow({ st, depth }: { st: Step; depth: number }) {
  const reasoning = st.reasoning ?? st.text;
  const hasOutput = st.output != null;
  const hasDetail = !!st.detail && Object.keys(st.detail).length > 0;
  const more = !!reasoning || hasOutput || hasDetail;
  return (
    <tr className="border-b border-line/60 align-top">
      <td className="py-1.5 pr-3" style={{ paddingLeft: `${depth * 0.9}rem` }}>
        {more ? (
          <details>
            <summary className="cursor-pointer text-ink">
              {stepName(st)}
              {hasOutput && <span className="ml-2 rounded bg-brand-50 px-1.5 py-0.5 text-[11px] text-brand-fg">출력</span>}
            </summary>
            {reasoning && (
              <section className="mt-2">
                <p className="text-xs font-medium text-mute">판단 이유</p>
                <pre className="mt-1 whitespace-pre-wrap break-words rounded-md bg-canvas p-2 text-xs text-sub">{reasoning}</pre>
              </section>
            )}
            {hasOutput && (
              <section className="mt-2">
                <p className="text-xs font-medium text-mute">출력 원문 <span className="font-normal">(이 단계가 낸 결과, 가린 값 · 답 문장·통계 값 제외)</span></p>
                <pre className="mt-1 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-md bg-canvas p-2 text-xs text-ink">{JSON.stringify(st.output, null, 2)}</pre>
              </section>
            )}
            {hasDetail && (
              <section className="mt-2">
                <p className="text-xs font-medium text-mute">요약 키</p>
                <pre className="mt-1 whitespace-pre-wrap break-all rounded-md bg-canvas p-2 text-xs text-mute">{JSON.stringify(st.detail, null, 1)}</pre>
              </section>
            )}
          </details>
        ) : (
          <span className={st.kind === "llm" ? "text-sub" : "text-ink"}>{stepName(st)}</span>
        )}
      </td>
      <td className="py-1.5 pr-3 text-right tabular-nums text-mute">{ms(st.start_ms)}</td>
      <td className="py-1.5 pr-3 text-right tabular-nums text-ink">{ms(st.duration_ms)}</td>
      <td className={`py-1.5 pr-3 ${st.status === "error" ? "text-danger" : "text-mute"}`}>{st.status === "error" ? `실패${st.error_type ? ` (${st.error_type})` : ""}` : "정상"}</td>
      <td className="py-1.5 text-right tabular-nums text-mute">{st.input_tokens != null ? `${count(st.input_tokens)} / ${count(st.output_tokens ?? 0)}` : "–"}</td>
    </tr>
  );
}
