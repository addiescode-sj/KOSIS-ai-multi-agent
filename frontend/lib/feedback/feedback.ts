import { request, type ApiResult } from "../backend/request.ts";
import { sessionHeaders } from "../chat/session.ts";

import {
  DOWN_CATEGORIES, FEEDBACK_CATEGORIES, FeedbackRequest, FeedbackResponse, REASON_MAX, UP_CATEGORIES,
  type FeedbackCategory, type FeedbackValue,
} from "./schemas.ts";
import { COPY } from "../copy.ts";

// 👍/👎 on one answer: POST /feedback through /api/feedback (api.md 3장). The one place feedback is stored; the
// screen shows what was sent from the mutation, and a member's restored chat from GET /chat/{id}.

export { DOWN_CATEGORIES, FEEDBACK_CATEGORIES, REASON_MAX, UP_CATEGORIES, type FeedbackCategory, type FeedbackValue };

export const CATEGORY_LABELS: Record<FeedbackCategory, string> = {
  accurate_number: COPY.feedback.categories.accurate_number,
  right_table: COPY.feedback.categories.right_table,
  easy: COPY.feedback.categories.easy,
  chart_helpful: COPY.feedback.categories.chart_helpful,
  wrong_number: COPY.feedback.categories.wrong_number,
  wrong_table: COPY.feedback.categories.wrong_table,
  hard: COPY.feedback.categories.hard,
  other: COPY.feedback.categories.other,
};

export type FeedbackInput = {
  requestId: string;
  value: FeedbackValue;
  category: string | null; // null: the value only, no choice made (api.md 3장 제안값)
  reason?: string;
};

export type FeedbackResult = { ok: true; updated: boolean } | { ok: false; code: string; message: string };

/** What the form may send, in the words the form shows: null when fine. FeedbackRequest checks the same again. */
export function feedbackProblem(input: FeedbackInput): string | null {
  if (input.category !== null && !(FEEDBACK_CATEGORIES[input.value] as readonly string[]).includes(input.category)) {
    return COPY.feedback.errors.badChoice;
  }
  const reason = input.reason?.trim() ?? "";
  if ([...reason].length > REASON_MAX) return COPY.feedback.errors.tooLong(REASON_MAX);
  if (input.category === "other" && !reason) return COPY.feedback.errors.otherNeedsReason;
  return null;
}

/** The POST /feedback body, before its schema check: reason trimmed, left out when empty. */
export function feedbackBody(input: FeedbackInput) {
  const reason = input.reason?.trim();
  return {
    request_id: input.requestId,
    value: input.value,
    category: input.category,
    ...(reason ? { reason } : {}),
  };
}

const MESSAGES: Record<number, string> = {
  404: COPY.feedback.errors.gone,
  422: COPY.feedback.errors.invalid,
  429: COPY.feedback.errors.tooOften,
};

/** The answer as the form reads it; a fixed message when the server sent none of its own. */
export function feedbackFrom(res: ApiResult<FeedbackResponse>): FeedbackResult {
  if (res.ok) return { ok: true, updated: res.data.updated };
  if (res.code === "network") return { ok: false, code: "network", message: COPY.feedback.errors.network };
  const fixed = res.status !== null ? MESSAGES[res.status] : undefined;
  const own = !res.code.startsWith("http_") && res.code !== "bad_response";
  return { ok: false, code: res.code, message: own ? res.message : (fixed ?? res.message) };
}

export async function sendFeedback(input: FeedbackInput): Promise<FeedbackResult> {
  const problem = feedbackProblem(input);
  if (problem) return { ok: false, code: "invalid_feedback", message: problem };
  return feedbackFrom(await request("/api/feedback", {
    method: "POST",
    headers: sessionHeaders(),
    body: feedbackBody(input),
    bodySchema: FeedbackRequest,
    responseSchema: FeedbackResponse,
  }));
}
