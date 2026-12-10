import { expect, test } from "@jest/globals";

import type { ChatMessage } from "../../types/chat.ts";
import {
  announcement, answerKind, cardHeadline, citation, copyText, formatValue, headline, resultOf, progress, refusalReason, refusalTitle, REFUSALS, requestIdOf, threadIdOf, unverified, unverifiedNotice, cardHeadlines, citations, displayText, questionLabel,
  GeneratingStatus,
  nowStep,
  numberSlot,
  readingChips,
  readings,
  turnState,
} from "./answer.ts";
import { ANSWERED, CHART_FAILED, CLARIFY, PARTIAL, REFUSED, SEARCH_REFUSED } from "./fixtures.ts";
import { ChatResult, ReadingEvent } from "./schemas.ts";
import { COPY } from "../copy.ts";

const parse = (x: unknown) => ChatResult.parse(x);

test("every backend outcome parses and picks its card", () => {
  expect(answerKind(parse(ANSWERED))).toBe("answered");
  expect(answerKind(parse(REFUSED))).toBe("refused");
  expect(answerKind(parse(SEARCH_REFUSED))).toBe("refused");
  expect(answerKind(parse(CLARIFY))).toBe("clarify");
  expect(answerKind(parse(PARTIAL))).toBe("partial"); // answered overall, one sub-answer refused
  expect(answerKind(parse(CHART_FAILED))).toBe("failed");
});

test("a clarify sub-answer also makes the turn partial; all answered stays answered", () => {
  const subs = PARTIAL.sub_results;
  expect(answerKind(parse({ ...PARTIAL, sub_results: [subs[0], { ...subs[1], outcome: "clarify" }] }))).toBe("partial");
  expect(answerKind(parse({ ...PARTIAL, sub_results: [subs[0], subs[0]] }))).toBe("answered");
});

test("records without outcome (before T3-23) fall back to no_answer", () => {
  expect(answerKind(parse({ ...ANSWERED, outcome: undefined }))).toBe("answered");
  expect(answerKind(parse({ ...REFUSED, outcome: undefined }))).toBe("refused");
});

test("the headline is the first cited fact as phase 1 computed it, never on a refusal", () => {
  expect(headline(parse(ANSWERED))).toEqual({ value: "100", raw: 100, round: null, unit: "명", period: "2024" });
  expect(headline(parse(REFUSED))).toBeNull();
  expect(headline(parse(PARTIAL))).toBeNull();
  const symbol = structuredClone(ANSWERED);
  symbol.stat_answer.result.facts[0] = { ...symbol.stat_answer.result.facts[0], value: null as never, raw: "-" as never };
  expect(headline(parse(symbol))).toBeNull(); // a symbol cell has no number to show
});

test("the headline is the fact the backend picked when the answer cites it, else the first cited fact", () => {
  const two = structuredClone(ANSWERED);
  const first = two.stat_answer.result.facts[0];
  two.stat_answer.result.facts.push({ ...first, id: "share", value: 11.68, unit: "%", period: null as never });
  two.stat_answer.parts.push({ kind: "fact", fact_id: "share" } as never);
  expect(headline(parse({ ...two, key_fact_id: "share" }))).toMatchObject({ raw: 11.68, unit: "%" });
  expect(headline(parse(two))).toMatchObject({ raw: 100 }); // nothing picked: the first cited number, as before
  expect(headline(parse({ ...two, key_fact_id: "not-cited" }))).toMatchObject({ raw: 100 });
});

test("a gap between two places shows no sign; a change over time keeps it (T3-132)", () => {
  const at = (period: string) => {
    const r = structuredClone(ANSWERED);
    const f = r.stat_answer.result.facts[0];
    r.stat_answer.result.facts = [{ ...f, id: "f1" }, { ...f, id: "f2", value: 120, period },
      { ...f, id: "f3", value: -20, period: null as never, derivation: "f1 - f2" as never, round: 0 as never }];
    r.stat_answer.parts.push({ kind: "fact", fact_id: "f3" });
    return headline(parse({ ...r, key_fact_id: "f3" }));
  };
  expect(at("2024")).toMatchObject({ value: "20", raw: 20 });
  expect(at("2023")).toMatchObject({ value: "-20", raw: -20 });
});

