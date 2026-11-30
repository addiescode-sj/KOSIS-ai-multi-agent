import fixtures from "@/fixtures/demo.json";

import { ChatResult } from "./schemas";

// Demo branch only: the backend is off, so /api/chat answers from recorded results (scripts/capture-demo.mjs).
// A question without a recording gets a refusal card that says the server is off, instead of a call that would hang.
const RECORDED = fixtures as Record<string, unknown>;

export const SERVER_OFF_ANSWER =
  "지금은 데모 모드라 서버가 꺼져 있어 새 질문에는 응답할 수 없습니다.\n아래 추천 질문을 누르면 미리 저장해 둔 실제 응답을 볼 수 있습니다.";

export function demoResult(question: string): ChatResult {
  const recorded = RECORDED[question.trim()];
  if (recorded) return ChatResult.parse(recorded);
  return ChatResult.parse({
    question, route: "refuse", no_answer: true, no_answer_reason: "server_off", outcome: "refused",
    answer: SERVER_OFF_ANSWER, answer_origin: "demo",
  });
}
