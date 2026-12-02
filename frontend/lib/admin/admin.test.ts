import { expect, test } from "@jest/globals";

import { apiQuery, DEFAULT_FILTER, filterFrom, filterQuery, kstToday, metricsQuery, rangeOf, TABS, tabFrom } from "./filter.ts";
import { countFrame } from "../motion/count-up.ts";
import { count, dotDate, numberPart, sec, secPart, share, shortDate, signed, tickIndexes, withUnit } from "./format.ts";
import { AdminMetrics } from "./schemas.ts";
import { toView } from "./view.ts";

test("tab: read from the address, unknown or missing is summary, summary stays out of the address (T3-77)", () => {
  expect(tabFrom({})).toBe("summary");
  expect(tabFrom({ tab: "usage" })).toBe("usage");
  expect(tabFrom({ tab: ["cost", "quality"] })).toBe("cost");
  expect(tabFrom({ tab: "요약" })).toBe("summary");
  expect(metricsQuery(DEFAULT_FILTER, "summary")).toBe(filterQuery(DEFAULT_FILTER));
  for (const t of TABS) {
    const back = new URLSearchParams(metricsQuery(DEFAULT_FILTER, t));
    expect([tabFrom(back), filterFrom(back)]).toEqual([t, DEFAULT_FILTER]);
  }
});

test("axis labels: at most 7, evenly spaced, first and last kept (T3-77)", () => {
  expect(tickIndexes(5)).toEqual([0, 1, 2, 3, 4]);
  expect(tickIndexes(30)).toEqual([0, 5, 10, 15, 19, 24, 29]);
  expect(tickIndexes(7)).toHaveLength(7);
  expect(tickIndexes(0)).toEqual([]);
});

test("filter: read from the address, unknown or missing values fall back to the default", () => {
  expect(filterFrom({})).toEqual(DEFAULT_FILTER);
  expect(filterFrom({ period: "30d", user: "guest", internal: "1" })).toEqual({ period: "30d", user: "guest", internal: true });
  expect(filterFrom({ period: "today", user: ["member", "guest"], internal: "yes" })).toEqual({ ...DEFAULT_FILTER, user: "member" });
  const f = { period: "yesterday", user: "member", internal: true } as const;
  expect(filterFrom(new URLSearchParams(filterQuery(f)))).toEqual(f);
});

test("periods end yesterday (KST), as the operator app's metrics do", () => {
  expect(rangeOf("yesterday", "2026-11-27")).toEqual({ start: "2026-11-26", end: "2026-11-26" });
  expect(rangeOf("7d", "2026-11-27")).toEqual({ start: "2026-11-20", end: "2026-11-26" });
  expect(rangeOf("30d", "2026-03-01")).toEqual({ start: "2026-01-30", end: "2026-02-28" }); // Jan 30-31 + 28 days
  expect(apiQuery({ period: "7d", user: "guest", internal: false }, "2026-11-27")).toBe("start=2026-11-20&end=2026-11-26&user=guest&internal=false");
  expect(kstToday(new Date("2026-11-26T15:30:00Z"))).toBe("2026-11-27"); // 00:30 in Korea is already the next day
});

test("format: units, signs, shares and dates", () => {
  expect(withUnit(2841, "건")).toBe("2,841건");
  expect(withUnit(6.4, "%")).toBe("6.4%");
  expect(signed(128, "건")).toBe("+128");
  expect(signed(-1.2, "%p")).toBe("-1.2%p");
  expect(share(412, 988)).toBe("41.7%");
  expect(count(1204)).toBe("1,204");
  expect(dotDate("2026-11-19")).toBe("2026.11.19");
  expect(shortDate("2026-11-09")).toBe("11/09");
});

// A made-up operator app answer in the shape of GET /admin/api/metrics (log_metrics rows as JSON)
const summary = (n: number, refusedShare: number, ratio: number | null) => ({
  question_count: [{ n }],
  outcome_ratio: n ? [{ outcome: "answered", n: n - 1, share: 1 - refusedShare }, { outcome: "refused", n: 1, share: refusedShare }] : [],
  thumbs_up_ratio: [{ up: 3, down: 1, ratio }],
  latency: [{ p50: 1000, p95: 2000 }],
});
const answer = {
  filter: { start: "2026-11-20", end: "2026-11-26", user: "all", internal: false },
  notice: null,
  read_at: "2026-11-27T05:00:00+00:00",
  labels: { outcome: { answered: "답함", refused: "거절" }, reason: { no_period: "기간 없음" }, up: { easy: "이해하기 쉬움" }, down: {} },
  tabs: {
    summary: { rows: summary(10, 0.1, 0.75), daily: { question_count: [{ day: "2026-11-25", n: 4 }, { day: "2026-11-26" }] } },
    quality: { rows: { refusal_reasons: [{ reason_code: "no_period", n: 1 }], up_reasons: [{ choice: "easy", n: 3 }], down_reasons: [{ choice: "new_code", n: 1 }], failed_stages: [], rewrite_kinds: [] } },
    usage: { rows: {
      top_tables: [{ picked_key: "101_X", survey_name: null, n: 9 }],
      turns_per_conversation: [{ turns: "1", n: 6 }, { turns: "2", n: 1 }, { turns: "4+", n: 1 }],
      citation_click_rate: [{ clicked: 2, with_numbers: 8, rate: 0.25 }],
      abort_rate: [{ aborted: 1, questions: 11, rate: 0.0909 }],
      copy_rate: [{ copied: 3, answered: 9, rate: 0.3333 }],
      retry_rate: [{ after_failure: 1, regenerate: 2, unknown_origin: 0, auto_reconnect: 1, questions: 11, after_failure_rate: 0.0909, rate: 0.2727 }],
    } },
    cost: { rows: {
      llm_usage: [{ calls: 2.4, input_tokens: 4210.5, output_tokens: 612 }],
      log_quality: [{ reason: "bad_props", event_type: "citation_click", n: 3 }, { reason: "unknown_event_type", event_type: "", n: 1 }],
    } },
  },
  first_token: [{ p50: 2640, p95: 7980 }],
  previous: summary(8, 0.125, 0.8),
};

