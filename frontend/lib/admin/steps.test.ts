import { expect, test } from "@jest/globals";

import { depthOf, stepName } from "./steps.ts";

test("steps read as Korean names; an unknown tool keeps its own name (T3-98)", () => {
  expect(stepName({ name: "invoke_agent", kind: "turn", model: null })).toBe("질문 전체");
  expect(stepName({ name: "execute_tool rewrite_queries", kind: "tool", model: null })).toBe("검색용·계산용 문장 만들기");
  expect(stepName({ name: "chat qwen", kind: "llm", model: "qwen" })).toBe("LLM 호출 (qwen)");
  expect(stepName({ name: "execute_tool new_tool", kind: "tool", model: null })).toBe("new_tool");
});

test("depth follows parent_seq and stops on a loop", () => {
  const d = depthOf([{ seq: 0, parent_seq: null }, { seq: 1, parent_seq: 0 }, { seq: 2, parent_seq: 1 }, { seq: 3, parent_seq: 3 }]);
  expect([d.get(0), d.get(1), d.get(2), d.get(3)]).toEqual([0, 1, 2, 8]);
});
