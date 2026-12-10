import type { AnswerKind, Citation, Headline, Tone } from "../../types/answer.ts";
import type { ChatMessage } from "../../types/chat.ts";
import { COPY } from "../copy.ts";
import type { ChatResult, Fact, ReadingEvent, StatAnswer } from "./schemas.ts";

// Pure view logic over a ChatResult. Nothing here makes a number: values come from phase 1 facts as they are,
// and every sentence shown is the backend's own text.

export function answerKind(result: ChatResult): AnswerKind {
  const outcome = result.outcome ?? (result.no_answer ? "refused" : "answered"); // records older than T3-23
  const subs = result.sub_results ?? [];
  if (outcome === "answered" && subs.some((s) => s.outcome !== "answered")) return "partial";
  return outcome;
}

// The answer's numbers were not checked against the table: the card says so and points to the original table.
// T3-109 S1b: one verdict, the backend's (review.numbers, graph/step_tools.py review). A result without it (older
// records) is judged by the same rule: numbers the model wrote, or code's numbers whose check failed.
export function unverified(result: ChatResult): boolean {
  if (answerKind(result) !== "answered") return false;
  const checked = result.review?.numbers;
  if (typeof checked === "boolean") return !checked;
  const stat = result.stat_answer;
  return stat?.numbers_origin === "model" || (stat?.numbers_origin === "code" && stat.numbers_verified === false);
}

// The backend already appends its notice to the answer text when it judged the numbers unchecked (UNVERIFIED_TEXT,
// graph/step_tools.py): the card then draws no second notice box (T3-109 S1b: one notice per answer).
const UNVERIFIED_LINE = "코드 검증을 거치지 않았어요";
export function unverifiedNotice(result: ChatResult): boolean {
  return unverified(result) && !result.answer.includes(UNVERIFIED_LINE);
}

// The number the question asks for: the fact the backend picked (key_fact_id, 12/3 QA: a share's result, not its
// part) when it is one the answer cites, else the first number the answer cites (its first fact part). Shown only
// when the cell has a value; a fact with a derivation carries its own rounding, which display keeps; a source cell is
// shown with all its digits.
export function headline(result: ChatResult): Headline | null {
  return headlineOf(result.stat_answer, result.key_fact_id);
}

function headlineOf(stat: StatAnswer | null | undefined, keyFactId?: string | null): Headline | null {
  if (!stat || stat.outcome !== "answered") return null;
  const cited = stat.parts.filter((p) => p.kind === "fact");
  const picked = keyFactId ? cited.find((p) => p.kind === "fact" && p.fact_id === keyFactId) : undefined;
  const first = picked ?? cited[0];
  if (!first || first.kind !== "fact") return null;
  const facts = stat.result.facts;
  const found = facts.find((f) => f.id === first.fact_id);
  if (!found || found.value == null) return null;
  // T3-132: a gap between two targets at one period has no sign, as the sentence says it ("그 차이는 20,158건").
  // A change over time keeps its sign: the card shows no 늘었다/줄었다 next to it.
  const sides = /^\s*(f\d+)\s*-\s*(f\d+)\s*$/.exec(found.derivation ?? "");
  const periodOf = (id?: string) => facts.find((f) => f.id === id)?.period;
  const gap = sides != null && periodOf(sides[1]) != null && periodOf(sides[1]) === periodOf(sides[2]);
  const fact = { ...found, value: gap ? Math.abs(found.value) : found.value };
  return { value: formatValue(fact), raw: fact.value, round: fact.round ?? null, unit: fact.unit ?? null, period: fact.period ?? null };
}

// The 핵심 수치 the answered card shows: a one-question answered turn's headline (a multi-question turn has none).
// The card (answered.tsx) and the chat's scroll (scroll to it first, T3-64) both use this, so they agree.
export function cardHeadline(result: ChatResult): Headline | null {
  if (answerKind(result) !== "answered" || result.sub_results) return null;
  return headline(result);
}

// The 핵심 수치 of an answered card, one per question: a one-question turn has its headline (label null), a
// multi-question turn one per answered sub-question, labelled with that sub-question. Shown stacked.
export function cardHeadlines(result: ChatResult): { label: string | null; head: Headline }[] {
  if (answerKind(result) !== "answered") return [];
  if (!result.sub_results) {
    const head = headline(result);
    return head ? [{ label: null, head }] : [];
  }
  return result.sub_results.flatMap((s) => {
    const head = s.outcome === "answered" ? headlineOf(s.answer) : null;
    return head ? [{ label: questionLabel(s.question), head }] : [];
  });
}

