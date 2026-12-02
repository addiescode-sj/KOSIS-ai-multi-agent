import type { Step } from "./screens.ts";

// T3-95: names and nesting of the stored steps (request_spans) for the question screen's "단계" panel.
const TOOL_NAMES: Record<string, string> = {
  classify_question: "질문 이해·나누기",
  rewrite_question: "질문 다시 쓰기",
  rewrite_queries: "검색용·계산용 문장 만들기",
  retrieve_candidates: "후보 통계표 찾기",
  search_tables: "통계표 고르기",
  summarize_stat: "수치 계산",
  make_chart: "차트 만들기",
  combine_values: "값 합치기",
  review_answer: "답 검토",
};
export const DROPS: Record<string, string> = {
  form: "문장 모양", year: "연도", number: "숫자", region: "지역", condition: "조건", count: "개수",
};

/** The Korean name of a step: the turn, an LLM call (with its model) or a tool; an unknown tool keeps its own name */
export function stepName(s: Pick<Step, "name" | "kind" | "model">): string {
  if (s.kind === "turn") return "질문 전체";
  if (s.kind === "llm") return `LLM 호출${s.model ? ` (${s.model})` : ""}`;
  const tool = s.name.replace(/^execute_tool /, "");
  return TOOL_NAMES[tool] ?? tool;
}

/** How deep each step sits under the turn (0 = the turn), following parent_seq; a broken chain stops at 8 */
export function depthOf(steps: Pick<Step, "seq" | "parent_seq">[]): Map<number, number> {
  const parent = new Map(steps.map((s) => [s.seq, s.parent_seq]));
  const depth = new Map<number, number>();
  for (const s of steps) {
    let d = 0;
    for (let p = s.parent_seq; p != null && d < 8; p = parent.get(p) ?? null) d += 1;
    depth.set(s.seq, d);
  }
  return depth;
}
