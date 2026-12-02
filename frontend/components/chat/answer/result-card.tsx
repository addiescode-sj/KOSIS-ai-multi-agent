import { AlertTriangle } from "@/components/icons";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { answerKind, unverified } from "@/lib/chat/answer";
import type { ChatResult } from "@/lib/chat/schemas";
import type { Citation } from "@/types/answer";
import type { Ask } from "@/types/chat";

import { Answered } from "./answered";
import { Clarify } from "./clarify";
import { Notice } from "./notice";
import { Partial } from "./partial";
import { Refused } from "./refused";
import { SourceBlock } from "./source-block";
import { COPY } from "@/lib/copy";

// The card for one finished turn, chosen by its outcome. actions: the copy button (top right), footer: feedback.
export function ResultCard({ result, live = false, onAsk, onCitation, actions, footer }: {
  result: ChatResult;
  live?: boolean; // streamed in on this screen: the 핵심 수치 counts up (T3-64)
  onAsk?: Ask;
  onCitation?: (c: Citation) => void;
  actions?: ReactNode;
  footer?: ReactNode;
}) {
  const kind = answerKind(result);
  return (
    // glass .lit: the answer being read (focus inside: copy, source link, feedback) lights its edge (T3-71)
    <Card className="lit space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <div className="flex items-center gap-1.5">
          {result.reused_table && <Badge variant="blue">{COPY.result.badge.reusedTable}</Badge>}
          {result.degraded && <Badge variant="amber">{COPY.result.badge.degraded}</Badge>}
          {kind === "answered" && (unverified(result)
            ? <Badge variant="amber">{COPY.result.badge.unverified}</Badge>
            : <Badge variant="green">{COPY.result.badge.answered}</Badge>)}
          {kind === "partial" && <Badge variant="amber">{COPY.result.badge.partial}</Badge>}
          {actions}
        </div>
      </div>
      {kind === "answered" && <Answered result={result} live={live} />}
      {kind === "partial" && <Partial result={result} live={live} />}
      {kind === "clarify" && <Clarify result={result} onAsk={onAsk} />}
      {kind === "refused" && <Refused result={result} live={live} onAsk={onAsk} />}
      {kind === "failed" && (
        <Notice icon={AlertTriangle} tone="red" title={COPY.failed.title}>
          <p className="whitespace-pre-wrap">{result.answer || result.chart_note}</p>
          <p>{COPY.failed.retry}</p>
        </Notice>
      )}
      {result.chart_note && kind !== "failed" && <p className="text-[13px] text-warning">{result.chart_note}</p>}
      <SourceBlock result={result} onOpen={onCitation} />
      {footer}
    </Card>
  );
}