// A sub-question as a short label over its number: the request ending goes ("2024년 사망자 수 알려 줘" →
// "2024년 사망자 수", "2023년 합계출산율은?" → "2023년 합계출산율"). Falls back to the question when nothing is left.
// ponytail: a fixed list of common endings; add one here when a new phrasing shows up.
const REQUEST_ENDING = /\s*(?:(?:좀|를|을)\s*)?(?:알려|보여|말해|찾아|가르쳐)\s*(?:줘|줄래|주세요|줄\s*수\s*있어\?*|주실래요)\s*[?.!]*$|\s*(?:은|는)?\s*(?:얼마|몇|어때|어떻게\s*돼)?\s*(?:야|예요|이에요|인가요|일까|니|나요|요)?\s*[?.!]+$/;
export function questionLabel(question: string): string {
  const label = question.trim().replace(REQUEST_ENDING, "").trim();
  return label || question.trim();
}

// The answer text as the card shows it: the 출처 lines go, and so do raw links left in the text (the source box
// below names and links every table, so the card does not say them twice). Copy keeps the full text.
const SOURCE_LINE = /^\s*출처\s*:/;
export function displayText(text: string): string {
  return text
    .split("\n")
    .filter((line) => !SOURCE_LINE.test(line))
    .join("\n")
    .replace(/\s*\(https?:\/\/[^\s)]+\)/g, "")
    .replace(/[ \t]*https?:\/\/\S+/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trimEnd();
}

// The turn's finished result (its data-result part), if it has one yet.
export function resultOf(message: Pick<ChatMessage, "parts">): ChatResult | null {
  const part = message.parts.findLast((p) => p.type === "data-result");
  return part?.type === "data-result" ? part.data : null;
}

export function formatValue(fact: Pick<Fact, "value" | "round">): string {
  if (fact.value == null) return "";
  return fact.value.toLocaleString("ko-KR", {
    minimumFractionDigits: fact.round ?? 0,
    maximumFractionDigits: fact.round ?? 20,
  });
}

// 출처: KOSIS / 조사명 / 통계표명 (+링크). The table phase 1 answered from first, else the table search picked.
// key and rank name the table for the citation_click event (log props table_key, rank: 1-based among the picked
// tables, else among the candidates; null when the table is in neither list).
export function citation(result: ChatResult): Citation | null {
  const source = result.stat_answer?.source;
  const picked = result.picked.find((t) => t.key === result.table_key) ?? result.picked[0];
  if (source) {
    const url = source.url ?? (picked && picked.tbl_id === source.tbl_id ? picked.url : null);
    const key = `${source.org_id}_${source.tbl_id}`;
    return { survey: source.survey_nm, table: source.tbl_nm, url, text: `KOSIS / ${source.survey_nm} / ${source.tbl_nm}`,
      key, rank: rankOf(result, key) };
  }
  if (picked && result.outcome !== "refused") {
    return { survey: picked.survey_name, table: picked.table_name, url: picked.url,
      text: `KOSIS / ${picked.survey_name} / ${picked.table_name}`, key: picked.key, rank: rankOf(result, picked.key) };
  }
  return null;
}

// Every table the answer was made from, in answer order without repeats: each answered sub-question's source(s),
// else the turn's own (phase 1 sources, else source), else the table search picked (citation()).
export function citations(result: ChatResult): Citation[] {
  const stats = result.sub_results
    ? result.sub_results.flatMap((s) => (s.outcome === "answered" && s.answer ? [s.answer] : []))
    : result.stat_answer ? [result.stat_answer] : [];
  const out = new Map<string, Citation>();
  for (const stat of stats) {
    const list = stat.sources.length ? stat.sources : stat.source ? [stat.source] : [];
    for (const src of list) {
      const key = `${src.org_id}_${src.tbl_id}`;
      if (out.has(key)) continue;
      const picked = result.picked.find((t) => t.key === key);
      out.set(key, { survey: src.survey_nm, table: src.tbl_nm, url: src.url ?? picked?.url ?? null,
        text: `KOSIS / ${src.survey_nm} / ${src.tbl_nm}`, key, rank: rankOf(result, key) });
    }
  }
  if (out.size) return [...out.values()];
  const one = citation(result);
  return one ? [one] : [];
}

function rankOf(result: ChatResult, key: string): number | null {
  for (const list of [result.picked, result.candidates]) {
    const i = list.findIndex((t) => t.key === key);
    if (i >= 0) return i + 1;
  }
  return null;
}

// What the 복사 button puts on the clipboard: the backend's answer as it is, with its 출처 line (added only when the
// answer text does not carry it already). Nothing is reworded.
export function copyText(result: ChatResult): string {
  const c = citation(result);
  const answer = result.answer.trim();
  if (!c || answer.includes(c.text)) return answer;
  return `${answer}\n\n${COPY.copyText.source}: ${c.text}${c.url ? ` (${c.url})` : ""}`;
}