test("the operator app's answer becomes the cards: its numbers as they are, nothing made up", () => {
  const v = toView(AdminMetrics.parse(answer));
  const stat = Object.fromEntries(v.stats.map((s) => [s.key, s]));
  expect(stat.questions).toMatchObject({ value: 10, delta: 2, good: true });
  expect(stat.refusal_rate).toMatchObject({ value: 10, delta: -2.5, good: true }); // 10.0% vs 12.5%
  expect(stat.thumbs_up_rate).toMatchObject({ value: 75, delta: -5, good: false, note: "피드백 4건 중" });
  expect(stat.accuracy).toMatchObject({ value: null, delta: null }); // no stored source
  expect(v.answerTypes).toEqual([{ label: "답함", count: 9 }, { label: "거절", count: 1 }]);
  expect(v.refusals).toEqual([{ code: "no_period", label: "기간 없음", count: 1 }]);
  expect(v.downReasons).toEqual([{ label: "new_code", count: 1 }]); // an unknown code is shown as is
  expect(v.daily).toEqual([{ day: "2026-11-25", count: 4 }, { day: "2026-11-26", count: 0 }]);
  expect(v.rates.citationClick.value).toBe(25);
  expect(v.rates.multiTurn.value).toBe(25); // 2 of 8 conversations asked more than once
  expect(v.rates.dropBeforeAnswer.value).toBe(9.1);
  expect(v.tables).toEqual([{ key: "101_X", survey: "-", uses: 9 }]);
  expect(v.ttft).toEqual({ p50: 2640, p95: 7980 });
  expect(v.llm).toMatchObject({ calls: 2.4, costUsd: null });
  expect(v.latency).toEqual({ p50: 1000, p95: 2000 });
  expect(v.hourly).toBeNull();
  // T3-68: copy and retry rates as the operator app gave them, the retry split in the note; rejects by reason
  expect(v.rates.copyAnswer).toEqual({ value: 33.3, note: "답한 질문 9건 중 복사" });
  expect(v.rates.retry).toEqual({ value: 27.3, note: "오류 후 1 · 다시 받기 2 · 원래 턴 미상 0 · 자동 재연결 1(비율 밖)" });
  expect(v.logQuality).toEqual([
    { reason: "bad_props", eventType: "citation_click", count: 3 }, { reason: "unknown_event_type", eventType: "-", count: 1 },
  ]);
});

test("no range before (90-day limit) and no questions: no change, no rate", () => {
  const empty = { ...answer, previous: null, tabs: { ...answer.tabs, summary: { rows: summary(0, 0, null), daily: { question_count: [] } } } };
  const v = toView(AdminMetrics.parse(empty));
  expect(v.stats.map((s) => s.delta)).toEqual([null, null, null, null]);
  expect(v.stats.find((s) => s.key === "refusal_rate")!.value).toBeNull();
  expect(v.stats.find((s) => s.key === "thumbs_up_rate")!.value).toBeNull();
  expect(v.answerTypes).toEqual([]);
});

test("an answer missing a metric the screen draws fails the check", () => {
  const broken = { ...answer, tabs: { ...answer.tabs, cost: { rows: {} } } };
  expect(AdminMetrics.safeParse(broken).success).toBe(false);
});

test("a count-up on an admin number ends on the text the card showed before (T3-74)", () => {
  for (const [n, unit] of [[2841, "건"], [0, "건"], [1234567, "건"], [6.4, "%"], [87.8, "%"], [0, "%"], [3.3333, "%"]] as const) {
    const part = numberPart(n, unit);
    expect(`${part.value}${unit}`).toBe(withUnit(n, unit)); // number part + unit = the shown text
    expect(countFrame(part, 1) + unit).toBe(withUnit(n, unit)); // the last frame
    expect(countFrame(part, 0.5).split(".")[1]?.length ?? 0).toBe(unit === "%" ? 1 : 0); // width kept on the way
  }
  for (const ms of [8120, 950, 0]) expect(`${countFrame(secPart(ms), 1)}초`).toBe(sec(ms));
});