test("display keeps a derived fact's rounding and a source cell's digits", () => {
  expect(formatValue({ value: 230028, round: null })).toBe("230,028");
  expect(formatValue({ value: 0.72, round: null })).toBe("0.72");
  expect(formatValue({ value: -7.7, round: 1 })).toBe("-7.7");
  expect(formatValue({ value: 12, round: 2 })).toBe("12.00");
});

test("citation: KOSIS / survey / table with the KOSIS link of the same table", () => {
  expect(citation(parse(ANSWERED))).toEqual({
    survey: "조사", table: "표 DT_A", url: "https://kosis.kr", text: "KOSIS / 조사 / 표 DT_A", key: "101_DT_A", rank: 1,
  });
  expect(citation(parse(SEARCH_REFUSED))).toBeNull(); // no table behind a search refusal
});

test("refusal reasons: phase 1 reason first, then the search reason; every phase 1 reason has a title", () => {
  expect(refusalReason(parse(REFUSED))).toBe("no_period");
  expect(refusalReason(parse(SEARCH_REFUSED))).toBe("out_of_scope");
  for (const r of ["no_period", "no_item", "class_mismatch", "unit_mismatch", "not_aggregatable", "causal", "missing_value", "out_of_scope"]) {
    expect(REFUSALS[r]).toBeDefined();
  }
  expect(refusalTitle("something_new").title).toBe(COPY.refused.unknown);
});

test("T3-109: a refusal the answer check made gets its own title; other messages keep the reason's title", () => {
  // the messages are backend answer_checks REGION_REFUSAL / CALC_REFUSAL as they are sent
  const region = "질문하신 지역(대구광역시)의 값을 이 표에서 읽지 못해 답하지 않았습니다.";
  const calc = "'조건에 맞는 곳이 몇 개인지 세기'는 아직 계산하지 못해 답하지 않았습니다.";
  expect(refusalTitle("class_mismatch", region).title).toBe(COPY.checkRefusals.region);
  expect(refusalTitle("out_of_scope", calc).title).toBe(COPY.checkRefusals.calc);
  expect(refusalTitle("class_mismatch", "표에 그 구분이 없습니다.").title).toBe(COPY.refusals.class_mismatch);
  expect(refusalTitle("out_of_scope", null).title).toBe(COPY.refusals.out_of_scope);
});

test("progress follows the stream: search nodes, stat, result", () => {
  const at = (...parts: ChatMessage["parts"]) => progress({ parts });
  expect(at()).toBe(0);
  expect(at({ type: "data-node", data: { name: "parse", seconds: 0.1 } })).toBe(1);
  expect(at({ type: "data-node", data: { name: "gate", seconds: 0.1 } })).toBe(2);
  expect(at({ type: "data-stat", data: { key: "101_DT_A", seconds: 1 } })).toBe(3);
  expect(at({ type: "data-result", data: parse(ANSWERED) })).toBe(4);
});

const node = (name: string) => ({ type: "data-node" as const, data: { name, seconds: 0.1 } });
const stat = { type: "data-stat" as const, data: { key: "101_DT_A", seconds: 1 } };

test("the generating line: the furthest step so far, never a node's own name, never back (T3-105)", () => {
  const at = (...parts: ChatMessage["parts"]) => nowStep({ parts });
  expect(at()).toBe("read");
  expect(at(node("parse"), node("condition"))).toBe("find");
  expect(at(node("parse"), node("retrieve_bm25"), node("retrieve_dense"), node("embed"), node("fuse"))).toBe("narrow");
  expect(at(node("fuse"), node("rerank1"))).toBe("pick");
  expect(at(node("rerank1"), node("rerank2"))).toBe("check");
  expect(at(node("rerank2"), node("gate"))).toBe("compute");
  expect(at(node("gate"), stat)).toBe("write");
  // a no_item re-search or a prefetch sends earlier nodes again: the line stays where it got to
  expect(at(node("rerank1"), node("retrieve_bm25"), node("fuse"))).toBe("pick");
  expect(at(node("gate"), stat, node("parse"))).toBe("write");
  // an unknown node moves nothing
  expect(at(node("foo_bar"))).toBe("read");
  expect(at(node("rerank1"), node("foo_bar"))).toBe("pick");
  expect(at(node("gate"), node("refuse"))).toBe("guide");
  expect(at(node("guide"))).toBe("guide");
  // every step has a sentence, and none of them is a node name
  for (const [key, line] of Object.entries(COPY.generating.now)) {
    expect(line).toMatch(/[가-힣]/);
    expect(line).not.toMatch(/[a-z_]{3,}|\bms\b/);
    expect(key).toBeTruthy();
  }
});