// The request_id of one assistant turn: the result's own (backend T3-55), else the stream's meta (trace_id).
// Restored turns have only the result. null for a turn the backend never answered.
export function requestIdOf(message: Pick<ChatMessage, "parts">): string | null {
  let fromMeta: string | null = null;
  for (const p of message.parts) {
    if (p.type === "data-result") {
      if (p.data.request_id) return p.data.request_id;
    } else if (p.type === "data-meta") fromMeta = p.data.requestId ?? null;
  }
  return fromMeta;
}

// The backend thread of one streamed turn (its meta); null for a restored turn (the conversation's own then).
export function threadIdOf(message: Pick<ChatMessage, "parts">): string | null {
  const meta = message.parts.find((p) => p.type === "data-meta");
  return meta?.type === "data-meta" ? meta.data.threadId : null;
}

// Where an assistant turn stands while (or after) it streams, for the generating card.
export enum GeneratingStatus {
  WORKING = "WORKING",
  RECONNECTING = "RECONNECTING",
  STOPPED = "STOPPED",
  INCOMPLETE = "INCOMPLETE",
}

// The heading the generating card shows for a status
export interface GeneratingUserMessage {
  title: string;
  text: string;
}

export function turnState(message: Pick<ChatMessage, "parts">, running: boolean): GeneratingStatus {
  const reconnecting = message.parts.some((p) => p.type === "data-reconnect" && !p.data.connected);
  const draft = message.parts.some((p) => p.type === "data-draft" && p.data.text);
  if (running) return reconnecting ? GeneratingStatus.RECONNECTING : GeneratingStatus.WORKING;
  // tokens already shown stay, marked unfinished (api.md 2 error)
  return draft ? GeneratingStatus.INCOMPLETE : GeneratingStatus.STOPPED;
}

export function refusalReason(result: ChatResult): string | null {
  return result.stat_answer?.refusal?.reason ?? result.no_answer_reason ?? null;
}

// Phase 1 RefusalReason (kosis_ai.schemas) → the title of the refusal card. The body is the backend's message.
const R = COPY.refusals;
export const REFUSALS: Record<string, { title: string; tone: Tone }> = {
  no_period: { title: R.no_period, tone: "amber" },
  no_item: { title: R.no_item, tone: "amber" },
  class_mismatch: { title: R.class_mismatch, tone: "amber" },
  unit_mismatch: { title: R.unit_mismatch, tone: "amber" },
  not_aggregatable: { title: R.not_aggregatable, tone: "amber" },
  causal: { title: R.causal, tone: "red" },
  missing_value: { title: R.missing_value, tone: "gray" },
  out_of_scope: { title: R.out_of_scope, tone: "gray" },
  server_off: { title: COPY.serverOff.title, tone: "gray" }, // demo branch (lib/chat/demo.ts)
};
export const UNKNOWN_REFUSAL = { title: COPY.refused.unknown, tone: "gray" as Tone };

// T3-109: the agent's answer check refuses with an existing reason (class_mismatch / out_of_scope) and its own message
// (backend answer_checks REGION_REFUSAL / CALC_REFUSAL); its title says that situation, not the reason's usual one.
const CHECK_REFUSALS: [RegExp, { title: string; tone: Tone }][] = [
  [/^질문하신 지역\(.+\)의 값을 이 표에서 읽지 못해 답하지 않았습니다\.$/, { title: COPY.checkRefusals.region, tone: "amber" }],
  [/^'.+'는 아직 계산하지 못해 답하지 않았습니다\.$/, { title: COPY.checkRefusals.calc, tone: "gray" }],
];

export function refusalTitle(reason: string | null, message?: string | null): { title: string; tone: Tone } {
  const check = message ? CHECK_REFUSALS.find(([pattern]) => pattern.test(message.trim())) : undefined;
  return check?.[1] || (reason && REFUSALS[reason]) || UNKNOWN_REFUSAL;
}

// What a screen reader hears once when a turn's card arrives (T3-78): what the card says, as the card says it.
// The sentence is the backend's own text (no number is made here); a refusal or failure leads with its card title.
export function announcement(result: ChatResult): string {
  const kind = answerKind(result);
  const text = displayText(result.answer).trim();
  const lead = {
    answered: COPY.a11y.arrived,
    partial: COPY.a11y.partArrived,
    clarify: COPY.a11y.clarify,
    refused: refusalTitle(refusalReason(result), result.stat_answer?.refusal?.message).title,
    failed: COPY.failed.title,
  }[kind];
  return [lead, text].filter(Boolean).join(" ");
}

// Progress of one assistant message from the stream events it has so far (the generating screen).
// The backend sends phase 2 search nodes, then `stat` per table, then tokens, then `result`.
export const STEPS = COPY.steps;
const SEARCH_END = new Set(["gate", "guide", "refuse"]);

