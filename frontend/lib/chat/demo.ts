import fixtures from "@/fixtures/demo.json";

import { ChatResult } from "./schemas";
import { COPY } from "../copy.ts";

// Demo branch only: the backend is off, so /api/chat answers from recorded results (scripts/capture-demo.mjs).
// A question without a recording gets a refusal card that says the server is off, instead of a call that would hang.
const RECORDED = fixtures as Record<string, unknown>;

export const SERVER_OFF_ANSWER =
  COPY.serverOff.text;

export function demoResult(question: string): ChatResult {
  const recorded = RECORDED[question.trim()];
  if (recorded) return ChatResult.parse(recorded);
  return ChatResult.parse({
    question, route: "refuse", no_answer: true, no_answer_reason: "server_off", outcome: "refused",
    answer: SERVER_OFF_ANSWER, answer_origin: "demo",
  });
}