test("the skeleton's 핵심 수치 slot opens only after a stat with no guide or refusal (T3-105)", () => {
  const at = (...parts: ChatMessage["parts"]) => numberSlot({ parts });
  expect(at()).toBe(false); // a clarify turn may send no node at all
  expect(at(node("parse"), node("rerank2"), node("gate"))).toBe(false); // searching: not computed yet
  expect(at(node("gate"), stat)).toBe(true);
  expect(at(node("gate"), stat, stat)).toBe(true); // a multi-table turn: still one slot
  expect(at(node("rerank2"), node("refuse"))).toBe(false);
  expect(at(node("guide"), stat)).toBe(false);
});

test("an unknown backend field passes through, a wrong type is caught", () => {
  expect((parse({ ...ANSWERED, new_field: 1 }) as Record<string, unknown>).new_field).toBe(1);
  expect(() => parse({ ...ANSWERED, outcome: "maybe" })).toThrow();
  expect(() => parse({ ...ANSWERED, picked: "101_DT_A" })).toThrow();
});

test("citation rank: 1-based among the picked tables, else the candidates, else null", () => {
  const other = { ...ANSWERED.picked[0], key: "101_DT_B", tbl_id: "DT_B" };
  const r = parse({ ...ANSWERED, picked: [other, ANSWERED.picked[0]] });
  expect(citation(r)?.rank).toBe(2);
  expect(citation(parse({ ...ANSWERED, picked: [other], candidates: [other, other, ANSWERED.picked[0]] }))?.rank).toBe(3);
  expect(citation(parse({ ...ANSWERED, picked: [], candidates: [] }))?.rank).toBeNull();
});

test("copy text: the backend answer as is, 출처 added only when the answer lacks it", () => {
  expect(copyText(parse(ANSWERED))).toBe(ANSWERED.answer); // already ends with its 출처 line
  expect(copyText(parse({ ...ANSWERED, answer: "100명입니다." }))).toBe("100명입니다.\n\n출처: KOSIS / 조사 / 표 DT_A (https://kosis.kr)");
  expect(copyText(parse({ ...SEARCH_REFUSED, answer: " 범위 밖 " }))).toBe("범위 밖");
});

test("request id: the result's own, else the stream meta; thread id from the meta", () => {
  const withMeta: Pick<ChatMessage, "parts"> = { parts: [{ type: "data-meta", data: { threadId: "t1", requestId: "m".repeat(32) } }] };
  expect(requestIdOf(withMeta)).toBe("m".repeat(32));
  expect(threadIdOf(withMeta)).toBe("t1");
  const done: Pick<ChatMessage, "parts"> = {
    parts: [...withMeta.parts, { type: "data-result", data: parse({ ...ANSWERED, request_id: "r".repeat(32) }) }],
  };
  expect(requestIdOf(done)).toBe("r".repeat(32));
  expect(requestIdOf({ parts: [] })).toBeNull();
  expect(threadIdOf({ parts: [] })).toBeNull();
});

test("turn state: reconnecting until the new attempt's meta, unfinished draft kept as incomplete", () => {
  const reconnect = (connected: boolean): Pick<ChatMessage, "parts"> => ({
    parts: [{ type: "data-draft", data: { text: "2024년 " } }, { type: "data-reconnect", data: { attempt: 1, connected } }],
  });
  expect(turnState({ parts: [] }, true)).toBe(GeneratingStatus.WORKING);
  expect(turnState(reconnect(false), true)).toBe(GeneratingStatus.RECONNECTING);
  expect(turnState(reconnect(true), true)).toBe(GeneratingStatus.WORKING);
  expect(turnState(reconnect(false), false)).toBe(GeneratingStatus.INCOMPLETE); // the reconnect failed too: tokens stay, marked
  expect(turnState({ parts: [] }, false)).toBe(GeneratingStatus.STOPPED);
});

test("the card's 핵심 수치: an answered one-question turn only (the chat scrolls to it first)", () => {
  expect(cardHeadline(parse(ANSWERED))?.value).toBe("100");
  expect(cardHeadline(parse(REFUSED))).toBeNull();
  expect(cardHeadline(parse(PARTIAL))).toBeNull(); // partial: no single number
  expect(cardHeadline(parse({ ...PARTIAL, sub_results: [PARTIAL.sub_results[0], PARTIAL.sub_results[0]] }))).toBeNull(); // multi, all answered
});

