import { expect, test } from "@jest/globals";

import { REVEAL_MS, revealPieces } from "./reveal.ts";

const ANSWER = "2024년 값은 관광취업 3,164명, 관광상륙 135명입니다.\n참고: 질문의 조건\n\n출처: KOSIS / 국제인구이동통계";

test("the pieces joined back are the text itself", () => {
  expect(revealPieces(ANSWER).map((p) => p.text).join("")).toBe(ANSWER);
});

test("a number is never cut: every word is whole", () => {
  const words = revealPieces(ANSWER).filter((p) => p.delayMs !== null).map((p) => p.text);
  expect(words).toContain("3,164명,");
  expect(words).toEqual(ANSWER.split(/\s+/).filter(Boolean));
});

test("words come in order and the last one starts before the reveal ends", () => {
  const long = Array.from({ length: 300 }, (_, i) => `w${i}`).join(" ");
  const delays = revealPieces(long).flatMap((p) => (p.delayMs === null ? [] : [p.delayMs]));
  expect(delays[0]).toBe(0);
  expect(delays.every((d, i) => i === 0 || d >= delays[i - 1])).toBe(true);
  expect(delays.at(-1)).toBeLessThan(REVEAL_MS);
});

test("empty text has no pieces", () => {
  expect(revealPieces("")).toEqual([]);
});
