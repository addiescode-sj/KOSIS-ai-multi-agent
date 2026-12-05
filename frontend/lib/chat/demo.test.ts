import { describe, expect, it } from "@jest/globals";

import fixtures from "@/fixtures/demo.json";

import { answerKind, refusalReason } from "./answer";
import { demoResult, SERVER_OFF_ANSWER } from "./demo";

describe("demoResult", () => {
  it("answers an unrecorded question with the server-off refusal", () => {
    const r = demoResult("부산 인구는?");
    expect(answerKind(r)).toBe("refused");
    expect(refusalReason(r)).toBe("server_off");
    expect(r.answer).toBe(SERVER_OFF_ANSWER);
  });

  it("replays every recorded result as it was saved", () => {
    for (const [q, saved] of Object.entries(fixtures as Record<string, { answer: string }>)) {
      expect(demoResult(` ${q} `).answer).toBe(saved.answer);
    }
  });
});