test("resultOf finds the turn's result part, none while it streams", () => {
  const result = parse(ANSWERED);
  const done = { parts: [{ type: "data-meta", data: { threadId: "t" } }, { type: "data-result", data: result }] } as unknown as ChatMessage;
  expect(resultOf(done)).toBe(result);
  expect(resultOf({ parts: [{ type: "data-meta", data: { threadId: "t" } }] } as unknown as ChatMessage)).toBeNull();
});

test("unverified: an answered turn whose numbers nobody checked, by the backend's rule when review is missing", () => {
  const withNumbers = (origin: string | null, verified: boolean | null, base: typeof ANSWERED | typeof REFUSED = ANSWERED) =>
    parse({ ...base, stat_answer: { ...base.stat_answer, numbers_origin: origin, numbers_verified: verified } });
  expect(unverified(withNumbers("model", false))).toBe(true);
  expect(unverified(withNumbers("model", null))).toBe(true);
  expect(unverified(withNumbers("code", false))).toBe(true); // T3-109 S1b: was "검증된 수치" beside the backend's notice
  expect(unverified(withNumbers("code", true))).toBe(false);
  expect(unverified(withNumbers("code", null))).toBe(false);
  expect(unverified(withNumbers(null, false))).toBe(false); // records before v2
  expect(unverified(withNumbers("model", false, REFUSED))).toBe(false);
});

test("unverified: the backend's review.numbers decides when it is there", () => {
  const withReview = (numbers: boolean, origin: string) =>
    parse({ ...ANSWERED, review: { source: true, numbers }, stat_answer: { ...ANSWERED.stat_answer, numbers_origin: origin, numbers_verified: true } });
  expect(unverified(withReview(false, "code"))).toBe(true);
  expect(unverified(withReview(true, "model"))).toBe(false);
});

test("unverifiedNotice: one notice per answer, none when the answer text already carries the backend's", () => {
  const unchecked = { ...ANSWERED, review: { numbers: false } };
  expect(unverifiedNotice(parse(unchecked))).toBe(true);
  const said = { ...unchecked, answer: `${ANSWERED.answer}

※ 이 답의 숫자는 코드 검증을 거치지 않았어요. 출처 통계표의 원자료로 확인해 주세요.` };
  expect(unverifiedNotice(parse(said))).toBe(false);
  expect(unverified(parse(said))).toBe(true); // the badge still says 원표 확인 필요
});

test("a multi-question turn: a headline and a source per answered sub-question, links out of the shown text", () => {
  const stat = ANSWERED.stat_answer;
  const other = { ...stat, source: { org_id: "101", tbl_id: "DT_B", survey_nm: "조사", tbl_nm: "표 B", url: null } };
  const sub = (question: string, answer: unknown) => ({ question, table_key: null, outcome: "answered", reason: null, text: "t", answer });
  const multi = parse({ ...ANSWERED, stat_answer: other, sub_results: [sub("첫째", stat), sub("둘째", other), sub("셋째", stat)] });
  expect(cardHeadlines(multi).map((h) => h.label)).toEqual(["첫째", "둘째", "셋째"]);
  expect(citations(multi).map((c) => c.key)).toEqual(["101_DT_A", "101_DT_B"]); // in answer order, no repeats
  expect(cardHeadlines(parse(ANSWERED))).toEqual([{ label: null, head: headline(parse(ANSWERED)) }]);
  // the 출처 line is the source box's to show (it names and links the table); the card says the answer only
  expect(displayText("100명입니다.\n\n출처: KOSIS / 조사 / 표 (http://kosis.kr/a?b=1&c=2)")).toBe("100명입니다.");
  expect(displayText("100명입니다.\n참고: 2024년 잠정치입니다.\n\n출처: KOSIS / 조사 / 표; KOSIS / 조사 / 표2"))
    .toBe("100명입니다.\n참고: 2024년 잠정치입니다.");
  expect(displayText("출처가 다른 두 통계의 차이는 10명입니다.")).toBe("출처가 다른 두 통계의 차이는 10명입니다.");
});

test("a sub-question label drops its request ending", () => {
  expect(questionLabel("2024년 사망자 수 알려 줘")).toBe("2024년 사망자 수");
  expect(questionLabel("2024년 출생아 수 알려주세요")).toBe("2024년 출생아 수");
  expect(questionLabel("2023년 합계출산율은?")).toBe("2023년 합계출산율");
  expect(questionLabel("서울 고령 인구 비율 좀 보여 줘")).toBe("서울 고령 인구 비율");
  expect(questionLabel("2024년 출생아 수")).toBe("2024년 출생아 수");
  expect(questionLabel("서울은?")).toBe("서울");
  expect(questionLabel("알려 줘")).toBe("알려 줘"); // nothing left: keep the question
});