export function progress(message: Pick<ChatMessage, "parts">): number {
  let done = 0;
  for (const p of message.parts) {
    if (p.type === "data-node") done = Math.max(done, SEARCH_END.has(p.data.name) ? 2 : 1);
    else if (p.type === "data-reading") done = Math.max(done, 2); // phase 1 starts: the table is chosen
    else if (p.type === "data-stat") done = Math.max(done, 3);
    else if (p.type === "data-result") done = 4;
  }
  return done;
}

// The generating card's one line (T3-105): the furthest step reached so far, named by what comes next (a node event
// arrives when its node is done). A re-search or a prefetch sends earlier nodes again; the line never goes back. A
// node name not listed here moves nothing, so no node's own name can reach the screen.
export type NowStep = keyof typeof COPY.generating.now;
const NOW_ORDER: readonly NowStep[] = ["read", "find", "narrow", "pick", "check", "compute", "write"];
const NODE_RANK: Readonly<Record<string, number>> = { parse: 1, condition: 1, embed: 2, fuse: 2, rerank1: 3, rerank2: 4, gate: 5 };
const GUIDE_NODES = new Set(["guide", "refuse"]);
const COMPUTE = NOW_ORDER.indexOf("compute");
const nodeRank = (name: string) => NODE_RANK[name] ?? (name.startsWith("retrieve") ? 2 : 0);

export function nowStep(message: Pick<ChatMessage, "parts">): NowStep {
  let rank = 0;
  for (const p of message.parts) {
    if (p.type === "data-node") {
      if (GUIDE_NODES.has(p.data.name)) return "guide";
      rank = Math.max(rank, nodeRank(p.data.name));
    } else if (p.type === "data-reading") rank = Math.max(rank, COMPUTE); // a turn reusing the last table has no node
    else if (p.type === "data-stat") rank = NOW_ORDER.length - 1;
  }
  return NOW_ORDER[rank];
}

// Whether the answer skeleton opens its 핵심 수치 slot: only after a table was computed (a stat event) and with no
// guide or refusal node. A clarify turn may send no node at all and a phase 1 refusal comes after its stat, so the
// slot is never there from the start. One slot, however many numbers the answer will have.
export function numberSlot(message: Pick<ChatMessage, "parts">): boolean {
  let stat = false;
  for (const p of message.parts) {
    if (p.type === "data-node" && GUIDE_NODES.has(p.data.name)) return false;
    if (p.type === "data-stat") stat = true;
  }
  return stat;
}

// What phase 1 is reading while the answer is made (T3-105): the tables (names from tables.csv) and the conditions the
// rules read in the question, as chips. Code text only, never a value: numbers come with the result. A retry replaces
// the last entry (another table this turn); a decomposed turn reads once per sub-question, so entries stack (last 3).
export type Reading = { retry: boolean; tables: string[]; chips: string[] };

// "2024" -> "2024년", "202403" -> "2024년 3월"
function periodText(p: string): string {
  return p.length === 6 ? `${p.slice(0, 4)}년 ${Number(p.slice(4))}월` : `${p}년`;
}

export function readingChips(r: ReadingEvent): string[] {
  const chips: string[] = [];
  if (r.period_start && r.period_end && r.period_start !== r.period_end) {
    chips.push(`${periodText(r.period_start)}~${periodText(r.period_end)}`);
  } else if (r.years.length) {
    chips.push(...r.years.map((y) => `${y}년`));
  } else if (r.period_start) {
    chips.push(periodText(r.period_start));
  }
  if (r.recent) chips.push(COPY.generating.reading.recent);
  chips.push(...r.regions, ...r.dimensions.map((d) => `${d}${COPY.generating.reading.by}`));
  return [...new Set(chips)];
}

// The part id is reading-<reconnect>-<n> (app/api/chat/route.ts). A reconnect sends the question again from the
// start, so only the last attempt's parts count: the earlier attempt's tables would stack again or stay after a refusal.
const readingAttempt = (id: string | undefined) => Number(/^reading-(\d+)-/.exec(id ?? "")?.[1] ?? 0);

export function readings(message: Pick<ChatMessage, "parts">): Reading[] {
  const out: Reading[] = [];
  const parts = message.parts.filter((p) => p.type === "data-reading");
  const last = Math.max(0, ...parts.map((p) => readingAttempt(p.id)));
  for (const p of parts) {
    if (p.type !== "data-reading" || readingAttempt(p.id) !== last) continue;
    const tables = p.data.tables.map((t) => [t.survey_name, t.table_name].filter(Boolean).join(" · ")).filter(Boolean);
    const entry = { retry: p.data.retry, tables, chips: readingChips(p.data) };
    const prev = out[out.length - 1];
    if (p.data.retry && prev) out[out.length - 1] = entry;
    else if (!prev || JSON.stringify(prev) !== JSON.stringify(entry)) out.push(entry);
  }
  return out.slice(-3);
}
