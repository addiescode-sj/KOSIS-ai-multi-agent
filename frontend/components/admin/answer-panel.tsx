import type { AnswerDetail, AnswerFact } from "@/lib/admin/screens";

import { Panel } from "./panel";

// T3-99: what the turn answered. The sentence the user saw (masked, gone after the 90-day retention) and how it was
// made: the table, the values code computed with their unit and period, the chart's series and periods, the review.
// Values are shown as stored, without formatting, so a wrong unit or a mixed period reads as it was.
const ORIGIN: Record<string, string> = { stat: "계산한 답", refusal: "거절", chart: "차트만 다시 그림", multi: "여러 질문 이음" };
const REVIEW: Record<string, string> = { numbers_verified: "숫자 검증", source: "출처 줄", chart: "차트" };

function factLabel(f: AnswerFact) {
  const dims = f.dims ? Object.values(f.dims).join(" · ") : "";
  return [f.period, dims].filter(Boolean).join(" · ") || f.id || "–";
}

function Facts({ facts }: { facts: AnswerFact[] }) {
  if (facts.length === 0) return <p className="mt-2 text-sm text-mute">계산한 값 없음</p>;
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full min-w-[28rem] text-left text-sm">
        <thead className="text-xs text-mute"><tr><th className="py-1 pr-3 font-normal">값 이름</th><th className="py-1 pr-3 font-normal">값</th><th className="py-1 pr-3 font-normal">단위</th><th className="py-1 font-normal">계산식</th></tr></thead>
        <tbody>
          {facts.map((f, i) => (
            <tr key={`${f.id ?? i}`} className="border-t border-line">
              <td className="py-1 pr-3 text-ink">{factLabel(f)}</td>
              <td className="py-1 pr-3 tabular-nums text-ink">{f.value ?? "–"}</td>
              <td className="py-1 pr-3 text-ink">{f.unit ?? "–"}</td>
              <td className="py-1 text-xs text-mute"><code>{f.derivation ?? ""}</code></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AnswerPanel({ text, detail, isInternal }: { text?: string | null; detail?: AnswerDetail | null; isInternal: boolean }) {
  const d = detail ?? null;
  const empty = isInternal ? "(평가·팀 요청이라 남기지 않음)" : d ? "(보관 기간 지남)" : "(답 기록 없음 · 12/2 T3-99 이전 질문이거나 답이 나오기 전에 끝남)";
  const review = d?.review ? Object.entries(d.review) : [];
  return (
    <Panel title="답" sub={d?.origin ? ORIGIN[d.origin] ?? d.origin : undefined} className="lg:col-span-3">
      <p className="mt-3 whitespace-pre-wrap text-[15px] leading-relaxed text-ink">{text ?? <span className="text-sm text-mute">{empty}</span>}</p>
      {d && (
        <div className="mt-4 space-y-4">
          {(d.source || d.table_key) && (
            <p className="text-sm text-sub">표 {d.source ? `${d.source.survey_nm ?? ""} / ${d.source.tbl_nm ?? ""}` : ""} {d.table_key && <code className="text-xs text-mute">{d.table_key}</code>}</p>
          )}
          {d.facts && <section><h4 className="text-xs text-mute">답에 쓴 값 {d.numbers_verified !== undefined && `· 숫자 검증 ${d.numbers_verified ? "통과" : "안 됨"}`}</h4><Facts facts={d.facts} /></section>}
          {d.defaults && <p className="text-xs text-mute">기본값으로 채운 조건: {Object.entries(d.defaults).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>}
          {d.subs?.map((s, i) => (
            <section key={i}>
              <h4 className="text-xs text-mute">나눠 물은 질문 {i + 1} · {s.outcome ?? "–"}{s.reason ? ` (${s.reason})` : ""} {s.table_key && <code>{s.table_key}</code>}</h4>
              <Facts facts={s.facts ?? []} />
            </section>
          ))}
          {d.chart && (
            <section>
              <h4 className="text-xs text-mute">차트 {d.chart.kind ?? "–"} · 단위 {d.chart.unit ?? "–"}</h4>
              <ul className="mt-2 space-y-1 text-sm">
                {d.chart.series.map((s, i) => (
                  <li key={i} className="text-ink">{s.name ?? `계열 ${i + 1}`} <span className="text-mute">· 점 {s.points}개 · 기간</span> <code className="break-all text-xs text-sub">{s.periods.join(", ")}</code></li>
                ))}
              </ul>
            </section>
          )}
          {review.length > 0 && (
            <p className="text-xs text-mute">답 검토: {review.map(([k, v]) => `${REVIEW[k] ?? k} ${v === null ? "–" : v ? "통과" : "안 됨"}`).join(" · ")}</p>
          )}
        </div>
      )}
    </Panel>
  );
}