test("a label keeps a word that only looks like a particle", () => {
  expect(questionLabel("서울 평균 나이?")).toBe("서울 평균 나이");
});

test("announcement: the card's own words once, a refusal or failure led by its title (T3-78)", () => {
  const answered = ChatResult.parse(ANSWERED);
  expect(announcement(answered)).toBe(`${COPY.a11y.arrived} ${displayText(answered.answer).trim()}`);
  const refused = ChatResult.parse(REFUSED);
  expect(announcement(refused).startsWith(refusalTitle(refusalReason(refused)).title)).toBe(true);
  expect(announcement(ChatResult.parse(CLARIFY)).startsWith(COPY.a11y.clarify)).toBe(true);
  expect(announcement(ChatResult.parse(PARTIAL)).startsWith(COPY.a11y.partArrived)).toBe(true);
  // no link text is read out (the card shows none either)
  expect(announcement(ChatResult.parse({ ...ANSWERED, answer: "합계 100명 (https://kosis.kr/x)" }))).toBe(`${COPY.a11y.arrived} 합계 100명`);
});

const reading = (data: Record<string, unknown>) => ({ type: "data-reading" as const, data: ReadingEvent.parse(data) });
const msg = (parts: ChatMessage["parts"]) => ({ parts });

test("the reading lines: table names and the conditions as chips, a retry replaces, sub-questions stack (T3-105)", () => {
  const t = { key: "101_A", survey_name: "인구동향조사", table_name: "시도별 출생아수" };
  const one = readings(msg([reading({ tables: [t], years: [2024], regions: ["서울특별시"], dimensions: ["성"], retry: false })]));
  expect(one).toEqual([{ retry: false, tables: ["인구동향조사 · 시도별 출생아수"], chips: ["2024년", "서울특별시", "성별"] }]);
  // a range, a month, the latest data; a table missing from tables.csv shows no name, only its conditions
  expect(readingChips(ReadingEvent.parse({ period_start: "2015", period_end: "202403", recent: false }))).toEqual(["2015년~2024년 3월"]);
  expect(readingChips(ReadingEvent.parse({ recent: true }))).toEqual(["최근 자료"]);
  expect(readings(msg([reading({ tables: [{ key: "101_X", survey_name: null, table_name: null }], years: [2024] })]))[0].tables).toEqual([]);
  // retry on another table replaces the entry; a decomposed turn stacks; the same event twice (reconnect) shows once
  const other = { key: "101_B", survey_name: "조사", table_name: "표 B" };
  const retried = readings(msg([reading({ tables: [t], years: [2024] }), reading({ tables: [other], years: [2024], retry: true })]));
  expect(retried).toEqual([{ retry: true, tables: ["조사 · 표 B"], chips: ["2024년"] }]);
  expect(readings(msg([reading({ tables: [t] }), reading({ tables: [other] }), reading({ tables: [other] })]))).toHaveLength(2);
  // a reconnect sends the question again: only the last attempt's parts count (no A, B, A; no table refused before)
  const at = (id: string, data: Record<string, unknown>) => ({ ...reading(data), id });
  const again = readings(msg([at("reading-0-0", { tables: [t] }), at("reading-0-1", { tables: [other] }),
    at("reading-1-0", { tables: [t] }), at("reading-1-1", { tables: [other] })]));
  expect(again.map((r) => r.tables)).toEqual([["인구동향조사 · 시도별 출생아수"], ["조사 · 표 B"]]);
  expect(readings(msg([at("reading-0-0", { tables: [other] }), at("reading-1-0", { tables: [t] })])).map((r) => r.tables))
    .toEqual([["인구동향조사 · 시도별 출생아수"]]);
  // a bad payload is dropped field by field, never a number shown
  expect(readingChips(ReadingEvent.parse({ years: "2024", regions: 3 }))).toEqual([]);
});

test("reading moves the card to phase 1 even with no search node (a turn reusing the last table, T3-105)", () => {
  const m = msg([reading({ tables: [] })]);
  expect(nowStep(m)).toBe("compute");
  expect(progress(m)).toBe(2);
});
